"""Stage 4: the founder playbook, grounded in the board's heaviest frictions.

There is no template fallback. The model gets up to PLAYBOOK_MAX_ATTEMPTS tries; fields
that pass validation are kept and only the failing ones are asked for again, with the
exact problems as feedback. If the playbook still is not valid, PlaybookUnavailable is
raised and the API answers 502, so the user retries instead of seeing canned advice.
"""
from __future__ import annotations

from functools import lru_cache
from typing import Annotated

from pydantic import TypeAdapter, ValidationError

from core import llm_stage
from core.config import PLAYBOOK_MAX_ATTEMPTS, PLAYBOOK_RISK_NODES
from core.plain_language import plain_texts
from core.schemas import DomainPhysics, FounderPlaybook, PlaybookUnavailable, StructuredBusinessInput, playbook_field_problems
from core.validators import clean_text, repair_prompt_suffix
from prompts.playbook import playbook_prompt

FounderPlaybook.model_rebuild()
MOVE_KEYS = {"zero_to_one_moves": "ZERO_TO_ONE", "shoe_dog_execution": "SHOE_DOG"}


@lru_cache(maxsize=None)
def _field_adapter(key: str) -> TypeAdapter:
    field = FounderPlaybook.model_fields[key]
    return TypeAdapter(Annotated[(field.annotation, *field.metadata)] if field.metadata else field.annotation)


def field_check(key: str, value: object, context: dict) -> tuple[object | None, list[str]]:
    """Validate one playbook field on its own: shape first, then the content rules."""
    try:
        parsed = _field_adapter(key).validate_python(value)
    except ValidationError as error:
        first = error.errors()[0]
        return None, [f"{key}: {'.'.join(str(part) for part in first.get('loc', ()))} {first.get('msg', '')}"]
    problems = playbook_field_problems(key, parsed, context)
    return (None, problems) if problems else (value, [])


def top_risk_nodes(graph: dict, limit: int = PLAYBOOK_RISK_NODES) -> list[dict]:
    """The board's frictions, most panel voices first; ties keep board order."""
    red = [node for node in graph["nodes"] if node["level"] == 4]
    ranked = sorted(enumerate(red), key=lambda pair: (-int(pair[1].get("consensus_weight") or 0), pair[0]))
    return [
        {"id": node["id"], "title": node["node_title"], "problem": clean_text(node["problem_statement"], 300),
         **({"raised_by": node["consensus_label"]} if node.get("consensus_label") else {})}
        for _, node in ranked[:limit]
    ]


def _number_moves(result: dict) -> None:
    """Fill methodology and sequence from position only; content is never invented."""
    for key, methodology in MOVE_KEYS.items():
        moves = result.get(key)
        if isinstance(moves, list):
            start = 1 if methodology == "ZERO_TO_ONE" else 5
            for index, move in enumerate(moves):
                if isinstance(move, dict):
                    move.setdefault("methodology", methodology)
                    move.setdefault("sequence", start + index)


NOT_PROSE = {"methodology", "target_node_id", "sequence"}


def _walk(value: object, path: str = ""):
    """(path, text) for every sentence in the playbook, skipping ids and codes."""
    if isinstance(value, dict):
        for key, item in value.items():
            if key not in NOT_PROSE:
                yield from _walk(item, f"{path}.{key}" if path else key)
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from _walk(item, f"{path}.{index}")
    elif isinstance(value, str) and value:
        yield path, value


def _with_texts(value: object, texts: dict[str, str], path: str = "") -> object:
    if isinstance(value, dict):
        return {key: _with_texts(item, texts, f"{path}.{key}" if path else key) for key, item in value.items()}
    if isinstance(value, list):
        return [_with_texts(item, texts, f"{path}.{index}") for index, item in enumerate(value)]
    return texts.get(path, value)


def plain_playbook(plan: dict, brief: StructuredBusinessInput, context: dict, known_places: str = "") -> dict:
    """The accepted playbook with jargon rewritten. A field the rewrite breaks keeps its accepted version."""
    texts = plain_texts("stage-4-playbook", dict(_walk(plan)), allowed=" ".join(brief.model_dump().values()), known_places=known_places)
    plain = _with_texts(plan, texts)
    result = {key: plain[key] if field_check(key, plain[key], context)[1] == [] else plan[key] for key in plan}
    return FounderPlaybook.model_validate(result, context=context).model_dump()


def generate_founder_playbook(
    brief: StructuredBusinessInput,
    icps: list[dict],
    competitor_foresight: dict,
    graph: dict,
    physics: DomainPhysics,
    raw_brief_fragments: list[str],
    *,
    validation_feedback: str = "",
) -> dict:
    """STAGE 4: validated, board-linked playbook or PlaybookUnavailable."""
    risks = top_risk_nodes(graph)
    context = {"raw_brief_fragments": raw_brief_fragments, "valid_node_ids": [risk["id"] for risk in risks]}
    required = [key for key, field in FounderPlaybook.model_fields.items() if field.is_required()]
    accepted: dict[str, object] = {}
    feedback = validation_feedback
    problems: list[str] = []
    for attempt in range(PLAYBOOK_MAX_ATTEMPTS):
        keys = [key for key in FounderPlaybook.model_fields if key not in accepted]
        prompt = playbook_prompt(
            brief=brief, competitor_foresight=competitor_foresight, icps=icps, physics=physics, risks=risks,
            keys=keys, kept=list(accepted), repair_turn=repair_prompt_suffix(feedback),
        )
        result = llm_stage.stage_model_json("stage-4-playbook", prompt, num_predict=3600, temperature=0.3, read_timeout=300)
        problems = []
        if not isinstance(result, dict):
            problems.append("The reply was not a JSON object.")
        else:
            _number_moves(result)
            for key in keys:
                if key not in result:
                    if key in required:
                        problems.append(f"{key}: missing")
                    continue
                value, errors = field_check(key, result[key], context)
                if errors:
                    problems.extend(errors)
                else:
                    accepted[key] = value
        if all(key in accepted for key in required):
            try:
                plan = FounderPlaybook.model_validate(accepted, context=context).model_dump()
                return plain_playbook(plan, brief, context, str([competitor_foresight.get("real_cases"), competitor_foresight.get("named_competitors")]))
            except ValidationError as error:  # cross-field rule; ask again for everything it names
                problems.append(clean_text(str(error), 400))
                accepted.clear()
        feedback = "; ".join(problems)[:900]
        print(f"stage-4-playbook attempt {attempt + 1}/{PLAYBOOK_MAX_ATTEMPTS}: kept {len(accepted)} fields; problems: {feedback[:300]}")
    raise PlaybookUnavailable(
        "The founder playbook could not be generated reliably for this board. Please retry. "
        f"Last problems: {'; '.join(problems)[:300]}"
    )
