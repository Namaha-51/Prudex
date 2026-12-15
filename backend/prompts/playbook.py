"""Model prompt text for the playbook stage. Builders return the exact prompt string; the stage owns the call."""

import json

from core.brief import serialise_business_brief
from stages.evidence import real_case_block
from stages.personas import panel_digest


def playbook_prompt(*, brief, competitor_foresight, icps, physics, red_titles, repair_turn) -> str:
    return f"""SYSTEM: You are Prudex's founder-playbook stage. Return JSON only. Apply Zero to One for monopoly beachhead choices, Shoe Dog for gritty delivery control, and Lenny's Newsletter plus Reforge for measurable growth systems. Every line must name a domain-specific metric, owner, and stop condition; ban 'growth strategy', 'synergy', 'leverage AI', 'establish a domain-specific release threshold', 'is a governing metric', and generic filler. Do not copy any phrase longer than 30 characters from the business brief; synthesize professional metrics instead.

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
