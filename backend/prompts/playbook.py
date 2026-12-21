"""Model prompt text for the playbook stage. Builders return the exact prompt string; the stage owns the call."""

import json

from core.brief import serialise_business_brief
from core.plain_language import PLAIN_LANGUAGE_RULE
from stages.evidence import real_case_block
from stages.personas import panel_digest

PLAYBOOK_SHAPE = {
    "investment_thesis": '"2-3 sentences"',
    "zero_to_one_moves": '[{"sequence":1,"methodology":"ZERO_TO_ONE","action":"...","operating_detail":"...","success_signal":"...","failure_trigger":"..."}] (4-6 items, sequence 1-6)',
    "shoe_dog_execution": '[{"sequence":5,"methodology":"SHOE_DOG","action":"...","operating_detail":"...","success_signal":"...","failure_trigger":"..."}] (4-6 items, sequence 5-12)',
    "metrics": '[{"metric":"name","test_boundary":"threshold with a number","cadence":"weekly","owner":"role","why_it_matters":"one sentence"}] (8-12 items, every metric name different)',
    "first_30_days": '["Days 1-3: ..."] (6-10 items)',
    "failure_conditions": '["..."] (4-8 items)',
    "capital_discipline": '"one sentence"',
    "core_kpis": '["..."] (exactly 6)',
    "hard_data_metrics": '["..."] (exactly 6)',
    "tactical_execution": '["Owner: ..."] (exactly 6)',
    "mvp_definition": '"one sentence"',
    "north_star_metric": '"the one number to watch, with its target"',
    "cheat_sheet_notes": '["..."] (up to 6)',
    "steps": '[{"target_node_id":"one id from RISKS","concrete_action":"what your team does","validation_metric":"the number that proves it worked","timeframe":"e.g. 14 days"}] (one per risk, 3-5 items, each target_node_id different)',
}


def playbook_prompt(*, brief, competitor_foresight, icps, physics, risks, keys, kept, repair_turn) -> str:
    shape = "{" + ", ".join(f'"{key}": {PLAYBOOK_SHAPE[key]}' for key in keys) + "}"
    kept_note = f" These keys are already accepted, do not return them: {', '.join(kept)}." if kept else ""
    return f"""SYSTEM: You write the founder playbook for the board below. Return JSON only. Write in a direct, objective, second-person advisory voice ("Your team...", "Validate..."). Never mention the name of this tool, AI, simulated personas, panels, internal scores, or placeholder numbers such as X% or N days. Every line must be about this business: name its buyer, price, place, product or sales channel, say who does the work, and say when to stop. No generic advice. Every kind of business matters, so do not assume this is a tech company. Do not copy any phrase longer than 30 characters from the business brief.

BUSINESS BRIEF:
{serialise_business_brief(brief)}

TYPE OF BUSINESS: {physics.sector_label or physics.business_model}

RISKS ON THIS BOARD, heaviest first (the playbook must answer these, not generic risks):
{json.dumps(risks, ensure_ascii=False)}

BUYER EVIDENCE:
{json.dumps([{key: item[key] for key in ('designation', 'verdict')} for item in panel_digest(icps, size=6)], ensure_ascii=False)}

HOW TO STAND OUT: {competitor_foresight['standout_wedge']}
{real_case_block(competitor_foresight)}
Base failure_conditions on the shut-down cases above where they apply, citing [id].

Return exactly this JSON shape (strings are plain text, not objects):
{shape}{kept_note}
Every metrics[].test_boundary, core_kpis entry, hard_data_metrics entry, steps[].validation_metric and steps[].timeframe MUST contain a written numeral (a count, %, rupee amount, sample size or time horizon). These are founder test thresholds for this pitch, not market facts: choose them from this pitch's price, buyer and channel, not from industry averages. Each step's concrete_action must fix the problem named by its target node. No two lines may give the same advice.
{PLAIN_LANGUAGE_RULE}{repair_turn}"""
