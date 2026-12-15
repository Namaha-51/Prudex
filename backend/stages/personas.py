import json
import re
from concurrent.futures import ThreadPoolExecutor

from core import llm_stage
from core.brief import serialise_business_brief
from core.config import ALL_SENTIMENTS, CITY_ALIASES, ICP_MARKETS, OBJECTOR_SENTIMENTS, OPEN_SENTIMENTS, PANEL_GIVEN_NAMES, PANEL_SOURCE, PANEL_SURNAMES, PERSONALITY_TYPES, PERSONA_TIERS
from core.schemas import DomainPhysics, StructuredBusinessInput
from core.validators import clean_text, normalise_title_text
from engines.case_engine import CaseMatch, evidence_packet
from stages.evidence import lookalike_cases


def brief_markets(brief: StructuredBusinessInput) -> list[tuple[str, str]]:
    """Cities named in the brief; personas stay there instead of touring India."""
    text = " ".join(brief.model_dump().values()).lower()
    regions = dict(ICP_MARKETS)
    found: list[str] = []
    for city in regions:
        if city.lower() in text and city not in found:
            found.append(city)
    for alias, city in CITY_ALIASES.items():
        if re.search(rf"\b{alias}\b", text) and city not in found:
            found.append(city)
    return [(city, regions[city]) for city in found]


def fallback_segments(brief: StructuredBusinessInput, physics: DomainPhysics) -> list[dict]:
    """Brief-derived segments when the model is unavailable: one target user seen from five decision roles."""
    target = clean_text(brief.target_user, 120) or "the target user"
    problem = clean_text(brief.core_problem, 160) or "the stated problem"
    price = clean_text(brief.expected_price_point, 60) or "the stated price"
    rows = (
        ("primary buyer", f"Core {target}", f"Feels {problem} most often and pays for the fix."),
        ("daily user", f"Heavy-use {target}", f"Runs into {problem} in daily routine and judges the product on effort saved."),
        ("budget holder", f"Price-sensitive {target}", f"Compares {price} against what the current workaround costs."),
        ("early adopter", f"Already-switching {target}", "Has tried alternatives and knows where they break."),
        ("blocker", f"Habit-bound {target}", "Gets by with the current workaround and sees switching as a risk."),
    )
    tier = "ENTERPRISE_BUDGET" if physics.customer_mode == "B2B" and physics.domain in {"B2B_SAAS", "HARDWARE_CAPEX", "DEEPTECH"} else "MASS_MARKET"
    return [{
        "label": label, "decision_role": role, "situation": situation,
        "current_workaround": "Not stated in the brief; find out what they use today in the first interviews.",
        "current_spend": "Unknown; ask what they pay today in money and time.",
        "switching_trigger": f"A visible, first-week reduction in {problem}.",
        "deal_breaker": f"Paying {price} without beating the current workaround.",
        "purchasing_power_tier": tier, "basis": "assumption",
    } for role, label, situation in rows]


def normalise_segments(value: object, brief: StructuredBusinessInput, physics: DomainPhysics, case_ids: set[str]) -> list[dict]:
    raw = value if isinstance(value, list) else []
    segments: list[dict] = []
    labels: set[str] = set()
    for item in raw:
        if not isinstance(item, dict):
            continue
        label = clean_text(item.get("label"), 70).rstrip(".")
        workaround = clean_text(item.get("current_workaround"), 260)
        deal_breaker = clean_text(item.get("deal_breaker"), 260)
        if len(label) < 4 or len(workaround) < 8 or len(deal_breaker) < 8 or label.lower() in labels:
            continue
        basis = clean_text(item.get("basis"), 200)
        cited = set(re.findall(r"yc_\d+", basis))
        if cited - case_ids:  # a citation to a case we never supplied is invented
            basis = "assumption"
        tier = clean_text(item.get("purchasing_power_tier"), 30).upper()
        segments.append({
            "label": label,
            "decision_role": clean_text(item.get("decision_role"), 40).lower() or "primary buyer",
            "situation": clean_text(item.get("situation"), 260),
            "current_workaround": workaround,
            "current_spend": clean_text(item.get("current_spend"), 200) or "Unknown; ask in interviews.",
            "switching_trigger": clean_text(item.get("switching_trigger"), 260),
            "deal_breaker": deal_breaker,
            "purchasing_power_tier": tier if tier in PERSONA_TIERS else "MASS_MARKET",
            "basis": basis or "assumption",
        })
        labels.add(label.lower())
        if len(segments) == 5:
            break
    if len(segments) < 5:
        # Keep what the model gave and fill the remainder from the brief.
        for extra in fallback_segments(brief, physics):
            if len(segments) == 5:
                break
            if extra["label"].lower() not in labels:
                segments.append(extra)
                labels.add(extra["label"].lower())
    return segments


