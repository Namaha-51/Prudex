"""Parsing, sanitising and serialising the five-field business brief."""
import json
import re

from fastapi import HTTPException
from pydantic import ValidationError

from core.schemas import StructuredBusinessInput
from core.validators import clean_text


CONVERSATIONAL_PREFIX = re.compile(
    r"^\s*(?:i\s+(?:want|wanna|would\s+like|am\s+trying|plan)\s+(?:to\s+)?"
    r"(?:make|build|create|launch|start|develop)|(?:can|could)\s+you\s+"
    r"(?:make|build|create)|we\s+(?:want|need)\s+to\s+(?:make|build|create))\s+",
    re.IGNORECASE,
)


MAX_FIELD_CHARS = 500


def sanitize_concept(value: object) -> str:
    """The founder's idea in their own words, without a conversational opener such as "I want to build a".

    Nothing else is changed: every later step reads this, so a cut or a swapped word here is lost for good."""
    original = clean_text(value, MAX_FIELD_CHARS).strip(" .,:;!?\"'")
    candidate = CONVERSATIONAL_PREFIX.sub("", original)
    if candidate != original:
        candidate = re.sub(r"^(?:an?|the)\s+", "", candidate, flags=re.IGNORECASE)
        candidate = candidate[:1].upper() + candidate[1:]
    return candidate if len(candidate.split()) >= 2 else original


def sanitize_descriptor(value: object, limit: int = MAX_FIELD_CHARS) -> str:
    """Remove conversational wrappers from non-concept brief fields."""
    original = clean_text(value, limit).strip(" .,:;!?\"'")
    text = original
    text = re.sub(r"^\s*(?:i\s+(?:want|wanna|need)\s+(?:to\s+)?(?:target|reach|solve)\s+|the\s+(?:target|problem|channel)\s+is\s+)", "", text, flags=re.IGNORECASE)
    return clean_text(text, limit).strip(" .,:;!?\"'") or original


def sanitize_input(brief: StructuredBusinessInput) -> StructuredBusinessInput:
    """Produce the professional brief used by RAG and all three LLM calls."""
    return StructuredBusinessInput(
        concept=sanitize_concept(brief.concept),
        target_user=sanitize_descriptor(brief.target_user),
        core_problem=sanitize_descriptor(brief.core_problem),
        expected_price_point=sanitize_descriptor(brief.expected_price_point),
        acquisition_channel=sanitize_descriptor(brief.acquisition_channel),
    )


def parse_structured_brief(prompt: str) -> StructuredBusinessInput:
    """Decode the JSON brief emitted by the structured frontend gateway."""
    try:
        raw = json.loads(prompt)
    except json.JSONDecodeError as error:
        raise HTTPException(
            status_code=422,
            detail="Generate a map from the five-field structured questionnaire before calling this endpoint.",
        ) from error

    values = raw.get("business_simulation") if isinstance(raw, dict) else None
    if not isinstance(values, dict):
        raise HTTPException(status_code=422, detail="The structured business_simulation object is required.")

    try:
        brief = StructuredBusinessInput.model_validate(values)
    except ValidationError as error:
        raise HTTPException(status_code=422, detail="All five structured business inputs are required.") from error

    if any(not clean_text(value, 600) for value in brief.model_dump().values()):
        raise HTTPException(status_code=422, detail="All five structured business inputs must be non-empty.")
    return brief


def serialise_business_brief(brief: StructuredBusinessInput) -> str:
    """Keep the exact five inputs consistently available to each small call."""
    return "\n".join((
        f"Concept: {clean_text(brief.concept, 500)}",
        f"Target User: {clean_text(brief.target_user, 500)}",
        f"Core Problem: {clean_text(brief.core_problem, 500)}",
        f"Expected Price Point: {clean_text(brief.expected_price_point, 500)}",
        f"Acquisition Channel: {clean_text(brief.acquisition_channel, 500)}",
    ))
