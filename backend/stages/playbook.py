import json
from pydantic import ValidationError

from core import llm_stage
from core.brief import serialise_business_brief
from core.config import DOMAIN_NUMERIC_BENCHMARKS, DOMAIN_OPERATIONAL_CONTEXT
from core.schemas import DomainPhysics, FounderPlaybook, StructuredBusinessInput
from core.validators import clean_text, repair_prompt_suffix
from stages.evidence import real_case_block
from stages.personas import panel_digest


def numeric_benchmark_specs(physics: DomainPhysics) -> list[dict[str, str]]:
    """Return explicit founder test thresholds aligned one-to-one with domain physics metrics."""
    targets = DOMAIN_NUMERIC_BENCHMARKS[physics.domain]
    metric_specs = [
        {
            "metric": lens.title(),
            "target": targets[index],
            "cadence": ("Daily" if index in {0, 2, 3} else "Weekly"),
            "owner": ("Operations lead" if index in {0, 2, 3, 4} else "Commercial lead"),
        }
        for index, lens in enumerate(physics.metric_lenses)
    ]
    metric_specs.extend((
        {
            "metric": "Beachhead paid commitment",
            "target": ">= 3 paid or contracted commitments from the first 20 qualified conversations",
            "cadence": "Weekly",
            "owner": "Founder",
        },
        {
            "metric": "Critical exception recurrence",
            "target": "<= 1 repeated critical failure per 50 completed operating cycles",
            "cadence": "Per operating cycle",
            "owner": "Operations lead",
        },
    ))
    return metric_specs


