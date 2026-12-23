"""Real-company lookalike cases and citation checks shared by several stages."""
from dataclasses import fields
import re

from core.brief import serialise_business_brief
from core.offer import offer_text
from core.schemas import StructuredBusinessInput
from core.validators import clean_text
from engines.case_engine import CaseMatch, evidence_packet, find_same_product, source_type_for


def strip_unknown_case_ids(text: str, valid_ids: set[str]) -> tuple[str, list[str]]:
    """Drop [yc_N] / [wd_QN] citations the model invented; return the text and the real ids cited."""
    cited: list[str] = []
    def keep(match: re.Match) -> str:
        # The model often shortens [yc_1266] to [1266] or [wd_Q123] to [Q123]; restore the canonical form.
        case_id = f"wd_Q{match.group(1)}" if match.group(1) else f"yc_{match.group(2)}"
        if case_id in valid_ids:
            if case_id not in cited:
                cited.append(case_id)
            return f"[{case_id}]"
        return ""
    cleaned = re.sub(r"\[(?:(?:wd[_ ]?)?Q(\d+)|(?:yc[_ ]?)?(\d+))\]", keep, text, flags=re.IGNORECASE)
    return re.sub(r"\s+([,.;:])", r"\1", " ".join(cleaned.split())), cited


def market_precedents(competitor_foresight: dict, limit: int = 6) -> list[dict]:
    """Market notes from lookalike companies, closest first, each with its outcome, source and link.

    Only real corpus records go in. When there are fewer close lookalikes than
    `limit`, the list is shorter (possibly empty); nothing is padded.
    """
    cases = sorted(competitor_foresight.get("real_cases") or [], key=lambda case: -float(case.get("similarity") or 0))
    notes = []
    for case in cases[:limit]:
        try:
            source_type = source_type_for(case["id"])
        except ValueError:
            continue  # not a corpus record: never show it as a precedent
        year = f" ({case['launched_year']})" if case.get("launched_year") else ""
        notes.append({
            "case_id": case["id"],
            "title": f"{case['name']}{year}: {case['outcome']}",
            "insight": clean_text(f"{case.get('one_liner') or ''}. {case.get('description') or ''}", 400),
            "source": f"{case.get('source') or source_type} [{case['id']}]",
            "source_type": source_type,
            "source_url": case.get("source_url") or case.get("website") or "",
        })
    return notes


def real_case_block(competitor_foresight: dict) -> str:
    known = {field.name for field in fields(CaseMatch)}
    cases = [CaseMatch(**{key: value for key, value in case.items() if key in known})
             for case in competitor_foresight.get("real_cases") or []]
    return evidence_packet(cases)


def lookalike_cases(brief: StructuredBusinessInput) -> list[CaseMatch]:
    try:
        return find_same_product(offer_text(brief.concept, brief.target_user), brief.concept, serialise_business_brief(brief))
    except Exception as error:  # corpus missing or vector store unavailable
        print(f"case retrieval unavailable: {error}")
        return []
