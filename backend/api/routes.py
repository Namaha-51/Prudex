"""Model-calling endpoints. Each handler validates input, calls one stage or the pipeline, and maps errors to HTTP codes.

Every route here spends model quota, so the whole router requires the API key.
"""
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse

from api.security import verify_api_key
from core.brief import parse_structured_brief, sanitize_input
from core.config import DOMAIN_RULES
from core.schemas import ClarificationNeeded, GraphRequest, PlaybookUnavailable, LiveIntelRequest, LiveIntelResponse, MarketOracleRequest, NodeChatRequest, WarRoomPayload
from core.validators import clean_text
from engines.market_scoring import unclear_idea
from pipeline import compile_war_room_payload
from stages.chat import generate_live_intel, generate_market_oracle, persona_chat_reply
from stages.domain import domain_gate


router = APIRouter(tags=["analysis"], dependencies=[Depends(verify_api_key)])


@router.post("/api/generate-graph", response_model=WarRoomPayload)
def generate_graph(req: GraphRequest) -> WarRoomPayload:
    if not req.prompt.strip():
        raise HTTPException(status_code=400, detail="Prompt cannot be empty")
    raw_brief = parse_structured_brief(req.prompt)
    unclear = unclear_idea(raw_brief)
    if unclear is not None:
        # Gibberish or a very vague brief: ask for detail instead of building a board.
        raise HTTPException(status_code=422, detail=unclear["message"])
    choice = (req.domain_choice or "").strip().upper() or None
    if choice and choice not in DOMAIN_RULES:
        raise HTTPException(status_code=422, detail=f"Unknown domain choice: {req.domain_choice}")
    intent, question = domain_gate(raw_brief, choice)
    if question is not None:
        return JSONResponse(question)
    brief = sanitize_input(raw_brief)
    try:
        return compile_war_room_payload(brief, raw_brief, domain_choice=choice, intent=intent)
    except ClarificationNeeded as question:
        return JSONResponse(question.payload)
    except PlaybookUnavailable as error:
        # No template fallback: tell the client to retry instead of showing canned advice.
        raise HTTPException(status_code=502, detail=str(error)) from error
    except HTTPException:
        raise
    except Exception as error:
        raise HTTPException(status_code=500, detail=f"Unable to create the knowledge map: {error}") from error


@router.post("/api/live-intel", response_model=LiveIntelResponse)
def live_intel(req: LiveIntelRequest) -> LiveIntelResponse:
    """Return short, RAG-grounded telemetry for the currently selected node."""
    try:
        return generate_live_intel(req)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    except Exception as error:
        raise HTTPException(status_code=500, detail=f"Unable to synthesize live threat intel: {error}") from error


@router.post("/api/market-oracle")
def market_oracle(req: MarketOracleRequest):
    """Board-wide, balanced chat endpoint; intentionally not persona-scoped."""
    try:
        return {"reply": generate_market_oracle(req)}
    except HTTPException:
        raise
    except Exception as error:
        raise HTTPException(status_code=500, detail=f"Unable to synthesize the market view: {error}") from error


@router.post("/api/chat-node")
def chat_node(req: NodeChatRequest):
    node = req.node
    if not clean_text(node.get("persona_name"), 100) or not clean_text(node.get("first_person_sentiment"), 700):
        raise HTTPException(
            status_code=400,
            detail="Persona chat is available only after selecting a persona avatar on the board.",
        )
    try:
        return {"reply": persona_chat_reply(req)}
    except HTTPException:
        raise
    except Exception as error:
        raise HTTPException(status_code=500, detail=f"Unable to continue this node conversation: {error}")
