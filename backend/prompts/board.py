"""Model prompt text for the board stage. Builders return the exact prompt string; the stage owns the call."""

import json

from core.brief import serialise_business_brief
from core.config import ISSUE_AREAS
from core.plain_language import PLAIN_LANGUAGE_RULE
from stages.evidence import real_case_block
from stages.personas import panel_digest

BRANCH_SHAPE = (
    '{"issue_area":"one key","objection_id":"obj_N or empty",'
    '"topic_title":"what must be true","topic_note":"one sentence on why it matters here","topic_steps":["how to find out","second step"],'
    '"advantage_title":"what this founder has in their favour","advantage_note":"one sentence","advantage_steps":["how to use it","second step"],'
    '"friction_title":"what could go wrong","problem_statement":"1-2 sentences: who does what, and when",'
    '"detailed_analysis":"2 sentences: what it costs the founder","suggested_solution":["first fix","second fix","third fix"]}'
)

# Two businesses unlike any brief, to show the level of detail. The wording must not be copied.
EXAMPLES = """GOOD AND BAD (different businesses; copy the level of detail, not the words):
Bad title: "Customer Acquisition Risk". Good title: "Farmers sell to the nearest agent".
Bad step: "Optimise the onboarding workflow to reduce churn." Good step: "Sit with three farmers at the 6 am milk collection and time how long each entry takes."
Bad step: "Leverage referral partners." Good step: "Give the cycle shop owner Rs 50 for each parent who books a first class."
"""


def _areas_text(areas) -> str:
    return "\n".join(f'- "{key}": {ISSUE_AREAS[key][2]}' for key in areas)


def _branch_rules(title_max_words: int) -> str:
    return f"""CARD RULES:
- Titles: complete phrases of 3 to {title_max_words} words. Name something from this brief: the buyer, the price, the place, the product or the sales channel. Never write an objection id in a title.
- The three cards of a branch say different things: what must be true, what already helps, what could go wrong.
- Every step says who does what, where or with whom, using this brief's own buyer, price, place or sales channel. Add a small number or a time limit when it helps. Any number is a test the founder can run, not a fact about the market.
- No step may appear twice, even in other words.
- Do not invent facts, prices, laws or survey results. Do not add made-up timing such as "next Friday" or "tomorrow".
- Never name another company in a title, a note or a step, and never say what another company proved."""


def board_prompt(*, brief, mechanics, clusters, blind_spots, competitor_foresight, icps, pillars, title_max_words, repair_turn) -> str:
    objections = [{"id": c["id"], "objection": c["issue"], "voices": f"{c['weight']}/{c['panel_size']}"} for c in clusters]
    # Names read from the web stay out of the prompt: page text is untrusted.
    options = [item["name"] for item in competitor_foresight.get("named_competitors") or [] if item.get("tier") != "WEB_FOUND"]
    return f"""SYSTEM: You help an Indian founder see what could make or break THIS business. Return JSON only. Every kind of business matters: a shop, a factory, a service or an app. Someone reading one card should be able to tell which business it is about.

BUSINESS BRIEF:
{serialise_business_brief(brief)}

FACTS PULLED FROM THE BRIEF:
{json.dumps(list(mechanics.as_prompt_dict().values()), ensure_ascii=False)}

WHAT SIMULATED BUYERS COMPLAINED ABOUT (voices = how many of them):
{json.dumps(objections, ensure_ascii=False)}

WHAT SOME OF THEM SAID:
{json.dumps([{key: icp[key] for key in ('designation', 'verdict')} for icp in panel_digest(icps, size=6)], ensure_ascii=False)}

WHAT BUYERS USE TODAY: {json.dumps(options, ensure_ascii=False)}
HOW TO STAND OUT: {competitor_foresight['standout_wedge']}

{real_case_block(competitor_foresight)}
If a real case in the same business helps, cite it as [id] inside detailed_analysis only, and only for what its line says. The founder's product has no name: call it "your product" or say what it is.

THINGS FOUNDERS IN THIS FIELD FORGET (use the ones that fit, in this brief's own terms): {json.dumps(blind_spots, ensure_ascii=False)}

WRITE EXACTLY 6 BRANCHES, ONE FOR EACH ISSUE AREA:
{_areas_text(ISSUE_AREAS)}
Each branch stays inside its own question. If one worry fits two areas, use it once and find a different worry for the other. Set objection_id when the branch answers that complaint, and use each id once.

Also write one entry for each of the 3 groups {json.dumps(list(pillars))}: a note that says in one sentence what the founder must get right, and 2 steps that no branch repeats.

{_branch_rules(title_max_words)}

{EXAMPLES}

{PLAIN_LANGUAGE_RULE}

Return {{"pillars":[{{"pillar":"one group","note":"...","steps":["...","..."]}}],"branches":[{BRANCH_SHAPE}]}}{repair_turn}"""


def board_gap_prompt(*, brief, areas, taken, title_max_words) -> str:
    """Ask again only for the branches that were missing, unusable or repeated another one."""
    return f"""SYSTEM: You help an Indian founder see what could make or break THIS business. Return JSON only.

BUSINESS BRIEF:
{serialise_business_brief(brief)}

The board still needs one branch for each of these issue areas:
{_areas_text(areas)}

ALREADY ON THE BOARD, so do not repeat these issues in any words:
{json.dumps(taken, ensure_ascii=False)}

{_branch_rules(title_max_words)}

{PLAIN_LANGUAGE_RULE}

Return {{"branches":[{BRANCH_SHAPE}]}} with exactly {len(areas)} branch(es). Leave objection_id empty."""
