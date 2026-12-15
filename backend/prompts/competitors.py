"""Model prompt text for the competitors stage. Builders return the exact prompt string; the stage owns the call."""

from core.brief import serialise_business_brief
from engines.case_engine import evidence_packet


def competitor_prompt(*, brief, cases, llm_names, physics, read, tier_lines) -> str:
    return f"""SYSTEM: You are the India competitor-reality stage of a business-validation tool. Apply Blue Ocean Strategy: identify the precise non-consumption, cost, complexity, or workflow boundary that incumbents leave open. Return JSON only. Never invent a funding round, a product launch, a YC batch outcome, or an Inc42 article. Write competitor_threats only for these competitors: {', '.join(llm_names)}.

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
