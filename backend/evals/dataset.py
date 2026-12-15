"""The golden brief set (evals/eval_dataset.json)."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from core.config import DOMAIN_RULES

DATASET_PATH = Path(__file__).resolve().parent / "eval_dataset.json"
# Offline baseline on 2026-12-15 was 0.667 (20 of 30). The gate sits just under it, so a drop
# is a regression; raise it as the domain picker improves.
DOMAIN_ACCURACY_GATE = 0.65


class BriefFields(BaseModel):
    concept: str
    target_user: str
    core_problem: str
    expected_price_point: str
    acquisition_channel: str


class EvalBrief(BaseModel):
    id: str
    category: Literal["proven", "failed", "ambiguous"]
    brief: BriefFields
    # Every domain that counts as a right pick; empty means only a question is right.
    expected_domains: list[str]
    # Asking the founder a clarifying question also counts as right.
    ask_ok: bool = False
    # Real corpus companies a good retrieval should surface (soft recall metric).
    reference_ids: list[str] = Field(default_factory=list)
    # Phrases a good board should cover (soft coverage metric).
    expected_risks: list[str] = Field(default_factory=list)
    notes: str = ""

    @model_validator(mode="after")
    def check_labels(self) -> "EvalBrief":
        unknown = [domain for domain in self.expected_domains if domain not in DOMAIN_RULES]
        if unknown:
            raise ValueError(f"{self.id}: unknown domains {unknown}")
        if not self.expected_domains and not self.ask_ok:
            raise ValueError(f"{self.id}: no acceptable outcome")
        return self

    def domain_ok(self, outcome: str) -> bool:
        """outcome is a domain key or 'ASK'."""
        return outcome in self.expected_domains or (outcome == "ASK" and self.ask_ok)


def load_dataset(path: Path = DATASET_PATH, ids: list[str] | None = None) -> list[EvalBrief]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    briefs = [EvalBrief.model_validate(item) for item in raw["briefs"]]
    if len({brief.id for brief in briefs}) != len(briefs):
        raise ValueError("Duplicate brief ids in the eval dataset.")
    if ids:
        wanted = set(ids)
        briefs = [brief for brief in briefs if brief.id in wanted]
        missing = wanted - {brief.id for brief in briefs}
        if missing:
            raise ValueError(f"Unknown brief ids: {sorted(missing)}")
    return briefs
