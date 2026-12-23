"""How much real evidence is behind a board: a number computed from facts, never from a model's opinion.

It is confidence in the EVIDENCE, not the chance that the business succeeds.

Learned from data: only the business-type probability (engines/business_type.py).
Chosen by hand: every weight in MAX_POINTS, the Beta prior, the similarity range, the "half full" counts and
the low / medium / high limits. They are planning judgements, not measured facts.

Guard: ConfidenceInputs accepts only a closed set of numbers, never text or a ready-made score, and the board
schema recomputes the score from them, so a number written by a language model cannot get through.
"""
from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

MAX_POINTS = {"business_type": 20, "competitors": 25, "similar_companies": 20, "brief": 10, "interviews": 25}
PRIOR_FOUND, PRIOR_MISSED = 1, 3        # Beta(1, 3): with nothing checked, assume 1 in 4
SIMILAR_FROM, SIMILAR_RANGE = 0.35, 0.40  # similarity 0.35 counts as nothing, 0.75 as a full match
SIMILAR_HALF = 2                        # this many full matches give half the points
INTERVIEWS_HALF = 5                     # this many clear answers give half the points
UNSURE_COUNTS = 0.5                     # an "unsure" answer tells us half as much as a yes or a no
MEDIUM_FROM, HIGH_FROM = 40, 65
FOUNDER_CHOICE = 0.95                   # the founder told us the type; they can still misread a label

Count = Annotated[int, Field(ge=0, le=500)]


class ConfidenceInputs(BaseModel):
    """Everything the score may use. Strict: a text such as "90" is refused, not converted."""
    model_config = ConfigDict(strict=True, frozen=True, extra="forbid")

    type_probability: float | None = Field(default=None, ge=0, le=1)
    type_source: Literal["model", "founder", "unknown"] = "unknown"
    companies_looked_up: Count = 0
    companies_found: Count = 0
    similarities: list[Annotated[float, Field(ge=-1, le=1)]] = Field(default_factory=list, max_length=20)
    brief_completeness: int = Field(default=0, ge=0, le=100)
    interviews_clear: Count = 0
    interviews_unsure: Count = 0


class ConfidencePart(BaseModel):
    key: str
    label: str
    points: float
    out_of: int
    detail: str


def _plural(count: int, one: str, many: str) -> str:
    return f"{count} {one if count == 1 else many}"


def score(inputs: ConfidenceInputs) -> dict:
    """The score, its level, a plain summary and the five parts that add up to it."""
    found, looked_up = min(inputs.companies_found, inputs.companies_looked_up), inputs.companies_looked_up
    likely = inputs.type_probability or 0.0
    full_matches = sum(min(1.0, max(0.0, (value - SIMILAR_FROM) / SIMILAR_RANGE)) for value in inputs.similarities)
    heard = inputs.interviews_clear + UNSURE_COUNTS * inputs.interviews_unsure
    interviews = inputs.interviews_clear + inputs.interviews_unsure
    shares = {
        "business_type": likely,
        "competitors": (PRIOR_FOUND + found) / (PRIOR_FOUND + PRIOR_MISSED + looked_up),
        "similar_companies": full_matches / (full_matches + SIMILAR_HALF),
        "brief": inputs.brief_completeness / 100,
        "interviews": heard / (heard + INTERVIEWS_HALF),
    }
    details = {
        "business_type": {
            "model": f"We are {round(likely * 100)}% sure what type of business this is.",
            "founder": "You told us what type of business this is.",
            "unknown": "We could not measure how sure we are about the type of business.",
        }[inputs.type_source],
        "competitors": (f"We looked up {_plural(looked_up, 'company', 'companies')} from our own list and found {found} online."
                        if looked_up else "No company from our own list was checked online."),
        "similar_companies": (f"We found {_plural(len(inputs.similarities), 'similar real company', 'similar real companies')}. Closer matches count more."
                              if inputs.similarities else "We found no similar real company."),
        "brief": f"Your brief is {inputs.brief_completeness}% complete. A price, a place and clear details raise this.",
        "interviews": (f"You added {_plural(interviews, 'talk', 'talks')} with real buyers." if interviews
                       else "No talks with real buyers yet. This is the best way to raise the score."),
    }
    labels = {"business_type": "Type of business", "competitors": "Companies checked online", "similar_companies": "Similar real companies",
              "brief": "Detail in your brief", "interviews": "Talks with real buyers"}
    parts = [ConfidencePart(key=key, label=labels[key], points=round(most * shares[key], 1), out_of=most, detail=details[key])
             for key, most in MAX_POINTS.items()]
    total = round(sum(part.points for part in parts))
    level = "high" if total >= HIGH_FROM else "medium" if total >= MEDIUM_FROM else "low"
    advice = {
        "low": "There is little real evidence behind this board yet. Treat it as a list of things to check.",
        "medium": "There is some real evidence behind this board. Use it to plan what to ask buyers, not as fact.",
        "high": "There is good evidence behind this board. Keep checking it as you sell.",
    }[level]
    return {"confidence": total, "evidence_level": level,
            "evidence_note": advice,
            "confidence_parts": [part.model_dump() for part in parts]}