def domain_playbook_fallback(physics: DomainPhysics) -> dict:
    """Dense numerical recovery plan that remains readable when the model misses schema."""
    specs = numeric_benchmark_specs(physics)
    primary = specs[:6]
    context = DOMAIN_OPERATIONAL_CONTEXT[physics.domain]
    constraint = physics.primary_constraint.rstrip(".")

    zero_moves = [
        {
            "sequence": 1,
            "methodology": "ZERO_TO_ONE",
            "action": f"Use 20 buyer conversations to isolate the moment where {primary[0]['metric'].lower()} changes the purchase decision; open a paid pilot only after the cohort demonstrates {primary[0]['target']}.",
            "operating_detail": f"The founder records the current workaround, its cost, and the observed result inside one {context} scorecard.",
            "success_signal": "At least 3 buyers turn the pain into a paid or contracted commitment without a bespoke feature promise.",
            "failure_trigger": "The first 20 conversations produce compliments but fewer than 3 budgeted commitments.",
        },
        {
            "sequence": 2,
            "methodology": "ZERO_TO_ONE",
            "action": f"Give the buyer a weekly view of {primary[1]['metric'].lower()} and require {primary[1]['target']} before selling a second workflow.",
            "operating_detail": f"Trace the result back to the operating rule: {constraint}.",
            "success_signal": "A renewal or expansion request arrives without a discount, custom integration, or founder-side rescue.",
            "failure_trigger": "The outcome disappears whenever the founding team manually intervenes.",
        },
        {
            "sequence": 3,
            "methodology": "ZERO_TO_ONE",
            "action": f"Make {primary[2]['metric'].lower()} the proof point for one narrow cohort and hold it at {primary[2]['target']} through two comparable operating cycles.",
            "operating_detail": "Reject adjacent buyers until the same job, delivery path, and economic argument repeat without a new product exception.",
            "success_signal": "Buyers can name the replaced alternative and quantify the gained result in their own language.",
            "failure_trigger": "Every qualified prospect needs a different implementation route or price justification.",
        },
        {
            "sequence": 4,
            "methodology": "ZERO_TO_ONE",
            "action": f"Capture the exception data behind {primary[3]['metric'].lower()} until the cohort can sustain {primary[3]['target']} without hiding edge cases.",
            "operating_detail": "Store the decision, owner, recovery time, and customer consequence in the product instead of a founder-only spreadsheet.",
            "success_signal": "The second cohort reaches the result with fewer interventions than the first.",
            "failure_trigger": "An incumbent could reproduce the visible feature while the team still lacks the operating evidence.",
        },
    ]
    shoe_moves = [
        {
            "sequence": 5,
            "methodology": "SHOE_DOG",
            "action": f"Run 30 live {context} cycles and keep {primary[4]['metric'].lower()} inside {primary[4]['target']} before adding delivery headcount.",
            "operating_detail": "A named operator logs each exception at the moment it occurs and closes the customer loop within one business day.",
            "success_signal": "The leading failure type declines in the second 15-cycle sample without weakening quality.",
            "failure_trigger": "The result holds only because a founder manually rescues every difficult case.",
        },
        {
            "sequence": 6,
            "methodology": "SHOE_DOG",
            "action": f"Reconcile labour, recovery, fulfilment, support, and incentives each Friday until {primary[5]['metric'].lower()} reaches {primary[5]['target']}.",
            "operating_detail": "Put every direct cost and promised value event in one operating ledger so the buyer outcome and cash outcome can be compared.",
            "success_signal": "The contribution result remains intact after a second cohort enters the same operating loop.",
            "failure_trigger": "Growth adds hidden service cost faster than the paid value captured.",
        },
        {
            "sequence": 7,
            "methodology": "SHOE_DOG",
            "action": f"Pause the affected workflow when critical exception recurrence breaches {specs[7]['target']} and give one owner 24 hours to document the root cause.",
            "operating_detail": "Keep a customer-impact log, an explicit reversal option, and a follow-up sample of 50 completed cycles.",
            "success_signal": "The same exception does not recur in the next 50 completed operating cycles.",
            "failure_trigger": "The team patches visible symptoms while the original hand-off stays broken.",
        },
        {
            "sequence": 8,
            "methodology": "SHOE_DOG",
            "action": f"Limit expansion to 20 qualified conversations until the beachhead proves {specs[6]['target']} in a paid setting.",
            "operating_detail": "Every Friday, the founder reviews cash use, delivery quality, and the buyer's renewal evidence before approving the next cohort.",
            "success_signal": "A second cohort starts without eroding the first cohort's measured outcome.",
            "failure_trigger": "Headcount or paid acquisition rises before repeatable delivery is proven.",
        },
    ]
    why_templates = (
        "It tests whether the buyer-facing result survives the first live operating cycle.",
        "It shows whether value persists after the initial implementation effort fades.",
        "It exposes the capacity constraint that can erase the promised buyer outcome.",
        "It catches reliability damage before it becomes a margin or reputation leak.",
        "It quantifies the hidden operating cost that a polished demo conceals.",
        "It distinguishes a repeatable buyer habit from a short-lived subsidised spike.",
        "It turns polite demand into a commercial commitment the founder can price.",
        "It prevents a known exception from consuming the next growth budget.",
    )
    metrics = [
        {
            "metric": spec["metric"],
            "test_boundary": f"In the next live cohort: {spec['target']}.",
            "cadence": spec["cadence"],
            "owner": spec["owner"],
            "why_it_matters": why_templates[index],
        }
        for index, spec in enumerate(specs)
    ]
    core_kpis = (
        f"Review {primary[0]['metric'].lower()} across 20 qualified buyer conversations before funding another acquisition experiment.",
        f"Give {primary[1]['metric'].lower()} a weekly buyer scorecard; the commercial lead must explain any 2-week deterioration.",
        f"Inspect {primary[2]['metric'].lower()} across 2 comparable cohorts before calling the delivery path repeatable.",
        f"Escalate {primary[3]['metric'].lower()} within 24 hours whenever an exception changes the customer promise.",
        f"Finance reviews {primary[4]['metric'].lower()} after every 30 live cycles before approving added capacity.",
        f"Hold a 14-day distribution pause whenever {primary[5]['metric'].lower()} weakens in two consecutive reviews.",
    )
    hard_data_metrics = (
        f"Record {primary[0]['metric'].lower()} after every dispatch or delivery event; audit a 30-case sample each week.",
        f"Publish a 7-day cohort view of {primary[1]['metric'].lower()} with a named commercial owner.",
        f"Compare {primary[2]['metric'].lower()} across 2 matched buyer cohorts, not aggregate sign-ups.",
        f"Require a 24-hour incident note for any deterioration in {primary[3]['metric'].lower()}.",
        f"Reconcile finance and operations against {primary[4]['metric'].lower()} every Friday for 4 consecutive weeks.",
        f"Do not add a channel until {primary[5]['metric'].lower()} holds through a 14-day observation window.",
    )
    first_30_days = (
        f"Days 1-3: baseline the current {context} with 5 live buyer or operator observations.",
        f"Days 4-7: interview 20 qualified prospects and log the exact workaround they would replace.",
        f"Days 8-11: run one paid workflow with a single accountable delivery owner.",
        f"Days 12-15: review the first 15 exceptions and remove the largest repeat source.",
        f"Days 16-20: compare two buyer cohorts against the same operating scorecard.",
        f"Days 21-24: reconcile cash, service recovery, and support time in one ledger.",
        f"Days 25-27: ask 3 paying users to describe the switched-from alternative without prompting.",
        f"Days 28-30: decide whether the measured {primary[0]['metric'].lower()} justifies a second cohort.",
    )
    tactical = (
        f"Founder: own the first 20 conversations and tag each budget objection by workflow stage.",
        f"Operations: assign one person to close a 24-hour exception loop for every live customer impact.",
        f"Commercial: publish a 7-day buyer scorecard instead of promising a broad product roadmap.",
        f"Finance: reconcile the first 30 live cycles before releasing another acquisition tranche.",
        f"Product: preserve the decision trail from 15 early exceptions before automating edge cases.",
        f"Leadership: approve a second cohort only after 2 comparable operating cycles show the same buyer outcome.",
    )
    return {
        "investment_thesis": f"This is investable only if {physics.unit_economic_law.lower()} The first beachhead must turn 20 qualified conversations into paid evidence, then reproduce the result for 2 comparable cohorts.",
        "zero_to_one_moves": zero_moves,
        "shoe_dog_execution": shoe_moves,
        "metrics": metrics[:8],
        "first_30_days": list(first_30_days),
        "failure_conditions": [move["failure_trigger"] for move in [*zero_moves[:2], *shoe_moves[:3]]],
        "capital_discipline": "Release the next capital tranche only after 2 controlled operating cycles, a 14-day cohort review, and a Friday ledger show that service recovery is not quietly consuming gross margin.",
        "core_kpis": core_kpis,
        "hard_data_metrics": list(hard_data_metrics),
        "tactical_execution": list(tactical),
        "mvp_definition": f"The smallest paid {context} workflow that produces a buyer-visible result across 30 live cases without founder-only intervention.",
        "north_star_metric": f"{primary[0]['metric']} — {primary[0]['target']}",
        "cheat_sheet_notes": [physics.primary_constraint, *physics.friction_lenses[:5]],
    }


