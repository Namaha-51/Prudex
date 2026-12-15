"""Model prompt text for the board stage. Builders return the exact prompt string; the stage owns the call."""

import json

from core.brief import serialise_business_brief
from stages.evidence import real_case_block
from stages.personas import panel_digest


# Stage 3 receives a concrete structural target instead of an abstract
# diversity instruction. These examples are intentionally from the same
# operating domain but use different verbs, evidence, owners, and clocks.
GRAPH_SOLUTION_FEW_SHOT = """FEW-SHOT REFERENCE — COPY THE QUALITY, NOT THE WORDING:

Example 1 — node: "Idle Driver Hours"
{
  "suggested_solution": [
    "Implement a geofencing trigger to pause dispatcher allocation if a driver remains idle at a charging station for over 15 minutes.",
    "Run a 2-week pilot offering a flat ₹50 incentive for drivers who maintain an idle-time ratio below 10% during peak hours.",
    "Audit the battery degradation logs for drivers with consistently high idle times to check for correlation."
  ]
}

Example 2 — node: "Cash Settlement Dispute"
{
  "suggested_solution": [
    "Mandate an automated daily ledger reconciliation before the driver can accept the first dispatch of the next day.",
    "Shift from weekly bulk payouts to dynamic T+1 settlements for high-performing drivers to reduce dispute backlogs.",
    "Review the escalation matrix for COD failures to ensure no dispute remains unresolved for more than 48 hours."
  ]
}

Notice how the examples above do NOT use repetitive structures like "At audit marker X" or "Before hand-off Y". They use completely different verbs, sentence structures, and operational focuses. You MUST match this level of structural diversity and specificity.

The examples provided above are for a Logistics company. DO NOT copy the logistics context. Your generated solutions MUST strictly obey the physical laws and metrics of the current classified domain (e.g., use "Billable Hours" and "Compliance" for Legal SaaS, not "Driver Idle Time"). Focus ONLY on matching the structural diversity of the examples."""


def friction_prompt(*, blueprint, brief, competitor_foresight, icps, physics, red_ids, repair_turn) -> str:
    return f"""SYSTEM: You are Prudex's brutal operating-friction stage. Return JSON only. The Domain Physics contract is binding: do not apply generic E-commerce rules to every brief. If it is SaaS, focus on churn and CAC payback. If it is a marketplace, focus on liquidity and supply constraints. If it is hardware, focus on BOM and supply chain. You may enrich prose for the fixed red nodes below, but you must not add corporate jargon, change node titles, create a fifth level, or introduce a competitor not supplied.

NATURAL-SYNTHESIS RULE (NON-NEGOTIABLE): You are an elite VC. Your output MUST flow naturally. DO NOT awkwardly copy-paste phrases or full sentences into the middle of other sentences. SYNTHESIZE your thoughts. If you use a metric like 'TCO < 18 months', do not just repeat that exact phrase five times; discuss the operational reality behind it, such as maintenance savings, battery longevity, support burden, working capital, or the specific hand-off that fails. Each suggested-solution bullet must explain a distinct mechanism, owner, or failure mode rather than reciting the same metric.

BUSINESS BRIEF:
{serialise_business_brief(brief)}

DOMAIN PHYSICS (immutable):
{physics.model_dump_json()}

TOP ICP EVIDENCE:
{json.dumps([{key: icp[key] for key in ('name', 'designation', 'verdict')} for icp in panel_digest(icps)], ensure_ascii=False)}

COMPETITIVE WEDGE:
{competitor_foresight['standout_wedge']}

{real_case_block(competitor_foresight)}
Where a real case is relevant to a friction, cite it as [id] inside detailed_analysis. A citation may only support what that case's line says (what the company does, its outcome). Never attribute problems, losses, subsidies, or a cause of shutdown to a company unless its line states it. Only for a case whose line says "shut down" may you add "cause not recorded". Cite only cases in the same business as the brief; ignore unrelated ones. The founder's product is unnamed: call it "the venture", never "Prudex".

FIXED RED FRICTIONS:
{json.dumps([{ 'id': red_ids[index], 'title': row[2] } for index, row in enumerate(blueprint)], ensure_ascii=False)}

{GRAPH_SOLUTION_FEW_SHOT}

Return {{"frictions":[{{"id":"fixed id","problem_statement":"specific domain-grounded reality","detailed_analysis":"why it kills adoption or margin under the stated economic laws","suggested_solution":["first domain-specific operational sentence","second structurally distinct operational sentence","third structurally distinct operational sentence"]}}]}}. Every `suggested_solution` MUST be a JSON array of exactly 3 complete sentences. Across each three-sentence array, cover a concrete operating mechanism, a numeric guardrail or sampling window, an accountable owner or control, and the exact failure prevented; distribute those details naturally rather than forcing the same grammar into every sentence. Never use 'Observe the live', 'with one ICP', 'Run a paid or operational test', 'Stop expansion if', 'Contain the [node] incident that inflates', 'Map the [node] trigger, owner', 'explicit release gate', 'synergy', 'digital transformation', or 'seamless experience'. Do not write fill-in-the-blank sentence structures.{repair_turn}"""
