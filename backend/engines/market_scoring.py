"""Brief-specific market scores for Prudex's competitor stage.

Everything here is deterministic and offline: no LLM call. It reads the five
brief fields, matches them (whole words only) against competitor_pool.py, takes
the real-company lookalikes from case_engine, and turns that evidence into:

* sector detection, including the traditional sectors (agri/dairy, food
  service, retail, manufacturing, building materials, local services);
* a competitor set in up to four tiers (MNC, traditional, local habit, startup);
  a tier the brief gives no evidence for stays empty;
* saturation computed from the evidence (confidence is in engines/confidence.py);
* a durability read and a short 1 / 5 / 10+ year timeline;
* brief checks: "unclear idea" for gibberish or very vague briefs, and an
  India-only warning when the brief points at another country.
"""

from __future__ import annotations

from functools import lru_cache
import json
from pathlib import Path
import re

from core.offer import offer_text
from engines.competitor_pool import (
    COMMON_CHANNEL_WORDS,
    FOREIGN_MARKERS,
    FOREIGN_SYMBOLS,
    HABIT,
    INDIA_MARKERS,
    LOCAL_HABITS,
    MNC,
    NECESSITY_WORDS,
    POOL,
    RECURRING_WORDS,
    SECTOR_KEYWORDS,
    SECTOR_META,
    STARTUP,
    TIERS,
    TRAD,
    WORKING_CAPITAL_WORDS,
)

BASE_DIR = Path(__file__).resolve().parent.parent  # backend/
COMPANIES_PATH = BASE_DIR / "knowledge_base" / "companies.json"

BRIEF_FIELDS = ("concept", "target_user", "core_problem", "expected_price_point", "acquisition_channel")
TIER_LABELS = {
    MNC: "Large companies",
    TRAD: "Local and traditional businesses",
    HABIT: "What people do on their own",
    STARTUP: "Newer companies",
}
# How many entries each tier may show on the board.
TIER_LIMITS = {MNC: 3, TRAD: 2, HABIT: 2, STARTUP: 3}
TRADITIONAL_SECTORS = {"AGRI_DAIRY", "FOOD_SERVICE", "RETAIL_TRADING", "MANUFACTURING", "BUILDING_MATERIALS", "LOCAL_SERVICES"}
LIVE_STATUSES = {"Active", "Public", "Acquired"}

# Extra Indian place words so "Gujarat" or "Pune" count as India markers.
INDIA_PLACES = (
    "bharat", "gujarat", "maharashtra", "karnataka", "tamil nadu", "kerala", "punjab", "haryana", "rajasthan",
    "uttar pradesh", "bihar", "odisha", "assam", "telangana", "andhra", "bengal", "madhya pradesh", "goa",
    "mumbai", "delhi", "bengaluru", "bangalore", "hyderabad", "chennai", "kolkata", "pune", "ahmedabad",
    "surat", "jaipur", "lucknow", "indore", "anand", "kochi", "coimbatore", "patna", "nagpur", "tier 2", "tier 3",
    "upi", "kirana", "gst", "msme",
)

# Small everyday vocabulary used with the company corpus to tell real words
# from keyboard noise ("asdf qwe zzz").
COMMON_WORDS = frozenset(
    "a an the and or but for to of in on at by with from into per our we you they their them it its is are was "
    "be been can will would should could may might do does did not no yes this that these those who what when "
    "where why how which all any each every some more most less few many much one two three four five ten "
    "small big large local new old good bad high low cheap costly free paid price prices pay pays paying month "
    "monthly year yearly week weekly day daily rupee rupees rs inr lakh crore app apps tool tools platform "
    "service services business businesses customer customers user users owner owners shop shops buyer buyers "
    "seller sellers people family families farmer farmers village villages city cities town towns time money "
    "help helps sell sells buy buys order orders make makes need needs want wants use uses using get gets work "
    "works worker workers staff team teams manage managing track tracking record records collect collection "
    "deliver delivery home office market markets cafe restaurant milk food".split()
)

