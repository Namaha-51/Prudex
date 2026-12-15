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


def board_prompt(*, brief, physics, mechanics, clusters, blind_spots, competitor_foresight, icps, pillars, per_pillar, title_max_words, repair_turn) -> str:
    objections = [{"id": c["id"], "objection": c["issue"], "voices": f"{c['weight']}/{c['panel_size']}", "segments": c["segments"][:3]} for c in clusters]
    return f"""SYSTEM: You are the operating-risk stage of a business-validation tool. Return JSON only. Build this startup's decision board from ITS OWN mechanics, not from its industry category: two startups in the same industry must get different boards when their buyers, channels, pricing or operations differ.

BUSINESS BRIEF:
{serialise_business_brief(brief)}

PASS-1 MECHANICS (build every branch from these):
{json.dumps(mechanics.as_prompt_dict(), ensure_ascii=False)}

DOMAIN ECONOMICS (context only): {physics.business_model}. {physics.unit_economic_law} {physics.primary_constraint}

PANEL OBJECTIONS, merged and weighted (how many simulated buyers raised each):
{json.dumps(objections, ensure_ascii=False)}

PANEL EVIDENCE:
{json.dumps([{key: icp[key] for key in ('name', 'designation', 'verdict')} for icp in panel_digest(icps)], ensure_ascii=False)}

COMPETITIVE WEDGE: {competitor_foresight['standout_wedge']}

{real_case_block(competitor_foresight)}
Where a real case is relevant to a friction, cite it as [id] inside detailed_analysis. A citation may only support what that case's line says (what the company does, its outcome). Never attribute problems, losses, subsidies, or a cause of shutdown to a company unless its line states it. Cite only cases in the same business as the brief. The founder's product is unnamed: call it "the venture".

DOMAIN BLIND-SPOT AUDIT: ensure your branches evaluate these blind spots where they apply to this pitch, but express each strictly through this startup's specific mechanics (never as a generic category heading): {json.dumps(blind_spots, ensure_ascii=False)}

BOARD SHAPE: exactly {per_pillar} branches under each pillar {json.dumps(list(pillars))}. A branch is topic -> advantage -> friction:
- topic_title: the operating condition this pitch depends on, named through one mechanic.
- advantage_title: the positive proof that would show the condition holds.
- friction_title: the specific way it breaks. Prefer the heaviest panel objections; set objection_id to the objection it covers, or "" if none.
TITLE RULES: 2-{title_max_words} words, at most 56 characters, plain title case. Every title must name a specific buyer, channel, price, product mechanism or bottleneck from the mechanics above. Bad: "Customer Acquisition Risk". Good: "Cold Outbound to Mid-Market HR Heads". No two titles may say the same thing in different words, and no two branches may cover the same risk.

{GRAPH_SOLUTION_FEW_SHOT}

Return {{"branches":[{{"pillar":"one pillar","mechanic":"one of {', '.join(mechanics.as_prompt_dict())}","objection_id":"obj_N or empty","blind_spot":"the audited blind spot or empty","topic_title":"...","advantage_title":"...","friction_title":"...","problem_statement":"the specific reality for this pitch, 1-2 sentences","detailed_analysis":"why it kills adoption or margin for this pitch, 2-3 sentences","suggested_solution":["first operational sentence","second structurally distinct sentence","third structurally distinct sentence"]}}]}}. Every suggested_solution is a JSON array of exactly 3 complete sentences covering a concrete mechanism, a numeric guardrail or sampling window, an accountable owner, and the failure prevented. Never use 'Observe the live', 'with one ICP', 'Run a paid or operational test', 'Stop expansion if', 'explicit release gate', 'synergy', 'digital transformation', or 'seamless experience'.{repair_turn}"""