def generate_segments(brief: StructuredBusinessInput, physics: DomainPhysics, cases: list[CaseMatch]) -> list[dict]:
    """STAGE 1a — split the brief's target user into five concrete buying segments."""
    prompt = f"""SYSTEM: You are Prudex's customer-segmentation stage. Return JSON only. Split the TARGET USER in the brief into exactly five concrete, mutually distinct segments of real people who would buy or block this product. Describe what they actually do today, not opinions about the idea (The Mom Test).

BUSINESS BRIEF:
{serialise_business_brief(brief)}

DOMAIN PHYSICS:
{physics.model_dump_json()}

{evidence_packet(cases)}

Return {{"segments":[{{"label":"2-6 word segment name","decision_role":"primary buyer|daily user|budget holder|early adopter|influencer|blocker","situation":"when and how the problem shows up for them","current_workaround":"what they use or do today instead (a named product, a person, a manual habit, or nothing)","current_spend":"what that workaround costs them in money or time, or 'unknown'","switching_trigger":"the concrete event that would make them switch","deal_breaker":"the specific condition that makes them say no","purchasing_power_tier":"VALUE_CONSTRAINED|MASS_MARKET|ASPIRATIONAL|AFFLUENT|ENTERPRISE_BUDGET","basis":"'brief', a case id like [yc_123] whose customers match this segment, or 'assumption'"}}]}}
Rules: every segment must be a slice of the stated target user, not a different market.{" This is a consumer product: every segment is individuals or households, never businesses, enterprises, or corporate buyers." if physics.customer_mode == "B2C" else ""} State money in Indian rupees (INR), never dollars. Do not invent statistics, survey results, or market sizes. If you do not know what something costs, say 'unknown'. Mark basis 'assumption' unless the brief or a supplied case supports it."""
    result = llm_stage.stage_model_json("stage-1a-segments", prompt, num_predict=1400, temperature=0.3) or {}
    return normalise_segments(result.get("segments"), brief, physics, {case.id for case in cases})


def segment_persona_slots(segments: list[dict], brief: StructuredBusinessInput, physics: DomainPhysics) -> list[dict]:
    """5 segments x 10 personality types = 50 distinct people."""
    markets = brief_markets(brief) or list(ICP_MARKETS)
    segment_type = "CONSUMER" if physics.customer_mode == "B2C" else "B2B"
    slots: list[dict] = []
    for segment_index, segment in enumerate(segments):
        for type_index, (type_key, type_label, trait, lean) in enumerate(PERSONALITY_TYPES):
            index = segment_index * len(PERSONALITY_TYPES) + type_index
            city, region = markets[index % len(markets)]
            # 13 is coprime with 50, so given name and surname never repeat.
            name = f"{PANEL_GIVEN_NAMES[index]} {PANEL_SURNAMES[(index * 13) % len(PANEL_SURNAMES)]}"
            slots.append({
                "id": f"persona_{index + 1:02d}",
                "name": name,
                "designation": f"{type_label}, {segment['label']}",
                "market_importance": f"{segment['decision_role'].capitalize()} in the '{segment['label']}' segment. {segment['situation']}".strip()[:400],
                "purchasing_power_tier": segment["purchasing_power_tier"],
                "segment_type": segment_type,
                "city": city,
                "state_or_region": region,
                "lean": lean,
                "segment_index": segment_index,
                "segment": segment["label"],
                "situation": segment["situation"],
                "current_workaround": segment["current_workaround"],
                "current_spend": segment["current_spend"],
                "switching_trigger": segment["switching_trigger"],
                "deal_breaker": segment["deal_breaker"],
                "evidence_basis": segment["basis"],
                "personality_type": type_label,
                "personality_trait": trait,
            })
    return slots


