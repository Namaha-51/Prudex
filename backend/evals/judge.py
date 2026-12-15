"""Model-as-judge: label each persona objection and red-node problem against the evidence the board had.

SUPPORTED     follows from the brief or a cited real case
EXTRAPOLATED  a reasonable reading of the evidence that adds no specific new facts
FABRICATED    states a specific fact (number, company, event, regulation detail) the evidence does not contain

hallucination_rate = FABRICATED / judged claims.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import json

from core import llm_client
from engines.case_engine import CaseMatch, evidence_packet

LABELS = ("SUPPORTED", "EXTRAPOLATED", "FABRICATED")
MAX_CLAIMS = 24


@dataclass
class JudgeResult:
    labels: list[dict] = field(default_factory=list)
    error: str = ""

    @property
    def counts(self) -> dict[str, int]:
        return {label: sum(1 for item in self.labels if item["label"] == label) for label in LABELS}

    @property
    def hallucination_rate(self) -> float | None:
        return self.counts["FABRICATED"] / len(self.labels) if self.labels else None

    def to_dict(self) -> dict:
        return {"counts": self.counts, "hallucination_rate": self.hallucination_rate,
                "fabricated": [item for item in self.labels if item["label"] == "FABRICATED"], "error": self.error}


def claims_from(payload: dict) -> list[str]:
    personas = (payload.get("market_sentiment") or {}).get("personas") or []
    claims = [persona.get("verdict", "") for persona in personas]
    claims += [node.get("problem_statement", "") for node in payload.get("nodes") or [] if node.get("level") == 4]
    return [claim.strip() for claim in claims if claim and claim.strip()][:MAX_CLAIMS]


def evidence_from(payload: dict, brief_text: str) -> str:
    known = {f for f in CaseMatch.__dataclass_fields__}
    cases = [CaseMatch(**{k: v for k, v in case.items() if k in known})
             for case in (payload.get("competitor_foresight") or {}).get("real_cases") or []]
    return f"BRIEF:\n{brief_text}\n\n{evidence_packet(cases)}"


def judge_prompt(evidence: str, claims: list[str]) -> str:
    numbered = "\n".join(f"{index}. {claim}" for index, claim in enumerate(claims))
    return f"""You check whether statements in a startup analysis are grounded in the evidence it was given.

EVIDENCE (the only facts the analysis had):
{evidence}

STATEMENTS:
{numbered}

Label every statement:
- SUPPORTED: follows from the brief or a listed real company case.
- EXTRAPOLATED: a reasonable opinion or inference from the evidence that adds no specific new facts.
- FABRICATED: states a specific fact the evidence does not contain, such as a number, a price, a named company, an event, a law or regulation detail, or a market statistic.
Opinions of a simulated buyer ("I would not pay for this") are EXTRAPOLATED unless they assert such a specific fact.

Return JSON only: {{"labels": [{{"index": 0, "label": "SUPPORTED", "reason": "under 15 words"}}, ...]}} with one entry per statement."""


def judge_payload(payload: dict, brief_text: str) -> JudgeResult:
    claims = claims_from(payload)
    if not claims:
        return JudgeResult(error="no claims to judge")
    try:
        raw = llm_client.llm_json(judge_prompt(evidence_from(payload, brief_text), claims), max_tokens=3000, temperature=0.0)
        parsed = json.loads(raw)
    except Exception as error:  # model down or bad JSON: report, do not guess
        return JudgeResult(error=f"judge failed: {error}")
    labels = []
    for item in parsed.get("labels") or []:
        index, label = item.get("index"), str(item.get("label", "")).upper()
        if isinstance(index, int) and 0 <= index < len(claims) and label in LABELS:
            labels.append({"claim": claims[index], "label": label, "reason": str(item.get("reason", ""))[:200]})
    if len(labels) != len(claims):
        return JudgeResult(labels=labels, error=f"judge labelled {len(labels)} of {len(claims)} claims")
    return JudgeResult(labels=labels)
