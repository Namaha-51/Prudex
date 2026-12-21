"""Model prompt text for the personas stage. Builders return the exact prompt string; the stage owns the call."""

import json

from core.brief import serialise_business_brief
from core.plain_language import PLAIN_LANGUAGE_RULE
from engines.case_engine import evidence_packet


def segments_prompt(*, brief, cases, physics) -> str:
    return f"""SYSTEM: You are the customer-segmentation stage of a business-validation tool. Return JSON only. Split the TARGET USER in the brief into exactly five concrete, mutually distinct segments of real people who would buy or block this product. Describe what they actually do today, not opinions about the idea (The Mom Test).

BUSINESS BRIEF:
{serialise_business_brief(brief)}

TYPE OF BUSINESS: {physics.sector_label or physics.business_model}

{evidence_packet(cases)}

Return {{"segments":[{{"label":"2-6 word segment name","decision_role":"primary buyer|daily user|budget holder|early adopter|influencer|blocker","situation":"when and how the problem shows up for them","current_workaround":"what they use or do today instead (a named product, a person, a manual habit, or nothing)","current_spend":"what that workaround costs them in money or time, or 'unknown'","switching_trigger":"the concrete event that would make them switch","deal_breaker":"the specific condition that makes them say no","purchasing_power_tier":"VALUE_CONSTRAINED|MASS_MARKET|ASPIRATIONAL|AFFLUENT|ENTERPRISE_BUDGET","basis":"'brief', a case id like [yc_123] whose customers match this segment, or 'assumption'"}}]}}
Rules: every segment must be a slice of the stated target user, not a different market.{" This is a consumer product: every segment is individuals or households, never businesses, enterprises, or corporate buyers." if physics.customer_mode == "B2C" else ""} State money in Indian rupees (INR), never dollars. Do not invent statistics, survey results, or market sizes. If you do not know what something costs, say 'unknown'. Mark basis 'assumption' unless the brief or a supplied case supports it.
{PLAIN_LANGUAGE_RULE}"""


def segment_voices_prompt(*, brief, people, segment) -> str:
    return f"""SYSTEM: You are simulating a customer-feedback panel. Return JSON only. Ten people from the SAME customer segment react to this product after hearing about it. They share the segment's situation but have different personalities, so their feelings and complaints must differ. Speak as real customers giving honest feedback in a Mom Test interview: talk about what they do today, what it costs them, how the product makes them feel, and the exact thing that would make them pay or walk away. No hype and no invented statistics.

BUSINESS BRIEF:
{serialise_business_brief(brief)}

SEGMENT: {segment['segment']}
Situation: {segment['situation']}
What they use today: {segment['current_workaround']}
What it costs them today: {segment['current_spend']}
Typical switching trigger: {segment['switching_trigger']}
Typical deal-breaker: {segment['deal_breaker']}

PEOPLE:
{json.dumps(people, ensure_ascii=False)}

Return exactly {{"personas":[{{"id":"given id","verdict":"1-2 first-person sentences in this person's own voice and temperament","sentiment":"one of that person's allowed_sentiment values","top_issue":"the single issue they raise, max 10 words","would_win_me":"what would change their mind, max 20 words"}}]}}.
Rules: return all ten ids once. Each person's top_issue must be a different problem, not the same one in other words. People talk like themselves: everyday spoken English, no business words. Money is in rupees (INR), never dollars. The product has no brand name; never call it "Prudex". Do not start two verdicts with the same words. Ban "it depends", "I need to see", "this tool", "game changer"."""