def generate_founder_playbook(
    brief: StructuredBusinessInput,
    icps: list[dict],
    competitor_foresight: dict,
    graph: dict,
    physics: DomainPhysics,
    raw_brief_fragments: list[str],
    *,
    validation_feedback: str = "",
) -> dict:
    """STAGE 4 — dense domain metrics; reject raw brief copies rather than repair them."""
    red_titles = [node["node_title"] for node in graph["nodes"] if node["level"] == 4]
    repair_turn = repair_prompt_suffix(validation_feedback)
    prompt = f"""SYSTEM: You are Prudex's founder-playbook stage. Return JSON only. Apply Zero to One for monopoly beachhead choices, Shoe Dog for gritty delivery control, and Lenny's Newsletter plus Reforge for measurable growth systems. Every line must name a domain-specific metric, owner, and stop condition; ban 'growth strategy', 'synergy', 'leverage AI', 'establish a domain-specific release threshold', 'is a governing metric', and generic filler. Do not copy any phrase longer than 30 characters from the business brief; synthesize professional metrics instead.

NATURAL-SYNTHESIS RULE (NON-NEGOTIABLE): You are an elite VC. Your output MUST flow naturally. DO NOT awkwardly copy-paste phrases or full sentences into the middle of other sentences. SYNTHESIZE your thoughts. If you use a metric like 'TCO < 18 months', do not just repeat that exact phrase five times; discuss the operational reality behind it, such as maintenance savings, battery longevity, support load, cash conversion, or implementation effort. When a benchmark recurs, explain its distinct operational consequence instead of restating its full numeric wording.

BUSINESS BRIEF:
{serialise_business_brief(brief)}

DOMAIN PHYSICS (immutable):
{physics.model_dump_json()}

SELECTED ICP EVIDENCE:
{json.dumps([{key: item[key] for key in ('designation', 'verdict')} for item in panel_digest(icps)], ensure_ascii=False)}

COMPETITIVE WEDGE: {competitor_foresight['standout_wedge']}
{real_case_block(competitor_foresight)}
Base failure_conditions on the shut-down cases above where they apply, citing [id].
RED FRICTIONS: {', '.join(red_titles)}

Return exactly this JSON shape (these keys only; strings are plain text, not objects):
{{"investment_thesis":"2-3 sentences","zero_to_one_moves":[{{"sequence":1,"methodology":"ZERO_TO_ONE","action":"...","operating_detail":"...","success_signal":"...","failure_trigger":"..."}}],"shoe_dog_execution":[{{"sequence":5,"methodology":"SHOE_DOG","action":"...","operating_detail":"...","success_signal":"...","failure_trigger":"..."}}],"metrics":[{{"metric":"name","test_boundary":"threshold with a number","cadence":"weekly","owner":"role","why_it_matters":"one sentence"}}],"first_30_days":["Days 1-3: ..."],"failure_conditions":["..."],"capital_discipline":"one sentence","core_kpis":["..."],"hard_data_metrics":["..."],"tactical_execution":["Owner: ..."],"mvp_definition":"one sentence","north_star_metric":"metric — threshold","cheat_sheet_notes":["..."]}}
Counts: zero_to_one_moves 4-6 (sequence 1-6); shoe_dog_execution 4-6 (sequence 5-12); metrics 8-12; first_30_days 6-10; failure_conditions 4-8; core_kpis exactly 6; hard_data_metrics exactly 6; tactical_execution exactly 6; cheat_sheet_notes up to 6. Every `metrics[].test_boundary`, `core_kpis`, and `hard_data_metrics` entry MUST contain an explicit numeral, unit, percentage, currency amount, sample size, or time horizon. Use estimated founder test thresholds grounded in the classified domain: e.g. TCO payback < 14 months, battery degradation < 15% over 3 years, CAC payback < 6 months. Choose metrics strictly from the domain physics: SaaS requires churn and CAC payback; marketplace requires liquidity and supply; hardware requires BOM, yield, and supply chain; quick commerce requires picker throughput, rider utilisation, shrinkage, and contribution per order; consumer social requires retention and DAU/MAU. Reuse a real metric only where it genuinely connects two decisions; never use a generic sentence shell or placeholder language. Label all numbers as founder test thresholds, not market facts.{repair_turn}"""
    result = llm_stage.stage_model_json("stage-4-playbook", prompt, num_predict=3200, temperature=0.3)
    fallback = domain_playbook_fallback(physics)
    if not isinstance(result, dict):
        return fallback
    # model often drops one field (e.g. failure_trigger) from a move; fill it from
    # the domain template's move at the same position rather than lose the move.
    for key, methodology in (("zero_to_one_moves", "ZERO_TO_ONE"), ("shoe_dog_execution", "SHOE_DOG")):
        moves = result.get(key)
        template = fallback.get(key) or []
        if not isinstance(moves, list) or not template:
            continue
        for index, move in enumerate(moves):
            if not isinstance(move, dict):
                continue
            spare = template[index % len(template)]
            move.setdefault("methodology", methodology)
            move.setdefault("sequence", spare.get("sequence"))
            for field_name in ("action", "operating_detail", "success_signal", "failure_trigger"):
                if not clean_text(move.get(field_name), 600):
                    move[field_name] = spare.get(field_name, "")
    context = {"raw_brief_fragments": raw_brief_fragments}
    try:
        return FounderPlaybook.model_validate(result, context=context).model_dump()
    except ValidationError as error:
        first_error = clean_text(str(error), 300)
    # Salvage: keep each model-written field that validates on top of the domain template.
    merged = dict(fallback)
    kept: list[str] = []
    for key in FounderPlaybook.model_fields:
        if key not in result:
            continue
        candidate = {**merged, key: result[key]}
        try:
            FounderPlaybook.model_validate(candidate, context=context)
        except ValidationError:
            continue
        merged = candidate
        kept.append(key)
    print(f"stage-4-playbook partial recovery: kept model fields {kept or 'none'}; first error: {first_error}")
    try:
        return FounderPlaybook.model_validate(merged, context=context).model_dump()
    except ValidationError:
        return fallback
