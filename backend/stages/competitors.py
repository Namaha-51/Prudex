"""Stage 2: what this buyer uses or pays for today, how crowded the market is, and how to stand out.

Candidates come from two checked places: the India pool (specific keyword matches only) and real
lookalike companies. The model drops the ones that do not fit this buyer and may add options the pool
does not know, such as informal ones. Added names are always labelled HYPOTHESIS, carry no link and no
strength score, and lose any sentence that states an unchecked fact. The crowding and confidence scores
are computed in engines/market_scoring.py from the checked candidates only.
"""
import re

from core import llm_stage
from core.brief_facts import BriefFacts, brief_facts
from core.config import TIER_ALTERNATIVE_TYPE
from core.plain_language import plain_texts
from core.schemas import DomainPhysics, StructuredBusinessInput
from core.validators import clean_text, contains_banned_semantic_template, one_clause, semantic_atoms
from engines.case_engine import CaseMatch
from engines.competitor_pool import HABIT as TIER_HABIT, MNC as TIER_MNC, STARTUP as TIER_STARTUP, TIERS as COMPETITOR_TIERS, TRAD as TIER_TRAD
from engines.market_scoring import market_read
from prompts.competitors import competitor_prompt
from stages.evidence import lookalike_cases, strip_unknown_case_ids

MAX_OPTIONS = 7
FEW_OPTIONS = 4  # below this the board says the list is short
KIND_TIERS = {"BIG_COMPANY": TIER_MNC, "LOCAL_BUSINESS": TIER_TRAD, "OWN_HABIT": TIER_HABIT, "NEWER_COMPANY": TIER_STARTUP}
AI_SOURCE = "Suggested by AI from your brief. Not checked: confirm it with real buyers."
# Claims nobody checked: funding, launches, dates, market share, links.
UNCHECKED_CLAIM = re.compile(
    r"https?:|www\.|\.(?:com|in)\b|\b(?:funding|funded|raised|investors?|valuation|series [a-f]|crores?|millions?|billions?|"
    r"market share|market leader|launched|founded|acquired|ipo|listed company)\b|\b(?:19|20)\d\d\b|\d\s?%", re.IGNORECASE)
RUPEE_AMOUNT = re.compile(r"(?:₹|\brs\.?|\binr)\s*([\d,]+)", re.IGNORECASE)
OPTION_TEXT_KEYS = ("what_it_does", "why_buyers_pick_it", "where_it_falls_short", "founder_move", "current_signal")


def name_key(value: object) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", str(value or "").lower()))


def has_unchecked_claim(text: str, known_text: str) -> bool:
    """True when a sentence states a fact about a competitor that came from neither the brief nor the corpus."""
    known = set(re.findall(r"\d+", known_text.replace(",", "")))
    amounts = {match.replace(",", "") for match in RUPEE_AMOUNT.findall(text)}
    return bool(UNCHECKED_CLAIM.search(text)) or bool(amounts - known - {""})


def sentences(value: object, count: int, limit: int = 420) -> str:
    """The first `count` sentences, each ending in a full stop."""
    text = re.sub(r"\bRs\.\s*", "Rs ", clean_text(value, limit * 2))
    kept = " ".join(semantic_atoms(text)[:count])[:limit].strip(" ,;:")
    return kept if not kept or kept[-1] in ".!?" else f"{kept}."


