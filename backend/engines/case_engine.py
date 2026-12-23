"""Real-company lookalike retrieval for Prudex.

Given a business brief, return the closest real companies from
knowledge_base/companies.json (built by ingest/build_company_corpus.py), with
their outcome (Active / Acquired / Inactive / Public) and a source URL. The
pipeline uses these as cited evidence instead of fixed per-domain lists.

Ranking = Chroma vector similarity (same ONNX MiniLM model as rag_engine)
plus a small lexical overlap score, an India boost when the brief mentions
India, and a quota so dead companies are always represented.
"""

from __future__ import annotations

from dataclasses import dataclass, asdict
import json
from pathlib import Path
import re
from functools import lru_cache
from threading import Lock

from core.offer import stem

try:
    import chromadb
    from chromadb.config import Settings
    from chromadb.utils.embedding_functions.onnx_mini_lm_l6_v2 import ONNXMiniLM_L6_V2
except ImportError:
    chromadb = None
    Settings = None
    ONNXMiniLM_L6_V2 = None

BASE_DIR = Path(__file__).resolve().parent.parent  # backend/
KNOWLEDGE_DIR = BASE_DIR / "knowledge_base"
# companies.json = YC startups; companies_*.json = other sources (e.g. Wikidata).
COMPANIES_PATH = KNOWLEDGE_DIR / "companies.json"
VECTOR_STORE_DIR = BASE_DIR / ".prudex_chroma"
EMBEDDING_CACHE_DIR = VECTOR_STORE_DIR / "embedding_model"
COLLECTION_NAME = "prudex_companies_v2"
UPSERT_BATCH = 500
# Larger pool now that the corpus holds established businesses as well as startups.
CANDIDATE_POOL = 150
# When enough established businesses clear the threshold, show at least this many.
MIN_ESTABLISHED = 3
# Cosine similarity below this is "same vocabulary, different business".
MIN_SIMILARITY = 0.45
# Lexical fallback (no chromadb): minimum shared words and overlap ratio.
LEXICAL_MIN_SHARED = 3
LEXICAL_MIN_OVERLAP = 0.2
# "Sells the same thing" cutoffs. Chosen by hand from the matches of 16 made-up ideas, not learned: at 0.48
# real matches such as SalaryBox for an attendance app stay, and MilkRun for a poultry farm goes. An idea
# with a single specific word ("billing") proves less, so it needs a closer meaning.
MIN_SAME_PRODUCT = 0.48
MIN_SAME_PRODUCT_ONE_WORD = 0.55
MAX_CHECKED = 40  # companies whose text is compared, nearest first; keeps this to about two seconds
GENERIC_OFFER_WORDS = tuple(
    "software website system centre center company new based fixed store make making made box class sell selling "
    "verified style hour minute day fresh quality rate".split())

STOPWORDS = frozenset(
    "a an and are as at be by for from in into is it of on or our the their them this to "
    "we with who what will your you via using use app platform tool tools based help helps "
    "people users user business businesses company startup product service services".split()
)
INDIA_TERMS = ("india", "indian", "bharat", "bengaluru", "bangalore", "mumbai", "delhi",
               "hyderabad", "pune", "chennai", "kolkata", "tier 2", "tier-2", "tier 3", "upi", "kirana", "inr", "₹")
OUTCOME_LABEL = {
    "Inactive": "shut down",
    "Acquired": "acquired",
    "Public": "public",
    "Active": "still operating",
}
# Where a case comes from, read from its id prefix (yc_N = YC directory, wd_QN = Wikidata).
SOURCE_TYPE_BY_PREFIX = {"yc_": "YC", "wd_": "Wikidata"}


def source_type_for(case_id: str) -> str:
    """'YC' or 'Wikidata' for a corpus id; raises on an id from no known source."""
    for prefix, source_type in SOURCE_TYPE_BY_PREFIX.items():
        if case_id.startswith(prefix):
            return source_type
    raise ValueError(f"Case id {case_id!r} comes from no known corpus source.")


@dataclass(frozen=True)
class CaseMatch:
    id: str
    name: str
    one_liner: str
    description: str
    status: str
    outcome: str
    batch: str
    launched_year: int | None
    industry: str
    subindustry: str
    regions: list[str]
    team_size: int | None
    website: str
    source_url: str
    similarity: float
    source: str = "YC directory"
    source_kind: str = "startup"  # "startup" (YC) or "established" (Wikidata etc.)

    def to_dict(self) -> dict:
        return asdict(self)

    def evidence_line(self) -> str:
        """One-line citation the LLM can quote verbatim."""
        region = f", {self.regions[0]}" if self.regions else ""
        if self.source_kind == "startup":
            label = self.batch or "YC"
            year = f", launched {self.launched_year}" if self.launched_year else ""
        else:
            label = self.source.replace(" directory", "")
            year = f", founded {self.launched_year}" if self.launched_year else ""
        text = self.one_liner or self.description[:200]
        if self.source_kind != "startup" and self.description:
            text = f"{text}. {self.description[:160]}"
        return f"[{self.id}] {self.name} ({label}{year}{region}; {self.outcome}): {text}"


