"""Pick the brief's domain by meaning, and measure how sure that pick is.

Evidence comes from pluggable SOURCES, each returning candidates
(domain, similarity, name, text, source):

* "curated"  - hand-written example briefs per domain (the anchor; the only
               source for traditional businesses, which the corpus lacks);
* "yc"       - the nearest real companies from case_engine's Chroma index,
               with their YC category mapped to our 12 domains.

A domain's score is the mean of its TOP_K best candidate similarities across
all sources. Confidence is arithmetic, not an LLM's opinion:
gap = best domain score - second-best score. A small gap -> ask the user
"Is your idea closer to A or B?", with real companies as examples.

To add a corpus (e.g. Wikidata Indian companies), write one function that
returns candidates and append it to SOURCES; nothing else changes.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from threading import Lock
from typing import Callable, NamedTuple

import numpy as np

BASE_DIR = Path(__file__).resolve().parent.parent  # backend/
EMBEDDING_CACHE_DIR = BASE_DIR / ".prudex_chroma" / "embedding_model"

# Thresholds (cosine similarity gaps). Tuned on the "tune" half of
# scripts/eval_domain.py and checked on the held-out half.
GAP_T = 0.025     # below this the top two domains are too close: ask
TINY_GAP_T = 0.015  # below this, offer the top three domains instead of two
TOP_K = 5         # best candidates averaged per domain
NEIGHBOURS = 40   # nearest corpus companies considered per brief
# Volume correction: the corpus is mostly US B2B software, so B2B_SAAS has close
# neighbours for almost any brief. Each domain's score is reduced by this share
# of its "background" score (what it scores for generic example briefs).
PRIOR_WEIGHT = 0.25


class Candidate(NamedTuple):
    domain: str
    similarity: float
    name: str
    text: str
    source: str


# Conservative YC category -> domain map. Fuzzy categories are left out on
# purpose (plain "B2B", "B2B -> Retail", supply chain, food and beverage, home
# and personal, energy, transport, jobs, real estate, government).
YC_CATEGORY_TO_DOMAIN: dict[str, str] = {
    **{f"B2B -> {sub}": "B2B_SAAS" for sub in (
        "Analytics", "Engineering, Product and Design", "Finance and Accounting", "Human Resources", "Legal",
        "Marketing", "Office Management", "Operations", "Productivity", "Recruiting and Talent", "Sales",
        "Security", "Infrastructure")},
    "Fintech": "FINTECH",
    **{f"Fintech -> {sub}": "FINTECH" for sub in (
        "Asset Management", "Banking and Exchange", "Consumer Finance", "Credit and Lending", "Insurance", "Payments")},
    "Healthcare": "HEALTHTECH",
    **{f"Healthcare -> {sub}": "HEALTHTECH" for sub in (
        "Healthcare IT", "Healthcare Services", "Consumer Health and Wellness", "Diagnostics")},
    **{f"Healthcare -> {sub}": "DEEPTECH" for sub in ("Drug Discovery and Delivery", "Therapeutics", "Industrial Bio")},
    "Industrials -> Aviation and Space": "DEEPTECH",
    "Industrials -> Defense": "DEEPTECH",
    "Industrials -> Manufacturing and Robotics": "HARDWARE_CAPEX",
    "Industrials -> Drones": "HARDWARE_CAPEX",
    "Industrials -> Automotive": "HARDWARE_CAPEX",
    "Healthcare -> Medical Devices": "HARDWARE_CAPEX",
    "Education": "EDTECH",
    "Consumer -> Social": "CONSUMER_SOCIAL",
    "Consumer -> Content": "CONSUMER_SOCIAL",
    "Consumer -> Gaming": "CONSUMER_SOCIAL",
    "Consumer -> Apparel and Cosmetics": "D2C_BRAND",
}

DOMAIN_LABELS: dict[str, str] = {
    "QUICK_COMMERCE": "Quick delivery of groceries and daily essentials",
    "B2B_SAAS": "Software or an app sold to businesses (subscription)",
    "MARKETPLACE": "A platform matching buyers with sellers or service providers",
    "HARDWARE_CAPEX": "A physical device, machine or equipment",
    "DEEPTECH": "Deep science or engineering (space, biotech, chips, advanced AI)",
    "CONSUMER_SOCIAL": "A consumer app, community or social network",
    "HYPERLOCAL_LOGISTICS": "Logistics, delivery fleets or shipping",
    "D2C_BRAND": "Your own consumer product brand sold directly",
    "FINTECH": "Payments, lending, credit or insurance",
    "HEALTHTECH": "Healthcare, clinics, doctors or medicines",
    "EDTECH": "Education, tuition, coaching or exam prep",
    "GENERAL_BUSINESS": "A traditional business you run yourself (shop, farm, cafe, service, factory)",
}

DOMAIN_EXAMPLES: dict[str, tuple[str, ...]] = {
    "QUICK_COMMERCE": (
        "10-minute grocery delivery from dark stores in Bengaluru apartments",
        "Instant delivery of daily essentials and snacks to college hostels",
        "Late-night medicine and grocery delivery app for Pune residents",
        "Dark-store network delivering fresh vegetables within 15 minutes",
        "Quick commerce for pet food and supplies in Mumbai suburbs",
        "Order milk, bread and eggs on an app and get them in minutes",
    ),
    "B2B_SAAS": (
        "Subscription software that helps Indian SMEs track customer feedback and complaints",
        "Billing and inventory app for kirana stores, charged monthly",
        "Attendance and payroll software for small factories",
        "Record-keeping app for farmer cooperatives to log collections and payments",
        "CRM and follow-up dashboard for real-estate brokers",
        "Mobile app for clinics to manage appointments and billing, sold per clinic per month",
        "Workflow tool for CA firms to manage GST filings for clients",
        "Software for restaurants to manage orders and stock, monthly fee",
    ),
    "MARKETPLACE": (
        "Platform connecting homeowners with verified plumbers and electricians",
        "Online marketplace where small manufacturers find wholesale buyers",
        "App matching dog owners with local dog walkers",
        "Marketplace for renting farm equipment between farmers",
        "Platform where tutors list classes and parents book them",
        "B2B marketplace connecting kirana stores with FMCG distributors",
    ),
    "HARDWARE_CAPEX": (
        "Solar-powered cold storage units for vegetable farmers",
        "IoT sensors that monitor milk temperature in collection tanks",
        "Electric three-wheeler for last-mile cargo",
        "Low-cost water purification machine for villages",
        "Smart energy meters for small factories",
        "Agricultural drone for spraying crops, sold to farmer groups",
    ),
    "DEEPTECH": (
        "Satellite imagery and AI to predict crop yields",
        "Semiconductor design for low-power chips",
        "Biotech startup developing a cheaper diagnostic test using new molecules",
        "Small launch vehicles for satellites",
        "Computer vision for automated defect detection in steel plants",
        "Quantum-safe encryption for banks",
    ),
    "CONSUMER_SOCIAL": (
        "Social app for college students to find study partners and events",
        "Community app for women in tier-2 cities to share local recommendations",
        "Short-video app in regional languages",
        "Dating app for young professionals in Indian metros",
        "Creator community where fans pay for exclusive content",
        "Social fitness app where friends challenge each other",
    ),
    "HYPERLOCAL_LOGISTICS": (
        "Same-day parcel delivery network for small online sellers in Delhi",
        "Fleet management for truck operators moving goods between cities",
        "Last-mile delivery riders shared across restaurants",
        "Cold-chain transport for dairy and frozen food",
        "Courier service for documents between offices",
        "Dispatch app for tempo drivers doing local shifting",
    ),
    "D2C_BRAND": (
        "Ayurvedic skincare brand sold on Instagram and our website",
        "Healthy snack brand made from millets sold online",
        "Affordable sneaker brand for college students",
        "Premium tea brand from Assam sold directly to consumers",
        "Ethnic fashion label selling kurtas online",
        "Packaged ghee and dairy products brand sold online direct to homes",
    ),
    "FINTECH": (
        "Working-capital loans for kirana stores based on UPI data",
        "UPI app for paying school fees in instalments",
        "Insurance for gig delivery riders, charged per week",
        "Credit line for farmers to buy seeds and fertiliser",
        "Digital ledger and payment reminders for small merchants",
        "Micro-savings and gold investment app for first-time savers",
    ),
    "HEALTHTECH": (
        "Teleconsultation with doctors for patients in small towns",
        "Home sample collection for diagnostic tests",
        "Online pharmacy delivering medicines with prescriptions",
        "Mental health therapy sessions over video",
        "Chronic diabetes care programme with doctor follow-ups",
        "Physiotherapy at home booked through an app",
    ),
    "EDTECH": (
        "Online coaching for JEE and NEET aspirants in Hindi",
        "Spoken English classes for working professionals",
        "After-school tuition for class 6-10 students over video",
        "Coding courses for school children",
        "Exam revision app with daily quizzes for board exams",
        "Skill training for nurses to get jobs abroad",
    ),
    "GENERAL_BUSINESS": (
        "A dairy farm selling milk to nearby households",
        "A tiffin service delivering home-cooked lunches to offices",
        "A cafe serving coffee and snacks near a college",
        "A wholesale trading business for cement and building materials",
        "A small factory making packaging boxes for local brands",
        "A laundry and dry-cleaning shop in a residential area",
        "A cattle feed and fodder shop in a village",
        "A catering business for weddings and events",
    ),
}

_lock = Lock()
_embedder = None


def _load_embedder():
    global _embedder
    if _embedder is None:
        with _lock:
            if _embedder is None:
                from chromadb.utils.embedding_functions.onnx_mini_lm_l6_v2 import ONNXMiniLM_L6_V2
                embedder = ONNXMiniLM_L6_V2()
                embedder.DOWNLOAD_PATH = EMBEDDING_CACHE_DIR  # reuse the model RAG already has
                _embedder = embedder
    return _embedder


def _embed(texts: list[str]) -> np.ndarray:
    vectors = np.asarray(_load_embedder()(texts), dtype=np.float32)
    norms = np.linalg.norm(vectors, axis=1, keepdims=True)
    return vectors / np.clip(norms, 1e-9, None)


def embed(texts: list[str]) -> np.ndarray:
    """Unit-length MiniLM sentence vectors; shared with other engines so the model loads once."""
    return _embed(texts)


_short_tokenizer = None


def embed_fast(texts: list[str]) -> np.ndarray:
    """The same vectors as embed() without padding every text to 256 tokens: many times faster for short texts."""
    global _short_tokenizer
    _load_embedder()
    if _short_tokenizer is None:
        with _lock:
            if _short_tokenizer is None:
                # Its own copy, so other threads keep using the padded one.
                tokenizer = type(_embedder.tokenizer).from_str(_embedder.tokenizer.to_str())
                tokenizer.no_padding()
                tokenizer.enable_truncation(256)
                _short_tokenizer = tokenizer
    out = np.zeros((len(texts), 384), dtype=np.float32)
    order = sorted(range(len(texts)), key=lambda number: len(texts[number]))
    for start in range(0, len(order), 16):
        batch = order[start:start + 16]
        encoded = [_short_tokenizer.encode(texts[number]) for number in batch]
        ids = np.zeros((len(batch), max(len(item.ids) for item in encoded)), dtype=np.int64)
        mask = np.zeros_like(ids)
        for row, item in enumerate(encoded):
            ids[row, :len(item.ids)], mask[row, :len(item.ids)] = item.ids, 1
        hidden = _embedder.model.run(None, {"input_ids": ids, "attention_mask": mask, "token_type_ids": np.zeros_like(ids)})[0]
        wide = mask[:, :, None].astype(np.float32)
        mean = (hidden * wide).sum(axis=1) / np.clip(wide.sum(axis=1), 1, None)
        out[batch] = mean / np.clip(np.linalg.norm(mean, axis=1, keepdims=True), 1e-9, None)
    return out


@lru_cache(maxsize=1)
def _example_matrix() -> tuple[tuple[tuple[str, str], ...], np.ndarray]:
    rows = tuple((domain, example) for domain, examples in DOMAIN_EXAMPLES.items() for example in examples)
    return rows, _embed([example for _, example in rows])


def brief_text(fields: dict[str, str]) -> str:
    """What is built and the problem carry the meaning; price and channel add context."""
    return ". ".join(
        str(fields.get(key) or "").strip()
        for key in ("concept", "core_problem", "target_user", "expected_price_point", "acquisition_channel")
        if str(fields.get(key) or "").strip()
    )


# ---------------------------------------------------------------------------
# Evidence sources
# ---------------------------------------------------------------------------

def curated_source(text: str, exclude_ids: frozenset[str]) -> list[Candidate]:
    rows, matrix = _example_matrix()
    sims = matrix @ _embed([text])[0]
    return [Candidate(domain, float(sim), "", example, "curated") for (domain, example), sim in zip(rows, sims)]



def _case_engine():
    from engines import case_engine
    if case_engine._engine is None:
        with case_engine._engine_lock:
            if case_engine._engine is None:
                case_engine._engine = case_engine.CaseEngine()
    return case_engine._engine


def yc_source(text: str, exclude_ids: frozenset[str]) -> list[Candidate]:
    """Nearest real companies from the existing Chroma index (no new downloads)."""
    engine = _case_engine()
    if engine.collection is None:
        return []
    result = engine.collection.query(query_texts=[text], n_results=NEIGHBOURS + len(exclude_ids), include=["distances"])
    out: list[Candidate] = []
    for rid, distance in zip(result["ids"][0], result["distances"][0]):
        if rid in exclude_ids:
            continue
        record = engine.by_id.get(rid)
        domain = YC_CATEGORY_TO_DOMAIN.get((record or {}).get("subindustry") or "")
        if record is None or domain is None:
            continue
        out.append(Candidate(domain, 1.0 - float(distance), record["name"], record.get("one_liner") or "", "yc"))
    return out


SOURCES: list[Callable[[str, frozenset[str]], list[Candidate]]] = [curated_source, yc_source]


# ---------------------------------------------------------------------------
# Scoring and the question
# ---------------------------------------------------------------------------

def _domain_scores(candidates: list[Candidate]) -> tuple[dict[str, float], dict[str, list[Candidate]]]:
    by_domain: dict[str, list[Candidate]] = {domain: [] for domain in DOMAIN_LABELS}
    for candidate in candidates:
        by_domain[candidate.domain].append(candidate)
    scores: dict[str, float] = {}
    for domain, rows in by_domain.items():
        rows.sort(key=lambda c: c.similarity, reverse=True)
        best = [c.similarity for c in rows[:TOP_K]]
        scores[domain] = sum(best) / TOP_K if best else 0.0  # missing evidence counts as 0
    return scores, by_domain


@lru_cache(maxsize=4)
def _background(source_names: tuple[str, ...], exclude_ids: frozenset[str]) -> dict[str, float]:
    """Average score each domain gets from the corpus sources for generic briefs (the curated examples)."""
    sources = [s for s in SOURCES if s.__name__ in source_names and s is not curated_source]
    if not sources:
        return {domain: 0.0 for domain in DOMAIN_LABELS}
    queries = [example for examples in DOMAIN_EXAMPLES.values() for example in examples]
    totals = {domain: 0.0 for domain in DOMAIN_LABELS}
    for query in queries:
        candidates = [c for source in sources for c in source(query, exclude_ids)]
        for domain, value in _domain_scores(candidates)[0].items():
            totals[domain] += value / len(queries)
    return totals


def score(fields: dict[str, str], *, exclude_ids: frozenset[str] = frozenset(), sources=None) -> dict:
    """Rank the 12 domains for this brief and measure confidence from the top-2 gap."""
    text = brief_text(fields)
    active = list(sources or SOURCES)
    candidates: list[Candidate] = []
    for source in list(active):
        try:
            candidates.extend(source(text, exclude_ids))
        except Exception as error:  # one failing source must not stop the picker
            print(f"domain_intent source {source.__name__} unavailable: {error}")
            active.remove(source)
    raw, by_domain = _domain_scores(candidates)
    background = _background(tuple(s.__name__ for s in active), exclude_ids)
    per_domain = {domain: round(value - PRIOR_WEIGHT * background[domain], 4) for domain, value in raw.items()}
    ranked = sorted(per_domain.items(), key=lambda item: item[1], reverse=True)
    (top_domain, top), (second_domain, second) = ranked[0], ranked[1]
    gap = round(top - second, 4)
    if gap < GAP_T:
        level, reason = "low", "ambiguous"
    else:
        level, reason = ("high" if gap >= 2 * GAP_T else "medium"), ""
    return {
        "domain": top_domain,
        "runner_up": second_domain,
        "top": round(top, 4),
        "second": round(second, 4),
        "gap": gap,
        "level": level,
        "reason": reason,
        "ranked": ranked[:4],
        "all_scores": per_domain,
        "evidence": {domain: [c._asdict() for c in rows[:2]] for domain, rows in by_domain.items()},
        "thresholds": {"gap": GAP_T, "tiny_gap": TINY_GAP_T, "prior_weight": PRIOR_WEIGHT},
    }


def option_examples(domain: str, result: dict) -> list[dict]:
    """Two nearest real companies for this domain; a curated text example when none fits."""
    rows = result["evidence"].get(domain) or []
    real = [c for c in rows if c["source"] != "curated"]
    picked = real[:2] or rows[:1]
    return [
        {"name": c["name"], "text": c["text"], "source": c["source"], "real_company": c["source"] != "curated"}
        for c in picked
    ]


def clarifying_question(fields: dict[str, str], result: dict, candidates: list[str] | None = None) -> dict:
    """Fixed-template question with real companies as examples; nothing is generated."""
    if candidates:
        options = candidates
    else:
        count = 3 if result["gap"] < TINY_GAP_T else 2
        options = [domain for domain, _ in result["ranked"][:count]]
    if result.get("reason") == "too_thin":
        question = "Your brief is too short to tell what kind of business this is. Which is closest to your idea?"
    elif len(options) == 2:
        question = "Is your idea closer to " + " or ".join(f"'{DOMAIN_LABELS[d]}'" for d in options) + "?"
    else:
        question = "Which of these is closest to your idea?"
    return {
        "needs_input": True,
        "reason": result.get("reason") or "ambiguous",
        "question": question,
        "options": [
            {"domain": domain, "label": DOMAIN_LABELS[domain], "examples": option_examples(domain, result),
             # Kept for older frontends: one plain example line.
             "example": "; ".join((f"{e['name']}: {e['text']}" if e["name"] else e["text"]) for e in option_examples(domain, result)[:1])}
            for domain in options
        ],
        "confidence": {k: result[k] for k in ("domain", "runner_up", "top", "second", "gap", "level")},
    }
