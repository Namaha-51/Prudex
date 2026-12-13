"""Build knowledge_base/companies.json from the public yc-oss dataset.

Run from pulsegraph-api:  python ingest/build_company_corpus.py
Source: https://github.com/yc-oss/api (scraped from the public YC directory).
Keeps dead (Inactive) and Acquired companies on purpose: they are the
real-world outcomes Prudex should reason from.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import requests

SOURCE_URL = "https://raw.githubusercontent.com/yc-oss/api/main/companies/all.json"
OUT_PATH = Path(__file__).resolve().parent.parent / "knowledge_base" / "companies.json"
DESCRIPTION_LIMIT = 900


def _clean(value: object, limit: int = 300) -> str:
    text = " ".join(str(value or "").split())
    return text[:limit]


def _record(raw: dict) -> dict | None:
    name = _clean(raw.get("name"), 120)
    one_liner = _clean(raw.get("one_liner"), 240)
    description = _clean(raw.get("long_description"), DESCRIPTION_LIMIT)
    if not name or not (one_liner or description):
        return None
    return {
        "id": f"yc_{raw.get('id') or raw.get('slug')}",
        "name": name,
        "one_liner": one_liner,
        "description": description,
        "status": _clean(raw.get("status"), 20) or "Unknown",
        "batch": _clean(raw.get("batch"), 20),
        "launched_year": _year(raw.get("launched_at")),
        "industry": _clean(raw.get("industry"), 80),
        "subindustry": _clean(raw.get("subindustry"), 160),
        "tags": [_clean(t, 60) for t in (raw.get("tags") or [])][:12],
        "regions": [_clean(r, 60) for r in (raw.get("regions") or [])][:6],
        "locations": _clean(raw.get("all_locations"), 160),
        "team_size": raw.get("team_size") if isinstance(raw.get("team_size"), int) else None,
        "stage": _clean(raw.get("stage"), 40),
        "website": _clean(raw.get("website"), 200),
        "source_url": _clean(raw.get("url"), 200),
        "source": "YC company directory via yc-oss/api",
    }


def _year(value: object) -> int | None:
    # launched_at is a unix timestamp in the dataset.
    try:
        from datetime import datetime, timezone
        return datetime.fromtimestamp(int(value), tz=timezone.utc).year
    except (TypeError, ValueError, OSError):
        return None


def main() -> int:
    response = requests.get(SOURCE_URL, timeout=60)
    response.raise_for_status()
    records = [r for r in (_record(raw) for raw in response.json()) if r]
    seen: set[str] = set()
    unique = [r for r in records if not (r["id"] in seen or seen.add(r["id"]))]
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(unique, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    statuses: dict[str, int] = {}
    for r in unique:
        statuses[r["status"]] = statuses.get(r["status"], 0) + 1
    print(f"wrote {len(unique)} companies to {OUT_PATH} {statuses}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
