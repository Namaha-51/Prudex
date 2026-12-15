"""Deterministic grounding checks on a board payload. No model calls.

A *phantom* is a company id the board shows that is not in the corpus, or a
case whose name, link or source does not match its corpus record. An
*unretrieved* citation is a real corpus id cited in text that was not among
the cases retrieved for this brief, so the model named it from memory.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import re
from typing import Any, Iterator

from engines.case_engine import source_type_for

CASE_ID = re.compile(r"\b(yc_\d+|wd_Q\d+)\b")


@dataclass
class CitationReport:
    cited_ids: set[str] = field(default_factory=set)
    phantoms: list[str] = field(default_factory=list)
    unretrieved: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.phantoms

    def to_dict(self) -> dict:
        return {"cited": len(self.cited_ids), "phantoms": self.phantoms, "unretrieved": sorted(self.unretrieved)}


def _strings(value: Any, path: str = "") -> Iterator[tuple[str, str]]:
    if isinstance(value, str):
        yield path, value
    elif isinstance(value, dict):
        for key, item in value.items():
            yield from _strings(item, f"{path}.{key}" if path else str(key))
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from _strings(item, f"{path}[{index}]")


def _same_url(a: str, b: str) -> bool:
    return a.rstrip("/").lower() == b.rstrip("/").lower()


def check_citations(payload: dict, corpus: dict[str, dict]) -> CitationReport:
    report = CitationReport()
    foresight = payload.get("competitor_foresight") or {}
    retrieved = {case.get("id") for case in foresight.get("real_cases") or []}

    # 1. Every id-shaped string anywhere in the board must be a corpus record.
    for path, text in _strings(payload):
        for case_id in CASE_ID.findall(text):
            report.cited_ids.add(case_id)
            if case_id not in corpus:
                report.phantoms.append(f"{path}: {case_id} is not in the corpus")
            elif case_id not in retrieved and not path.startswith("competitor_foresight.real_cases"):
                if case_id not in report.unretrieved:
                    report.unretrieved.append(case_id)

    # 2. Retrieved cases must match their corpus record.
    for index, case in enumerate(foresight.get("real_cases") or []):
        record = corpus.get(case.get("id", ""))
        where = f"competitor_foresight.real_cases[{index}]"
        if record is None:
            continue  # already reported above
        if case.get("name") != record["name"]:
            report.phantoms.append(f"{where}: name {case.get('name')!r} != corpus {record['name']!r}")
        if case.get("source_url") and not _same_url(case["source_url"], record.get("source_url", "")):
            report.phantoms.append(f"{where}: source_url does not match the corpus")

    # 3. Market precedents must point at a retrieved case, with its real link and source.
    for index, note in enumerate((payload.get("market_sentiment") or {}).get("market_precedents") or []):
        where = f"market_sentiment.market_precedents[{index}]"
        record = corpus.get(note.get("case_id", ""))
        if record is None:
            report.phantoms.append(f"{where}: case_id {note.get('case_id')!r} is not in the corpus")
            continue
        if note.get("case_id") not in retrieved:
            report.phantoms.append(f"{where}: {note['case_id']} was not among the retrieved cases")
        if note.get("source_type") != source_type_for(note["case_id"]):
            report.phantoms.append(f"{where}: source_type {note.get('source_type')!r} is wrong")
        url = note.get("source_url") or ""
        if url and not (_same_url(url, record.get("source_url", "")) or _same_url(url, record.get("website", ""))):
            report.phantoms.append(f"{where}: source_url does not match the corpus")
    return report


def retrieval_recall(retrieved_ids: list[str], reference_ids: list[str]) -> float | None:
    """Share of the labelled reference companies that retrieval surfaced; None when none are labelled."""
    if not reference_ids:
        return None
    return sum(1 for case_id in reference_ids if case_id in retrieved_ids) / len(reference_ids)


def risk_coverage(payload: dict, expected_risks: list[str]) -> float | None:
    """Share of expected risk phrases whose words all appear somewhere in the board's node text."""
    if not expected_risks:
        return None
    text = " ".join(
        f"{node.get('node_title', '')} {node.get('problem_statement', '')} {node.get('detailed_analysis', '')}"
        for node in payload.get("nodes") or []
    ).lower()
    words = set(re.findall(r"[a-z0-9]+", text))

    def covered(phrase: str) -> bool:
        terms = [term for term in re.findall(r"[a-z0-9]+", phrase.lower()) if len(term) > 3]
        return bool(terms) and all(any(word.startswith(term[:5]) for word in words) for term in terms)

    return sum(1 for phrase in expected_risks if covered(phrase)) / len(expected_risks)
