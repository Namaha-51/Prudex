"""Real-company lookalike cases and citation checks shared by several stages."""
import re

from core.brief import serialise_business_brief
from core.schemas import StructuredBusinessInput
from core.validators import clean_text
from engines.case_engine import CaseMatch, evidence_packet, find_lookalikes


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


def real_case_precedents(competitor_foresight: dict, limit: int = 6) -> list[dict]:
    """Market notes from lookalike companies, closest first, each with its outcome and link."""
    cases = sorted(competitor_foresight.get("real_cases") or [], key=lambda case: -float(case.get("similarity") or 0))
    notes = []
    for case in cases[:limit]:
        year = f" ({case['launched_year']})" if case.get("launched_year") else ""
        notes.append({
            "thread": f"{case['name']}{year}: {case['outcome']}",
            "insight": clean_text(f"{case.get('one_liner') or ''}. {case.get('description') or ''}", 400),
            "source": f"{case.get('source') or 'YC directory'} [{case['id']}] {case.get('source_url') or ''}".strip(),
        })
    padding = (
        ("No close real-company precedent", "The company corpus (YC startups and Wikidata businesses) has no close analog for this idea. Treat demand as untested until real buyers confirm it."),
        ("Check uncovered players", "Search for local and unlisted companies doing this before assuming the space is empty."),
        ("Price is unvalidated", "No precedent anchors the stated price. Test willingness to pay with real buyers before building."),
    )
    for thread, insight in padding[: max(0, 3 - len(notes))]:
        notes.append({"thread": thread, "insight": insight, "source": "Prudex inference"})
    return notes


def real_case_block(competitor_foresight: dict) -> str:
    cases = [CaseMatch(**case) for case in competitor_foresight.get("real_cases") or []]
    return evidence_packet(cases)


def lookalike_cases(brief: StructuredBusinessInput) -> list[CaseMatch]:
    try:
        return find_lookalikes(serialise_business_brief(brief), k=8, min_dead=2)
    except Exception as error:  # corpus missing or vector store unavailable
        print(f"case retrieval unavailable: {error}")
        return []
