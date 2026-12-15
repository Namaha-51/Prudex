"""Model prompt text for Pass 1 (mechanics extraction). Builders return the exact prompt string; the stage owns the call."""

from core.brief import serialise_business_brief


def mechanics_prompt(*, brief) -> str:
    return f"""SYSTEM: Return JSON only. Extract the atomic business mechanics of this pitch. Analyse the idea itself, not its industry category: two companies in the same industry should get different answers when their mechanics differ.

BUSINESS BRIEF:
{serialise_business_brief(brief)}

Return only {{"core_value_prop":"what the buyer gets that they cannot get today, in one concrete clause","target_buyer":"the specific person or organisation who pays, with role and size","acquisition_channel":"how the first buyers are actually reached","monetization_mechanism":"who pays how much, how often, for what","primary_operational_bottleneck":"the one operating step most likely to break as volume grows"}}.
Rules: each value is one plain clause of 4-25 words. Use the brief's own facts (place, price, buyer, channel); infer only what the brief clearly implies. Money in Indian rupees. No marketing language, no statistics."""