def fallback_option_text(name: str, tier: str, facts: BriefFacts) -> dict[str, str]:
    """Short honest text when the model gave none: what the brief says, and what to go and ask."""
    why = {
        TIER_HABIT: f"It is familiar and costs {facts.buyer} little or nothing extra.",
        TIER_TRAD: f"It is nearby, and {facts.buyer} may already know and trust the people.",
        TIER_MNC: f"It is a well-known name, so {facts.buyer} may feel safe choosing it.",
        TIER_STARTUP: f"It sells something close to your idea, so {facts.buyer} may compare the two.",
    }[tier]
    move = {
        TIER_HABIT: f"Do the job once for a few buyers and show them the time or money saved, next to your price of {facts.price}.",
        TIER_TRAD: f"Visit two or three{facts.in_place} and note what buyers like, then offer the part they do badly.",
        TIER_MNC: f"Do not try to match everything it does. Fix one thing it leaves out for {facts.buyer}.",
        TIER_STARTUP: f"Try it yourself as a buyer, then write down what {facts.buyer} would still be missing.",
    }[tier]
    return {
        "why_buyers_pick_it": why,
        "where_it_falls_short": f"We do not know yet. Your brief says this is still a problem: {facts.problem}.",
        "founder_move": move,
        "current_signal": f"Ask five buyers how often they use {name} and what still goes wrong.",
    }


def option_text(row: dict | None, name: str, tier: str, facts: BriefFacts, known_text: str, unchecked_company: bool = False) -> dict[str, str]:
    """Model text for one option, field by field, with the honest fallback for anything unusable.

    unchecked_company: a company the model named itself. What it does well or badly is then unknown,
    so only the founder's move and the question to ask are taken from the model."""
    fallback = fallback_option_text(name, tier, facts)
    if unchecked_company:
        fallback["why_buyers_pick_it"] = f"AI thinks {facts.buyer} may compare you with it. We have not checked."
        fallback["where_it_falls_short"] = "We have not checked what it does badly. Try it, or ask someone who uses it."
        row = {**row, "why_buyers_pick_it": "", "where_it_falls_short": ""} if row else row
    if not row:
        return fallback
    written = {
        "why_buyers_pick_it": sentences(row.get("why_buyers_pick_it"), 1),
        "where_it_falls_short": sentences(row.get("where_it_falls_short"), 1),
        "founder_move": sentences(row.get("founder_move"), 2),
        "current_signal": sentences(row.get("what_to_ask"), 1),
    }
    for key, text in written.items():
        # The founder's own move may carry test numbers; statements about the option may not.
        about_option = key in {"why_buyers_pick_it", "where_it_falls_short"}
        unchecked = has_unchecked_claim(text, known_text) if about_option else "http" in text
        if len(text.split()) < 4 or unchecked or contains_banned_semantic_template(text):
            written[key] = fallback[key]
    if not 6 <= len(written["current_signal"].split()) <= 42:
        written["current_signal"] = fallback["current_signal"]
    return written


def select_options(rows: object, candidates: list[dict], own_product: str = "") -> list[tuple[dict, dict | None]]:
    """(option, model row) pairs in the model's order: listed candidates it kept, plus names it added.

    With no usable model answer, the matched candidates stand on their own."""
    by_key = {name_key(row["name"]): row for row in candidates}
    picked: list[tuple[dict, dict | None]] = []
    seen: set[str] = set()
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict):
            continue
        name = clean_text(row.get("name"), 80).strip(" .")
        key = name_key(name)
        if len(key) < 3 or key in seen or key == name_key(own_product):
            continue
        listed = by_key.get(key)
        if listed is None:
            tier = KIND_TIERS.get(clean_text(row.get("kind"), 30).upper())
            if tier is None or has_unchecked_claim(name, ""):
                continue
            listed = {"name": name[:1].upper() + name[1:], "tier": tier, "what_it_does": "", "strength": None,
                      "matched_words": [], "matched": False, "suggested": True}
        seen.add(key)
        picked.append((listed, row))
        if len(picked) == MAX_OPTIONS:
            break
    return picked or [(row, None) for row in candidates[:MAX_OPTIONS]]


def today_option(facts: BriefFacts) -> dict:
    """The one option every brief states: how the buyer copes now."""
    return {"name": "The way they manage today", "tier": TIER_HABIT, "what_it_does": f"From your brief: {facts.problem}",
            "strength": None, "matched_words": [], "matched": False, "from_brief": True}


