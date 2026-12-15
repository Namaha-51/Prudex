import re

from core import llm_stage
from core.brief import serialise_business_brief
from core.config import TIER_ALTERNATIVE_TYPE
from core.schemas import DomainPhysics, StructuredBusinessInput
from core.validators import clean_text, contains_banned_semantic_template, one_clause, semantic_atoms, semantic_template_evasion_detected
from engines.case_engine import CaseMatch, evidence_packet
from engines.competitor_pool import HABIT as TIER_HABIT, MNC as TIER_MNC, STARTUP as TIER_STARTUP, TIERS as COMPETITOR_TIERS, TRAD as TIER_TRAD
from engines.market_scoring import TIER_LABELS, market_read
from stages.evidence import lookalike_cases


def default_wedge(category: str) -> str:
    wedges = {
        "quick_commerce": "Win one dense micro-market by reducing stock-out substitutions and rider idle time without subsidising every order.",
        "b2b_saas": "Own the approval-to-outcome workflow where incumbent suites require costly setup before a team sees value.",
        "marketplace": "Win one constrained local match where supply reliability matters more than listing volume.",
        "hardware_capex": "Win the deployment step where field uptime, not a feature checklist, determines buyer payback.",
        "deeptech": "Win the validation bottleneck where measured technical proof shortens a buyer's expensive approval cycle.",
        "consumer_social": "Win the first retained social loop before paid traffic reaches an empty or unsafe network.",
        "hyperlocal_logistics": "Win one high-density route exception where dispatchers currently lose completed stops and cash visibility.",
        "d2c_brand": "Win repeat purchase through a product moment that marketplaces cannot commoditise with a lower price.",
        "fintech": "Win a regulated exception where verified trust and loss containment matter more than generic payment acceptance.",
        "healthtech": "Win the care hand-off where lost context creates staff delay and patient trust damage.",
        "edtech": "Win the parent-visible learning moment where free content cannot demonstrate sustained progress.",
        "payments": "Own same-day exception reconciliation for one merchant cohort; do not compete for generic QR acceptance.",
        "commerce": "Own the post-order exception where catalogue, payment, and fulfilment hand-offs currently require owner intervention.",
        "logistics": "Own one dispatch exception that costs a fleet operator a completed trip, not broad route-management software.",
        "health": "Own one staff-to-patient hand-off where missed context creates a measurable delay or repeat visit.",
        "education": "Own the parent-payment or lesson-completion moment that a tuition operator currently chases manually.",
        "creator": "Own a repeatable monetisation decision after a creator publishes, not generic audience analytics.",
        "workplace": "Own the single approval or hand-off that creates measurable rework inside one operating team.",
    }
    return wedges.get(category, "Own one high-frequency operating exception that incumbent suites leave to calls, spreadsheets, or WhatsApp.")


def fallback_competitor_research_note(name: str, physics: DomainPhysics, index: int) -> str:
    modes = (
        f"Verify {name}'s present pricing and service boundary before treating it as a direct alternative.",
        f"Audit where {name}'s buyer journey stops short of the {physics.primary_constraint.lower()} constraint.",
        f"Check whether {name} solves the same operating hand-off or only an adjacent purchase decision.",
        f"Review customer-switching evidence around {name} rather than inferring feature parity from its brand.",
    )
    return modes[index % len(modes)]


def model_competitor_threats(value: object, candidate_names: list[str]) -> dict[str, str]:
    """Accept LLM threat prose only when it covers the closed candidate set without templates."""
    rows = value if isinstance(value, list) else []
    by_name = {
        clean_text(row.get("name"), 100): clean_text(row.get("competitive_pressure"), 700)
        for row in rows if isinstance(row, dict)
    }
    # Per competitor: keep each valid model line; callers fall back only for the rest.
    return {
        name: entry
        for name in candidate_names
        if (entry := by_name.get(name, ""))
        and len(entry) >= 40
        and len(semantic_atoms(entry)) in {1, 2}
        and not contains_banned_semantic_template(entry)
        and not semantic_template_evasion_detected([entry])
    }


def model_competitor_signals(value: object, candidate_names: list[str]) -> dict[str, str]:
    """Accept only concise founder field checks; otherwise keep the safe fallback."""
    rows = value if isinstance(value, list) else []
    by_name = {
        clean_text(row.get("name"), 100): clean_text(row.get("current_signal"), 420)
        for row in rows if isinstance(row, dict)
    }
    field_verification_verbs = re.compile(
        r"\b(?:ask|audit|call|check|compare|confirm|inspect|interview|measure|review|shadow|test|verify)\b",
        re.IGNORECASE,
    )
    # Per competitor: keep each valid model line; callers fall back only for the rest.
    return {
        name: entry
        for name in candidate_names
        if (entry := by_name.get(name, ""))
        and 6 <= len(entry.split()) <= 42
        and len(semantic_atoms(entry)) == 1
        and field_verification_verbs.search(entry)
        and not contains_banned_semantic_template(entry)
    }