def allowed_sentiments(lean: str) -> set[str]:
    return OBJECTOR_SENTIMENTS if lean == "objector" else OPEN_SENTIMENTS if lean == "open" else ALL_SENTIMENTS


def fallback_segment_voice(slot: dict) -> dict:
    """Plain, labelled facts when the model is down; opens with the unique name so openings never collide."""
    head = f"{slot['name']} ({slot['personality_type'].lower()}, {slot['segment']}, {slot['city']}). Today: {slot['current_workaround'].rstrip('.')}."
    if slot["lean"] == "open":
        return {"verdict": f"{head} Would switch if: {slot['switching_trigger'].rstrip('.')}.", "sentiment": "NEUTRAL",
                "top_issue": "Unclear first-week benefit", "would_win_me": slot["switching_trigger"]}
    return {"verdict": f"{head} Says no if: {slot['deal_breaker'].rstrip('.')}.", "sentiment": "SKEPTICAL",
            "top_issue": clean_text(slot["deal_breaker"], 90), "would_win_me": slot["switching_trigger"]}


def finalise_personas(slots: list[dict], voiced: dict[str, dict]) -> list[dict]:
    records: list[dict] = []
    openings: set[str] = set()
    reasons: dict[str, int] = {}
    for index, slot in enumerate(slots):
        candidate = voiced.get(slot["id"], {})
        voice = {
            "verdict": clean_text(candidate.get("verdict"), 416),
            "sentiment": clean_text(candidate.get("sentiment"), 20).upper(),
            "top_issue": clean_text(candidate.get("top_issue"), 120),
            "would_win_me": clean_text(candidate.get("would_win_me"), 200),
        }
        opening = " ".join(normalise_title_text(voice["verdict"]).split()[:6])
        reason = (
            "missing" if not candidate else "short" if len(voice["verdict"]) < 28
            # The lean is a target, not a fact: keep a real verdict with its own valid sentiment.
            else "sentiment" if voice["sentiment"] not in ALL_SENTIMENTS
            else "opening" if opening in openings else ""
        )
        if reason:
            reasons[reason] = reasons.get(reason, 0) + 1
            voice = fallback_segment_voice(slot)
        verdict = clean_text(voice["verdict"], 416).rstrip(" ,;:-")
        if not verdict.endswith((".", "!", "?")):
            verdict = f"{verdict}."
        openings.add(" ".join(normalise_title_text(verdict).split()[:6]))
        record = {key: value for key, value in slot.items() if key not in {"lean", "segment_index"}}
        records.append({
            **record,
            "verdict": verdict,
            "sentiment": voice["sentiment"],
            "top_issue": voice["top_issue"] or "Not stated",
            "would_win_me": voice["would_win_me"] or slot["switching_trigger"],
            "verdict_structure_id": f"icp_voice_{index + 1:02d}",
            "source": PANEL_SOURCE,
        })
    # Stage 3 needs six objectors for its RED nodes; top up from objector-lean slots if the model was too kind.
    for index, slot in enumerate(slots):
        if sum(r["sentiment"] in OBJECTOR_SENTIMENTS for r in records) >= 6:
            break
        if slot["lean"] == "objector" and records[index]["sentiment"] not in OBJECTOR_SENTIMENTS:
            voice = fallback_segment_voice(slot)
            records[index].update(verdict=voice["verdict"], sentiment=voice["sentiment"], top_issue=voice["top_issue"])
            reasons["objector-topup"] = reasons.get("objector-topup", 0) + 1
    if reasons:
        print(f"stage-1b-voices fallback used for {sum(reasons.values())}/{len(slots)} personas: {reasons}")
    return records


