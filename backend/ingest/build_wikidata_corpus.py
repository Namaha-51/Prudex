"""Build knowledge_base/companies_wikidata.json: established, listed, traditional
and defunct businesses from Wikidata, so lookalikes are not startup-only.

Run from backend/:  python ingest/build_wikidata_corpus.py [slice ...]
(no arguments rebuilds everything; named slices are merged into the existing file)
Source: Wikidata Query Service (CC0). Four slices:
  1. india: Indian businesses (any company/business/enterprise with country = India)
  2. listed: listed companies worldwide (have a stock exchange), i.e. MNCs and large caps
  3. defunct: defunct businesses worldwide that state an industry (outcome = shut down)
  4. india_industry: anything based in India with a stated industry (catches subclasses)
The written corpus is capped per group (GROUP_CAP, ~25k records, < 15 MB) so it
stays laptop-friendly; it is generated, not committed (see backend/.gitignore).
Each slice is paged; a failed page is retried, then skipped, so a partial
corpus is still written. The optimizer hint makes Blazegraph page the item
list before the label/OPTIONAL lookups; without it every page hits the 60s limit.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import requests

ENDPOINT = "https://query.wikidata.org/sparql"
OUT_PATH = Path(__file__).resolve().parent.parent / "knowledge_base" / "companies_wikidata.json"
HEADERS = {"Accept": "application/sparql-results+json", "User-Agent": "PrudexCorpusBuilder/1.0 (research use)"}
# Rows per page, per slice, sized to stay under the endpoint's 60s query limit
# ("listed" is the heaviest: ~48s for 2000 rows). Totals match 4000 x (12, 10, 8).
PAGE = {"india": 2000, "listed": 1500, "defunct": 2000, "india_industry": 2000}
MAX_PAGES = {"india": 24, "listed": 27, "defunct": 16, "india_industry": 15}

# Business-like classes: business, company, enterprise, public company, business enterprise.
CLASSES = "wd:Q4830453 wd:Q783794 wd:Q6881511 wd:Q891723 wd:Q167037"

SELECTION = {
    "india": "VALUES ?cls { %s } ?item wdt:P31 ?cls ; wdt:P17 wd:Q668 ." % CLASSES,
    "listed": "?item wdt:P414 ?exchange ; wdt:P452 ?anyIndustry .",
    "defunct": "VALUES ?cls { %s } ?item wdt:P31 ?cls ; wdt:P576 ?anyEnd ; wdt:P452 ?anyIndustry ." % CLASSES,
    # Most Indian firms are typed as a subclass (bank, manufacturer, dairy cooperative...),
    # so the class list above misses them; "based in India and has an industry" catches them.
    "india_industry": "?item wdt:P17 wd:Q668 ; wdt:P452 ?anyIndustry .",
}

QUERY = """
SELECT ?item ?label ?desc
       (SAMPLE(?industryLabel) AS ?industry) (SAMPLE(?countryLabel) AS ?country)
       (MIN(YEAR(?inception)) AS ?founded) (MIN(YEAR(?dissolved)) AS ?ended)
       (SAMPLE(?exchangeLabel) AS ?listedOn) (MAX(?employees) AS ?staff) (SAMPLE(?site) AS ?website)
