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


AUDIENCE_TAIL = re.compile(
    r"\s+\b(?:for|targeting|aimed\s+at|built\s+for|designed\s+for)\b\s+.*$",
    re.IGNORECASE,
)


def sanitize_concept(value: object) -> str:
    """Turn conversational idea wording into a concise product noun phrase.

    This is deterministic rather than another LLM request, keeping the RAG
    pipeline fast and preventing the raw phrasing from entering any prompt.
    """
    original = clean_text(value, 500).strip(" .,:;!?\"'")
    candidate = CONVERSATIONAL_PREFIX.sub("", original)
    candidate = AUDIENCE_TAIL.sub("", candidate)
    candidate = re.sub(r"^(?:an?|the)\s+", "", candidate, flags=re.IGNORECASE)
    candidate = re.sub(r"^early[\s-]+stage\s+", "", candidate, flags=re.IGNORECASE)
    candidate = re.sub(r"\b(?:kind\s+of|sort\s+of|basically|really|just)\b", "", candidate, flags=re.IGNORECASE)
    candidate = re.sub(r"\b(?:tool|app|product|solution)\b", "platform", candidate, flags=re.IGNORECASE)
    candidate = re.sub(r"\bplatform\s+platform\b", "platform", candidate, flags=re.IGNORECASE)
    candidate = clean_text(candidate, 120).strip(" .,:;!?\"'")
    return candidate if len(re.findall(r"\S+", candidate)) >= 2 else original


def sanitize_descriptor(value: object, limit: int) -> str:
    """Remove conversational wrappers from non-concept brief fields."""
    original = clean_text(value, limit).strip(" .,:;!?\"'")
    text = original
    text = re.sub(r"^\s*(?:i\s+(?:want|wanna|need)\s+(?:to\s+)?(?:target|reach|solve)\s+|the\s+(?:target|problem|channel)\s+is\s+)", "", text, flags=re.IGNORECASE)
    return clean_text(text, limit).strip(" .,:;!?\"'") or original


def sanitize_input(brief: StructuredBusinessInput) -> StructuredBusinessInput:
    """Produce the professional brief used by RAG and all three LLM calls."""
    return StructuredBusinessInput(
        concept=sanitize_concept(brief.concept),
        target_user=sanitize_descriptor(brief.target_user, 180),
        core_problem=sanitize_descriptor(brief.core_problem, 320),
        expected_price_point=sanitize_descriptor(brief.expected_price_point, 100),
        acquisition_channel=sanitize_descriptor(brief.acquisition_channel, 180),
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
        f"Expected Price Point: {clean_text(brief.expected_price_point, 200)}",
        f"Acquisition Channel: {clean_text(brief.acquisition_channel, 500)}",
    ))