def option_evidence(row: dict) -> dict[str, str]:
    case: CaseMatch | None = row.get("case")
    if case is not None:
        link = case.source_url or case.website
        return {
            "alternative_type": "INDIAN_STARTUP" if "India" in " ".join(case.regions) else "GLOBAL_INCUMBENT",
            "evidence_status": "SOURCE_LINKED" if link else "HYPOTHESIS",
            "evidence_source": f"{case.source} [{case.id}]: {case.outcome}. {case.one_liner}"[:300],
            "evidence_url": link,
        }
    if row.get("from_brief"):
        source = "Taken from your brief."
    elif row.get("suggested"):
        source = AI_SOURCE
    else:
        source = "From Prudex's list of Indian businesses. Its strength score is our estimate, so confirm it with real buyers."
    return {"alternative_type": TIER_ALTERNATIVE_TYPE[row["tier"]], "evidence_status": "HYPOTHESIS", "evidence_source": source, "evidence_url": ""}


def option_reason(row: dict) -> str:
    """Why the option is on the board, in one plain line."""
    if row.get("case") is not None:
        return "A real company with a similar product. The link shows where we found it. The advice here is AI's view, so check it."
    if row.get("from_brief"):
        return "Your brief describes this."
    if row.get("suggested"):
        return "Suggested by AI from your brief. Not checked yet."
    return f"Your brief mentions: {', '.join(row['matched_words'][:4])}."


def research_steps(facts: BriefFacts) -> list[dict]:
    """Where to look next: two public directories and one job for the founder."""
    return [
        {"id": "yc_directory", "source_family": "YC", "source_reference": "Y Combinator list of companies in India",
         "source_url": "https://www.ycombinator.com/companies/location/india",
         "claim_or_research_angle": f"Search it for anyone selling {facts.product}. Note what they charge and whether they are still open.",
         "evidence_status": "SOURCE_LINKED"},
        {"id": "inc42_news", "source_family": "INC42", "source_reference": "Inc42 news on Indian companies",
         "source_url": "https://inc42.com/buzz/",
         "claim_or_research_angle": f"Look for news about companies that sell to {facts.buyer}. Trust only what a news report says.",
         "evidence_status": "SOURCE_LINKED"},
        {"id": "field_visits", "source_family": "LOCAL_WORKFLOW", "source_reference": f"Your own visits to {facts.buyer}",
         "claim_or_research_angle": f"Spend a day with two buyers. Write down what they use now, what it costs them, and when this goes wrong: {facts.problem}.",
         "evidence_status": "HYPOTHESIS"},
    ]


def list_note(competitors: list[dict]) -> str:
    """Say how much of the list is checked, and say so when it is short."""
    total = len(competitors)
    linked = sum(1 for item in competitors if item["evidence_status"] == "SOURCE_LINKED")
    guessed = sum(1 for item in competitors if item["evidence_source"] == AI_SOURCE)
    parts = []
    if total < FEW_OPTIONS:
        parts.append(f"We found only {total} option{'' if total == 1 else 's'} for your buyer, and did not add others to fill the list.")
    if guessed:
        parts.append(f"{guessed} of {total} {'was' if guessed == 1 else 'were'} suggested by AI and not checked.")
    if linked:
        parts.append(f"{linked} {'has' if linked == 1 else 'have'} a source link.")
    return " ".join(parts)