WHERE {
  hint:Query hint:optimizer "None" .
  { SELECT DISTINCT ?item WHERE { %(selection)s } LIMIT %(limit)d OFFSET %(offset)d }
  ?item rdfs:label ?label . FILTER(LANG(?label) = "en")
  OPTIONAL { ?item schema:description ?desc . FILTER(LANG(?desc) = "en") }
  OPTIONAL { ?item wdt:P452 ?ind . ?ind rdfs:label ?industryLabel . FILTER(LANG(?industryLabel) = "en") }
  OPTIONAL { ?item wdt:P17 ?c . ?c rdfs:label ?countryLabel . FILTER(LANG(?countryLabel) = "en") }
  OPTIONAL { ?item wdt:P571 ?inception }
  OPTIONAL { ?item wdt:P576 ?dissolved }
  OPTIONAL { ?item wdt:P414 ?ex . ?ex rdfs:label ?exchangeLabel . FILTER(LANG(?exchangeLabel) = "en") }
  OPTIONAL { ?item wdt:P1128 ?employees }
  OPTIONAL { ?item wdt:P856 ?site }
}
GROUP BY ?item ?label ?desc
"""


# Keep the corpus small enough to ship and index on a laptop (~25k records, < 15 MB).
# Groups: Indian businesses (any status), listed elsewhere, defunct elsewhere.
GROUP_CAP = {"india": 12000, "listed": 8000, "defunct": 5000}


def _group(record: dict) -> str:
    if "India" in record.get("regions", []):
        return "india"
    return "defunct" if record["status"] == "Inactive" else "listed"


def _cap(records: dict[str, dict]) -> list[dict]:
    """Keep the best-described records per group: description + industry first, then either."""
    groups: dict[str, list[dict]] = {name: [] for name in GROUP_CAP}
    for record in records.values():
        groups[_group(record)].append(record)
    kept: list[dict] = []
    for name, members in groups.items():
        def quality(record: dict) -> tuple:
            described = record["one_liner"] != f"{record['industry']} company"
            return (-(described and bool(record["industry"])), -(described or bool(record["industry"])), record["id"])
        members.sort(key=quality)
        kept.extend(members[: GROUP_CAP[name]])
        print(f"{name}: {len(members)} fetched, {min(len(members), GROUP_CAP[name])} kept")
    return kept


def _value(row: dict, key: str) -> str:
    return " ".join(str(row.get(key, {}).get("value", "")).split())


def _int(value: str) -> int | None:
    try:
        return int(float(value))
    except ValueError:
        return None


def _record(row: dict) -> dict | None:
    qid = _value(row, "item").rsplit("/", 1)[-1]
    name = _value(row, "label")[:120]
    if not qid.startswith("Q") or not name or name == qid:
        return None
    industry = _value(row, "industry")[:80]
    country = _value(row, "country")[:60]
    founded, ended = _int(_value(row, "founded")), _int(_value(row, "ended"))
    listed_on = _value(row, "listedOn")[:60]
    desc = _value(row, "desc")[:240]
    if not (desc or industry):
        return None  # nothing to match on
    status = "Inactive" if ended else "Public" if listed_on else "Active"
    facts = [
        f"{industry} business" if industry else "",
        f"based in {country}" if country else "",
        f"founded {founded}" if founded else "",
        f"shut down {ended}" if ended else "",
        f"listed on {listed_on}" if listed_on else "",
    ]
    return {
        "id": f"wd_{qid}",
        "name": name,
        "one_liner": desc or f"{industry} company",
        "description": ", ".join(f for f in facts if f) + ".",
        "status": status,
        "batch": "",
        "launched_year": founded,
        "ended_year": ended,
        "industry": industry,
        "subindustry": "",
        "tags": [t for t in (industry, "listed" if listed_on else "", "established") if t],
        "regions": [country] if country else [],
        "locations": country,
        "team_size": _int(_value(row, "staff")),
        "stage": "",
        "website": _value(row, "website")[:200],
        "source_url": f"https://www.wikidata.org/wiki/{qid}",
        "source": "Wikidata",
        "source_kind": "established",
    }


def _fetch(selection: str, offset: int, limit: int) -> list[dict]:
    query = QUERY % {"selection": selection, "limit": limit, "offset": offset}
    for attempt in range(3):
        try:
            response = requests.get(ENDPOINT, params={"query": query}, headers=HEADERS, timeout=120)
            if response.status_code == 429:
                time.sleep(30 * (attempt + 1))
                continue
            response.raise_for_status()
            return response.json()["results"]["bindings"]
        except (requests.RequestException, ValueError, KeyError) as error:
            print(f"  page at offset {offset} failed ({error}); retry {attempt + 1}/3")
            time.sleep(10 * (attempt + 1))
    return []


def main(slices: list[str]) -> int:
    """No arguments: rebuild every slice. With slice names: fetch only those and
    merge them into the existing corpus (useful when one slice failed part-way)."""
    unknown = [name for name in slices if name not in SELECTION]
    if unknown:
        print(f"Unknown slice(s) {unknown}; choose from {list(SELECTION)}")
        return 2
    records: dict[str, dict] = {}
    if slices and OUT_PATH.exists():
        records = {r["id"]: r for r in json.loads(OUT_PATH.read_text(encoding="utf-8"))}
        print(f"merging into existing corpus of {len(records)} companies")
    for slice_name in slices or list(SELECTION):
        selection = SELECTION[slice_name]
        for page in range(MAX_PAGES[slice_name]):
            rows = _fetch(selection, page * PAGE[slice_name], PAGE[slice_name])
            added = 0
            for row in rows:
                record = _record(row)
                if record and record["id"] not in records:
                    records[record["id"]] = record
                    added += 1
            print(f"{slice_name} page {page + 1}: {len(rows)} rows, {added} new, total {len(records)}")
            if len(rows) < PAGE[slice_name] // 2:
                break
            time.sleep(2)  # be polite to the public endpoint
    if not records:
        print("No records fetched; leaving any existing corpus untouched.")
        return 1
    kept = _cap(records)
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(kept, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    statuses: dict[str, int] = {}
    for record in kept:
        statuses[record["status"]] = statuses.get(record["status"], 0) + 1
    india = sum("India" in r.get("regions", []) for r in kept)
    print(f"wrote {len(kept)} companies ({india} in India) to {OUT_PATH} "
          f"[{OUT_PATH.stat().st_size / 1e6:.1f} MB] {statuses}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