def spread_by_segment(personas: list[dict]) -> list[dict]:
    """Round-robin across segments so the first N picks are not all one segment."""
    buckets: dict[str, list[dict]] = {}
    for persona in personas:
        buckets.setdefault(persona.get("segment", ""), []).append(persona)
    ordered: list[dict] = []
    while any(buckets.values()):
        for bucket in buckets.values():
            if bucket:
                ordered.append(bucket.pop(0))
    return ordered


def panel_digest(personas: list[dict], size: int = 10) -> list[dict]:
    """A small cross-section for downstream prompts: objectors first, spread over segments."""
    objectors = spread_by_segment([p for p in personas if p["sentiment"] in OBJECTOR_SENTIMENTS])
    others = spread_by_segment([p for p in personas if p["sentiment"] not in OBJECTOR_SENTIMENTS])
    return (objectors[: size - 3] + others[:3])[:size] if len(objectors) >= size - 3 else (objectors + others)[:size]


def voice_segment(brief: StructuredBusinessInput, segment_slots: list[dict]) -> dict[str, dict]:
    """One model call voices the ten personality types of one segment."""
    segment = segment_slots[0]
    people = [
        {"id": slot["id"], "name": slot["name"], "personality": f"{slot['personality_type']}: {slot['personality_trait']}",
         "allowed_sentiment": sorted(allowed_sentiments(slot["lean"]))}
        for slot in segment_slots
    ]
    prompt = f"""SYSTEM: You are simulating a customer-feedback panel. Return JSON only. Ten people from the SAME customer segment react to this product after hearing about it. They share the segment's situation but have different personalities, so their feelings and complaints must differ. Speak as real customers giving honest feedback in a Mom Test interview: talk about what they do today, what it costs them, how the product makes them feel, and the exact thing that would make them pay or walk away. No hype and no invented statistics.

BUSINESS BRIEF:
{serialise_business_brief(brief)}

SEGMENT: {segment['segment']}
Situation: {segment['situation']}
What they use today: {segment['current_workaround']}
What it costs them today: {segment['current_spend']}
Typical switching trigger: {segment['switching_trigger']}
Typical deal-breaker: {segment['deal_breaker']}

PEOPLE:
{json.dumps(people, ensure_ascii=False)}

Return exactly {{"personas":[{{"id":"given id","verdict":"1-2 first-person sentences in this person's own voice and temperament","sentiment":"one of that person's allowed_sentiment values","top_issue":"the single issue they raise, max 10 words","would_win_me":"what would change their mind, max 20 words"}}]}}.
Rules: return all ten ids once. Each person's top_issue must be different. Money is in rupees (INR), never dollars. The product has no brand name; never call it "Prudex". Do not start two verdicts with the same words. Ban "it depends", "I need to see", "this tool", "game changer"."""
    # Five of these are sent at once; a rate-limited provider may make the last
    # one wait, so allow a long read.
    result = llm_stage.stage_model_json(f"stage-1b-voices-{segment['segment_index'] + 1}", prompt, num_predict=1500, temperature=0.75, read_timeout=360)
    raw = result.get("personas") if isinstance(result, dict) and isinstance(result.get("personas"), list) else []
    return {clean_text(item.get("id"), 80): item for item in raw if isinstance(item, dict)}


def generate_icp_personas(brief: StructuredBusinessInput, physics: DomainPhysics) -> list[dict]:
    """STAGE 1 — segment the brief's target user, then voice 50 people (5 segments x 10 personality types)."""
    cases = lookalike_cases(brief)
    segments = generate_segments(brief, physics, cases)
    slots = segment_persona_slots(segments, brief, physics)
    by_segment: dict[int, list[dict]] = {}
    for slot in slots:
        by_segment.setdefault(slot["segment_index"], []).append(slot)
    voiced: dict[str, dict] = {}
    with ThreadPoolExecutor(max_workers=len(by_segment)) as pool:
        for result in pool.map(lambda group: voice_segment(brief, group), by_segment.values()):
            voiced.update(result)
    return finalise_personas(slots, voiced)
