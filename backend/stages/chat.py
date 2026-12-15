import json
from datetime import datetime, timezone
from pydantic import ValidationError
import requests

from core.brief import parse_structured_brief, sanitize_input, serialise_business_brief
from core.llm_client import llm_json, llm_text
from core.schemas import LiveIntelEvent, LiveIntelRequest, LiveIntelResponse, MarketOracleRequest, NodeChatRequest, StructuredBusinessInput
from core.validators import clean_text, parse_llm_json
from engines.case_engine import evidence_packet
from stages.evidence import lookalike_cases


def intel_category_for_node(node: dict) -> str:
    """Map a selected board signal onto the narrowest useful RAG lens."""
    kind = clean_text(node.get("node_type"), 40).lower()
    graph_type = clean_text(node.get("type"), 40).lower()
    if kind in {"trade_off"} or graph_type in {"cost", "projection", "competitor"}:
        return "Viability"
    if kind in {"drop_off"} or graph_type in {"risk", "bottleneck"}:
        return "Feasibility"
    return "Desirability"


def fallback_live_intel(node: dict) -> LiveIntelResponse:
    """Return selected-node-specific telemetry if the local model is busy."""
    title = clean_text(node.get("node_verdict") or node.get("label"), 100) or "Selected signal"
    metric = clean_text(node.get("metric"), 360)
    narrative = clean_text(node.get("detailed_analysis") or node.get("summary"), 360)
    persona = clean_text(node.get("persona_name"), 100)
    severity = "warning" if clean_text(node.get("node_type"), 40) == "drop_off" else "watch"
    source = metric or narrative or "The selected board signal needs founder review before the next build decision."
    events = [
        LiveIntelEvent(
            code="SYS_WARN" if severity == "warning" else "SYS_WATCH",
            severity="warning" if severity == "warning" else "watch",
            source="Prudex inference",
            message=source,
        ),
    ]
    if persona:
        events.append(LiveIntelEvent(
            code="PERSONA",
            severity="watch",
            source="Simulated persona",
            message=f"{persona} is the active buyer lens for this signal; inspect their stated objection before choosing the next move.",
        ))
    return LiveIntelResponse(
        status="warning" if severity == "warning" else "watch",
        headline=f"{title}: telemetry is anchored to the active board signal.",
        events=events,
        generated_at=datetime.now(timezone.utc).strftime("%H:%M:%SZ"),
    )


def generate_live_intel(req: LiveIntelRequest) -> LiveIntelResponse:
    """Synthesize a short, evidence-disciplined warning stream for one node.

    This deliberately uses one RAG category and one compact model call. It
    prevents the live UI from dumping the full board back into the model while
    still grounding the telemetry in the active persona and framework.
    """
    node = req.node if isinstance(req.node, dict) else {}
    if not node:
        raise ValueError("Live threat intel requires an active graph node.")

    try:
        brief = sanitize_input(parse_structured_brief(req.idea))
    except ValueError:
        brief = StructuredBusinessInput(
            concept=clean_text(node.get("label"), 120) or "the active business concept",
            target_user="the selected buyer",
            core_problem=clean_text(node.get("summary"), 260) or "the active operating constraint",
            expected_price_point="the stated offer",
            acquisition_channel="the active route to market",
        )

    category = intel_category_for_node(node)
    brief_text = serialise_business_brief(brief)
    active_board = "\n".join(
        f"- {clean_text(item.get('node_verdict') or item.get('label'), 80)} | "
        f"{clean_text(item.get('node_type') or item.get('type'), 32)}"
        for item in req.active_nodes
        if isinstance(item, dict)
    ) or "- No additional board nodes were supplied."

    # Ground the stream in real lookalike companies, not the generic persona KB.
    case_block = evidence_packet(lookalike_cases(brief)[:5])

    prompt = f"""You are Prudex's live threat-intelligence service. Return JSON only.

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
    {{"code": "SYS_WARN", "severity": "warning", "source": "YC directory [yc_id] or Prudex inference", "message": "A concrete market or execution warning tied to this node."}},
    {{"code": "BUYER_SIGNAL", "severity": "watch", "source": "Simulated persona", "message": "A precise buyer reaction or channel condition."}}
  ]
}}

Rules:
- Return two or three events, never more. Every line must be concise enough for a live telemetry panel.
- Use the selected node, its exact buyer, product mechanic, price, or channel. Do not write generic startup advice.
- Treat the real company cases as precedent, not proof of causes. NEVER invent a competitor, funding round, statistic, failure count, or claim such as "three startups failed" unless it is explicitly supplied above.
- Mark unverified concerns as a warning, watch, or condition; do not present speculation as market fact.
- The selected persona's communication tone must influence the buyer signal, but write telemetry—not a long quote.
- Every event MUST include a source: "YC directory [id]" when it rests on a supplied case, "Simulated persona" for buyer reactions, otherwise "Prudex inference". Never cite Reddit, Google, news, or a book: no such data was retrieved.
- Ban the generic phrases "Runway Trade-off", "AI Wrapper", "Free Board Loyalty", and "Drop-off".
"""

    try:
        reply_text = llm_json(prompt, max_tokens=420, temperature=0.25, timeout=(5, 35))
        payload = parse_llm_json(reply_text)
        payload["generated_at"] = datetime.now(timezone.utc).strftime("%H:%M:%SZ")
        return LiveIntelResponse.model_validate(payload)
    except (requests.RequestException, ValueError, TypeError, ValidationError, json.JSONDecodeError) as error:
        print(f"Live intel synthesis fallback: {error}")
        return fallback_live_intel(node)