def _tokens(text: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9]+", text.lower()) if len(t) > 2 and t not in STOPWORDS}


def _document(record: dict) -> str:
    return " | ".join(filter(None, (
        record["name"], record["one_liner"], record["description"],
        record["industry"], record["subindustry"], " ".join(record.get("tags") or []),
    )))


def _offer_roots(text: str) -> set[str]:
    """Specific word roots: cook, cooks and cooking are one. Generic words such as "app" or "shop" are left out."""
    roots = set()
    for word in re.findall(r"[a-z]+", text.lower()):
        root = stem(word)
        if len(word) < 3 or root in _generic_roots():
            continue
        for ending in ("ing", "er", "ed", "al"):
            if root.endswith(ending) and len(root) - len(ending) >= 4:
                root = root[:-len(ending)]
                break
        if root not in _generic_roots():
            roots.add(root)
    return roots


@lru_cache(maxsize=1)
def _generic_roots() -> frozenset[str]:
    from engines.market_scoring import COMMON_WORDS, GENERIC_WORDS, WEAK_MATCH_WORDS
    return frozenset(stem(word) for word in (*COMMON_WORDS, *GENERIC_WORDS, *WEAK_MATCH_WORDS, *STOPWORDS, *GENERIC_OFFER_WORDS))


def _mentions_india(text: str) -> bool:
    lowered = text.lower()
    return any(term in lowered for term in INDIA_TERMS)