_WORD_RE = re.compile(r"[a-z0-9₹£$€]+")


def normalise(text: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", (text or "").lower()))


def phrase_hit(normalised_text: str, phrase: str) -> bool:
    """Whole word / phrase match with an optional plural 's' ("feed" never matches "feedback")."""
    words = re.findall(r"[a-z0-9]+", phrase.lower())
    if not words:
        return False
    pattern = r"\b" + r"\s+".join(re.escape(w) for w in words) + r"s?\b"
    return re.search(pattern, normalised_text) is not None


def hits(normalised_text: str, phrases: tuple[str, ...] | list[str]) -> list[str]:
    return [p for p in phrases if phrase_hit(normalised_text, p)]


def brief_dict(brief: object) -> dict[str, str]:
    if isinstance(brief, dict):
        data = brief
    else:
        data = brief.model_dump()  # pydantic StructuredBusinessInput
    return {key: str(data.get(key) or "") for key in BRIEF_FIELDS}


@lru_cache(maxsize=1)
def corpus_vocabulary() -> frozenset[str]:
    """Words that appear in the real-company corpus plus every pool keyword."""
    vocab: set[str] = set(COMMON_WORDS)
    for _, keywords in SECTOR_KEYWORDS:
        for keyword in keywords:
            vocab.update(re.findall(r"[a-z0-9]+", keyword))
    for entries in (*POOL.values(), LOCAL_HABITS):
        for name, _tier, what, _strength, keywords in entries:
            vocab.update(re.findall(r"[a-z0-9]+", f"{name} {what} {' '.join(keywords)}".lower()))
    for words in (RECURRING_WORDS, NECESSITY_WORDS, WORKING_CAPITAL_WORDS, COMMON_CHANNEL_WORDS, INDIA_MARKERS, INDIA_PLACES, FOREIGN_MARKERS):
        for word in words:
            vocab.update(re.findall(r"[a-z0-9]+", word))
    if COMPANIES_PATH.exists():
        try:
            records = json.loads(COMPANIES_PATH.read_text(encoding="utf-8"))
            for record in records:
                text = " ".join(str(record.get(key) or "") for key in ("name", "one_liner", "description", "industry", "subindustry"))
                vocab.update(re.findall(r"[a-z]{2,}", text.lower()))
        except (OSError, ValueError):
            pass
    return frozenset(vocab)


def _is_real_word(token: str, vocab: frozenset[str]) -> bool:
    if token.isdigit():
        return True
    if len(token) < 2:
        return False
    if re.search(r"(.)\1\1", token):  # "zzz", "aaaa"
        return False
    if token in vocab:
        return True
    singular = token[:-1] if token.endswith("s") else token
    return singular in vocab


# ---------------------------------------------------------------------------
# Brief checks
# ---------------------------------------------------------------------------

def brief_quality(brief: object) -> dict:
    """How complete and specific the brief is, and whether it is readable at all."""
    fields = brief_dict(brief)
    vocab = corpus_vocabulary()
    tokens_all: list[str] = []
    real_all: list[str] = []
    filled_fields = 0
    for key, value in fields.items():
        tokens = re.findall(r"[a-z0-9]+", value.lower())
        real = [t for t in tokens if _is_real_word(t, vocab)]
        tokens_all.extend(tokens)
        real_all.extend(real)
        # A field counts as answered when it carries at least two real words
        # (price may be just a number, e.g. "₹499/month").
        if len(real) >= (1 if key == "expected_price_point" else 2):
            filled_fields += 1
    text = normalise(" ".join(fields.values()))
    real_ratio = (len(real_all) / len(tokens_all)) if tokens_all else 0.0
    has_price_number = bool(re.search(r"\d", fields["expected_price_point"]))
    has_place = bool(hits(text, INDIA_PLACES + INDIA_MARKERS + FOREIGN_MARKERS))
    content_words = [t for t in real_all if t not in COMMON_WORDS and not t.isdigit()]
    specificity = round(
        filled_fields * 12          # 0-60: all five fields answered
        + min(20, len(set(content_words)))  # 0-20: distinct content words
        + (10 if has_price_number else 0)
        + (10 if has_place else 0)
    )
    specificity = max(0, min(100, specificity))
    missing = [key for key, value in fields.items() if len([t for t in re.findall(r"[a-z0-9]+", value.lower()) if _is_real_word(t, vocab)]) < (1 if key == "expected_price_point" else 2)]
    return {
        "real_words": len(real_all),
        "total_words": len(tokens_all),
        "real_ratio": round(real_ratio, 2),
        "filled_fields": filled_fields,
        "missing_fields": missing,
        "has_price_number": has_price_number,
        "has_place": has_place,
        "specificity": specificity,
    }


def offer_words(brief: object) -> str:
    """What is sold, ready for matching. Words that only describe the buyer are left out (core/offer.py)."""
    fields = brief_dict(brief)
    return normalise(offer_text(fields["concept"], fields["target_user"]))


# Types that can carry a traditional trade: a marketplace for tiffins is still about food. Software sold to
# restaurants is not, so any other type keeps its own sector.
TRADE_CARRIERS = frozenset({"GENERAL_BUSINESS", "QUICK_COMMERCE", "MARKETPLACE", "D2C_BRAND", "CONSUMER_SOCIAL", "HYPERLOCAL_LOGISTICS"})


def detect_sector(brief: object, domain: str = "") -> tuple[str, dict[str, int]]:
    """The trade of what is SOLD, by whole-word keyword hits; '' when nothing matches.

    `domain` is the business type already chosen, when known: it settles ties such as "restaurant software"."""
    text = offer_words(brief)
    scores = {sector: len(hits(text, keywords)) for sector, keywords in SECTOR_KEYWORDS}

    def best(sectors) -> str:
        top = max(sectors, key=lambda sector: scores[sector], default="")
        return top if top and scores[top] > 0 else ""

    if not domain:
        return best(scores), scores
    trade = best([sector for sector in scores if sector in TRADITIONAL_SECTORS]) if domain in TRADE_CARRIERS else ""
    same = best([sector for sector in scores if SECTOR_META[sector]["domain"] == domain])
    return trade or same or ("" if domain == "GENERAL_BUSINESS" else domain), scores


# Words that describe nothing specific about a business. A brief whose concept,
# buyer and problem are built only from these (plus the common words above) is too
# generic to analyse, even when every word is a real English word.
GENERIC_WORDS = frozenset(
    "everyone everybody anyone anybody someone somebody person persons people human humans world life lives "
    "thing things stuff something everything anything way ways idea ideas problem problems issue issues solution "
    "solutions hard easy easier better best great nice simple simpler fast faster slow slower quick quickly "
    "difficult tough boring social media online offline internet digital smart modern marketing advertising "
    "ads ad word mouth website web mobile just really very also like lot lots kind sort type types other others "
    "everyday general various different connect connects connecting share sharing helping helpful useful find "
    "finding needs need who needs it its".split()
)
# Fewer distinct specific words than this across concept, buyer and problem means too generic to analyse.
MIN_SPECIFIC_WORDS = 5


def specific_words(brief: object) -> set[str]:
    """Distinct real content words in the concept, buyer and problem fields that are not generic filler."""
    fields = brief_dict(brief)
    vocab = corpus_vocabulary()
    found: set[str] = set()
    for key in ("concept", "target_user", "core_problem"):
        for token in re.findall(r"[a-z0-9]+", fields[key].lower()):
            if token.isdigit() or token in COMMON_WORDS or token in GENERIC_WORDS:
                continue
            singular = token[:-1] if token.endswith("s") else token
            if singular in COMMON_WORDS or singular in GENERIC_WORDS:
                continue
            if _is_real_word(token, vocab):
                found.add(token)
    return found


def unclear_idea(brief: object) -> dict | None:
    """Return a message asking for more detail when the brief is noise or too vague to analyse."""
    quality = brief_quality(brief)
    sector, _ = detect_sector(brief)
    reasons = []
    if quality["real_words"] < 6 or quality["real_ratio"] < 0.5:
        reasons.append("most of the text is not readable words")
    elif quality["filled_fields"] < 3 and not sector:
        reasons.append("too few fields describe a real buyer, problem or product")
    elif len(specific_words(brief)) < MIN_SPECIFIC_WORDS:
        reasons.append("the concept, buyer and problem are too generic to tell what the business is")
    if not reasons:
        return None
    missing = ", ".join(field.replace("_", " ") for field in quality["missing_fields"]) or "all fields"
    return {
        "code": "UNCLEAR_IDEA",
        "message": (
            "This idea is not clear enough to analyse: " + "; ".join(reasons) + ". "
            f"Please add plain detail to: {missing}. Say what you sell, who pays, what problem it fixes, "
            "the price, and how you will reach buyers."
        ),
        "quality": quality,
    }


def india_warning(brief: object) -> str:
    """Prudex's competitor pool and personas are India-only; say so when the brief is elsewhere."""
    raw = " ".join(brief_dict(brief).values())
    text = normalise(raw)
    foreign = hits(text, FOREIGN_MARKERS)
    symbols = [s for s in FOREIGN_SYMBOLS if s in raw]
    india = hits(text, INDIA_MARKERS + INDIA_PLACES) or ("₹" in raw)
    if (foreign or symbols) and not india:
        seen = ", ".join([*foreign[:3], *symbols[:2]])
        return (
            f"This brief mentions a market outside India ({seen}). Prudex's competitors, buyers and prices are "
            "India-only, so treat this board as an Indian version of the idea, not an analysis of that market."
        )
    return ""


# ---------------------------------------------------------------------------
# Competitors by tier
# ---------------------------------------------------------------------------

# Pool keywords too common to prove a match alone ("shop" matched every retailer in India).
WEAK_MATCH_WORDS = frozenset(
    "shop shops store general local home time service services business online price products small customer support "
    "sales family call calls order orders group groups value cheap social work job test tests free city goods consumer "
    "retail delivery daily fast class unit self busy trust community nearby video content short share it office fashion "
    "search market trade custom care personal natural health house site parts tools storage".split()
)


def match_tiers(sector: str, brief: object) -> dict[str, list[dict]]:
    """Whole-word keyword matches from the pool, grouped by tier, strongest relevance first.

    An entry needs at least one specific keyword hit. A tier with no real match stays empty:
    nothing is added to fill it.
    """
    # The sector is the trade of what is SOLD, so its sellers may match on the offer or on the problem it solves
    # ("restaurant food is oily" brings in food delivery apps). The buyer, the sales channel and the price never
    # count: a restaurant that buys an attendance app does not make Haldiram's a rival.
    text = f"{offer_words(brief)} {normalise(brief_dict(brief)['core_problem'])}"
    entries = list(POOL.get(sector or "GENERAL_BUSINESS") or POOL.get("GENERAL_BUSINESS") or ()) + list(LOCAL_HABITS)
    by_tier: dict[str, list[dict]] = {tier: [] for tier in TIERS}
    for name, tier, what, strength, keywords in entries:
        matched_words = hits(text, keywords)
        if not any(word not in WEAK_MATCH_WORDS for word in matched_words):
            continue
        by_tier[tier].append({
            "name": name, "tier": tier, "what_it_does": what, "strength": strength,
            "matched_words": matched_words, "matched": True,
        })
    for tier, rows in by_tier.items():
        rows.sort(key=lambda row: (-len(row["matched_words"]), -row["strength"]))
        by_tier[tier] = rows[: TIER_LIMITS[tier]]
    return by_tier


def sells_in_india(case) -> bool:
    """A similar company abroad shows what happened to the idea, but it does not take this founder's buyers."""
    return any("India" in region for region in getattr(case, "regions", None) or [])


def startup_lane_from_cases(cases: list, limit: int = 3) -> list[dict]:
    """Live Indian lookalikes go in the startup lane, with their source."""
    rows = []
    for case in cases:
        if getattr(case, "status", "") not in LIVE_STATUSES or not sells_in_india(case):
            continue
        rows.append({
            "name": case.name, "tier": STARTUP, "what_it_does": case.one_liner or case.description[:160],
            "strength": case_strength(case), "matched_words": [], "matched": True, "case": case,
        })
    return rows[:limit]


def case_strength(case) -> int:
    """Same proxy as main.case_strength: public 90, acquired 70, live 45-85 by team size."""
    import math
    if case.status == "Public":
        return 90
    if case.status == "Acquired":
        return 70
    team = case.team_size or 1
    return min(85, 45 + round(10 * math.log10(max(team, 1)) * 1.3))


# ---------------------------------------------------------------------------
# Scores
# ---------------------------------------------------------------------------

def compute_scores(brief: object, sector: str, tiers: dict[str, list[dict]], cases: list) -> dict:
    """How crowded the market is, from this brief's own evidence. Confidence lives in engines/confidence.py."""
    quality = brief_quality(brief)
    meta = SECTOR_META.get(sector or "GENERAL_BUSINESS", SECTOR_META["GENERAL_BUSINESS"])
    matched = [row for rows in tiers.values() for row in rows if row["matched"] and row.get("case") is None]
    live_cases = [c for c in cases if getattr(c, "status", "") in LIVE_STATUSES and sells_in_india(c)]
    dead_cases = [c for c in cases if getattr(c, "status", "") == "Inactive" and sells_in_india(c)]
    tier_counts = {tier: sum(1 for row in rows if row["matched"]) for tier, rows in tiers.items()}

    # Incumbent strength: mean strength of the competitors this brief actually matched
    # (pool entries plus live lookalikes). With no matches, a neutral 50 and low evidence.
    strength_rows = [row["strength"] for rows in tiers.values() for row in rows if row["matched"]]
    incumbent_strength = round(sum(strength_rows) / len(strength_rows)) if strength_rows else 50

    # Category density: half the sector's typical crowding, half this brief's own evidence
    # (matched competitors and live lookalikes), plus a little for each dead lookalike
    # (someone already tried it).
    evidence_crowding = min(100, 9 * len(matched) + 7 * len(live_cases))
    dead_bump = min(12, 4 * len(dead_cases))
    category_density = min(100, round(0.5 * meta["density"] + 0.5 * evidence_crowding) + dead_bump)

    saturation = round(incumbent_strength * 0.5 + category_density * 0.5)
    formula = (
        f"{saturation} is halfway between how strong the other options are ({incumbent_strength}) and how many there are ({category_density}). "
        + (f"Strength is the average of {len(strength_rows)} options that match what you sell. " if strength_rows
           else "No option in our list matched your brief, so strength is set to a neutral 50. ")
        + f"The count uses what is usual for this trade ({meta['density']}), {len(matched)} matched options, "
        f"{len(live_cases)} similar Indian companies still open and {len(dead_cases)} that shut down. "
        "Options suggested by AI are not counted."
    )

    return {
        "incumbent_strength": incumbent_strength,
        "category_density": category_density,
        "saturation_index": saturation,
        "saturation_formula": formula,
        "evidence_counts": {
            "matched_competitors": len(matched),
            "by_tier": tier_counts,
            "live_lookalikes": len(live_cases),
            "dead_lookalikes": len(dead_cases),
            "brief_specificity": quality["specificity"],
        },
    }


def durability_read(brief: object, sector: str) -> dict:
    """Sector durability adjusted for recurring, necessity and working-capital words."""
    meta = SECTOR_META.get(sector or "GENERAL_BUSINESS", SECTOR_META["GENERAL_BUSINESS"])
    text = normalise(" ".join(brief_dict(brief).values()))
    recurring = hits(text, RECURRING_WORDS)
    necessity = hits(text, NECESSITY_WORDS)
    capital = hits(text, WORKING_CAPITAL_WORDS)
    score = meta["durability"] + (6 if recurring else 0) + (6 if necessity else 0) - (6 if capital else 0)
    score = max(5, min(95, score))
    adjustments = []
    if recurring:
        adjustments.append(f"+6 repeat buying ({', '.join(recurring[:2])})")
    if necessity:
        adjustments.append(f"+6 everyday necessity ({', '.join(necessity[:2])})")
    if capital:
        adjustments.append(f"-6 cash tied up ({', '.join(capital[:2])})")
    note = meta["durability_note"]
    if adjustments:
        note += f" Adjusted from sector base {meta['durability']}: " + "; ".join(adjustments) + "."
    return {"score": score, "note": note}


def plain_timeline(sector: str, tiers: dict[str, list[dict]], durability: dict, saturation: int) -> dict:
    """Short 1 / 5 / 10+ year lines in plain language."""
    meta = SECTOR_META.get(sector or "GENERAL_BUSINESS", SECTOR_META["GENERAL_BUSINESS"])
    habit = (tiers.get(HABIT) or [{"name": "the way they manage today"}])[0]["name"]
    incumbent = (tiers.get(MNC) or tiers.get(TRAD) or [{"name": "the biggest local player"}])[0]["name"]
    crowded = saturation >= 65
    year_1 = (
        f"Some buyers may move away from {habit[:1].lower() + habit[1:]} if your offer suits them. If they do not switch at your price, change the offer before you spend on ads or staff."
    )
    year_5 = (
        f"{'This is a crowded trade. ' if crowded else ''}{incumbent[:1].upper() + incumbent[1:]} may copy what works for you. "
        f"You could stay ahead if buyers keep coming back, or if you have better terms or local contacts."
    )
    if durability["score"] >= 65:
        year_10 = f"Demand in {meta['label'].lower()} may still be there. Lasting could depend on loyal buyers and low costs."
    else:
        year_10 = f"Demand in {meta['label'].lower()} may change fast. You might have to change what you sell, or how you sell it."
    return {"year_1": year_1, "year_5": year_5, "year_10_plus": year_10}


def tiered_competitor_rows(sector: str, brief: object, cases: list) -> dict[str, list[dict]]:
    """Pool tiers with real-company startup matches placed first in the startup lane."""
    tiers = match_tiers(sector, brief)
    case_rows = startup_lane_from_cases(cases)
    if case_rows:
        pool_startups = [row for row in tiers[STARTUP] if row["matched"]]
        names = {row["name"].lower() for row in case_rows}
        tiers[STARTUP] = (case_rows + [row for row in pool_startups if row["name"].lower() not in names])[: TIER_LIMITS[STARTUP]]
    return tiers


def market_read(brief: object, cases: list, domain: str = "") -> dict:
    """One call for the competitor stage: sector, tiers, scores, durability, timeline, warning."""
    sector, sector_scores = detect_sector(brief, domain)
    tiers = tiered_competitor_rows(sector, brief, cases)
    scores = compute_scores(brief, sector, tiers, cases)
    durability = durability_read(brief, sector)
    meta = SECTOR_META.get(sector or "GENERAL_BUSINESS", SECTOR_META["GENERAL_BUSINESS"])
    return {
        "sector": sector or "GENERAL_BUSINESS",
        "sector_label": meta["label"],
        "sector_scores": sector_scores,
        "tiers": tiers,
        **scores,
        "durability": durability,
        "timeline": plain_timeline(sector, tiers, durability, scores["saturation_index"]),
        "india_warning": india_warning(brief),
    }