def panel_summary(graph: dict, limit: int = 12) -> str:
    """Compact view of the simulated customer panel for board-wide answers."""
    sentiment = graph.get("market_sentiment") if isinstance(graph.get("market_sentiment"), dict) else {}
    personas = [p for p in sentiment.get("personas") or [] if isinstance(p, dict)]
    if not personas:
        return "SIMULATED CUSTOMER PANEL: not available."
    counts: dict[str, int] = {}
    for persona in personas:
        counts[persona.get("sentiment", "?")] = counts.get(persona.get("sentiment", "?"), 0) + 1
    lines = [
        f"- {clean_text(p.get('personality_type') or p.get('designation'), 40)} / {clean_text(p.get('segment'), 50)} ({p.get('sentiment')}): {clean_text(p.get('top_issue') or p.get('verdict'), 120)}"
        for p in personas[:limit]
    ]
    return (
        f"SIMULATED CUSTOMER PANEL ({len(personas)} people; {', '.join(f'{v} {k.lower()}' for k, v in counts.items())}). "
        "Simulated, not survey data:\n" + "\n".join(lines)
    )


def board_snapshot(graph: dict) -> str:
    """Keep the board-wide chat prompt factual, compact, and bounded."""
    nodes = graph.get("nodes") if isinstance(graph.get("nodes"), list) else []
    edges = graph.get("edges") if isinstance(graph.get("edges"), list) else []
    node_rows = [
        " | ".join(filter(None, (
            clean_text(node.get("node_verdict") or node.get("label"), 90),
            clean_text(node.get("node_type") or node.get("type"), 32),
            clean_text(node.get("metric"), 180),
        )))
        for node in nodes[:30]
        if isinstance(node, dict)
    ]
    edge_rows = [
        f"{clean_text(edge.get('source'), 60)} --{clean_text(edge.get('relationship'), 60)}--> {clean_text(edge.get('target'), 60)}"
        for edge in edges[:40]
        if isinstance(edge, dict)
    ]
    return "Nodes:\n" + "\n".join(f"- {row}" for row in node_rows) + "\n\nConnections:\n" + "\n".join(f"- {row}" for row in edge_rows)


def fallback_market_oracle(graph: dict, question: str) -> str:
    """Give a board-derived answer if local retrieval or the model is unavailable."""
    nodes = graph.get("nodes") if isinstance(graph.get("nodes"), list) else []
    risks = [
        clean_text(node.get("node_verdict") or node.get("label"), 100)
        for node in nodes
        if isinstance(node, dict) and clean_text(node.get("node_type"), 40) == "drop_off"
    ][:2]
    positives = [
        clean_text(node.get("node_verdict") or node.get("label"), 100)
        for node in nodes
        if isinstance(node, dict) and clean_text(node.get("node_type"), 40) == "solution"
    ][:2]
    upside = ", ".join(positives) or "the board's positive validation signals"
    pressure = ", ".join(risks) or "the board's unresolved constraints"
    return (
        f"### **What supports the case**\n- {upside} are the strongest supportive signals currently on the board.\n\n"
        f"### **What could block it**\n- {pressure} still need direct evidence before the next commitment.\n\n"
        f"### **Decision**\n- Use this question to choose the next decision point: {clean_text(question, 220)}"
    )


def generate_market_oracle(req: MarketOracleRequest) -> str:
    """Answer a general graph question using all board context, never one persona."""
    brief = sanitize_input(parse_structured_brief(req.idea))
    brief_text = serialise_business_brief(brief)
    cases = lookalike_cases(brief)

    history = "\n".join(
        f"{clean_text(message.get('role'), 12).title()}: {clean_text(message.get('text'), 500)}"
        for message in req.history[-8:]
        if isinstance(message, dict)
    )
    context_block = f"{evidence_packet(cases)}\n\n{panel_summary(req.graph)}"
    prompt = f"""You are Prudex's Cumulative Market Synthesizer. You answer general questions about the whole decision board.

You are not a named persona. Do not mimic a hostile, emotional, or individual buyer voice. Aggregate the available buyer, cost, delivery, and channel evidence into a balanced answer.

--- BUSINESS BRIEF ---
{brief_text}

--- COMPLETE BOARD SNAPSHOT ---
{board_snapshot(req.graph)}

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
"""
    try:
        reply_text = llm_text(prompt, max_tokens=520, temperature=0.32, timeout=(5, 45))
        reply = clean_text(reply_text, 1800)
        return reply or fallback_market_oracle(req.graph, req.user_message)
    except (requests.RequestException, ValueError) as error:
        print(f"Market oracle synthesis fallback: {error}")
        return fallback_market_oracle(req.graph, req.user_message)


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


def persona_chat_reply(req: NodeChatRequest) -> str:
    """One in-character reply from the persona the founder clicked on the board."""
    node = req.node
    history = "\n".join(
        f"{clean_text(message.get('role'), 12).title()}: {clean_text(message.get('text'), 500)}"
        for message in req.history[-8:] if isinstance(message, dict)
    )
    system_prompt = f"""You are the specific selected buyer persona in a one-to-one Prudex conversation.
The founder deliberately clicked this persona avatar. Reply in first person as this individual, using their tone and stated concern. Never ask the user to select a node or repeat a generic instruction.
Answer in 2-4 concise sentences. Explain what would change your mind about this idea, what still concerns you, and a useful next step if appropriate.
Before writing, infer the specific industry from the business idea and use its actual operating vocabulary. Never answer with generic SaaS language or reuse the phrases "Runway Trade-off", "AI Wrapper", "Free Board Loyalty", or "Drop-off". Name a concrete product mechanism, buyer constraint, or channel condition from this particular idea so the reply is useful enough to add to the flowchart.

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
    reply_text = llm_text(system_prompt, max_tokens=700, temperature=0.6, timeout=(5, 60))
    return clean_text(reply_text, 1800) or "I could not generate a response for this point."
