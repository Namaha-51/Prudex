"""Model prompt text for the chat stage. Builders return the exact prompt string; the stage owns the call."""

from core.plain_language import PLAIN_LANGUAGE_RULE
from core.validators import clean_text


def persona_profile_block(context: object) -> str:
    """Extra character facts for 50-panel personas; empty for older boards."""
    if not isinstance(context, dict):
        return ""
    fields = (
        ("Personality", "personality_type"), ("Temperament", "personality_trait"), ("Segment", "segment"),
        ("Situation", "situation"), ("What you use today", "current_workaround"), ("What that costs you", "current_spend"),
        ("Your main issue with this product", "top_issue"), ("What would win you over", "would_win_me"),
        ("Your deal-breaker", "deal_breaker"), ("City", "city"),
    )
    lines = [f"{label}: {clean_text(context.get(key), 300)}" for label, key in fields if clean_text(context.get(key), 300)]
    if not lines:
        return ""
    return "Your character (stay consistent with it; let the personality shape tone and priorities):\n" + "\n".join(lines) + "\nYou are a simulated customer. Never claim real purchase history or statistics beyond these facts.\n"


def live_intel_prompt(*, active_board, brief_text, case_block, node) -> str:
    return f"""You are the live threat-intelligence service of a business-validation tool. Return JSON only.

--- BUSINESS BRIEF ---
{brief_text}

--- ACTIVE NODE ---
Verdict: {clean_text(node.get('node_verdict') or node.get('label'), 120)}
Node type: {clean_text(node.get('node_type') or node.get('type'), 48)}
Known signal: {clean_text(node.get('metric'), 420)}
Analysis: {clean_text(node.get('detailed_analysis') or node.get('summary'), 900)}
Persona: {clean_text(node.get('persona_name'), 100)} ({clean_text(node.get('persona_type'), 140)})
Persona quote: {clean_text(node.get('first_person_sentiment'), 700)}

--- BOARD SNAPSHOT ---
{active_board}

{case_block}

Produce exactly this object shape:
{{
  "status": "warning" | "watch" | "active",
  "headline": "One direct, industry-specific sentence about the selected node.",
  "events": [
    {{"code": "SYS_WARN", "severity": "warning", "source": "Real company case [case id] or Prudex inference", "message": "A concrete market or execution warning tied to this node."}},
    {{"code": "BUYER_SIGNAL", "severity": "watch", "source": "Simulated persona", "message": "A precise buyer reaction or channel condition."}}
  ]
}}

Rules:
- Return two or three events, never more. Every line must be concise enough for a live telemetry panel.
- Use the selected node, its exact buyer, product mechanic, price, or channel. Do not write generic startup advice.
- Treat the real company cases as precedent, not proof of causes. NEVER invent a competitor, funding round, statistic, failure count, or claim such as "three startups failed" unless it is explicitly supplied above.
- Mark unverified concerns as a warning, watch, or condition; do not present speculation as market fact.
- The selected persona's communication tone must influence the buyer signal, but write telemetry—not a long quote.
- Every event MUST include a source: "Real company case [id]" (the supplied id, e.g. yc_123 or wd_Q123) when it rests on a supplied case, "Simulated persona" for buyer reactions, otherwise "Prudex inference". Never cite Reddit, Google, news, or a book: no such data was retrieved.
- Ban the generic phrases "Runway Trade-off", "AI Wrapper", "Free Board Loyalty", and "Drop-off".
- {PLAIN_LANGUAGE_RULE}
"""


def market_oracle_prompt(*, brief_text, context_block, history, req, snapshot) -> str:
    return f"""You are the cumulative market synthesizer of a business-validation tool. You answer general questions about the whole decision board.

You are not a named persona. Do not mimic a hostile, emotional, or individual buyer voice. Aggregate the available buyer, cost, delivery, and channel evidence into a balanced answer.

--- BUSINESS BRIEF ---
{brief_text}

--- COMPLETE BOARD SNAPSHOT ---
{snapshot}

--- RESEARCH CONTEXT ---
{context_block}

Conversation so far:
{history or "No prior question."}

Founder question: {clean_text(req.user_message, 1000)}

Return Markdown only, in exactly this structure:
### **What supports the case**
- One to three concise bullets that name specific green board signals.

### **What could block it**
- One to three concise bullets that name specific red board frictions or missing proof.

### **Decision**
- One or two direct, concrete next decisions tied to the concept, buyer, price, or channel.

Rules: each section is limited to three or four sentences total. Use only headers and bullets—no preamble, no conclusion, no essay paragraphs. Cite the board's actual node titles where useful; never invent market facts, statistics, competitors, or source material; do not use generic software phrases; do not ask the founder to pick a node; do not adopt any individual persona tone.
{PLAIN_LANGUAGE_RULE}
"""


def persona_chat_prompt(*, history, node, req) -> str:
    return f"""You are the specific selected buyer persona in a one-to-one conversation.
The founder deliberately clicked this persona avatar. Reply in first person as this individual, using their tone and stated concern. Never ask the user to select a node or repeat a generic instruction.
Answer in 2-4 concise sentences. Explain what would change your mind about this idea, what still concerns you, and a useful next step if appropriate.
Before writing, infer the trade from the business idea and speak the way this person would at work: everyday spoken English, no business jargon. Never answer with generic SaaS language or reuse the phrases "Runway Trade-off", "AI Wrapper", "Free Board Loyalty", or "Drop-off". Name a concrete product mechanism, buyer constraint, or channel condition from this particular idea so the reply is useful enough to add to the flowchart.

Original business idea: {clean_text(req.idea, 600)}
Active map point: {clean_text(node.get('label'), 80)}
Selected persona: {clean_text(node.get('persona_name'), 100)} ({clean_text(node.get('persona_type'), 140)})
Persona's original voice: {clean_text(node.get('first_person_sentiment'), 700)}
{persona_profile_block(node.get('persona_context'))}Type: {clean_text(node.get('type'), 32)}
Hierarchy level: {clean_text(node.get('level'), 4)}
Data stamp: {clean_text(node.get('metric'), 120)}
Brief: {clean_text(node.get('summary'), 500)}
Detailed analysis: {clean_text(node.get('detailed_analysis'), 1400)}

Conversation so far:
{history or "The user has just opened this point."}

User's follow-up: {clean_text(req.user_message, 800)}
"""
