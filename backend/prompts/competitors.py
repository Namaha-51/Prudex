"""Model prompt text for the competitors stage. Builders return the exact prompt string; the stage owns the call."""

import json

from core.brief import serialise_business_brief
from core.plain_language import PLAIN_LANGUAGE_RULE
from engines.case_engine import evidence_packet


def competitor_prompt(*, brief, cases, candidates, max_options) -> str:
    listed = json.dumps([{"name": row["name"], "what_it_is": row["what_it_does"]} for row in candidates], ensure_ascii=False)
    return f"""SYSTEM: You help an Indian founder see what their buyer uses or pays for TODAY instead of the founder's product. Return JSON only.

BUSINESS BRIEF:
{serialise_business_brief(brief)}

POSSIBLE OPTIONS found by matching words. Some do not fit:
{listed}

{evidence_packet(cases)}

TASK: list the 4 to {max_options} options this exact buyer really chooses between, most common first.
- Think about the buyer's real day: what they do now, whom they pay, what is free, what they borrow, make or skip. Include informal options such as a relative, a register, a local shop, or going without.
- Keep an option from the list only if this buyer would use it for this same problem. Copy its name exactly. Leave out the rest, including companies in the same industry that solve a different problem.
- Add missing options yourself. Use a brand name only if you are sure it sells to this buyer in India. Otherwise name the kind of seller in this place, such as "Boutiques nearby selling new lehengas". Name a city only if the brief names it.
- List fewer if fewer fit. Never pad the list. The founder's own product, sales channel and partners are not options.

FACT RULES: you have not checked any of this. Never state a competitor's price, funding, size, launch, date, market share or web address. Do not claim a named company lacks a feature unless the text above says so; say what the buyer may still struggle with.

LOOKING AHEAD (next_months, next_years, long_term): nobody knows the future. Say what may happen and what it depends on, using "may", "might", "could" or "if". Never write "will". Give no dates, no number of weeks, months or years, and no promised sales or orders.

{PLAIN_LANGUAGE_RULE}

Return {{"options":[{{"name":"option","kind":"BIG_COMPANY|LOCAL_BUSINESS|OWN_HABIT|NEWER_COMPANY","what_it_is":"what it is, up to 14 words","why_buyers_pick_it":"one sentence: why THIS buyer picks it today","where_it_falls_short":"one sentence: what THIS buyer may still struggle with when using it","founder_move":"one or two sentences: what the founder should do about this option, using this brief's price, place or sales channel","what_to_ask":"one sentence starting with Ask or Check: what to find out from real buyers"}}],"stand_out":"1-2 sentences: the one thing this founder should do better than all of these, for this buyer","next_months":"one sentence: what may happen first, and what it depends on","next_years":"one sentence: what may happen later if the start goes well","long_term":"one sentence: what this lasting may depend on"}}.
Every option needs different reasons and a different founder_move. Money in rupees."""
