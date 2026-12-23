"""Notes from talks with real buyers: link each one to the closest risk on the board and update the confidence.

No language model is involved. The link is the closest meaning (MiniLM vectors); the score is counting.
"""
from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from engines import domain_intent
from engines.confidence import ConfidenceInputs, score

MIN_LINK = 0.35  # chosen by hand: below this no risk is close enough, so none is shown
PHONE = re.compile(r"(?<!\d)(?:\+?91[\s-]?|0)?[6-9]\d{4}[\s-]?\d{5}(?!\d)")
EMAIL = re.compile(r"\S+@\S+\.\S+")


class PersonalDetails(ValueError):
    """The note carries a phone number or an email address."""


class InterviewNote(BaseModel):
    role: str = Field(min_length=2, max_length=80)
    said: str = Field(min_length=5, max_length=1500)
    answer: Literal["would_buy", "would_not", "unsure"]

    @field_validator("role", "said", mode="before")
    @classmethod
    def trim(cls, value: object) -> object:
        return " ".join(value.split()) if isinstance(value, str) else value


class BoardIssue(BaseModel):
    id: str = Field(max_length=120)
    text: str = Field(max_length=2000)


def read_interviews(notes: list[InterviewNote], issues: list[BoardIssue], inputs: ConfidenceInputs) -> dict:
    """The linked risk for each note (or None), and the confidence with these talks counted."""
    if any(PHONE.search(text) or EMAIL.search(text) for note in notes for text in (note.role, note.said)):
        raise PersonalDetails("Please remove phone numbers and email addresses. Write only the person's role.")
    links: list[str | None] = [None] * len(notes)
    if notes and issues:
        vectors = domain_intent.embed_fast([note.said for note in notes] + [issue.text for issue in issues])
        close = vectors[:len(notes)] @ vectors[len(notes):].T
        links = [issues[int(row.argmax())].id if row.max() >= MIN_LINK else None for row in close]
    # The same words entered twice are one talk.
    distinct = {(note.role.lower(), note.said.lower()): note.answer for note in notes}
    unsure = sum(1 for answer in distinct.values() if answer == "unsure")
    updated = inputs.model_copy(update={"interviews_clear": len(distinct) - unsure, "interviews_unsure": unsure})
    return {"links": links, "confidence_inputs": updated.model_dump(), **score(updated)}