def domain_market_grounding(physics: DomainPhysics) -> list[dict]:
    """Return research lanes tied to the selected economic model, never generic competitors."""
    domain_label = physics.domain.replace("_", " ").title()
    return [
        {
            "id": f"yc_{physics.domain.lower()}",
            "source_family": "YC",
            "source_reference": f"YC India company directory — screen companies sharing the {physics.business_model} mechanism.",
            "source_url": "https://www.ycombinator.com/companies/location/india",
            "claim_or_research_angle": f"Verify whether any adjacent company changes the {physics.primary_constraint.lower()} constraint before citing a market move.",
            "evidence_status": "SOURCE_LINKED",
        },
        {
            "id": f"inc42_{physics.domain.lower()}",
            "source_family": "INC42",
            "source_reference": f"Inc42 reporting index — review current Indian {domain_label} coverage before claiming launches, funding, or pivots.",
            "source_url": "https://inc42.com/buzz/",
            "claim_or_research_angle": f"Track the incumbents that change {physics.competitor_lenses[0]} dynamics; mark every unsourced move as a hypothesis.",
            "evidence_status": "SOURCE_LINKED",
        },
        {
            "id": f"field_{physics.domain.lower()}",
            "source_family": "LOCAL_WORKFLOW",
            "source_reference": f"Founder-led {domain_label} workflow audit.",
            "claim_or_research_angle": f"Shadow the failure mode behind {physics.primary_constraint.lower()} and quantify the local substitute before pricing the wedge.",
            "evidence_status": "HYPOTHESIS",
        },
    ]


def tier_pressure(row: dict) -> str:
    """Plain two-sentence threat: what it is, then why it matters (grammar-safe for any description)."""
    name = row["name"]
    what = one_clause(row.get("what_it_does")) or "An existing option for the same buyer"
    case = row.get("case")
    if case is not None:
        return f"{name} ({case.outcome}): {what}. A funded team already works in this space, so the buyer may have an option for the same need."
    if row["tier"] == TIER_MNC:
        return f"{name}: {what}. Brand, reach and buyer trust here set the bar every newcomer is compared against."
    if row["tier"] == TIER_TRAD:
        return f"{name}: {what}. The buyer relationship already sits here, often with credit or a personal touch you must beat."
    if row["tier"] == TIER_HABIT:
        return f"{name}: {what}. This costs the buyer almost nothing extra, so your offer must save clear time or money to replace it."
    return f"{name}: {what}. This is a funded team chasing the same buyers with investor money."


def tier_relevance(row: dict) -> str:
    if row.get("case") is not None:
        return f"Close real-company lookalike (similarity {row['case'].similarity:.2f}) from the YC directory."
    if row.get("matched_words"):
        return f"Matched to your brief on: {', '.join(row['matched_words'][:4])}."
    return f"No word in your brief matched it; shown so the {TIER_LABELS[row['tier']].lower()} lane is not empty."