def generate_competitor_foresight(brief: StructuredBusinessInput, physics: DomainPhysics) -> dict:
    """STAGE 2: this buyer's real options, with crowding and confidence computed by code."""
    cases = lookalike_cases(brief)
    read = market_read(brief, cases)
    facts = brief_facts(brief)
    brief_text = " ".join(brief.model_dump().values())
    candidates = [row for tier in COMPETITOR_TIERS for row in read["tiers"][tier]]
    prompt = competitor_prompt(brief=brief, cases=cases, candidates=candidates, max_options=MAX_OPTIONS)
    result = llm_stage.stage_model_json("stage-2-competitor", prompt, num_predict=2000, temperature=0.3)
    if result is None:
        # The model sometimes breaks the JSON mid-string; one cooler retry usually parses.
        result = llm_stage.stage_model_json("stage-2-competitor-retry", prompt, num_predict=2000, temperature=0.1)
    result = result if isinstance(result, dict) else {}
    options = select_options(result.get("options"), candidates, brief.concept)
    if not any(row["tier"] == TIER_HABIT for row, _ in options):
        options = [*options[: MAX_OPTIONS - 1], (today_option(facts), None)]

    valid_ids = {case.id for case in cases}
    texts: dict[str, str] = {}
    for index, (row, model_row) in enumerate(options):
        case = row.get("case")
        known_text = f"{brief_text} {case.evidence_line() if case is not None else row['what_it_does']}"
        unchecked_company = bool(row.get("suggested")) and row["tier"] in {TIER_MNC, TIER_STARTUP}
        for key, text in option_text(model_row, row["name"], row["tier"], facts, known_text, unchecked_company).items():
            texts[f"{index}.{key}"] = strip_unknown_case_ids(text, valid_ids)[0]
        what = one_clause(row["what_it_does"] or (model_row or {}).get("what_it_is"), 240)
        # An added option's description is the model's word, so it may not carry unchecked facts.
        texts[f"{index}.what_it_does"] = "" if row.get("suggested") and has_unchecked_claim(what, brief_text) else what
    timeline = read["timeline"]
    outlook = {
        "stand_out": f"Fix this one thing better than anyone else for {facts.buyer}: {facts.problem}.",
        "next_months": timeline["year_1"], "next_years": timeline["year_5"], "long_term": timeline["year_10_plus"],
    }
    for key, fallback in outlook.items():
        text = strip_unknown_case_ids(sentences(result.get(key), 2, 500), valid_ids)[0]
        texts[key] = text if len(text.split()) >= 5 else fallback
    texts = plain_texts("stage-2-competitor", texts, allowed=brief_text)

    competitors = []
    for index, (row, _) in enumerate(options):
        text = {key: texts[f"{index}.{key}"] for key in OPTION_TEXT_KEYS}
        competitors.append({
            "name": row["name"],
            "category": "LOCAL_ALTERNATIVE" if row["tier"] == TIER_HABIT else "INDIRECT" if row["tier"] == TIER_TRAD else "DIRECT",
            "market": "INDIA",
            **text,
            # Older clients read these three fields; new ones show the split version above.
            "competitive_pressure": f"{sentences(text['why_buyers_pick_it'], 1)} {sentences(text['where_it_falls_short'], 1)}",
            "recent_product_or_market_move": text["current_signal"],
            "india_relevance": option_reason(row),
            "tier": row["tier"],
            "strength": row["strength"],
            "matched_to_brief": bool(row.get("matched")),
            **option_evidence(row),
        })
    shown = {row["name"] for row, _ in options}
    print(f"stage-2-competitor: {len(competitors)} options shown, {sum(1 for row, _ in options if row.get('suggested'))} suggested by the model; "
          f"dropped word matches: {', '.join(row['name'] for row in candidates if row['name'] not in shown) or 'none'}")
    return {
        "named_competitors": competitors,
        "competitor_note": list_note(competitors),
        "market_grounding": research_steps(facts),
        "incumbent_strength": read["incumbent_strength"],
        "category_density": read["category_density"],
        "saturation_index": read["saturation_index"],
        "saturation_formula": read["saturation_formula"],
        "confidence": read["confidence"],
        "evidence_level": read["evidence_level"],
        "evidence_note": read["evidence_note"],
        "evidence_counts": read["evidence_counts"],
        "sector": read["sector"],
        "sector_label": read["sector_label"],
        "durability": read["durability"],
        "timeline_plain": timeline,
        "standout_wedge": texts["stand_out"],
        "foresight_timeline": {
            "months_down_the_line": texts["next_months"],
            "years_down_the_line": texts["next_years"],
            "decades_down_the_line": texts["long_term"],
        },
        "real_cases": [case.to_dict() for case in cases],
    }
