"""Pass 1 of the idea-first board: extract the pitch's atomic mechanics before any node exists.

The board (Stage 3) is built from these, so two ideas in the same domain get different
boards. If the model is unavailable or returns something unusable, the mechanics are
read straight from the five brief fields: still this idea's own facts, never a template.
"""
from __future__ import annotations

from pydantic import ValidationError

from core import llm_stage
from core.schemas import ExtractedMechanics, StructuredBusinessInput
from core.validators import clean_text, one_clause
from prompts.mechanics import mechanics_prompt


def mechanics_from_brief(brief: StructuredBusinessInput) -> ExtractedMechanics:
    """Deterministic mapping of the five brief fields onto the five mechanics."""
    return ExtractedMechanics(
        core_value_prop=one_clause(f"Solves: {brief.core_problem}", 200) if len(brief.concept) < 8 else one_clause(brief.concept, 200),
        target_buyer=one_clause(brief.target_user, 200) or "the stated buyer",
        acquisition_channel=one_clause(brief.acquisition_channel, 200) or "not stated",
        monetization_mechanism=one_clause(brief.expected_price_point, 200) or "not stated",
        primary_operational_bottleneck=one_clause(brief.core_problem, 200),
        source="brief",
    )


def extract_mechanics(brief: StructuredBusinessInput) -> ExtractedMechanics:
    fallback = mechanics_from_brief(brief)
    result = llm_stage.stage_model_json("stage-1c-mechanics", mechanics_prompt(brief=brief), num_predict=500, temperature=0.1) or {}
    if not isinstance(result, dict):
        return fallback
    written = {key: clean_text(result.get(key), 220) for key in fallback.as_prompt_dict()}
    if sum(1 for value in written.values() if value) < 3:  # model down or mostly empty: use the brief itself
        return fallback
    # Keep each field the model got right; fill a missing one from the brief.
    merged = {key: value or getattr(fallback, key) for key, value in written.items()}
    try:
        return ExtractedMechanics(**merged, source="model")
    except ValidationError as error:
        print(f"stage-1c-mechanics used the brief fields: {error.errors()[0].get('msg', '')}")
        return fallback
