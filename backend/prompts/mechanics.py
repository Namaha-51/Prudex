"""Model prompt text for Pass 1 (mechanics extraction). Builders return the exact prompt string; the stage owns the call."""

from core.brief import serialise_business_brief
from core.plain_language import PLAIN_LANGUAGE_RULE


def mechanics_prompt(*, brief) -> str:
    return f"""SYSTEM: Return JSON only. Pull five plain facts out of this pitch. Describe this idea, not its industry: two businesses in the same trade should get different answers.

BUSINESS BRIEF:
{serialise_business_brief(brief)}

Return only {{"core_value_prop":"what the buyer gets that they cannot get today, in one concrete clause","target_buyer":"the specific person or organisation who pays, with role and size","acquisition_channel":"how the first buyers are actually reached","monetization_mechanism":"who pays how much, how often, for what","primary_operational_bottleneck":"the one operating step most likely to break as volume grows"}}.
Rules: each value is one plain clause of 4-25 words. Use the brief's own facts (place, price, buyer, channel); infer only what the brief clearly implies. Money in Indian rupees. No marketing language, no statistics.
{PLAIN_LANGUAGE_RULE}"""