class CaseEngine:
    def __init__(self) -> None:
        if not COMPANIES_PATH.exists():
            raise FileNotFoundError(
                f"{COMPANIES_PATH} is missing. Run: python ingest/build_company_corpus.py"
            )
        self.records: list[dict] = []
        seen: set[str] = set()
        for path in sorted(KNOWLEDGE_DIR.glob("companies*.json")):
            for record in json.loads(path.read_text(encoding="utf-8")):
                if record.get("id") in seen:
                    continue
                record.setdefault("source", "YC directory")
                record.setdefault("source_kind", "startup")
                seen.add(record["id"])
                self.records.append(record)
        kinds: dict[str, int] = {}
        for record in self.records:
            kinds[record["source_kind"]] = kinds.get(record["source_kind"], 0) + 1
        print(f"case_engine: {len(self.records)} companies loaded {kinds}")
        self.by_id = {r["id"]: r for r in self.records}
        self.token_index = {r["id"]: _tokens(_document(r)) for r in self.records}
        if chromadb is None:
            print("case_engine: chromadb is not installed; using weak lexical matching. pip install -r requirements.txt")
        self.collection = self._open_collection() if chromadb is not None else None

    def _open_collection(self):
        VECTOR_STORE_DIR.mkdir(parents=True, exist_ok=True)
        EMBEDDING_CACHE_DIR.mkdir(parents=True, exist_ok=True)
        embedding_function = ONNXMiniLM_L6_V2()
        embedding_function.DOWNLOAD_PATH = EMBEDDING_CACHE_DIR
        client = chromadb.PersistentClient(
            path=str(VECTOR_STORE_DIR), settings=Settings(anonymized_telemetry=False)
        )
        collection = client.get_or_create_collection(
            name=COLLECTION_NAME,
            embedding_function=embedding_function,
            metadata={"hnsw:space": "cosine", "description": "Real companies (YC directory + Wikidata)"},
        )
        # Embedding takes a while on CPU (~2 min per 6k records), once; later runs reuse it.
        if collection.count() < len(self.records):
            existing = set(collection.get(include=[])["ids"])
            missing = [r for r in self.records if r["id"] not in existing]
            print(f"case_engine: embedding {len(missing)} companies into {COLLECTION_NAME} (one-time)")
            for start in range(0, len(missing), UPSERT_BATCH):
                batch = missing[start:start + UPSERT_BATCH]
                collection.upsert(
                    ids=[r["id"] for r in batch],
                    documents=[_document(r) for r in batch],
                    metadatas=[{"status": r["status"], "source_kind": r["source_kind"]} for r in batch],
                )
                done = min(start + UPSERT_BATCH, len(missing))
                if done % 5000 < UPSERT_BATCH or done == len(missing):
                    print(f"case_engine: embedded {done}/{len(missing)}")
        return collection

    def _candidates(self, query: str) -> dict[str, float]:
        """Return {id: vector_similarity} for the top candidate pool."""
        if self.collection is not None:
            result = self.collection.query(query_texts=[query], n_results=CANDIDATE_POOL, include=["distances"])
            ids = result["ids"][0]
            distances = result["distances"][0]
            return {i: max(0.0, 1.0 - d) for i, d in zip(ids, distances)}
        # Lexical fallback when chromadb is not installed. Word overlap is a weak
        # signal, so require several shared words before calling it a lookalike.
        query_tokens = _tokens(query)
        scored = {
            rid: len(query_tokens & toks) / (len(query_tokens) or 1)
            for rid, toks in self.token_index.items()
            if len(query_tokens & toks) >= LEXICAL_MIN_SHARED
        }
        top = sorted(scored.items(), key=lambda kv: kv[1], reverse=True)[:CANDIDATE_POOL]
        return {rid: score for rid, score in top if score >= LEXICAL_MIN_OVERLAP}

    def find_lookalikes(
        self, brief_text: str, k: int = 8, min_dead: int = 2, min_similarity: float = MIN_SIMILARITY
    ) -> list[CaseMatch]:
        candidates = self._candidates(brief_text)
        if self.collection is not None:
            # No close analog is a finding in itself; never pad with weak matches.
            candidates = {i: s for i, s in candidates.items() if s >= min_similarity}
        query_tokens = _tokens(brief_text)
        india = _mentions_india(brief_text)
        ranked: list[tuple[float, dict, float]] = []
        for rid, vector_sim in candidates.items():
            record = self.by_id.get(rid)
            if record is None:
                continue
            lexical = len(query_tokens & self.token_index[rid]) / (len(query_tokens) or 1)
            score = 0.8 * vector_sim + 0.2 * lexical
            if india and any("India" in r for r in record.get("regions") or []):
                score += 0.05
            ranked.append((score, record, vector_sim))
        ranked.sort(key=lambda item: item[0], reverse=True)

        picked = ranked[:k]
        # Always show how similar ideas died, if any close ones did.
        dead_in_pick = sum(1 for _, r, _ in picked if r["status"] == "Inactive")
        if dead_in_pick < min_dead:
            extra_dead = [x for x in ranked[k:k * 3] if x[1]["status"] == "Inactive"][: min_dead - dead_in_pick]
            if extra_dead:
                picked = picked[: k - len(extra_dead)] + extra_dead
        # Not startup-only: if enough established businesses cleared the threshold,
        # swap them in for the weakest startups. Never pads below the threshold
        # (everything in `ranked` already passed it) and keeps the dead cases.
        def established(item: tuple) -> bool:
            return item[1].get("source_kind") != "startup"
        have = sum(1 for item in picked if established(item))
        pool = [item for item in ranked if established(item) and item not in picked]
        if have < MIN_ESTABLISHED and have + len(pool) >= MIN_ESTABLISHED:
            needed = MIN_ESTABLISHED - have
            dead_now = sum(1 for _, r, _ in picked if r["status"] == "Inactive")
            for victim in sorted(picked, key=lambda item: item[0]):  # weakest first
                if needed == 0 or not pool:
                    break
                if established(victim):
                    continue
                if victim[1]["status"] == "Inactive" and dead_now <= min_dead and pool[0][1]["status"] != "Inactive":
                    continue  # keep the minimum number of dead cases
                replacement = pool.pop(0)
                dead_now += (replacement[1]["status"] == "Inactive") - (victim[1]["status"] == "Inactive")
                picked = [replacement if item is victim else item for item in picked]
                needed -= 1
            picked.sort(key=lambda item: item[0], reverse=True)
        return [self._to_match(record, sim) for _, record, sim in picked]

    def same_product(self, offer: str, concept: str, wants_india: bool, k: int = 8, min_dead: int = 2) -> list[CaseMatch]:
        """Real companies that sell what the founder sells. Few or none rather than a loose match.

        Two gates, both needed: the company's own text shares the offer's specific words, and its meaning is
        close to the offer AND to the whole idea (so billing for hospitals does not match billing for shops)."""
        wanted = _offer_roots(offer)
        if not wanted:
            return []
        if self.collection is None:
            near = [record["id"] for record in self.records]
        else:
            near = self.collection.query(query_texts=[offer], n_results=CANDIDATE_POOL, include=[])["ids"][0]
        rows = []
        for rid in near:
            record = self.by_id.get(rid)
            if record is not None and len(wanted & _offer_roots(_document(record))) >= min(2, len(wanted)):
                rows.append(record)
        if not rows or self.collection is None:  # no meaning check possible: claim nothing
            return []
        rows = rows[:MAX_CHECKED]
        from engines import domain_intent  # imported here: it loads this module
        short = [record["one_liner"] or record["description"][:200] for record in rows]
        long = [f"{record['one_liner']}. {record['description'][:250]}" for record in rows]
        vectors = domain_intent.embed_fast([offer, concept, *short, *long])
        sims = vectors[2:] @ vectors[:2].T
        closest = [[max(float(sims[row][side]), float(sims[row + len(rows)][side])) for side in (0, 1)] for row in range(len(rows))]
        cutoff = MIN_SAME_PRODUCT if len(wanted) > 1 else MIN_SAME_PRODUCT_ONE_WORD
        ranked = []
        for record, sides in zip(rows, closest):
            if min(sides) >= cutoff:
                at_home = wants_india and any("India" in region for region in record.get("regions") or [])
                ranked.append((min(sides) + (0.05 if at_home else 0), record, min(sides)))
        ranked.sort(key=lambda item: item[0], reverse=True)
        picked = ranked[:k]
        dead_missing = min_dead - sum(1 for _, record, _ in picked if record["status"] == "Inactive")
        extra = [item for item in ranked[k:] if item[1]["status"] == "Inactive"][:max(0, dead_missing)]
        picked = picked[:k - len(extra)] + extra  # everything here already passed both gates
        return [self._to_match(record, similarity) for _, record, similarity in picked]

    @staticmethod
    def _to_match(record: dict, similarity: float) -> CaseMatch:
        return CaseMatch(
            id=record["id"], name=record["name"], one_liner=record["one_liner"],
            description=record["description"], status=record["status"],
            outcome=OUTCOME_LABEL.get(record["status"], record["status"].lower()),
            batch=record.get("batch", ""), launched_year=record.get("launched_year"),
            industry=record.get("industry", ""), subindustry=record.get("subindustry", ""),
            regions=record.get("regions") or [], team_size=record.get("team_size"),
            website=record.get("website", ""), source_url=record.get("source_url", ""),
            similarity=round(similarity, 3),
            source=record.get("source", "YC directory"),
            source_kind=record.get("source_kind", "startup"),
        )


