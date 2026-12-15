"""Run golden briefs through the same path as /api/generate-graph and score each one.

Offline (no model calls): domain outcome and retrieval recall.
With a model: the full board, deterministic citation checks, risk coverage,
and optionally the model-as-judge hallucination rate.
"""
from __future__ import annotations

import asyncio
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
import time
from typing import Iterator

from evals.citations import check_citations, retrieval_recall, risk_coverage
from evals.corpus import corpus_index
from evals.dataset import EvalBrief


@dataclass
class BriefResult:
    id: str
    category: str
    domain: str = ""
    domain_ok: bool = False
    recall: float | None = None
    retrieved_ids: list[str] = field(default_factory=list)
    board_built: bool = False
    citations: dict | None = None
    risk_coverage: float | None = None
    judge: dict | None = None
    error: str = ""
    seconds: float = 0.0

    @property
    def phantom_count(self) -> int:
        return len((self.citations or {}).get("phantoms") or [])

    def to_dict(self) -> dict:
        return asdict(self)


@contextmanager
def model_stubbed() -> Iterator[None]:
    """Skip every stage model call (they all go through core.llm_stage.stage_model_json)."""
    from core import llm_stage
    original = llm_stage.stage_model_json
    llm_stage.stage_model_json = lambda *_args, **_kwargs: None
    try:
        yield
    finally:
        llm_stage.stage_model_json = original


def domain_outcome(item: EvalBrief) -> str:
    """'ASK' or the picked domain, through the same gate the API uses."""
    from core.schemas import ClarificationNeeded, StructuredBusinessInput
    from engines.market_scoring import unclear_idea
    from stages.domain import classify_domain_physics, domain_gate

    raw = StructuredBusinessInput(**item.brief.model_dump())
    if unclear_idea(raw) is not None:
        return "ASK"
    intent, question = domain_gate(raw, None)
    if question is not None:
        return "ASK"
    try:
        return classify_domain_physics(raw, intent=intent, intent_fields=item.brief.model_dump()).domain
    except ClarificationNeeded:
        return "ASK"


def retrieved_case_ids(item: EvalBrief) -> list[str]:
    from core.schemas import StructuredBusinessInput
    from stages.evidence import lookalike_cases
    return [case.id for case in lookalike_cases(StructuredBusinessInput(**item.brief.model_dump()))]


def build_board(item: EvalBrief, domain: str) -> dict | None:
    """The full board; when the gate would ask, answer with the first acceptable domain like a founder would."""
    from core.brief import sanitize_input
    from core.schemas import ClarificationNeeded, StructuredBusinessInput
    from pipeline import compile_war_room_payload
    from stages.domain import domain_gate

    if not item.expected_domains:
        return None  # only a question is right; there is no board to check
    raw = StructuredBusinessInput(**item.brief.model_dump())
    choice = None if domain in item.expected_domains else item.expected_domains[0]
    intent, question = domain_gate(raw, choice)
    if question is not None:
        choice, intent = item.expected_domains[0], None
    try:
        payload = compile_war_room_payload(sanitize_input(raw), raw, domain_choice=choice, intent=intent)
    except ClarificationNeeded:
        payload = compile_war_room_payload(sanitize_input(raw), raw, domain_choice=item.expected_domains[0], intent=None)
    return payload.model_dump()


def evaluate_brief(item: EvalBrief, *, with_board: bool, with_judge: bool) -> BriefResult:
    from core.brief import serialise_business_brief
    from core.schemas import StructuredBusinessInput

    started = time.time()
    result = BriefResult(id=item.id, category=item.category)
    try:
        result.domain = domain_outcome(item)
        result.domain_ok = item.domain_ok(result.domain)
        result.retrieved_ids = retrieved_case_ids(item)
        result.recall = retrieval_recall(result.retrieved_ids, item.reference_ids)
        if with_board:
            payload = build_board(item, result.domain)
            if payload is not None:
                result.board_built = True
                result.citations = check_citations(payload, corpus_index()).to_dict()
                result.risk_coverage = risk_coverage(payload, item.expected_risks)
                if with_judge:
                    from evals.judge import judge_payload
                    brief_text = serialise_business_brief(StructuredBusinessInput(**item.brief.model_dump()))
                    result.judge = judge_payload(payload, brief_text).to_dict()
    except Exception as error:  # one failing brief must not stop the suite
        result.error = f"{type(error).__name__}: {error}"
    result.seconds = round(time.time() - started, 1)
    return result


async def evaluate_all(items: list[EvalBrief], *, with_board: bool, with_judge: bool, concurrency: int) -> list[BriefResult]:
    """Briefs run in worker threads, at most `concurrency` at once (the model API rate-limits)."""
    semaphore = asyncio.Semaphore(max(1, concurrency))

    async def one(item: EvalBrief) -> BriefResult:
        async with semaphore:
            result = await asyncio.to_thread(evaluate_brief, item, with_board=with_board, with_judge=with_judge)
            print(f"  {result.id:<24} domain {result.domain:<20} {'ok ' if result.domain_ok else 'BAD'} "
                  f"recall {'-' if result.recall is None else f'{result.recall:.2f}'} "
                  f"phantoms {result.phantom_count if result.citations else '-'} {result.seconds}s {result.error}", flush=True)
            return result

    return list(await asyncio.gather(*(one(item) for item in items)))


def summarise(results: list[BriefResult]) -> dict:
    def mean(values: list[float]) -> float | None:
        return round(sum(values) / len(values), 3) if values else None

    judged = [r.judge for r in results if r.judge and r.judge.get("hallucination_rate") is not None]
    summary = {
        "briefs": len(results),
        "errors": sum(1 for r in results if r.error),
        "domain_accuracy": mean([1.0 if r.domain_ok else 0.0 for r in results]),
        "domain_accuracy_by_category": {
            category: mean([1.0 if r.domain_ok else 0.0 for r in results if r.category == category])
            for category in ("proven", "failed", "ambiguous")
        },
        "retrieval_recall": mean([r.recall for r in results if r.recall is not None]),
        "boards_built": sum(1 for r in results if r.board_built),
        "phantom_citations": sum(r.phantom_count for r in results),
        "unretrieved_citations": sum(len((r.citations or {}).get("unretrieved") or []) for r in results),
        "risk_coverage": mean([r.risk_coverage for r in results if r.risk_coverage is not None]),
        "hallucination_rate": mean([j["hallucination_rate"] for j in judged]),
    }
    return summary
