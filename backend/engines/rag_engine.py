"""Local, persistent retrieval for Prudex's 15-persona business pressure test.

The engine ranks a diverse, semantically relevant panel for the full brief and
allocates five non-overlapping behavioural references to each fixed pillar.
This keeps the model grounded without choosing personas at random.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import re
from threading import Lock
from typing import Any

try:
    import chromadb
    from chromadb.config import Settings
    from chromadb.utils.embedding_functions.onnx_mini_lm_l6_v2 import ONNXMiniLM_L6_V2
except ImportError:  # Imported lazily so the API can return a safe fallback.
    chromadb = None
    Settings = None
    ONNXMiniLM_L6_V2 = None


BASE_DIR = Path(__file__).resolve().parent.parent  # backend/
KNOWLEDGE_BASE_DIR = BASE_DIR / "knowledge_base"
VECTOR_STORE_DIR = BASE_DIR / ".prudex_chroma"
EMBEDDING_CACHE_DIR = VECTOR_STORE_DIR / "embedding_model"
PERSONAS_PATH = KNOWLEDGE_BASE_DIR / "personas.json"
FRAMEWORKS_PATH = KNOWLEDGE_BASE_DIR / "frameworks.json"
# Chroma's bundled ONNX implementation of the open-source all-MiniLM-L6-v2
# model keeps vector retrieval independent from the chat model provider.
EMBEDDING_MODEL = "all-MiniLM-L6-v2 (Chroma ONNX)"
VALID_CATEGORIES = frozenset({"Desirability", "Viability", "Feasibility"})
STOPWORDS = frozenset({
    "and", "for", "the", "with", "that", "this", "from", "into", "your",
    "user", "target", "core", "price", "point", "channel", "business",
})
CATEGORY_TERMS = {
    "Desirability": frozenset({
        "customer", "user", "audience", "creator", "founder", "adoption",
        "onboarding", "product", "market", "positioning", "experience",
    }),
    "Viability": frozenset({
        "price", "pricing", "budget", "cfo", "cost", "revenue", "sales",
        "subscription", "margin", "roi", "finance", "paywall",
    }),
    "Feasibility": frozenset({
        "enterprise", "integration", "security", "procurement", "workflow",
        "operations", "technical", "api", "data", "compliance", "channel",
    }),
}
INTENT_PERSONA_BOOSTS = (
    (
        frozenset({"b2b", "enterprise", "saas"}),
        frozenset({"sofia_skeptical_enterprise_buyer", "marcus_cfo_gatekeeper"}),
        48.0,
    ),
    (
        frozenset({"college", "university", "incubator", "cohort"}),
        frozenset({"priya_incubator_gatekeeper"}),
        52.0,
    ),
    (
        frozenset({"creator", "social", "audience", "gen"}),
        frozenset({"talia_gen_z_creator"}),
        45.0,
    ),
    (
        frozenset({"agency", "client", "white", "consulting"}),
        frozenset({"omar_roi_agency_owner", "cameron_solo_consultant"}),
        42.0,
    ),
    (
        frozenset({"api", "developer", "technical", "integration"}),
        frozenset({"dev_burned_out_senior_developer", "yuki_technical_evaluator"}),
        42.0,
    ),
)
PERSONA_CATEGORY_AFFINITY = {
    "Desirability": {
        "arjun_cynical_bootstrapper": 24.0,
        "leena_curiosity_led_founder": 30.0,
        "rohan_free_tool_loyalist": 26.0,
        "talia_gen_z_creator": 28.0,
        "isabel_customer_success_lead": 26.0,
        "bianca_product_marketer": 24.0,
    },
    "Viability": {
        "maya_runway_guardian": 28.0,
        "marcus_cfo_gatekeeper": 38.0,
        "nikhil_frugal_indie_hacker": 25.0,
        "omar_roi_agency_owner": 30.0,
        "lucas_sales_leader": 27.0,
    },
    "Feasibility": {
        "priya_incubator_gatekeeper": 28.0,
        "dev_burned_out_senior_developer": 31.0,
        "sofia_skeptical_enterprise_buyer": 34.0,
        "grace_security_champion": 34.0,
        "theo_revops_builder": 29.0,
        "farah_procurement_manager": 31.0,
        "yuki_technical_evaluator": 32.0,
    },
}

# personas.json contains carefully authored archetype seeds. We materialise
# them into domain-scoped synthetic respondents at index time so retrieval has
# a meaningful, diverse 100+ person panel without a brittle static list of
# near-duplicate JSON records.
PERSONA_POOL_TARGET = 120
PERSONA_DOMAIN_LENSES = (
    ("enterprise_hardware", "Enterprise Hardware Operator", "enterprise hardware, fleet deployment, field operations, device maintenance, procurement", "field deployment and fleet reliability"),
    ("clinical_delivery", "Clinical Delivery Buyer", "healthcare, clinical workflow, patient safety, care delivery, reimbursement, compliance", "clinical workflow and patient safety"),
    ("creator_commerce", "Creator Commerce Buyer", "creator economy, social distribution, audience growth, visual content, consumer purchase", "audience attention and shareable output"),
    ("local_services", "Local Service Owner", "local service, bookings, staff shifts, footfall, repeat visits, service operations", "staff workload and repeat customer value"),
    ("developer_infrastructure", "Developer Infrastructure Evaluator", "developer tools, API, integration, observability, reliability, security", "implementation friction and technical reliability"),
    ("b2b_operations", "B2B Operations Buyer", "B2B SaaS, procurement, finance, governance, workflow, executive decision making", "commercial approval and operating ownership"),
)

# Retrieval must make a deliberate choice between an attention-driven consumer
# launch and a high-trust local/vertical B2B sale. A broad semantic search can
# otherwise pull an appealing but irrelevant creator persona for a clinic,
# facility, or local service workflow.
CONTEXT_ROUTES = {
    "viral_consumer": {
        "label": "consumer viral-loop validation",
        "keywords": frozenset({"creator", "consumer", "social", "community", "content", "audience", "gen", "fashion", "beauty", "viral", "share", "influencer", "student"}),
        "lenses": frozenset({"creator_commerce"}),
        "instruction": "Treat this as a consumer or creator launch. Analyse shareability, social proof, repeat use, audience hand-offs, creator distribution, and the exact moment a person chooses to share or buy. Do not invent procurement, security review, or enterprise approval steps unless the brief explicitly requires them.",
    },
    "local_niche_b2b": {
        "label": "local niche-B2B workflow validation",
        "keywords": frozenset({"local", "restaurant", "salon", "clinic", "venue", "store", "shop", "facility", "fleet", "operator", "booking", "staff", "footfall", "property", "hospitality"}),
        "lenses": frozenset({"local_services", "b2b_operations"}),
        "instruction": "Treat this as a local or vertical B2B workflow. Analyse the named operator, daily workflow, buyer authority, staffing or service constraint, local trust, and a paid operational outcome. Do not substitute a consumer viral loop for a workflow that requires a business owner or manager to approve change.",
    },
    "enterprise_b2b": {
        "label": "enterprise B2B validation",
        "keywords": frozenset({"enterprise", "procurement", "security", "compliance", "cfo", "contract", "integration", "sales", "b2b", "saas", "api"}),
        "lenses": frozenset({"b2b_operations", "developer_infrastructure", "enterprise_hardware"}),
        "instruction": "Treat this as an enterprise buying process. Analyse implementation ownership, security or procurement gates, financial approval, integration burden, and a measurable operational return. Do not frame the case as a viral consumer product.",
    },
}
DEFAULT_CONTEXT_ROUTE = {
    "label": "specific operating-market validation",
    "keywords": frozenset(),
    "lenses": frozenset({"b2b_operations", "local_services", "creator_commerce"}),
    "instruction": "Use the exact buyer, operating setting, price, and acquisition path in the brief. Choose consumer language only for an actual consumer journey; choose operational language only for an actual business workflow. Never fall back to a generic software template.",
}


class RAGUnavailableError(RuntimeError):
    """Raised when the optional local vector stack cannot be initialised."""


@dataclass(frozen=True)
class RelevantContext:
    category: str
    personas: list[dict[str, str]]
    framework: dict[str, str] | None
    route_label: str
    route_instruction: str

    def to_prompt_block(self) -> str:
        personas = "\n\n".join(
            "\n".join(
                (
                    f"Persona ID: {persona['id']}",
                    f"Name and role: {persona['name']} ({persona['role']})",
                    f"Persona type: {persona['type_title']}",
                    f"Core pain point: {persona['core_pain_point']}",
                    f"Communication tone (MUST use for the first-person quote): {persona['communication_tone']}",
                    f"Relevant contexts: {persona['focus_tags']}",
                    f"Emotional context: {persona['emotional_context']}",
                    f"Budget tolerance: {persona['budget_tolerance']}",
                    f"Tech savviness: {persona['tech_savviness']}",
                    f"Core objection: {persona['core_objection']}",
                    f"Required drop-off trigger: {persona['drop_off_trigger']}",
                )
            )
            for persona in self.personas
        ) or "No matching persona was retrieved."

        framework = (
            "\n".join(
                (
                    f"Framework: {self.framework['source']}",
                    f"Category: {self.framework['category']}",
                    f"Rule: {self.framework['rule']}",
                    f"Required fix application: {self.framework['fix_application']}",
                )
            )
            if self.framework
            else "No matching framework was retrieved."
        )
        return f"""--- RETRIEVAL ROUTE (NON-NEGOTIABLE) ---
