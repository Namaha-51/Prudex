"""Runs the stages in order (domain, personas, competitors, board, playbook) with bounded self-healing retries."""
from dataclasses import dataclass, field

from pydantic import ValidationError

from core.config import MAX_SELF_HEALING_ATTEMPTS
from core.schemas import DomainPhysics, StructuredBusinessInput, WarRoomPayload
from core.validators import validation_repair_message
from engines.market_scoring import india_warning
from stages.board import generate_friction_graph
from stages.competitors import generate_competitor_foresight
from stages.domain import classify_domain_physics
from stages.evidence import real_case_precedents
from stages.personas import generate_icp_personas
from stages.playbook import generate_founder_playbook


@dataclass
class WarRoomPipelineState:
    """Explicit state hand-off between Stage 0 and the four generation stages."""

    brief: StructuredBusinessInput
    raw_brief: StructuredBusinessInput
    domain: DomainPhysics
    icps: list[dict] = field(default_factory=list)
    competitor_foresight: dict = field(default_factory=dict)
    friction_graph: dict = field(default_factory=dict)
    founder_playbook: dict = field(default_factory=dict)


def compile_war_room_payload(
    brief: StructuredBusinessInput,
    raw_brief: StructuredBusinessInput | None = None,
    *,
    domain_choice: str | None = None,
    intent: dict | None = None,
) -> WarRoomPayload:
    """Execute the pipeline with bounded validation-aware self-healing retries."""
    original = raw_brief or brief
    physics = classify_domain_physics(
        brief, domain_choice=domain_choice, intent=intent, intent_fields=original.model_dump()
    )
    state = WarRoomPipelineState(brief=brief, raw_brief=original, domain=physics)
    raw_fragments = [str(value) for value in original.model_dump().values()]
    state.icps = generate_icp_personas(state.brief, state.domain)
    state.competitor_foresight = generate_competitor_foresight(state.brief, state.domain)
    repair_feedback = ""
    last_error: Exception | None = None

    for attempt in range(MAX_SELF_HEALING_ATTEMPTS):
        try:
            # The outer loop owns the complete payload budget. Restrict Stage 3
            # to one attempt here so a failed board costs at most three model
            # completions, not a nested 3×3 fanout.
            state.friction_graph = generate_friction_graph(
                state.brief,
                state.icps,
                state.competitor_foresight,
                state.domain,
                validation_feedback=repair_feedback,
                max_attempts=1,
            )
            state.founder_playbook = generate_founder_playbook(
                state.brief,
                state.icps,
                state.competitor_foresight,
                state.friction_graph,
                state.domain,
                raw_fragments,
                validation_feedback=repair_feedback,
            )
            # These used to be model-written "Reddit" notes with no Reddit data
            # behind them. They are now factual precedents from real companies.
            insights = real_case_precedents(state.competitor_foresight)
            payload = {
                "domain_physics": state.domain.model_dump(),
                "nodes": state.friction_graph["nodes"],
                "edges": state.friction_graph["edges"],
                "board_summary": state.founder_playbook,
                "market_sentiment": {
                    "personas": state.icps,
                    "consumer_responses": [{"persona": item["name"], "response": item["verdict"], "source": item["source"]} for item in state.icps],
                    "reddit_insights": insights,
                },
                "competitor_foresight": state.competitor_foresight,
                "warnings": [notice for notice in (india_warning(original),) if notice],
            }
            return WarRoomPayload.model_validate(payload, context={"raw_brief_fragments": raw_fragments})
        except (ValidationError, ValueError) as error:
            last_error = error
            repair_feedback = validation_repair_message(error)
            print(f"war-room self-healing retry {attempt + 1}/{MAX_SELF_HEALING_ATTEMPTS}: {repair_feedback}")

    if last_error is not None:
        raise last_error
    raise RuntimeError("War-room compilation exhausted without a payload or a validation error.")
