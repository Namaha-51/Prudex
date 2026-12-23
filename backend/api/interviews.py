"""Real buyer talks: links each note to a risk on the board and returns the new confidence. Uses no model quota.

Nothing is stored here: the notes are part of the board and are saved with it (api/boards.py)."""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from api.security import verify_api_key
from core.brief import parse_structured_brief
from engines.confidence import ConfidenceInputs
from engines.interviews import BoardIssue, InterviewNote, PersonalDetails, read_interviews
from engines.market_scoring import brief_quality

router = APIRouter(tags=["interviews"], dependencies=[Depends(verify_api_key)])


class InterviewsIn(BaseModel):
    notes: list[InterviewNote] = Field(max_length=100)
    issues: list[BoardIssue] = Field(default_factory=list, max_length=60)
    confidence_inputs: ConfidenceInputs | None = None
    # Only for boards saved before confidence_inputs existed.
    prompt: str = Field(default="", max_length=20_000)
    similarities: list[float] = Field(default_factory=list, max_length=20)


def inputs_for_old_board(prompt: str, similarities: list[float]) -> ConfidenceInputs:
    """What an older board can still prove: its brief and its similar companies."""
    try:
        completeness = brief_quality(parse_structured_brief(prompt))["specificity"]
    except HTTPException:  # the saved brief is missing or not readable
        completeness = 0
    return ConfidenceInputs(brief_completeness=completeness, similarities=[min(1.0, max(-1.0, value)) for value in similarities])


@router.post("/api/interviews")
def interviews(body: InterviewsIn) -> dict:
    inputs = body.confidence_inputs or inputs_for_old_board(body.prompt, body.similarities)
    try:
        return read_interviews(body.notes, body.issues, inputs)
    except PersonalDetails as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