Mode: {self.route_label}
{self.route_instruction}

--- RETRIEVED BEHAVIOURAL REFERENCES ---
Use the behavioural constraints below as retrieval context. Session graph
generation must create new, industry-specific people rather than copying these
names, roles, or labels into a new board.
{personas}

--- RETRIEVED FRAMEWORK (adapt its fix application) ---
{framework}"""


def _load_records(path: Path, required_fields: set[str]) -> list[dict[str, str]]:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise RAGUnavailableError(f"Could not read local knowledge file {path.name}: {error}") from error

    if not isinstance(raw, list):
        raise RAGUnavailableError(f"{path.name} must contain a JSON array.")

    records: list[dict[str, str]] = []
    for index, item in enumerate(raw):
        if not isinstance(item, dict) or not required_fields.issubset(item):
            raise RAGUnavailableError(
                f"{path.name} item {index} is missing one of: {', '.join(sorted(required_fields))}."
            )
        records.append({field: str(item[field]).strip() for field in required_fields})
    return records


def _expand_persona_pool(seed_records: list[dict[str, str]]) -> list[dict[str, str]]:
    """Create a 100+ contextual synthetic-persona library from authored seeds.

    A seed retains its behavioral signature while each lens gives it a credible
    buying environment, vocabulary, and churn trigger. This prevents a generic
    SaaS voice from being selected for a hardware, clinical, local-service, or
    creator brief merely because it ranked well semantically.
    """
    expanded: list[dict[str, str]] = []
    for lens_id, lens_title, lens_tags, operating_focus in PERSONA_DOMAIN_LENSES:
        for seed in seed_records:
            persona = dict(seed)
            persona["seed_id"] = seed["id"]
            persona["id"] = f"{seed['id']}__{lens_id}"
            persona["name"] = f"{seed['name']} — {lens_title}"
            persona["role"] = f"{seed['role']} in {lens_title}"
            persona["type_title"] = f"{seed['type_title']} / {lens_title}"
            persona["persona_type"] = persona["type_title"]
            persona["focus_tags"] = f"{seed['focus_tags']}, {lens_tags}"
            persona["buyer_context"] = (
                f"{seed['buyer_context']} In this simulation they evaluate {operating_focus}."
            )
            persona["core_pain_point"] = (
                f"{seed['core_pain_point']} In this context, they are accountable for {operating_focus}."
            )
            persona["drop_off_trigger"] = (
                f"{seed['drop_off_trigger']} They disengage when {operating_focus} is treated as a generic software problem."
            )
            expanded.append(persona)
    if len(expanded) < PERSONA_POOL_TARGET:
        raise RAGUnavailableError(
            f"Synthetic persona pool is undersized ({len(expanded)}); expected at least {PERSONA_POOL_TARGET}."
        )
    return expanded


def _persona_document(persona: dict[str, str]) -> str:
    return "\n".join(
        (
            f"{persona['name']} is a {persona['role']}.",
            f"Persona type: {persona['type_title']}",
            f"Core pain point: {persona['core_pain_point']}",
            f"Communication tone: {persona['communication_tone']}",
            f"Relevant contexts: {persona['focus_tags']}",
            f"Buyer context: {persona['buyer_context']}",
            f"Emotional context: {persona['emotional_context']}",
            f"Budget tolerance: {persona['budget_tolerance']}",
            f"Technical profile: {persona['tech_savviness']}",
            f"Core objection: {persona['core_objection']}",
            f"Drop-off trigger: {persona['drop_off_trigger']}",
        )
    )


def _framework_document(framework: dict[str, str]) -> str:
    return "\n".join(
        (
            f"Source: {framework['source']}",
            f"Category: {framework['category']}",
            f"Rule: {framework['rule']}",
            f"Fix application: {framework['fix_application']}",
        )
    )


def _first_query_records(result: dict[str, Any]) -> list[dict[str, str]]:
    """Convert Chroma's nested query response into metadata records."""
    metadatas = result.get("metadatas", [[]])
    if not metadatas or not isinstance(metadatas[0], list):
        return []
    return [
        {str(key): str(value) for key, value in metadata.items()}
        for metadata in metadatas[0]
        if isinstance(metadata, dict)
    ]