def evidence_packet(matches: list[CaseMatch]) -> str:
    """Prompt block: numbered real cases the model must cite by [id]."""
    if not matches:
        return (
            "REAL COMPANY CASES: no close analog in the company corpus (YC startups plus Wikidata "
            "businesses; coverage is incomplete, so other players may still exist). Say so plainly and "
            "mark every market claim as a hypothesis."
        )
    lines = "\n".join(m.evidence_line() for m in matches)
    return (
        "REAL COMPANY CASES (YC directory startups and Wikidata established/listed/defunct businesses; "
        "outcomes are factual status, not causes):\n"
        f"{lines}\n"
        "Cite a case as [id] whenever a claim rests on it. Do not state why a company "
        "shut down unless the case text says so; say 'shut down, cause not recorded'."
    )


_engine: CaseEngine | None = None
_engine_lock = Lock()


@lru_cache(maxsize=64)
def _cached_lookalikes(brief_text: str, k: int, min_dead: int, min_similarity: float) -> tuple[CaseMatch, ...]:
    global _engine
    if _engine is None:
        with _engine_lock:
            if _engine is None:
                _engine = CaseEngine()
    return tuple(_engine.find_lookalikes(brief_text, k=k, min_dead=min_dead, min_similarity=min_similarity))


@lru_cache(maxsize=64)
def _cached_same_product(offer: str, concept: str, wants_india: bool) -> tuple[CaseMatch, ...]:
    from engines import domain_intent
    return tuple(domain_intent._case_engine().same_product(offer, concept, wants_india))


def find_same_product(offer: str, concept: str, brief_text: str) -> list[CaseMatch]:
    """Real companies selling the same thing. Cached: the pipeline asks for the same brief in several stages."""
    return list(_cached_same_product(offer, concept, _mentions_india(brief_text)))


def find_lookalikes(
    brief_text: str, k: int = 8, min_dead: int = 2, min_similarity: float = MIN_SIMILARITY
) -> list[CaseMatch]:
    """Cached: the pipeline asks for the same brief in several stages."""
    return list(_cached_lookalikes(brief_text.strip(), k, min_dead, min_similarity))