def generate_competitor_foresight(brief: StructuredBusinessInput, physics: DomainPhysics) -> dict:
    """STAGE 2 — four-tier competitors from competitor_pool.py plus real lookalikes, with computed scores."""
    category = physics.domain.lower()
    cases = lookalike_cases(brief)
    read = market_read(brief, cases)
    selected = [row for tier in COMPETITOR_TIERS for row in read["tiers"][tier]]
    incumbent_strength = read["incumbent_strength"]
    category_density = read["category_density"]
    saturation = read["saturation_index"]
    candidate_names = [entry["name"] for entry in selected]
    # model writes prose for at most five competitors (matched first, strongest first);
    # the rest keep deterministic text. Ten at once overran the token budget.
    llm_rows = sorted(selected, key=lambda row: (not row.get("matched"), -int(row.get("strength") or 0)))[:5]
    llm_names = [row["name"] for row in llm_rows]
    tier_lines = "\n".join(
        f"- {TIER_LABELS[tier]}: " + ", ".join(row["name"] for row in read["tiers"][tier])
        for tier in COMPETITOR_TIERS
    )
    prompt = f"""SYSTEM: You are Prudex's India competitor-reality stage. Apply Blue Ocean Strategy: identify the precise non-consumption, cost, complexity, or workflow boundary that incumbents leave open. Return JSON only. Never invent a funding round, a product launch, a YC batch outcome, or an Inc42 article. Write competitor_threats only for these competitors: {', '.join(llm_names)}.

ALL COMPETITORS BY TIER (context) (large incumbents, traditional businesses, local habits, startups):
{tier_lines}

{evidence_packet(cases)}
Use the shut-down and acquired cases as precedent: say what the brief shares with them and what it does differently. Ground the standout_wedge and the timeline in these cases, citing [id].

NATURAL-SYNTHESIS RULE (NON-NEGOTIABLE): You are an elite VC. Your output MUST flow naturally. DO NOT awkwardly copy-paste phrases or full sentences into the middle of other sentences. SYNTHESIZE your thoughts. A competitor threat, relevance note, and current signal must each add different information.

BUSINESS BRIEF:
{serialise_business_brief(brief)}

DOMAIN PHYSICS (immutable):
{physics.model_dump_json()}

COMPUTED MARKET PRESSURE (immutable): {read['saturation_formula']} Evidence level: {read['evidence_level']}. {read['evidence_note']}

Return {{"competitor_threats":[{{"name":"one supplied competitor","competitive_pressure":"unique 1-2 sentence plain analysis of its actual business model and the precise threat","current_signal":"one concise natural-English sentence telling the founder what to verify in the field"}}],"standout_wedge":"one microscopic exploitable gap consistent with the domain physics","months_down_the_line":"specific near-term outcome","years_down_the_line":"specific medium-term outcome","decades_down_the_line":"durable long-term outcome"}}. Cover each of these once: {', '.join(llm_names)}. Keep every string short. If the evidence level is low, say plainly that the market picture is uncertain. Ban generic filler and unverified claims of a recent release. No phrase such as 'AI-powered differentiation'."""
    result = llm_stage.stage_model_json("stage-2-competitor", prompt, num_predict=1600, temperature=0.28)
    if result is None:
        # The model sometimes breaks the JSON mid-string; one cooler retry usually parses.
        result = llm_stage.stage_model_json("stage-2-competitor-retry", prompt, num_predict=1600, temperature=0.1)
    result = result or {}
    grounding = domain_market_grounding(physics)
    llm_threats = model_competitor_threats(result.get("competitor_threats"), llm_names)
    llm_signals = model_competitor_signals(result.get("competitor_threats"), llm_names)
    if result:
        print(f"stage-2-competitor: model lines kept for threats {len(llm_threats)}/{len(llm_names)}, signals {len(llm_signals)}/{len(llm_names)}")
    competitors = []
    for index, entry in enumerate(selected):
        name = entry["name"]
        case: CaseMatch | None = entry.get("case")
        current_signal = llm_signals.get(name) or fallback_competitor_research_note(name, physics, index)
        if case is not None:
            evidence = {
                "alternative_type": "INDIAN_STARTUP" if "India" in " ".join(case.regions) else "GLOBAL_INCUMBENT",
                "evidence_status": "SOURCE_LINKED",
                "evidence_source": f"YC directory [{case.id}]: {case.batch or 'YC'}, {case.outcome}. {case.one_liner}"[:300],
                "evidence_url": case.source_url or case.website,
            }
        else:
            evidence = {
                "alternative_type": TIER_ALTERNATIVE_TYPE[entry["tier"]],
                "evidence_status": "HYPOTHESIS",
                "evidence_source": "Prudex India competitor pool; strength is a planning estimate, verify with a primary source.",
                "evidence_url": "",
            }
        if entry["tier"] == TIER_HABIT:
            competitor_category = "LOCAL_ALTERNATIVE"
        elif entry["tier"] in {TIER_MNC, TIER_STARTUP} and entry.get("matched"):
            competitor_category = "DIRECT"
        else:
            competitor_category = "INDIRECT"
        competitors.append({
            "name": name,
            "category": competitor_category,
            "market": "INDIA",
            "competitive_pressure": llm_threats.get(name) or tier_pressure(entry),
            "current_signal": current_signal,
            # Retain this legacy API field until all persisted board payloads
            # and clients read `current_signal` directly.
            "recent_product_or_market_move": current_signal,
            "india_relevance": tier_relevance(entry),
            "tier": entry["tier"],
            "strength": entry["strength"],
            "what_it_does": one_clause(entry.get("what_it_does"), 240),
            "matched_to_brief": bool(entry.get("matched")),
            **evidence,
        })
    fallback = default_wedge(category)
    return {
        "named_competitors": competitors,
        "market_grounding": grounding,
        "incumbent_strength": incumbent_strength,
        "category_density": category_density,
        "saturation_index": saturation,
        "saturation_formula": read["saturation_formula"],
        "confidence": read["confidence"],
        "evidence_level": read["evidence_level"],
        "evidence_note": read["evidence_note"],
        "evidence_counts": read["evidence_counts"],
        "sector": read["sector"],
        "sector_label": read["sector_label"],
        "durability": read["durability"],
        "timeline_plain": read["timeline"],
        "standout_wedge": clean_text(result.get("standout_wedge"), 500) or fallback,
        "foresight_timeline": {
            "months_down_the_line": clean_text(result.get("months_down_the_line"), 500) or read["timeline"]["year_1"],
            "years_down_the_line": clean_text(result.get("years_down_the_line"), 500) or read["timeline"]["year_5"],
            "decades_down_the_line": clean_text(result.get("decades_down_the_line"), 500) or read["timeline"]["year_10_plus"],
        },
        "real_cases": [case.to_dict() for case in cases],
    }