def _tokenise(value: str) -> set[str]:
    return {
        token for token in re.findall(r"[a-z0-9]+", value.lower())
        if len(token) > 2 and token not in STOPWORDS
    }


def _context_route(user_input: str) -> tuple[str, dict[str, object]]:
    """Choose one operating route before semantic persona ranking.

    The deterministic route is deliberately transparent: it protects local
    service and vertical-B2B briefs from consumer-growth language, while
    allowing genuine creator/consumer ideas to surface the social loop people
    actually care about.
    """
    tokens = _tokenise(user_input)
    ranked = sorted(
        (
            (len(tokens.intersection(spec["keywords"])), route_id, spec)
            for route_id, spec in CONTEXT_ROUTES.items()
        ),
        key=lambda item: item[0],
        reverse=True,
    )
    if ranked and ranked[0][0] > 0:
        _, route_id, spec = ranked[0]
        return route_id, spec
    return "specific_market", DEFAULT_CONTEXT_ROUTE


class LocalRAGEngine:
    def __init__(self) -> None:
        if chromadb is None or Settings is None or ONNXMiniLM_L6_V2 is None:
            raise RAGUnavailableError(
                "RAG dependencies are unavailable. Install chromadb."
            )

        persona_fields = {
            "id", "name", "role", "budget_tolerance", "tech_savviness",
            "core_objection", "drop_off_trigger", "persona_type", "persona_icon",
            "emotional_context", "type_title", "core_pain_point",
            "communication_tone", "focus_tags", "buyer_context",
        }
        framework_fields = {"id", "source", "category", "rule", "fix_application"}
        self.persona_seeds = _load_records(PERSONAS_PATH, persona_fields)
        self.persona_records = _expand_persona_pool(self.persona_seeds)
        self.framework_records = _load_records(FRAMEWORKS_PATH, framework_fields)

        invalid_categories = {
            record["category"] for record in self.framework_records
        }.difference(VALID_CATEGORIES)
        if invalid_categories:
            raise RAGUnavailableError(
                f"frameworks.json uses invalid categories: {', '.join(sorted(invalid_categories))}."
            )

        VECTOR_STORE_DIR.mkdir(parents=True, exist_ok=True)
        # Managed Windows profiles can deny writes to Chroma's home-directory
        # cache. Store the model alongside the vector database instead.
        EMBEDDING_CACHE_DIR.mkdir(parents=True, exist_ok=True)
        embedding_function = ONNXMiniLM_L6_V2()
        embedding_function.DOWNLOAD_PATH = EMBEDDING_CACHE_DIR
        client = chromadb.PersistentClient(
            path=str(VECTOR_STORE_DIR),
            settings=Settings(anonymized_telemetry=False),
        )
        self.personas_col = client.get_or_create_collection(
            # v7 is a 100+ domain-contextual synthetic persona pool. A fresh
            # collection avoids mixing legacy generic profile embeddings.
            name="prudex_personas_v7",
            embedding_function=embedding_function,
            metadata={"description": "Prudex synthetic buyer and founder personas"},
        )
        self.frameworks_col = client.get_or_create_collection(
            name="prudex_frameworks_v4",
            embedding_function=embedding_function,
            metadata={"description": "Prudex validation frameworks"},
        )
        self._upsert_knowledge()

    def _upsert_knowledge(self) -> None:
        self.personas_col.upsert(
            ids=[record["id"] for record in self.persona_records],
            documents=[_persona_document(record) for record in self.persona_records],
            metadatas=self.persona_records,
        )
        self.frameworks_col.upsert(
            ids=[record["id"] for record in self.framework_records],
            documents=[_framework_document(record) for record in self.framework_records],
            metadatas=self.framework_records,
        )

    def _semantic_rank(
        self,
        user_input: str,
        *,
        category: str | None = None,
        candidates: list[dict[str, str]] | None = None,
        route_id: str | None = None,
    ) -> list[dict[str, str]]:
        """Combine vector relevance, category fit, and concept-keyword overlap.

        Chroma supplies the semantic ordering; deterministic term scoring makes
        sure explicit signals such as "enterprise", "CFO", "creator", or
        "college" cannot be washed out by a broad natural-language query.
        """
        semantic_results = _first_query_records(
            self.personas_col.query(
                query_texts=[user_input.strip()],
                n_results=len(self.persona_records),
                include=["metadatas"],
            )
        )
        semantic_rank = {
            record["id"]: index
            for index, record in enumerate(semantic_results)
        }
        query_tokens = _tokenise(user_input)
        resolved_route_id, route = _context_route(user_input)
        if route_id is not None:
            resolved_route_id = route_id
            route = CONTEXT_ROUTES.get(route_id, DEFAULT_CONTEXT_ROUTE)
        category_terms = CATEGORY_TERMS.get(category or "", frozenset())
        pool = candidates if candidates is not None else self.persona_records

        def score(record: dict[str, str]) -> tuple[float, str]:
            profile_tokens = _tokenise(" ".join((
                record["role"], record["type_title"], record["focus_tags"],
                record["buyer_context"], record["core_pain_point"],
                record["core_objection"], record["drop_off_trigger"],
            )))
            # Preserve the vector result as the primary signal while giving
            # explicit business terms a meaningful, transparent boost.
            vector_score = max(0, len(self.persona_records) - semantic_rank.get(record["id"], len(self.persona_records))) * 2.0
            lexical_score = len(query_tokens.intersection(profile_tokens)) * 4.0
            category_score = len(category_terms.intersection(profile_tokens)) * 1.75
            seed_id = record.get("seed_id", record["id"])
            intent_score = sum(
                boost
                for required_terms, persona_ids, boost in INTENT_PERSONA_BOOSTS
                if seed_id in persona_ids and required_terms.intersection(query_tokens)
            )
            affinity_score = PERSONA_CATEGORY_AFFINITY.get(category or "", {}).get(seed_id, 0.0)
            lens_id = record["id"].rsplit("__", 1)[-1]
            route_score = 72.0 if lens_id in route["lenses"] else -8.0
            # A selected route must materially influence retrieval, not only
            # prompt wording. This score keeps the 10–15-person panel coherent.
            return (vector_score + lexical_score + category_score + intent_score + affinity_score + route_score, record["id"])

        return sorted(pool, key=score, reverse=True)

    def select_persona_panel(self, user_input: str, limit: int = 15) -> list[dict[str, str]]:
        """Return a diverse 10–15 person panel for the full business brief."""
        if not 10 <= limit <= 15:
            raise ValueError("Persona panel size must be between 10 and 15.")
        panel: list[dict[str, str]] = []
        used_seeds: set[str] = set()
        route_id, _ = _context_route(user_input)
        for persona in self._semantic_rank(user_input, route_id=route_id):
            seed_id = persona.get("seed_id", persona["id"])
            if seed_id in used_seeds:
                continue
            panel.append(persona)
            used_seeds.add(seed_id)
            if len(panel) == limit:
                break
        return panel

    def get_persona_assignments(self, user_input: str, panel_size: int = 15) -> dict[str, list[dict[str, str]]]:
        """Allocate five non-overlapping profiles to each fixed pillar."""
        route_id, _ = _context_route(user_input)
        panel = self.select_persona_panel(user_input, panel_size)
        remaining = list(panel)
        assignments: dict[str, list[dict[str, str]]] = {}
        # Allocate the price and delivery gatekeepers first. Otherwise a broad
        # B2B query can let an enterprise/CFO profile be consumed by the
        # desirability branch before its natural decision context is reached.
        for category in ("Viability", "Feasibility", "Desirability"):
            ranked = self._semantic_rank(
                user_input,
                category=category,
                candidates=remaining,
                route_id=route_id,
            )
            assignments[category] = ranked[:5]
            assigned_ids = {persona["id"] for persona in assignments[category]}
            remaining = [persona for persona in remaining if persona["id"] not in assigned_ids]
        return assignments

    def get_relevant_context(
        self,
        user_input: str,
        category: str,
        personas: list[dict[str, str]] | None = None,
    ) -> RelevantContext:
        if category not in VALID_CATEGORIES:
            raise ValueError(f"Unsupported validation category: {category}")
        route_id, route = _context_route(user_input)
        query = f"{route['label']} | {category} validation for this business:\n{user_input.strip()}"
        selected_personas = personas if personas is not None else self._semantic_rank(
            query,
            category=category,
            route_id=route_id,
        )[:5]
        frameworks = _first_query_records(
            self.frameworks_col.query(
                query_texts=[query],
                n_results=1,
                where={"category": category},
                include=["metadatas"],
            )
        )
        return RelevantContext(
            category=category,
            personas=selected_personas[:5],
            framework=frameworks[0] if frameworks else None,
            route_label=str(route["label"]),
            route_instruction=str(route["instruction"]),
        )


_engine: LocalRAGEngine | None = None
_engine_lock = Lock()


def get_persona_assignments(user_input: str, panel_size: int = 15) -> dict[str, list[dict[str, str]]]:
    """Select a 10–15 person semantic panel and allocate fixed-pillar groups."""
    global _engine
    if _engine is None:
        with _engine_lock:
            if _engine is None:
                _engine = LocalRAGEngine()
    return _engine.get_persona_assignments(user_input, panel_size)


def get_relevant_context(
    user_input: str,
    category: str,
    personas: list[dict[str, str]] | None = None,
) -> RelevantContext:
    """Retrieve one framework plus the semantically allocated pillar panel."""
    global _engine
    if _engine is None:
        with _engine_lock:
            if _engine is None:
                _engine = LocalRAGEngine()
    return _engine.get_relevant_context(user_input, category, personas)
