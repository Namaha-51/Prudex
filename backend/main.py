from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, ValidationError, ValidationInfo, model_validator
import json
import math
import re
import requests
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Literal
from uuid import uuid4

from case_engine import CaseMatch, evidence_packet, find_lookalikes
from competitor_pool import HABIT as TIER_HABIT, MNC as TIER_MNC, SECTOR_META, STARTUP as TIER_STARTUP, TIERS as COMPETITOR_TIERS, TRAD as TIER_TRAD
import domain_intent
from market_scoring import (
    TIER_LABELS,
    brief_quality,
    TRADITIONAL_SECTORS,
    detect_sector,
    india_warning,
    market_read,
    unclear_idea,
)
from rag_engine import (
    RAGUnavailableError,
    RelevantContext,
    get_persona_assignments,
    get_relevant_context,
)

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://localhost:3001"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

VALID_TYPES = {
    "concept", "market", "competitor", "risk", "bottleneck",
    "customer_insight", "opportunity", "projection", "cost",
}
VALID_NODE_TYPES = {"core", "icp", "trade_off", "drop_off", "solution"}
BRANCH_NODE_TYPES = ("market", "projection", "opportunity")
EVIDENCE_TAGS = ("[A]", "[B]", "[C]")
FORBIDDEN_VISIBLE_BRANCH_LABELS = frozenset({
    "customer desirability", "commercial viability", "operational feasibility",
    "market analysis", "business opportunity", "growth strategy",
    "a brief-specific branch title", "brief-specific branch title",
    "same brief-specific title",
})
PERSONA_FIX_PATTERN = re.compile(
    r"^[A-Z][A-Za-z .'-]+\s*\([^)]+\):\s*.+\s+(?:FIX|SUGGESTED SOLUTION):\s*.+$",
    re.DOTALL,
)
PERSONA_IDENTITY_PATTERN = re.compile(
    r"^[A-Z][A-Za-z .'-]+\s*\([^)]+\):",
)
ROOT_RELATIONSHIPS = ("defines target", "forces trade-off", "triggers objection")
REACTION_RELATIONSHIPS = (
    "triggers objection", "unlocks win", "forces trade-off",
    "causes drop-off", "triggers objection", "causes drop-off",
)
OUTCOME_RELATIONSHIPS = (
    "requires pivot", "unlocked via", "requires pivot",
    "mitigated by", "requires pivot", "solved by",
)
SEMANTIC_TEMPLATE_EVASION_ERROR = (
    "Semantic Template Evasion Detected. You are repeating suffixes or sentence structures. "
    "Generate entirely unique, domain-specific sentences."
)

# These are generic sentence shells, not domain language.  They are deliberately
# narrow: shared operational benchmarks are legitimate when the same physical
# constraint is being discussed from different angles.
GENERIC_TEMPLATE_PATTERNS = (
    r"\bobserve the live\b",
    r"\bwith one icp\b",
    r"\brun a paid or operational test\b",
    r"\bstop expansion if\b",
    r"\bcurated .{0,80}? incumbent with a calculated competitive strength proxy\b",
    r"\bcontain the .{0,80}? incident that inflates\b",
    r"\bmap (?:the )?.{0,80}? trigger(?:,|\s)+(?:owner|owner and)\b",
    r"\btreat .{0,80}? as the explicit release gate\b",
    r"\bset a founder owned threshold\b",
    r"\bis a governing metric\b",
)

# Keep a separate expression because a quantified, domain-named limit can be
# useful, while an unqualified instruction to merely "establish a threshold"
# is filler.  The explicitly banned "domain-specific release threshold"
# remains boilerplate even when a model appends a number to evade the rule.
GENERIC_THRESHOLD_PATTERN = re.compile(
    r"\b(?:establish|define|create|set)\s+(?:a|the)?\s*"
    r"(?P<qualifier>(?:(?:domain[- ]specific|release)\s+)*)threshold\b"
)

# Stage 3 receives a concrete structural target instead of an abstract
# diversity instruction. These examples are intentionally from the same
# operating domain but use different verbs, evidence, owners, and clocks.
GRAPH_SOLUTION_FEW_SHOT = """FEW-SHOT REFERENCE — COPY THE QUALITY, NOT THE WORDING:

Example 1 — node: "Idle Driver Hours"
{
  "suggested_solution": [
    "Implement a geofencing trigger to pause dispatcher allocation if a driver remains idle at a charging station for over 15 minutes.",
    "Run a 2-week pilot offering a flat ₹50 incentive for drivers who maintain an idle-time ratio below 10% during peak hours.",
    "Audit the battery degradation logs for drivers with consistently high idle times to check for correlation."
  ]
}

Example 2 — node: "Cash Settlement Dispute"
{
  "suggested_solution": [
    "Mandate an automated daily ledger reconciliation before the driver can accept the first dispatch of the next day.",
    "Shift from weekly bulk payouts to dynamic T+1 settlements for high-performing drivers to reduce dispute backlogs.",
    "Review the escalation matrix for COD failures to ensure no dispute remains unresolved for more than 48 hours."
  ]
}

Notice how the examples above do NOT use repetitive structures like "At audit marker X" or "Before hand-off Y". They use completely different verbs, sentence structures, and operational focuses. You MUST match this level of structural diversity and specificity.

The examples provided above are for a Logistics company. DO NOT copy the logistics context. Your generated solutions MUST strictly obey the physical laws and metrics of the current classified domain (e.g., use "Billable Hours" and "Compliance" for Legal SaaS, not "Driver Idle Time"). Focus ONLY on matching the structural diversity of the examples."""
class GraphRequest(BaseModel):
    prompt: str
    # The user's answer to a clarifying question: one of the 12 domains.
    domain_choice: str | None = None


class ClarificationNeeded(Exception):
    """Raised when the domain pick is not confident enough to build a board."""

    def __init__(self, payload: dict) -> None:
        super().__init__(payload.get("question", "clarification needed"))
        self.payload = payload


class StructuredBusinessInput(BaseModel):
    concept: str
    target_user: str
    core_problem: str
    expected_price_point: str
    acquisition_channel: str


class NodeChatRequest(BaseModel):
    node: dict
    user_message: str
    idea: str = ""
    history: list[dict] = []


class LiveIntelRequest(BaseModel):
    """Focused telemetry request emitted whenever a founder opens a board node."""

    node: dict
    idea: str = ""
    active_nodes: list[dict] = Field(default_factory=list, max_length=28)


class LiveIntelEvent(BaseModel):
    code: str
    severity: str = Field(pattern="^(warning|watch|positive)$")
    source: str
    message: str


class LiveIntelResponse(BaseModel):
    status: str = Field(pattern="^(active|watch|warning)$")
    headline: str
    events: list[LiveIntelEvent] = Field(min_length=1, max_length=3)
    generated_at: str


class MarketOracleRequest(BaseModel):
    """Board-wide question; deliberately separate from the persona endpoint."""

    idea: str
    graph: dict
    user_message: str
    history: list[dict] = Field(default_factory=list, max_length=10)


class GraphNode(BaseModel):
    """A compact canvas title plus text reserved for the click-to-expand UI."""

    id: str
    node_title: str
    label: str
    node_verdict: str
    type: str
    node_type: str
    sentiment_type: str = Field(pattern="^(red|green)$")
    node_status: Literal["GREEN", "RED", "GREY"]
    problem_statement: str
    detailed_analysis: str
    summary: str = ""
    metric: str = ""
    persona_name: str = ""
    persona_type: str = ""
    persona_profiles: list[str] = Field(default_factory=list, max_length=3)
    persona_icon: str = ""
    first_person_sentiment: str = ""
    suggested_solution: str
    source_tag: str = "Established startup books"
    level: int

    @model_validator(mode="before")
    @classmethod
    def normalise_solution_array(cls, value: object) -> object:
        """Accept Stage 3's JSON-array form without changing the canvas API."""
        if not isinstance(value, dict) or not isinstance(value.get("suggested_solution"), (list, tuple)):
            return value
        node = dict(value)
        node["suggested_solution"] = serialise_suggested_solution(node["suggested_solution"])
        return node

    @model_validator(mode="after")
    def reject_canned_solution(self) -> "GraphNode":
        """Reject literal and suffix-level Mad-Libs phrasing before a node enters the board."""
        solution = normalise_solution_text(self.suggested_solution)
        canned_phrases = (
            "observe the live",
            "with one icp",
            "run a paid or operational test",
            "stop expansion if",
        )
        steps = solution_steps(self.suggested_solution)
        if (
            any(phrase in solution for phrase in canned_phrases)
            or len({normalise_solution_text(step) for step in steps}) != len(steps)
        ):
            raise ValueError(
                "Boilerplate template detected. You must generate uniquely tailored tactical advice based on Lenny's Newsletter and High Growth Handbook."
            )
        if contains_banned_semantic_template(self.suggested_solution) or repeated_terminal_suffix_detected(steps):
            raise ValueError(SEMANTIC_TEMPLATE_EVASION_ERROR)
        return self


class BranchRootNode(BaseModel):
    """The LLM-owned executive narrative at the top of one branch."""

    id: str
    label: str
    type: str
    detailed_analysis: str = ""
    summary: str = ""
    metric: str = ""
    level: int

    @model_validator(mode="before")
    @classmethod
    def provide_missing_executive_summary(
        cls, value: object, info: ValidationInfo
    ) -> object:
        """Keep a missing 8B-model field from becoming a frontend failure."""
        if not isinstance(value, dict):
            return value

        node = dict(value)
        detailed_analysis = str(node.get("detailed_analysis") or "").strip()
        if detailed_analysis:
            return node

        context = info.context or {}
        concept = str(context.get("sanitized_concept") or "the business concept").strip()
        category = str(context.get("category") or "business").strip().lower()
        node["detailed_analysis"] = (
            f"Synthesized analysis for {concept}. "
            f"The {category} case requires founder review before a decision."
        )
        return node


class GraphEdge(BaseModel):
    source: str
    target: str
    relationship: str


class FounderPlaybook(BaseModel):
    """Dense founder operating plan with compact visual summaries."""

    investment_thesis: str
    zero_to_one_moves: list["TacticalMove"] = Field(min_length=4, max_length=6)
    shoe_dog_execution: list["TacticalMove"] = Field(min_length=4, max_length=6)
    metrics: list["PlaybookMetric"] = Field(min_length=8, max_length=12)
    first_30_days: list[str] = Field(min_length=6, max_length=10)
    failure_conditions: list[str] = Field(min_length=4, max_length=8)
    capital_discipline: str
    core_kpis: list[str] = Field(min_length=6, max_length=6)
    hard_data_metrics: list[str] = Field(min_length=6, max_length=6)
    tactical_execution: list[str] = Field(min_length=6, max_length=6)
    mvp_definition: str = ""
    north_star_metric: str = ""
    cheat_sheet_notes: list[str] = Field(default_factory=list, max_length=6)

    @model_validator(mode="after")
    def reject_raw_input_copy_paste(self, info: ValidationInfo) -> "FounderPlaybook":
        """Force synthesized, numerical, non-repetitive founder guidance."""
        context = info.context or {}
        raw_fragments = context.get("raw_brief_fragments") or []
        for value in [*self.tactical_execution, *self.core_kpis]:
            if contains_raw_brief_substring(value, raw_fragments):
                raise ValueError(
                    "Raw input copy-pasting detected. You must SYNTHESIZE and ABSTRACT into professional metrics."
                )
        text_groups = (
            self.core_kpis,
            self.hard_data_metrics,
            self.tactical_execution,
            self.first_30_days,
            self.failure_conditions,
            [move.action for move in [*self.zero_to_one_moves, *self.shoe_dog_execution]],
            [metric.test_boundary for metric in self.metrics],
        )
        if any(semantic_template_evasion_detected(group) for group in text_groups):
            raise ValueError(SEMANTIC_TEMPLATE_EVASION_ERROR)
        numeric_kpis = [*self.core_kpis, *self.hard_data_metrics, *[metric.test_boundary for metric in self.metrics]]
        if any(not contains_explicit_numeric_benchmark(value) for value in numeric_kpis):
            raise ValueError(
                "FounderPlaybook KPIs must contain explicit numerical founder test thresholds, units, or time horizons."
            )
        return self


class TacticalMove(BaseModel):
    sequence: int = Field(ge=1, le=12)
    methodology: Literal["ZERO_TO_ONE", "SHOE_DOG"]
    action: str
    operating_detail: str
    success_signal: str
    failure_trigger: str


class PlaybookMetric(BaseModel):
    metric: str
    test_boundary: str
    cadence: str
    owner: str
    why_it_matters: str


class SentimentResponse(BaseModel):
    persona: str
    response: str
    source: str


class IndianPersona(BaseModel):
    """One distinct voice in the Indian market simulator, independent of graph nodes."""

    id: str
    name: str
    designation: str
    market_importance: str
    verdict: str
    sentiment: Literal["POSITIVE", "CYNICAL", "SKEPTICAL", "NEGATIVE", "NEUTRAL"]
    purchasing_power_tier: Literal[
        "VALUE_CONSTRAINED", "MASS_MARKET", "ASPIRATIONAL", "AFFLUENT", "ENTERPRISE_BUDGET"
    ]
    segment_type: Literal["CONSUMER", "B2B"]
    city: str
    state_or_region: str
    verdict_structure_id: str
    source: str
    # Segment grounding (empty on boards saved before segment-based personas).
    segment: str = ""
    situation: str = ""
    current_workaround: str = ""
    current_spend: str = ""
    switching_trigger: str = ""
    deal_breaker: str = ""
    evidence_basis: str = ""
    personality_type: str = ""
    personality_trait: str = ""
    top_issue: str = ""
    would_win_me: str = ""


class RedditInsight(BaseModel):
    thread: str
    insight: str
    source: str


class MarketSentiment(BaseModel):
    """The ten most relevant ICPs selected from the 100-profile retrieval pool."""

    personas: list[IndianPersona] = Field(min_length=10, max_length=60)
    consumer_responses: list[SentimentResponse] = Field(min_length=10, max_length=60)
    reddit_insights: list[RedditInsight] = Field(default_factory=list, min_length=3, max_length=6)

    @model_validator(mode="after")
    def enforce_market_simulator_diversity(self) -> "MarketSentiment":
        expected = len(self.personas)
        if len(self.consumer_responses) != expected:
            raise ValueError("Every persona needs exactly one consumer response.")
        if len({persona.id.lower() for persona in self.personas}) != expected:
            raise ValueError("ICP selection must contain ten unique IDs.")
        if len({persona.name.lower() for persona in self.personas}) != expected:
            raise ValueError("ICP selection must contain ten unique names.")
        surnames = {
            re.findall(r"[A-Za-z]+", persona.name)[-1].lower()
            for persona in self.personas
            if re.findall(r"[A-Za-z]+", persona.name)
        }
        if len(surnames) != expected:
            raise ValueError("ICP selection cannot reuse a surname.")
        if len({persona.designation.lower() for persona in self.personas}) != expected:
            raise ValueError("ICP selection must contain ten unique designations.")
        if len({normalise_title_text(persona.verdict) for persona in self.personas}) != expected:
            raise ValueError("ICP selection cannot repeat a verdict.")
        if len({persona.verdict_structure_id.lower() for persona in self.personas}) != expected:
            raise ValueError("ICP verdicts must use ten distinct sentence structures.")
        verdict_openings = {
            " ".join(normalise_title_text(persona.verdict).split()[:6])
            for persona in self.personas
        }
        if len(verdict_openings) != expected:
            raise ValueError("ICP verdicts cannot reuse an opening template.")
        return self


class CompetitorProfile(BaseModel):
    """A specific incumbent or substitute in the founder's decision set."""

    name: str
    category: Literal["DIRECT", "INDIRECT", "LOCAL_ALTERNATIVE"]
    market: Literal["INDIA"]
    alternative_type: Literal["INDIAN_STARTUP", "LOCAL_WORKFLOW", "UNORGANISED_ALTERNATIVE", "GLOBAL_INCUMBENT"]
    competitive_pressure: str
    # `recent_product_or_market_move` is retained for persisted clients.  New
    # payloads use `current_signal` for the concise founder field-check shown
    # in the UI and mirror it into the legacy field.
    current_signal: str = ""
    recent_product_or_market_move: str
    india_relevance: str
    evidence_status: Literal["SOURCE_LINKED", "HYPOTHESIS"]
    evidence_source: str
    evidence_url: str = ""
    # Four-tier competitor view (competitor_pool.py): MNC_INCUMBENT,
    # TRADITIONAL_BUSINESS, LOCAL_HABIT or STARTUP. Empty on older payloads.
    tier: str = ""
    strength: int | None = None
    what_it_does: str = ""
    matched_to_brief: bool = False

    @model_validator(mode="after")
    def reject_competitor_templates(self) -> "CompetitorProfile":
        if any(
            contains_banned_semantic_template(value)
            for value in (
                self.competitive_pressure,
                self.current_signal,
                self.recent_product_or_market_move,
                self.india_relevance,
            )
        ):
            raise ValueError(SEMANTIC_TEMPLATE_EVASION_ERROR)
        pressure_sentences = semantic_atoms(self.competitive_pressure)
        if not 1 <= len(pressure_sentences) <= 2:
            raise ValueError("Competitor pressure must be a unique one- or two-sentence VC threat analysis.")
        if self.current_signal:
            signal_sentences = semantic_atoms(self.current_signal)
            signal_words = self.current_signal.split()
            if len(signal_sentences) != 1 or not 6 <= len(signal_words) <= 42:
                raise ValueError(
                    "Competitor current_signal must be one concise, natural founder field-verification sentence."
                )
        return self


# Compatibility alias retained for existing integrations and persisted payloads.
NamedCompetitor = CompetitorProfile


class IndiaMarketGrounding(BaseModel):
    id: str
    source_family: Literal["YC", "INC42", "LOCAL_WORKFLOW", "FOUNDER_RESEARCH"]
    source_reference: str
    source_url: str = ""
    claim_or_research_angle: str
    evidence_status: Literal["SOURCE_LINKED", "HYPOTHESIS"]


class ForesightTimeline(BaseModel):
    months_down_the_line: str
    years_down_the_line: str
    decades_down_the_line: str


class CompetitorForesight(BaseModel):
    """The standalone, deliberately blunt competitive outlook for the board."""

    named_competitors: list[CompetitorProfile] = Field(min_length=3, max_length=12)
    market_grounding: list[IndiaMarketGrounding] = Field(min_length=3, max_length=8)
    incumbent_strength: int = Field(ge=0, le=100)
    category_density: int = Field(ge=0, le=100)
    saturation_index: int = Field(ge=0, le=100)
    saturation_formula: str
    standout_wedge: str
    foresight_timeline: ForesightTimeline
    # Closest real companies (YC directory) with factual outcomes and links.
    real_cases: list[dict] = Field(default_factory=list)
    # How much to trust the scores above, computed from this brief's evidence
    # (market_scoring.compute_scores). Unknown evidence defaults to low.
    confidence: int = Field(default=20, ge=0, le=100)
    evidence_level: Literal["low", "medium", "high"] = "low"
    evidence_note: str = "Scores were not computed from brief evidence; treat them as a rough guess."
    evidence_counts: dict = Field(default_factory=dict)
    sector: str = ""
    sector_label: str = ""
    # Durability read: {"score": int, "note": str}.
    durability: dict = Field(default_factory=dict)
    # Plain timeline: {"year_1": str, "year_5": str, "year_10_plus": str}.
    timeline_plain: dict = Field(default_factory=dict)

    @model_validator(mode="after")
    def enforce_india_grounding(self) -> "CompetitorForesight":
        source_families = {entry.source_family for entry in self.market_grounding}
        if not {"YC", "INC42", "LOCAL_WORKFLOW"}.issubset(source_families):
            raise ValueError("Competitor foresight must include YC, Inc42, and local-workflow research lanes.")
        generic_giants = {"google", "microsoft", "google workspace", "microsoft excel"}
        if self.named_competitors and all(entry.name.lower() in generic_giants for entry in self.named_competitors):
            raise ValueError("Competitor foresight cannot be a generic global-giant-only list.")
        if not any(entry.alternative_type in {"INDIAN_STARTUP", "LOCAL_WORKFLOW", "UNORGANISED_ALTERNATIVE"} for entry in self.named_competitors):
            raise ValueError("Competitor foresight needs an Indian startup or local operating alternative.")
        if any(entry.evidence_status == "SOURCE_LINKED" and not entry.evidence_url for entry in self.named_competitors):
            raise ValueError("Source-linked competitor claims require a direct evidence URL.")
        expected_saturation = round((self.incumbent_strength * 0.5) + (self.category_density * 0.5))
        if self.saturation_index != expected_saturation:
            raise ValueError("Saturation index must equal the weighted incumbent-strength and category-density score.")
        competitor_copy = [
            *[entry.competitive_pressure for entry in self.named_competitors],
            *[entry.current_signal for entry in self.named_competitors if entry.current_signal],
            *[entry.recent_product_or_market_move for entry in self.named_competitors],
            *[entry.india_relevance for entry in self.named_competitors],
        ]
        if semantic_template_evasion_detected(competitor_copy):
            raise ValueError(SEMANTIC_TEMPLATE_EVASION_ERROR)
        return self


class DomainPhysics(BaseModel):
    """The non-negotiable economic laws inherited by every downstream stage."""

    domain: Literal[
        "QUICK_COMMERCE", "B2B_SAAS", "MARKETPLACE", "HARDWARE_CAPEX",
        "DEEPTECH", "CONSUMER_SOCIAL", "HYPERLOCAL_LOGISTICS", "D2C_BRAND",
        "FINTECH", "HEALTHTECH", "EDTECH", "GENERAL_BUSINESS",
    ]
    customer_mode: Literal["B2B", "B2C", "MULTI_SIDED"]
    business_model: str
    unit_economic_law: str
    primary_constraint: str
    friction_lenses: list[str] = Field(min_length=3, max_length=6)
    metric_lenses: list[str] = Field(min_length=4, max_length=8)
    competitor_lenses: list[str] = Field(min_length=2, max_length=5)
    forbidden_mechanics: list[str] = Field(min_length=2, max_length=5)
    classification_rationale: str
    # competitor_pool sector (e.g. AGRI_DAIRY) behind the domain, if any.
    sector: str = ""
    sector_label: str = ""


class WarRoomPayload(BaseModel):
    domain_physics: DomainPhysics
    nodes: list[GraphNode]
    edges: list[GraphEdge]
    board_summary: FounderPlaybook
    market_sentiment: MarketSentiment
    competitor_foresight: CompetitorForesight
    # Plain notices shown as a banner (e.g. the India-only warning).
    warnings: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def enforce_cross_node_physics(self) -> "WarRoomPayload":
        """Reject malformed graph physics, boilerplate, and unsafe persona assignment."""
        persona_by_name = {persona.name: persona for persona in self.market_sentiment.personas}
        red_sentiments = {"CYNICAL", "SKEPTICAL", "NEGATIVE"}
        node_by_id = {node.id: node for node in self.nodes}
        if len(node_by_id) != len(self.nodes):
            raise ValueError("Graph nodes must have unique IDs.")
        if {node.level for node in self.nodes} != {1, 2, 3, 4}:
            raise ValueError("The war-room graph must contain exactly four levels.")
        roots = [node for node in self.nodes if node.level == 1]
        if {node.node_title for node in roots} != {
            "Commercial Viability", "Customer Desirability", "Operational Feasibility",
        } or len(roots) != 3:
            raise ValueError("Level 1 must contain exactly the three required pillars.")
        expected_status = {1: "GREY", 2: "GREY", 3: "GREEN", 4: "RED"}
        if any(node.node_status != expected_status[node.level] for node in self.nodes):
            raise ValueError("Graph node status must follow GREY, GREY, GREEN, RED level physics.")
        parents = {node.id: 0 for node in self.nodes}
        children = {node.id: [] for node in self.nodes}
        for edge in self.edges:
            source = node_by_id.get(edge.source)
            target = node_by_id.get(edge.target)
            if source is None or target is None:
                raise ValueError("Graph edges must reference known nodes.")
            if target.level != source.level + 1:
                raise ValueError("Graph edges must connect adjacent levels only.")
            parents[target.id] += 1
            children[source.id].append(target.id)
        if any(len(targets) > 3 for targets in children.values()):
            raise ValueError("The war-room graph permits at most three branches per node.")
        if any(parents[node.id] != 0 for node in roots) or any(
            parents[node.id] != 1 for node in self.nodes if node.level > 1
        ):
            raise ValueError("Each non-root graph node must have exactly one parent.")
        seen_solutions: list[str] = []
        phrase_counts = {phrase: 0 for phrase in ("observe the live", "with one icp", "run a paid or operational test", "stop expansion if")}
        for node in self.nodes:
            fingerprint = normalise_solution_text(node.suggested_solution)
            if any(solutions_share_boilerplate(node.suggested_solution, earlier) for earlier in seen_solutions):
                raise ValueError(
                    "Boilerplate template detected. You must generate uniquely tailored tactical advice based on Lenny's Newsletter and High Growth Handbook."
                )
            seen_solutions.append(node.suggested_solution)
            for phrase in phrase_counts:
                phrase_counts[phrase] += int(phrase in fingerprint)
            if node.level == 4 and node.node_status == "RED":
                assigned = node.persona_profiles or ([node.persona_name] if node.persona_name else [])
                if not assigned:
                    raise ValueError("RED implementation frictions require a skeptical, cynical, or negative ICP.")
                for name in assigned:
                    persona = persona_by_name.get(name)
                    if persona is None or persona.sentiment not in red_sentiments:
                        raise ValueError("RED implementation frictions may only use CYNICAL, SKEPTICAL, or NEGATIVE ICPs.")
        if any(count > 1 for count in phrase_counts.values()):
            raise ValueError(
                "Boilerplate template detected. You must generate uniquely tailored tactical advice based on Lenny's Newsletter and High Growth Handbook."
            )
        all_tactical_bullets = [
            bullet for node in self.nodes for bullet in solution_steps(node.suggested_solution)
        ]
        if repeated_terminal_suffix_detected(all_tactical_bullets):
            raise ValueError(SEMANTIC_TEMPLATE_EVASION_ERROR)
        return self


# Backwards-compatible name used by older helper functions and integrations.
BoardSummary = FounderPlaybook


# Compatibility alias for integrations that still import GraphResponse.
GraphResponse = WarRoomPayload


def clean_text(value: object, limit: int) -> str:
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    return text[:limit]


def serialise_suggested_solution(value: object, limit: int = 1400) -> str:
    """Convert Stage 3's list output into the numbered Markdown the canvas uses."""
    if isinstance(value, (list, tuple)):
        steps = [
            clean_text(item, 420)
            for item in value
            if isinstance(item, str) and clean_text(item, 420)
        ]
        return "\n".join(f"{index}. {step}" for index, step in enumerate(steps, start=1))[:limit]

    raw = str(value or "").replace("\r\n", "\n").replace("\r", "\n")
    lines = [
        re.sub(r"^\s*(?:[-*]|\d+[.)])\s*", "", line).strip()
        for line in raw.split("\n")
        if line.strip()
    ]
    if len(lines) > 1:
        return "\n".join(
            f"{index}. {clean_text(line, 420)}"
            for index, line in enumerate(lines, start=1)
        )[:limit]
    return clean_text(raw, limit)


def normalise_solution_text(value: object) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", str(value or "").lower()))


def solution_steps(value: object) -> list[str]:
    lines = serialise_suggested_solution(value).replace("\r", "").split("\n")
    parsed = [re.sub(r"^\s*(?:[-*]|\d+[.)])\s*", "", line).strip() for line in lines if line.strip()]
    return parsed or [str(value or "").strip()]


def semantic_atoms(value: object) -> list[str]:
    """Split list bullets and sentences without treating decimal thresholds as boundaries."""
    atoms: list[str] = []
    for step in solution_steps(value):
        atoms.extend(
            fragment.strip()
            for fragment in re.split(r"(?<=[.!?])\s+(?=[A-Z0-9])", step)
            if fragment.strip()
        )
    return atoms


def normalized_template_tokens(value: object) -> list[str]:
    """Normalize wording and numeric variations before comparing template signatures."""
    return ["<num>" if token.isdigit() else token for token in normalise_solution_text(value).split()]


def generic_template_marker(value: object) -> str:
    """Return a stable marker only for known generic prose shells.

    This intentionally does *not* fingerprint arbitrary language.  The same
    quantified operational constraint can correctly appear in a KPI, an
    operating instruction, and a competitor comparison without becoming a
    template violation.
    """
    normalized = " ".join(normalized_template_tokens(value))
    for index, pattern in enumerate(GENERIC_TEMPLATE_PATTERNS):
        if re.search(pattern, normalized):
            return f"generic-pattern-{index}"
    threshold_match = GENERIC_THRESHOLD_PATTERN.search(normalized)
    if threshold_match and (
        threshold_match.group("qualifier").strip()
        or not contains_explicit_numeric_benchmark(value)
    ):
        return "generic-threshold-instruction"
    return ""


def repeated_terminal_suffix_detected(values: object, repeat_limit: int = 3) -> bool:
    """Compatibility check that now flags only repeated generic boilerplate.

    Previous versions compared every 5–7-word suffix.  That turned valid
    domain metrics such as a route-throughput target into false positives and
    rewarded awkward paraphrasing.  Preserve the public helper, but limit it
    to the generic shells this pipeline actually forbids.
    """
    if not isinstance(values, (list, tuple, set)):
        return False
    marker_counts: dict[str, int] = {}
    for value in values:
        entry_markers = {
            marker
            for atom in semantic_atoms(value)
            if (marker := generic_template_marker(atom))
        }
        for marker in entry_markers:
            marker_counts[marker] = marker_counts.get(marker, 0) + 1
    return any(count >= repeat_limit for count in marker_counts.values())


def semantic_template_evasion_detected(values: object, repeat_limit: int = 3) -> bool:
    """Reject known boilerplate, while allowing legitimate shared metrics.

    `repeat_limit` remains part of the helper signature for callers from the
    earlier strict implementation.  A known generic shell is rejected on first
    use; repeating it merely makes the failure more obvious.  Ordinary 5–7-word
    overlaps are deliberately ignored.
    """
    if not isinstance(values, (list, tuple, set)):
        return bool(generic_template_marker(values))
    return any(generic_template_marker(atom) for value in values for atom in semantic_atoms(value))


def contains_banned_semantic_template(value: object) -> bool:
    """Block only named generic boilerplate families, not domain-specific copy."""
    if isinstance(value, (list, tuple, set)):
        return any(contains_banned_semantic_template(item) for item in value)
    return bool(generic_template_marker(value))


def contains_explicit_numeric_benchmark(value: object) -> bool:
    """A KPI without a written numeral is a placeholder, not a founder test threshold."""
    return bool(re.search(r"\d", str(value or "")))


def contains_raw_brief_substring(value: object, raw_fragments: object, minimum_characters: int = 31) -> bool:
    """Find a meaningful contiguous raw-brief copy without punishing common terms."""
    candidate = normalise_solution_text(value)
    if not candidate or not isinstance(raw_fragments, (list, tuple)):
        return False
    for fragment in raw_fragments:
        raw = normalise_solution_text(fragment)
        if len(raw) < minimum_characters:
            continue
        if raw in candidate:
            return True
        words = raw.split()
        for start in range(len(words)):
            phrase: list[str] = []
            for word in words[start:]:
                phrase.append(word)
                joined = " ".join(phrase)
                if len(joined) >= minimum_characters and joined in candidate:
                    return True
    return False


def solutions_share_boilerplate(left: object, right: object) -> bool:
    """Catch rewritten Mad-Libs answers while allowing genuinely different domain actions."""
    left_normalized = normalise_solution_text(left)
    right_normalized = normalise_solution_text(right)
    if not left_normalized or not right_normalized:
        return False
    if left_normalized == right_normalized:
        return True
    left_steps = {normalise_solution_text(step) for step in solution_steps(left)}
    right_steps = {normalise_solution_text(step) for step in solution_steps(right)}
    left_steps.discard("")
    right_steps.discard("")
    if len(left_steps & right_steps) >= 2:
        return True
    # A 24-token copied run identifies a lifted sentence without rejecting
    # distinct operating advice that naturally shares a metric or control.
    left_tokens = left_normalized.split()
    right_tokens = right_normalized.split()
    if len(left_tokens) >= 24 and len(right_tokens) >= 24:
        left_ngrams = {tuple(left_tokens[index:index + 24]) for index in range(len(left_tokens) - 23)}
        right_ngrams = {tuple(right_tokens[index:index + 24]) for index in range(len(right_tokens) - 23)}
        if left_ngrams & right_ngrams:
            return True
    overlap = len(set(left_tokens) & set(right_tokens)) / max(1, len(set(left_tokens) | set(right_tokens)))
    # The dedicated suffix validator catches template families across the board;
    # reserve pairwise overlap for almost verbatim cloned answers.
    return overlap >= 0.96


def compact_label(value: object, fallback: str = "Decision Signal") -> str:
    """Keep canvas labels scannable even when a model returns a sentence."""
    words = re.findall(r"[^\s]+", clean_text(value, 120))
    if len(words) < 2:
        words = re.findall(r"[^\s]+", fallback)
    return " ".join(words[:3])


def detail_text(value: object, summary: object, metric: object) -> str:
    """Normalise the click-to-expand narrative without leaking it onto canvas."""
    explicit_detail = clean_text(value, 1400)
    if explicit_detail:
        return explicit_detail
    parts = [clean_text(summary, 700), clean_text(metric, 700)]
    return clean_text(" ".join(part for part in parts if part), 1400) or (
        "This signal needs a closer review before it informs a business decision."
    )


def classify_node_type(value: object, level: int, graph_type: str) -> str:
    """Translate analysis semantics into the visual board's sticky-note type."""
    requested = clean_text(value, 32).lower().replace("-", "_").replace(" ", "_")
    if requested in VALID_NODE_TYPES:
        return requested
    if level == 1:
        return "core"
    if level == 4:
        return "solution"
    if graph_type in {"risk", "bottleneck"}:
        return "drop_off"
    if graph_type in {"cost", "competitor"}:
        return "trade_off"
    if graph_type in {"market", "customer_insight"}:
        return "icp"
    return "core"


def normalise_board_summary(value: object, brief: StructuredBusinessInput) -> dict:
    """Preserve model-written board guidance while guaranteeing a usable HUD."""
    raw = value if isinstance(value, dict) else {}
    notes = [
        clean_text(note, 240)
        for note in raw.get("cheat_sheet_notes", [])
        if clean_text(note, 240)
    ] if isinstance(raw.get("cheat_sheet_notes"), list) else []

    price = professional_price(brief.expected_price_point)
    mvp_definition = clean_text(raw.get("mvp_definition"), 320) or (
        f"Give {brief.target_user} a useful first decision map for {brief.concept} before asking them to configure anything."
    )
    north_star_metric = clean_text(raw.get("north_star_metric"), 240) or (
        "Track how many people reach a clear next decision in their first session."
    )
    fallback_notes = (
        "Show a useful first map before asking for integrations or extra inputs.",
        f"Position {price} as a decision-making outcome, not another software subscription.",
        f"Use {brief.acquisition_channel} for trust, then convert through channels with budget authority.",
        "Make investor-ready sharing the visible payoff that turns early users into advocates.",
    )
    for note in fallback_notes:
        if len(notes) == 4:
            break
        if note.lower() not in {existing.lower() for existing in notes}:
            notes.append(note)

    return {
        "mvp_definition": mvp_definition,
        "north_star_metric": north_star_metric,
        "cheat_sheet_notes": notes[:4],
    }


CONVERSATIONAL_PREFIX = re.compile(
    r"^\s*(?:i\s+(?:want|wanna|would\s+like|am\s+trying|plan)\s+(?:to\s+)?"
    r"(?:make|build|create|launch|start|develop)|(?:can|could)\s+you\s+"
    r"(?:make|build|create)|we\s+(?:want|need)\s+to\s+(?:make|build|create))\s+",
    re.IGNORECASE,
)
AUDIENCE_TAIL = re.compile(
    r"\s+\b(?:for|targeting|aimed\s+at|built\s+for|designed\s+for)\b\s+.*$",
    re.IGNORECASE,
)


def sanitize_concept(value: object) -> str:
    """Turn conversational idea wording into a concise product noun phrase.

    This is deterministic rather than another LLM request, keeping the RAG
    pipeline fast and preventing the raw phrasing from entering any prompt.
    """
    original = clean_text(value, 500).strip(" .,:;!?\"'")
    candidate = CONVERSATIONAL_PREFIX.sub("", original)
    candidate = AUDIENCE_TAIL.sub("", candidate)
    candidate = re.sub(r"^(?:an?|the)\s+", "", candidate, flags=re.IGNORECASE)
    candidate = re.sub(r"^early[\s-]+stage\s+", "", candidate, flags=re.IGNORECASE)
    candidate = re.sub(r"\b(?:kind\s+of|sort\s+of|basically|really|just)\b", "", candidate, flags=re.IGNORECASE)
    candidate = re.sub(r"\b(?:tool|app|product|solution)\b", "platform", candidate, flags=re.IGNORECASE)
    candidate = re.sub(r"\bplatform\s+platform\b", "platform", candidate, flags=re.IGNORECASE)
    candidate = clean_text(candidate, 120).strip(" .,:;!?\"'")
    return candidate if len(re.findall(r"\S+", candidate)) >= 2 else original


def sanitize_descriptor(value: object, limit: int) -> str:
    """Remove conversational wrappers from non-concept brief fields."""
    original = clean_text(value, limit).strip(" .,:;!?\"'")
    text = original
    text = re.sub(r"^\s*(?:i\s+(?:want|wanna|need)\s+(?:to\s+)?(?:target|reach|solve)\s+|the\s+(?:target|problem|channel)\s+is\s+)", "", text, flags=re.IGNORECASE)
    return clean_text(text, limit).strip(" .,:;!?\"'") or original


def sanitize_input(brief: StructuredBusinessInput) -> StructuredBusinessInput:
    """Produce the professional brief used by RAG and all three LLM calls."""
    return StructuredBusinessInput(
        concept=sanitize_concept(brief.concept),
        target_user=sanitize_descriptor(brief.target_user, 180),
        core_problem=sanitize_descriptor(brief.core_problem, 320),
        expected_price_point=sanitize_descriptor(brief.expected_price_point, 100),
        acquisition_channel=sanitize_descriptor(brief.acquisition_channel, 180),
    )


def professional_price(value: object) -> str:
    """Turn common price wording into a concise business-facing notation."""
    text = clean_text(value, 80)
    amount = re.search(r"\d+(?:\.\d+)?", text)
    if not amount:
        return text
    currency = (
        "₹" if "₹" in text or "inr" in text.lower()
        else "£" if "£" in text or "gbp" in text.lower()
        else "€" if "€" in text or "eur" in text.lower()
        else "$" if "$" in text or "dollar" in text.lower() or "usd" in text.lower()
        else ""
    )
    amount_text = f"{currency}{amount.group()}"
    lower = text.lower()
    if "month" in lower or "/mo" in lower:
        return f"{amount_text}/mo"
    if "year" in lower or "/yr" in lower:
        return f"{amount_text}/yr"
    if "session" in lower:
        return f"{amount_text}/session"
    return amount_text or text


def normalise_suggested_solution(value: object, brief: StructuredBusinessInput) -> str:
    """Guarantee a readable three-step, brief-specific markdown action plan."""
    raw = str(value or "")[:1400].replace("\r\n", "\n").replace("\r", "\n")
    raw_lines = [
        re.sub(r"^\s*(?:[-*]|\d+[.)])\s*", "", line).strip()
        for line in raw.splitlines()
        if line.strip() and not re.fullmatch(r"\s*(?:suggested solution|solution)\s*:?\s*", line, flags=re.IGNORECASE)
    ]
    if len(raw_lines) >= 3:
        return "\n".join(
            f"{index}. {clean_text(line, 360)}"
            for index, line in enumerate(raw_lines[:3], start=1)
        )

    concept = clean_text(brief.concept, 100)
    target = clean_text(brief.target_user, 110)
    channel = clean_text(brief.acquisition_channel, 110)
    price = professional_price(brief.expected_price_point)
    problem = clean_text(brief.core_problem, 160)
    return "\n".join((
        f"1. Build one demonstrable {concept} flow that resolves {problem}.",
        f"2. Put that flow in front of {target} through {channel} with {price} visible before the commitment point.",
        "3. Keep the offer only when the buyer can name the operational or financial result it creates without prompting.",
    ))


def safe_id(value: object, fallback: str) -> str:
    value = re.sub(r"[^a-z0-9_-]+", "_", clean_text(value, 60).lower()).strip("_")
    return value or fallback


def evidence_tag(value: object, fallback: str = "[B] Validate with a pilot") -> str:
    text = clean_text(value, 360) or fallback
    if PERSONA_FIX_PATTERN.match(text):
        return text
    return text if text.startswith(EVIDENCE_TAGS) else f"[B] {text}"


def has_persona_fix(metric: object) -> bool:
    return bool(PERSONA_FIX_PATTERN.match(clean_text(metric, 360)))


def has_persona_identity(value: object) -> bool:
    """A reaction must identify the simulated person behind the observation."""
    return bool(PERSONA_IDENTITY_PATTERN.match(clean_text(value, 360)))


def persona_identity(value: object) -> str:
    """Return a stable ``Name (Role)`` key for pairing reactions and fixes."""
    match = PERSONA_IDENTITY_PATTERN.match(clean_text(value, 360))
    return match.group(0).rstrip(":").lower() if match else ""


PERSONA_FALLBACKS = (
    {
        "name": "Arjun Mehta",
        "persona_type": "The Cynical Bootstrapper",
        "icon": "😒",
        "sentiment": "I'm tired of paying for thin AI wrappers. If this cannot give me a decision I can take to an investor this week, I'm staying with the free boards I already know.",
    },
    {
        "name": "Leena Kapoor",
        "persona_type": "The Curious Early Adopter",
        "icon": "✨",
        "sentiment": "I will try a new tool when it surprises me immediately. If I have to fill out a long form before I see a sharp map worth sharing, I lose interest fast.",
    },
    {
        "name": "Maya Rao",
        "persona_type": "The Runway Guardian",
        "icon": "💸",
        "sentiment": "Every recurring charge has to earn its place in my runway. I will not add another subscription unless it clearly saves a painful decision cycle or helps me raise money.",
    },
    {
        "name": "Rohan Shah",
        "persona_type": "The Free-Tool Loyalist",
        "icon": "🧩",
        "sentiment": "I already have Miro, Notion, and a spreadsheet. If this just redraws what I can make for free, I'm not changing my workflow.",
    },
    {
        "name": "Priya Nair",
        "persona_type": "The Incubator Gatekeeper",
        "icon": "🏫",
        "sentiment": "I can introduce tools to founders, but I cannot make them pay. I need a clear cohort benefit before I put my programme's credibility behind it.",
    },
    {
        "name": "Dev Iyer",
        "persona_type": "The Burned-out Dev",
        "icon": "🧠",
        "sentiment": "I already spend my day wiring tools together. If I am asked for an API key or a data upload before I see a useful answer, I'm closing the tab.",
    },
)

FIRST_PERSON_SENTIMENT_PATTERN = re.compile(
    r"\b(?:i|i'm|i am|i've|i'd|my|me)\b", re.IGNORECASE
)


def persona_fields(
    node: dict,
    fallback: dict[str, str] | None = None,
    *,
    inherit_sentiment: str = "",
) -> dict[str, str]:
    """Return safe, presentation-ready persona metadata for a graph signal."""
    fallback = fallback or {}
    sentiment = clean_text(node.get("first_person_sentiment"), 700)
    if not FIRST_PERSON_SENTIMENT_PATTERN.search(sentiment):
        sentiment = clean_text(inherit_sentiment, 700)
    if not FIRST_PERSON_SENTIMENT_PATTERN.search(sentiment):
        sentiment = fallback.get("sentiment", "")
    return {
        "persona_name": clean_text(node.get("persona_name"), 100) or fallback.get("name", ""),
        "persona_type": clean_text(node.get("persona_type"), 140) or fallback.get("persona_type", ""),
        "persona_icon": clean_text(node.get("persona_icon"), 12) or fallback.get("icon", ""),
        "first_person_sentiment": sentiment,
    }


INDUSTRY_PROFILES = (
    (
        ("drone", "aviation", "fleet", "hardware", "robot", "sensor", "vehicle"),
        {
            "industry": "enterprise hardware and field operations",
            "lexicon": "fleet, deployment, airspace, maintenance, telemetry, operator, procurement, safety, service-level agreement",
            "reaction_labels": ("Airspace Confidence", "Operator Workflow", "Budget Authorization", "Fleet Reliability", "Procurement Readiness", "Field Deployment"),
            "outcome_labels": ("Flight Proof", "Crew Adoption", "Budget Case", "Service Assurance", "Contract Readiness", "Deployment Plan"),
        },
    ),
    (
        ("medical", "clinical", "patient", "hospital", "health", "therapy", "care"),
        {
            "industry": "healthcare delivery",
            "lexicon": "patient, clinician, clinical workflow, care team, reimbursement, consent, evidence, safety, treatment",
            "reaction_labels": ("Clinical Credibility", "Care Workflow", "Reimbursement Logic", "Patient Trust", "Compliance Review", "Staff Capacity"),
            "outcome_labels": ("Clinical Proof", "Care Fit", "Payment Path", "Patient Confidence", "Approval Pack", "Staff Rollout"),
        },
    ),
    (
        ("restaurant", "retail", "salon", "local", "store", "venue", "service"),
        {
            "industry": "local service operations",
            "lexicon": "footfall, booking, staff shift, location, repeat visit, local reputation, unit economics, service delivery",
            "reaction_labels": ("Footfall Relevance", "Staff Friction", "Unit Economics", "Repeat Visits", "Owner Approval", "Shift Readiness"),
            "outcome_labels": ("Local Demand", "Staff Trial", "Margin Proof", "Repeat Trigger", "Owner Case", "Shift Launch"),
        },
    ),
    (
        ("creator", "consumer", "gen z", "social", "community", "fashion", "beauty", "content"),
        {
            "industry": "consumer and creator commerce",
            "lexicon": "shareable outcome, audience, creator workflow, visual identity, purchase moment, community, retention, social proof",
            "reaction_labels": ("Shareability Test", "Creator Friction", "Purchase Moment", "Audience Pull", "Community Trust", "Launch Momentum"),
            "outcome_labels": ("Shareable Asset", "Creator Flow", "Price Moment", "Audience Hook", "Trust Signal", "Launch Loop"),
        },
    ),
    (
        ("api", "developer", "code", "devtool", "infrastructure", "data", "security"),
        {
            "industry": "developer infrastructure",
            "lexicon": "developer workflow, API, integration, latency, reliability, observability, security review, implementation",
            "reaction_labels": ("Integration Burden", "Developer Trust", "Usage Economics", "Reliability Proof", "Security Review", "Implementation Load"),
            "outcome_labels": ("API Proof", "Developer Win", "Usage Case", "Reliability Gate", "Security Packet", "Integration Path"),
        },
    ),
)

DEFAULT_INDUSTRY_PROFILE = {
    "industry": "the brief's specific operating market",
    "lexicon": "buyer workflow, operating constraint, purchase decision, delivery condition, market trigger, adoption evidence",
    "reaction_labels": ("Buyer Urgency", "Workflow Fit", "Purchase Logic", "Market Signal", "Channel Access", "Delivery Readiness"),
    "outcome_labels": ("Urgency Proof", "Workflow Plan", "Purchase Case", "Signal Capture", "Channel Route", "Delivery Path"),
}


def infer_industry_profile(brief: StructuredBusinessInput) -> dict[str, object]:
    """Provide an industry vocabulary sandbox for both model and recovery paths."""
    corpus = " ".join(brief.model_dump().values()).lower()
    for keywords, profile in INDUSTRY_PROFILES:
        if any(keyword in corpus for keyword in keywords):
            return profile
    return DEFAULT_INDUSTRY_PROFILE


def contextual_reaction_specs(brief: StructuredBusinessInput) -> tuple[tuple[str, str, str, str, str], ...]:
    """Industry-grounded recovery content when a local model omits a branch."""
    profile = infer_industry_profile(brief)
    labels = profile["reaction_labels"]
    concept = clean_text(brief.concept, 100)
    target = clean_text(brief.target_user, 100)
    problem = clean_text(brief.core_problem, 140)
    price = professional_price(brief.expected_price_point)
    channel = clean_text(brief.acquisition_channel, 100)
    concerns = (
        f"needs proof that {concept} resolves {problem} in a real {profile['industry']} setting",
        f"will reject a workflow that slows {target} before it produces an operational result",
        f"needs a defensible reason to approve {price} against the cost of the current process",
        f"will compare the proposed outcome with established {profile['industry']} alternatives",
        f"must see how {channel} reaches a buyer with authority rather than only creating awareness",
        f"needs confidence that deployment will work within the constraints of {profile['industry']}",
    )
    types = ("risk", "bottleneck", "cost", "competitor", "opportunity", "risk")
    return tuple(
        (
            PERSONA_FALLBACKS[index]["persona_type"],
            labels[index],
            types[index],
            f"{PERSONA_FALLBACKS[index]['name']} ({PERSONA_FALLBACKS[index]['persona_type']}): {concerns[index]}.",
            f"[C] The buyer needs evidence tied to {profile['industry']}, not a generic product claim.",
        )
        for index in range(6)
    )


def contextual_leaf_specs(brief: StructuredBusinessInput) -> tuple[tuple[str, str, str, str], ...]:
    """Specific industry-aware recovery outcomes; never a SaaS template library."""
    profile = infer_industry_profile(brief)
    labels = profile["outcome_labels"]
    concept = clean_text(brief.concept, 100)
    target = clean_text(brief.target_user, 100)
    problem = clean_text(brief.core_problem, 140)
    price = professional_price(brief.expected_price_point)
    channel = clean_text(brief.acquisition_channel, 100)
    actions = (
        f"Build one demonstrable {concept} scenario around {problem}; show it to {target} before expanding the product.",
        f"Put a guided first-use path in front of {target} through {channel}; remove every nonessential setup step.",
        f"Present {price} beside the specific operating cost it replaces; keep pricing only when the buyer can name that trade in one sentence.",
        f"Produce a side-by-side outcome against the current {profile['industry']} alternative; lead with the measurable difference.",
        f"Use {channel} to secure a named buyer introduction, then ask that buyer to approve a bounded paid use case for {concept}.",
        f"Run one controlled deployment of {concept} with {target}; document the operating constraint that must be solved before scale.",
    )
    summaries = (
        f"The buyer needs a concrete proof that {concept} changes {problem} in their operating context.",
        f"{target} need an immediate path from first touch to a useful result without added workflow burden.",
        f"{price} must map to a visible financial or operating consequence for {target}.",
        f"The current market alternative remains attractive until {concept} shows an industry-specific advantage.",
        f"{channel} must create access to a budget owner, not just interest from adjacent audiences.",
        f"The delivery path for {concept} must be credible under the actual constraints of {profile['industry']}.",
    )
    types = ("market", "customer_insight", "cost", "competitor", "opportunity", "bottleneck")
    return tuple(
        (
            labels[index],
            types[index],
            summaries[index],
            f"{PERSONA_FALLBACKS[index]['name']} ({PERSONA_FALLBACKS[index]['persona_type']}): {summaries[index]} SUGGESTED SOLUTION: {actions[index]}",
        )
        for index in range(6)
    )


def fallback_persona_for_brief(brief: StructuredBusinessInput, index: int) -> dict[str, str]:
    """Keep malformed-output recovery domain-specific rather than SaaS-shaped."""
    seed = PERSONA_FALLBACKS[index % len(PERSONA_FALLBACKS)]
    profile = infer_industry_profile(brief)
    concept = clean_text(brief.concept, 100)
    target = clean_text(brief.target_user, 100)
    price = professional_price(brief.expected_price_point)
    channel = clean_text(brief.acquisition_channel, 100)
    return {
        **seed,
        "sentiment": (
            f"I'm accountable for {profile['industry']}, so I need {concept} to prove a concrete result for {target}. "
            f"At {price}, I will not move forward until {channel} gets me a credible path to that proof."
        ),
    }


def parse_structured_brief(prompt: str) -> StructuredBusinessInput:
    """Decode the JSON brief emitted by the structured frontend gateway."""
    try:
        raw = json.loads(prompt)
    except json.JSONDecodeError as error:
        raise HTTPException(
            status_code=422,
            detail="Generate a map from the five-field structured questionnaire before calling this endpoint.",
        ) from error

    values = raw.get("business_simulation") if isinstance(raw, dict) else None
    if not isinstance(values, dict):
        raise HTTPException(status_code=422, detail="The structured business_simulation object is required.")

    try:
        brief = StructuredBusinessInput.model_validate(values)
    except ValidationError as error:
        raise HTTPException(status_code=422, detail="All five structured business inputs are required.") from error

    if any(not clean_text(value, 600) for value in brief.model_dump().values()):
        raise HTTPException(status_code=422, detail="All five structured business inputs must be non-empty.")
    return brief


def normalise_graph(
    payload: object,
    brief: StructuredBusinessInput,
    verified_source_ids: tuple[str, ...] = (),
) -> dict:
    raw = payload if isinstance(payload, dict) else {}
    raw_nodes = raw.get("nodes") if isinstance(raw.get("nodes"), list) else []
    parsed_nodes: list[dict] = []
    seen_ids: set[str] = set()
    seen_labels: set[str] = set()

    for index, raw_node in enumerate(raw_nodes[:30]):
        if not isinstance(raw_node, dict):
            continue
        raw_label = clean_text(raw_node.get("node_verdict") or raw_node.get("label"), 120)
        if not raw_label:
            continue
        label = compact_label(raw_label)
        if label.lower() in seen_labels:
            continue
        node_id = safe_id(raw_node.get("id"), f"point_{index + 1}")
        suffix = 2
        base_id = node_id
        while node_id in seen_ids:
            node_id = f"{base_id}_{suffix}"
            suffix += 1
        node_type = clean_text(raw_node.get("type"), 32).lower().replace(" ", "_")
        if node_type not in VALID_TYPES:
            node_type = "market"
        try:
            level = int(raw_node.get("level", 2))
        except (TypeError, ValueError):
            level = 2
        level = min(4, max(1, level))
        metric = evidence_tag(raw_node.get("metric"))
        # A fact tag is valid only when retrieval actually supplied a matching
        # source label. Otherwise make the uncertainty explicit as an [B].
        if metric.startswith("[A]") and not any(source_id in metric.upper() for source_id in verified_source_ids):
            metric = f"[B]{metric[3:]}"
        parsed_nodes.append({
            "id": node_id,
            "label": label,
            "node_verdict": label,
            "type": node_type,
            "node_type": classify_node_type(raw_node.get("node_type"), level, node_type),
            "summary": clean_text(raw_node.get("summary"), 360) or "This point needs a closer look before you make a decision.",
            # Every node carries its uncertainty badge in its metric. This is
            # enforced server-side in case Ollama misses the output contract.
            "metric": metric,
            "detailed_analysis": detail_text(
                raw_node.get("detailed_analysis"), raw_node.get("summary"), metric
            ),
            "persona_name": clean_text(raw_node.get("persona_name"), 100),
            "persona_type": clean_text(raw_node.get("persona_type"), 140),
            "persona_icon": clean_text(raw_node.get("persona_icon"), 12),
            "first_person_sentiment": clean_text(raw_node.get("first_person_sentiment"), 700),
            "suggested_solution": normalise_suggested_solution(raw_node.get("suggested_solution"), brief) if level == 4 else "",
            "level": level,
        })
        seen_ids.add(node_id)
        seen_labels.add(label.lower())

    root_title = compact_label(brief.concept, "Core Brief")
    root = next((node for node in parsed_nodes if node["level"] == 1), None) or next((node for node in parsed_nodes if node["type"] == "concept"), None)
    if root is None:
        root = {
            "id": safe_id(root_title, "core_brief"),
            "label": root_title,
            "node_verdict": root_title,
            "type": "concept",
            "node_type": "core",
            "summary": f"Evaluate {brief.concept} for {brief.target_user} against the stated problem and route to market.",
            "metric": f"[B] Test {professional_price(brief.expected_price_point)} through {brief.acquisition_channel}.",
            "detailed_analysis": "",
            "persona_name": "",
            "persona_type": "",
            "persona_icon": "",
            "first_person_sentiment": "",
            "level": 1,
        }
        parsed_nodes.insert(0, root)
    elif parsed_nodes[0]["id"] != root["id"]:
        parsed_nodes.remove(root)
        parsed_nodes.insert(0, root)

    root["type"] = "concept"
    root["node_type"] = "core"
    root["level"] = 1
    root["label"] = root_title
    root["node_verdict"] = root_title
    root["summary"] = clean_text(
        f"Evaluate {brief.concept} for {brief.target_user} against {brief.core_problem}.",
        360,
    )
    root["metric"] = evidence_tag(
        f"[B] Test {professional_price(brief.expected_price_point)} through {brief.acquisition_channel}."
    )
    root["detailed_analysis"] = detail_text("", root["summary"], root["metric"])
    root["suggested_solution"] = ""

    # Ollama can occasionally return every item as a direct child. Keep useful
    # analysis content, but construct the actual parent/child tree here so the
    # user always receives a readable four-tier decision map.
    def label_key(value: str) -> str:
        return re.sub(r"[^a-z0-9]+", "", value.lower())

    available = [node for node in parsed_nodes if node["id"] != root["id"]]
    # Internal RAG lenses are not visible board taxonomy. Preserve the model's
    # brief-specific Level-2 titles so unrelated ideas cannot share stock
    # branch names.
    pillar_candidates = [node for node in available if node["level"] == 2]
    if len(pillar_candidates) < 3:
        raise ValueError("The model did not generate three dynamic executive branches.")
    pillars: list[dict] = []
    for index, matched in enumerate(pillar_candidates[:3]):
        available.remove(matched)
        branch_type = matched["type"] if matched["type"] in VALID_TYPES else BRANCH_NODE_TYPES[index]
        matched.update({
            "id": safe_id(matched["id"], f"dynamic_branch_{index + 1}"),
            "label": compact_label(matched["label"], root_title),
            "type": branch_type,
            "level": 2,
            "node_type": "core",
        })
        matched["node_verdict"] = matched["label"]
        pillars.append(matched)

    # A small local model is much more reliable when it has six purposeful
    # founder reactions and one-or-two validation outcomes beneath each one,
    # rather than being pressured into producing eighteen filler leaves.
    reaction_specs = contextual_reaction_specs(brief)
    leaf_specs = contextual_leaf_specs(brief)
    placeholder_markers = (
        "simulated reaction",
        "value threshold",
        "adoption friction",
        "buyer friction",
        "delivery risk",
        "proof needed",
        "validate with a pilot",
        "estimate:",
        "tbd",
        "n/a",
        "the skeptic",
        "the early adopter",
        "the price-sensitive",
        "the competitor loyalist",
        "enterprise buyer/gatekeeper",
        "delivery/ launch",
        "task list",
        "checklist",
        "focus on user needs",
        "consider pivoting",
        "use the selected signal",
        "improve the experience",
        "build trust",
        "test with users",
    )
    def is_low_quality(node: dict) -> bool:
        text = f"{node['label']} {node['summary']} {node['metric']}".lower()
        label_words = re.findall(r"[\w-]+", node["label"])
        return (
            not 2 <= len(label_words) <= 3
            or any(marker in text for marker in placeholder_markers)
            or bool(
                re.search(r"\b(?:node|validation|insight|metric|leaf)\s*\d+\b", text)
            )
        )

    # Prefer the model's declared reactions, but recover a specific reaction
    # when it omits one. This prevents artificial numbered padding.
    level_three = [node for node in available if node["level"] == 3][:6]
    selected_reaction_ids = {node["id"] for node in level_three}
    for node in available:
        if len(level_three) == 6:
            break
        if node["id"] not in selected_reaction_ids:
            level_three.append(node)
            selected_reaction_ids.add(node["id"])
    while len(level_three) < 6:
        index = len(level_three)
        archetype, label, node_type, summary, metric = reaction_specs[index]
        level_three.append({
            "id": f"contextual_reaction_{index + 1}",
            "label": label,
            "node_verdict": label,
            "type": node_type,
            "summary": summary,
            "metric": metric,
            "detailed_analysis": "",
            "level": 3,
        })

    for index, node in enumerate(level_three):
        node["level"] = 3
        archetype, fallback_label, fallback_type, fallback_summary, fallback_metric = reaction_specs[index]
        # Repair malformed generations without discarding a valid, tailored
        # reaction. Every Level-3 branch must identify the synthetic person
        # behind it, rather than exposing an archetype or prompt template.
        if not has_persona_identity(node["summary"]) or is_low_quality(node):
            node["label"] = fallback_label
            node["summary"] = fallback_summary
            node["detailed_analysis"] = ""
        node["type"] = node["type"] if node["type"] in VALID_TYPES else fallback_type
        node["node_type"] = classify_node_type(
            node.get("node_type"), 3, node["type"]
        )
        metric_text = node["metric"].lower()
        if (
            not node["metric"].startswith("[C]")
            or any(marker in metric_text for marker in placeholder_markers)
            or is_low_quality(node)
        ):
            node["metric"] = fallback_metric
            node["detailed_analysis"] = ""
        node["label"] = compact_label(node["label"], fallback_label)
        node["node_verdict"] = node["label"]
        node["detailed_analysis"] = detail_text(
            node.get("detailed_analysis"), node["summary"], node["metric"]
        )
        node["suggested_solution"] = ""
        node.update(persona_fields(node, fallback_persona_for_brief(brief, index)))
        node["parent_id"] = pillars[index // 2]["id"]

    # Keep only distinct, usable model leaves. The first six give every
    # archetype one founder-centred outcome; up to six more provide a second.
    # Any missing outcome is replaced with contextual sentiment or trade-off,
    # never a procedural task list or numbered placeholder.
    level_three_ids = {node["id"] for node in level_three}
    leaf_candidates = [
        node for node in available
        if node["id"] not in level_three_ids and node["level"] == 4
    ]
    seen_labels = {node["label"].strip().lower() for node in [root, *pillars, *level_three]}
    seen_metrics = {node["metric"].strip().lower() for node in [root, *pillars, *level_three]}
    selected_leaves: list[dict] = []
    for node in leaf_candidates:
        label_key = node["label"].strip().lower()
        metric_key = node["metric"].strip().lower()
        # A final outcome is useful only when it names the person whose
        # objection it represents and gives that founder a concrete fix.
        if (
            is_low_quality(node)
            or not has_persona_fix(node["metric"])
            or label_key in seen_labels
            or metric_key in seen_metrics
        ):
            continue
        selected_leaves.append(node)
        seen_labels.add(label_key)
        seen_metrics.add(metric_key)
        if len(selected_leaves) == 12:
            break

    # Pair an outcome only with the reaction raised by the same named persona.
    # This keeps a polished model response honest and makes the fallback just
    # as useful if the model omits a matching leaf.
    remaining_leaves = list(selected_leaves)
    level_four: list[dict] = []
    for reaction_index in range(6):
        parent_persona = persona_identity(level_three[reaction_index]["summary"])
        matching_leaf = next(
            (
                candidate for candidate in remaining_leaves
                if persona_identity(candidate["metric"]) == parent_persona
            ),
            None,
        )
        if matching_leaf is not None:
            remaining_leaves.remove(matching_leaf)
            node = matching_leaf
        else:
            label, node_type, summary, metric = leaf_specs[reaction_index]
            # Reuse the parent identity so the Define & Fix node can always
            # be traced directly back to the simulated person who raised it.
            fallback_persona = persona_identity(metric) or parent_persona
            metric_body = metric.split(":", 1)[1].strip() if ":" in metric else metric
            node = {
                "id": f"contextual_outcome_{reaction_index + 1}",
                "label": label,
                "node_verdict": label,
                "type": node_type,
                "summary": summary,
                "metric": f"{fallback_persona.title()}: {metric_body}",
                "detailed_analysis": "",
                "level": 4,
            }
        node["level"] = 4
        node["type"] = node["type"] if node["type"] in VALID_TYPES else leaf_specs[reaction_index][1]
        node["node_type"] = classify_node_type(
            node.get("node_type"), 4, node["type"]
        )
        node["label"] = compact_label(node["label"], leaf_specs[reaction_index][0])
        node["node_verdict"] = node["label"]
        node["detailed_analysis"] = detail_text(
            node.get("detailed_analysis"), node["summary"], node["metric"]
        )
        node["suggested_solution"] = normalise_suggested_solution(
            node.get("suggested_solution"), brief
        )
        parent_persona_node = level_three[reaction_index]
        node.update(persona_fields(
            {"first_person_sentiment": node.get("first_person_sentiment", "")},
            {
                "name": parent_persona_node["persona_name"],
                "persona_type": parent_persona_node["persona_type"],
                "icon": parent_persona_node["persona_icon"],
                "sentiment": parent_persona_node["first_person_sentiment"],
            },
            inherit_sentiment=parent_persona_node["first_person_sentiment"],
        ))
        node["parent_id"] = level_three[reaction_index]["id"]
        level_four.append(node)

    for node in [root, *pillars]:
        node["node_verdict"] = compact_label(node["label"], node["label"])
        node["persona_name"] = ""
        node["persona_type"] = ""
        node["persona_icon"] = ""
        node["first_person_sentiment"] = ""

    nodes = [root, *pillars, *level_three, *level_four]
    edges = [
        {
            "source": root["id"],
            "target": pillar["id"],
            "relationship": ROOT_RELATIONSHIPS[index],
        }
        for index, pillar in enumerate(pillars)
    ]
    edges.extend(
        {
            "source": node.pop("parent_id"),
            "target": node["id"],
            "relationship": REACTION_RELATIONSHIPS[index],
        }
        for index, node in enumerate(level_three)
    )
    edges.extend(
        {
            "source": node.pop("parent_id"),
            "target": node["id"],
            "relationship": OUTCOME_RELATIONSHIPS[index % len(OUTCOME_RELATIONSHIPS)],
        }
        for index, node in enumerate(level_four)
    )

    return {
        "nodes": nodes,
        "edges": edges,
        "board_summary": normalise_board_summary(raw.get("board_summary"), brief),
    }


ALLOWED_SOURCE_PREFIXES = (
    "reddit", "google", "duckduckgo", "the mom test", "lean startup",
    "zero to one", "shoe dog", "the psychology of money",
)
V2_REQUIRED_NODE_FIELDS = frozenset({
    "id", "node_title", "sentiment_type", "node_status", "problem_statement",
    "suggested_solution", "level", "type", "node_type", "detailed_analysis",
    "source_tag", "persona_profiles",
})
V2_PILLAR_TITLES = (
    "Commercial Viability",
    "Customer Desirability",
    "Operational Feasibility",
)
V2_BANNED_TITLE_PATTERN = re.compile(
    r"\b(?:cascade|execute|evaluator|signal|outcome|action|node|validation|risk)\b(?:\s*\d+)?",
    re.IGNORECASE,
)


def normalise_title_text(value: object) -> str:
    """Create a comparison form for detecting copied brief fragments."""
    return " ".join(re.findall(r"[a-z0-9]+", clean_text(value, 160).lower()))


def is_raw_brief_echo(title: object, brief: StructuredBusinessInput) -> bool:
    """Reject a canvas title that simply repeats a submitted phrase or price."""
    candidate = normalise_title_text(title)
    if not candidate or re.search(r"\d", candidate):
        return True
    for raw_value in brief.model_dump().values():
        source = normalise_title_text(raw_value)
        if len(source.split()) >= 2 and (candidate == source or candidate in source):
            return True
    return False


def restricted_source_tag(value: object) -> str:
    """Keep every visible citation inside the explicitly allowed source set."""
    source = clean_text(value, 100)
    if source.lower().startswith(ALLOWED_SOURCE_PREFIXES):
        return source
    return "Established startup books"


def v2_title(value: object, fallback: object, brief: StructuredBusinessInput, level: int) -> str:
    """Accept only abstract, business-grade canvas titles; never echo the brief."""
    candidate = clean_text(value, 120)
    words = candidate.split()
    if level == 1 and candidate in V2_PILLAR_TITLES:
        return candidate
    if not 3 <= len(words) <= 6 or V2_BANNED_TITLE_PATTERN.search(candidate) or is_raw_brief_echo(candidate, brief):
        candidate = clean_text(fallback, 120)
    candidate = " ".join(candidate.split()[:6])
    if (
        not 3 <= len(candidate.split()) <= 6
        or V2_BANNED_TITLE_PATTERN.search(candidate)
        or is_raw_brief_echo(candidate, brief)
    ):
        candidate = "Strategic Decision Architecture"
    return candidate


def v2_sentiment(value: object, node_type: str, graph_type: str) -> str:
    requested = clean_text(value, 16).lower()
    if requested in {"red", "green"}:
        return requested
    if node_type == "drop_off" or graph_type in {"risk", "bottleneck", "cost"}:
        return "red"
    return "green"


def v2_node_status(value: object, level: int) -> str:
    """Status is structural: pillars/topics are neutral, evidence is yin-yang."""
    requested = clean_text(value, 16).upper()
    if level in {1, 2}:
        return "GREY"
    if level == 3:
        return "GREEN"
    if level == 4:
        return "RED"
    return requested if requested in {"GREEN", "RED", "GREY"} else "GREY"


def default_competitor_foresight(brief: StructuredBusinessInput) -> dict:
    """Use Indian operating substitutes, never generic global giants, on recovery."""
    return {
        "named_competitors": [{
            "name": "Unorganised Excel-led workflow",
            "category": "LOCAL_ALTERNATIVE",
            "market": "INDIA",
            "alternative_type": "UNORGANISED_ALTERNATIVE",
            "competitive_pressure": (
                "A spreadsheet maintained by the owner or operator stays free, familiar, and flexible until the "
                "new product proves a sharply better decision or reconciliation outcome."
            ),
            "recent_product_or_market_move": "No product launch is asserted; this is the incumbent local operating behaviour to displace in a founder-led pilot.",
            "india_relevance": "Excel remains the default record-keeping layer across many Indian micro, small, and owner-operated workflows.",
            "evidence_status": "HYPOTHESIS",
            "evidence_source": "Founder verification required: observe the current spreadsheet workflow.",
        }, {
            "name": "WhatsApp-first coordination",
            "category": "LOCAL_ALTERNATIVE",
            "market": "INDIA",
            "alternative_type": "LOCAL_WORKFLOW",
            "competitive_pressure": (
                "Teams often settle buyer, staff, distributor, and family decisions in existing WhatsApp groups before "
                "a standalone workflow product gets a chance to create habit."
            ),
            "recent_product_or_market_move": "No product launch is asserted; validate whether the target workflow already closes inside chat threads.",
            "india_relevance": "The alternative carries zero incremental training cost and already has the participant network in place.",
            "evidence_status": "HYPOTHESIS",
            "evidence_source": "Founder verification required: map a live WhatsApp decision thread.",
        }, {
            "name": "Phone-and-paper reconciliation",
            "category": "LOCAL_ALTERNATIVE",
            "market": "INDIA",
            "alternative_type": "LOCAL_WORKFLOW",
            "competitive_pressure": "For cash-sensitive or relationship-led purchases, a phone call and paper register can feel faster and more trustworthy than a new dashboard.",
            "recent_product_or_market_move": "No product launch is asserted; inspect the offline exception path before automating the happy path.",
            "india_relevance": "The workflow reveals whether the proposed product removes real coordination work or merely digitises a habit people tolerate.",
            "evidence_status": "HYPOTHESIS",
            "evidence_source": "Founder verification required: shadow one full offline reconciliation cycle.",
        }],
        "market_grounding": [
            {
                "id": "yc_india_directory",
                "source_family": "YC",
                "source_reference": "YC India company directory — use it to verify named Indian YC companies before making a current-company claim.",
                "source_url": "https://www.ycombinator.com/companies/location/india",
                "claim_or_research_angle": "Find adjacent India-headquartered YC companies and compare their wedge, buyer, and distribution model; do not infer a recent product move without checking the source.",
                "evidence_status": "SOURCE_LINKED",
            },
            {
                "id": "inc42_india_startup_news",
                "source_family": "INC42",
                "source_reference": "Inc42 Indian startup news index — use it to verify reported launches, funding, and market moves.",
                "source_url": "https://inc42.com/buzz/",
                "claim_or_research_angle": "Use current Inc42 coverage to identify category activity, but label any uncited startup move as a hypothesis.",
                "evidence_status": "SOURCE_LINKED",
            },
            {
                "id": "local_workflow_audit",
                "source_family": "LOCAL_WORKFLOW",
                "source_reference": "Founder-led field observation of the existing Indian operating workflow.",
                "claim_or_research_angle": "Observe Excel, WhatsApp, phone, paper, agent, or distributor alternatives in the target city before assuming a software gap.",
                "evidence_status": "HYPOTHESIS",
            },
        ],
        "incumbent_strength": 68,
        "category_density": 62,
        "saturation_index": 65,
        "saturation_formula": "round((incumbent_strength 68 × 0.5) + (category_density 62 × 0.5)) = 65 (fixed recovery values, not computed from this brief)",
        "confidence": 15,
        "evidence_level": "low",
        "evidence_note": "These are fixed recovery values because the competitor stage did not run. Do not rely on them.",
        "standout_wedge": (
            "Win a narrowly defined, high-frequency decision where the incumbent workflow "
            "cannot produce a materially faster or more defensible outcome."
        ),
        "foresight_timeline": {
            "months_down_the_line": "Without a measured wedge, early interest will be compared against familiar alternatives and price resistance will rise.",
            "years_down_the_line": "A defensible position requires proprietary workflow data, repeatable distribution, or switching costs beyond surface-level features.",
            "decades_down_the_line": "Only durable operating infrastructure or an entrenched network can outlive feature convergence in this category.",
        },
    }


def normalise_competitor_foresight(value: object, brief: StructuredBusinessInput) -> dict:
    """Preserve India-specific evidence and refuse generic giant-only analysis."""
    raw = value if isinstance(value, dict) else {}
    competitors: list[dict] = []
    entries = raw.get("named_competitors") if isinstance(raw.get("named_competitors"), list) else []
    for entry in entries[:8]:
        if not isinstance(entry, dict):
            continue
        name = clean_text(entry.get("name"), 100)
        category = clean_text(entry.get("category"), 32).upper()
        pressure = clean_text(entry.get("competitive_pressure"), 320)
        alternative_type = clean_text(entry.get("alternative_type"), 40).upper()
        if (
            name.lower() not in {"google", "microsoft"}
            and category in {"DIRECT", "INDIRECT", "LOCAL_ALTERNATIVE"}
            and alternative_type in {"INDIAN_STARTUP", "LOCAL_WORKFLOW", "UNORGANISED_ALTERNATIVE", "GLOBAL_INCUMBENT"}
            and pressure
        ):
            evidence_url = clean_text(entry.get("evidence_url"), 500)
            competitors.append({
                "name": name,
                "category": category,
                "market": "INDIA",
                "alternative_type": alternative_type,
                "competitive_pressure": pressure,
                "recent_product_or_market_move": clean_text(entry.get("recent_product_or_market_move"), 360) or "No source-linked recent move supplied; founder verification required.",
                "india_relevance": clean_text(entry.get("india_relevance"), 360) or "India-specific relevance requires founder verification.",
                "evidence_status": "SOURCE_LINKED" if clean_text(entry.get("evidence_status"), 24).upper() == "SOURCE_LINKED" and evidence_url else "HYPOTHESIS",
                "evidence_source": clean_text(entry.get("evidence_source"), 160) or "Founder verification required.",
                "evidence_url": evidence_url,
            })
    fallback = default_competitor_foresight(brief)
    timeline = raw.get("foresight_timeline") if isinstance(raw.get("foresight_timeline"), dict) else {}
    parsed_timeline = {
        key: clean_text(timeline.get(key), 500) or fallback["foresight_timeline"][key]
        for key in ("months_down_the_line", "years_down_the_line", "decades_down_the_line")
    }
    def bounded_score(value: object, fallback_value: int) -> int:
        try:
            return min(100, max(0, int(value)))
        except (TypeError, ValueError):
            return fallback_value

    incumbent_strength = bounded_score(raw.get("incumbent_strength"), fallback["incumbent_strength"])
    category_density = bounded_score(raw.get("category_density"), fallback["category_density"])
    saturation = round((incumbent_strength * 0.5) + (category_density * 0.5))
    raw_grounding = raw.get("market_grounding") if isinstance(raw.get("market_grounding"), list) else []
    grounding: list[dict] = []
    for item in raw_grounding[:8]:
        if not isinstance(item, dict):
            continue
        family = clean_text(item.get("source_family"), 32).upper()
        if family not in {"YC", "INC42", "LOCAL_WORKFLOW", "FOUNDER_RESEARCH"}:
            continue
        reference = clean_text(item.get("source_reference"), 240)
        angle = clean_text(item.get("claim_or_research_angle"), 420)
        if reference and angle:
            grounding.append({
                "id": safe_id(item.get("id"), f"grounding_{len(grounding) + 1}"),
                "source_family": family,
                "source_reference": reference,
                "source_url": clean_text(item.get("source_url"), 500),
                "claim_or_research_angle": angle,
                "evidence_status": (
                    "SOURCE_LINKED"
                    if clean_text(item.get("evidence_status"), 24).upper() == "SOURCE_LINKED" and clean_text(item.get("source_url"), 500)
                    else "HYPOTHESIS"
                ),
            })
    selected_competitors = competitors if len(competitors) >= 3 else fallback["named_competitors"]
    if not any(item["alternative_type"] in {"INDIAN_STARTUP", "LOCAL_WORKFLOW", "UNORGANISED_ALTERNATIVE"} for item in selected_competitors):
        selected_competitors = fallback["named_competitors"]
    required_grounding_families = {"YC", "INC42", "LOCAL_WORKFLOW"}
    if not required_grounding_families.issubset({item["source_family"] for item in grounding}):
        grounding = fallback["market_grounding"]
    return {
        "named_competitors": selected_competitors,
        "market_grounding": grounding if len(grounding) >= 3 else fallback["market_grounding"],
        "incumbent_strength": incumbent_strength,
        "category_density": category_density,
        "saturation_index": saturation,
        "saturation_formula": (
            f"round((incumbent_strength {incumbent_strength} × 0.5) + "
            f"(category_density {category_density} × 0.5)) = {saturation}"
        ),
        "standout_wedge": clean_text(raw.get("standout_wedge"), 500) or fallback["standout_wedge"],
        "foresight_timeline": parsed_timeline,
    }


def _pilot_cac_boundary(brief: StructuredBusinessInput) -> str:
    """Set a test threshold, never a fabricated market benchmark."""
    price = professional_price(brief.expected_price_point)
    match = re.search(r"₹\s*(\d+(?:\.\d+)?)", price)
    if match:
        threshold = max(100, round(float(match.group(1)) * 0.40))
        return f"Pilot ceiling: CAC ≤ ₹{threshold}; revise only after 20 paid conversions."
    return "Pilot ceiling: CAC must stay below 40% of first-year gross contribution; reset after 20 paid conversions."


def _fallback_tactical_moves(brief: StructuredBusinessInput) -> tuple[list[dict], list[dict]]:
    concept = clean_text(brief.concept, 120)
    target = clean_text(brief.target_user, 120)
    channel = clean_text(brief.acquisition_channel, 160)
    price = professional_price(brief.expected_price_point)
    problem = clean_text(brief.core_problem, 220)
    zero = [
        {"sequence": 1, "methodology": "ZERO_TO_ONE", "action": f"Choose one narrow, painful decision inside {problem} that {target} currently resolve poorly.", "operating_detail": f"Write a one-page monopoly memo naming the sole workflow {concept} will own before adding adjacent features.", "success_signal": "Five target buyers describe the same decision as urgent without being prompted.", "failure_trigger": "Buyers describe the product as a nicer version of an existing general-purpose tool."},
        {"sequence": 2, "methodology": "ZERO_TO_ONE", "action": f"Prototype the single irreversible outcome {concept} must deliver for {target}.", "operating_detail": f"Show that output during conversations sourced through {channel}; do not demo dashboards or future roadmap scope.", "success_signal": "At least three buyers ask how soon they can use the exact outcome in their own workflow.", "failure_trigger": "Interest disappears once the buyer sees the concrete output and switching effort."},
        {"sequence": 3, "methodology": "ZERO_TO_ONE", "action": f"Position the {price} offer against the cost of leaving {problem} untouched.", "operating_detail": "Use one written counterfactual per prospect: current process, error or delay, and measurable consequence.", "success_signal": "A buyer can repeat the financial or operational trade-off in their own words.", "failure_trigger": "Every price discussion turns into a request for free access or a feature checklist."},
        {"sequence": 4, "methodology": "ZERO_TO_ONE", "action": "Deliberately reject adjacent audiences until one beachhead repeats the same urgent use case.", "operating_detail": "Maintain a rejection log for leads that require a different buyer, workflow, or implementation model.", "success_signal": "The next ten qualified conversations need progressively less explanation of the core use case.", "failure_trigger": "Each sale requires a custom narrative, integration, or exception to close."},
    ]
    shoe = [
        {"sequence": 5, "methodology": "SHOE_DOG", "action": f"Shadow one end-to-end live workflow before automating {concept}.", "operating_detail": f"Watch the hand-offs, exceptions, payment or approval moments, and rework around {problem} with {target}.", "success_signal": "The team can name one repeatable operational bottleneck and its owner.", "failure_trigger": "The workflow varies so radically across customers that no repeatable delivery path exists."},
        {"sequence": 6, "methodology": "SHOE_DOG", "action": f"Run a paid concierge pilot through {channel} before building a scaled service layer.", "operating_detail": f"Deliver the promised result manually for a small cohort and price it at {price} from day one.", "success_signal": "At least two buyers renew, expand, or refer after seeing the manually delivered result.", "failure_trigger": "The pilot only works with founder heroics, unbounded support, or hidden discounts."},
        {"sequence": 7, "methodology": "SHOE_DOG", "action": "Instrument every failure hand-off rather than celebrating aggregate sign-ups.", "operating_detail": "Log acquisition source, setup time, failed step, operator intervention, and reason for abandonment in one daily operating sheet.", "success_signal": "The dominant failure mode is visible enough to remove in the next weekly build cycle.", "failure_trigger": "The team cannot explain why users abandon, delay payment, or require manual rescue."},
        {"sequence": 8, "methodology": "SHOE_DOG", "action": "Set a hard operating-capacity boundary before chasing top-line growth.", "operating_detail": "Cap active pilots at the number the founding team can support without compromising response time or promised output quality.", "success_signal": "Delivery quality remains stable while the cohort grows by one controlled increment.", "failure_trigger": "Support load grows faster than paid usage or damages trust with the first reference customers."},
    ]
    return zero, shoe


def _fallback_playbook_metrics(brief: StructuredBusinessInput) -> list[dict]:
    target = clean_text(brief.target_user, 120)
    channel = clean_text(brief.acquisition_channel, 160)
    concept = clean_text(brief.concept, 120)
    return [
        {"metric": "Qualified buyer conversations", "test_boundary": "20 conversations with the named buyer before expanding scope.", "cadence": "Weekly", "owner": "Founder", "why_it_matters": f"Separates genuine {target} demand from polite feedback around {concept}."},
        {"metric": "Pilot customer acquisition cost", "test_boundary": _pilot_cac_boundary(brief), "cadence": "Weekly", "owner": "Founder", "why_it_matters": f"Tests whether {channel} can produce a buyer without buying vanity traffic."},
        {"metric": "Time to first useful outcome", "test_boundary": "Measure from first touch to the exact decision or operational result; reduce every week.", "cadence": "Per pilot", "owner": "Product lead", "why_it_matters": "Long setup hides whether the product solves the real job or simply adds process."},
        {"metric": "Paid pilot conversion", "test_boundary": "At least 3 paid commitments from the first 20 qualified conversations.", "cadence": "Weekly", "owner": "Founder", "why_it_matters": "Money is a stronger signal than compliments, waitlists, or free-trial usage."},
        {"metric": "Repeat workflow completion", "test_boundary": "Two completed core workflows per active account before calling the use case sticky.", "cadence": "Weekly", "owner": "Product lead", "why_it_matters": "Repeat behaviour reveals whether the product has become part of the operating rhythm."},
        {"metric": "Manual service burden", "test_boundary": "Track founder minutes per delivered outcome and require a downward trend across pilots.", "cadence": "Daily", "owner": "Operations lead", "why_it_matters": "Shoe Dog discipline prevents a polished demo from masking an unscalable delivery model."},
        {"metric": "Contribution after delivery", "test_boundary": "Positive contribution after direct support, fulfilment, and acquisition costs on every paid pilot.", "cadence": "Monthly", "owner": "Finance owner", "why_it_matters": "A price point only matters after the real cost to serve the promise is visible."},
        {"metric": "Referenceable proof", "test_boundary": "Secure two buyers willing to state the before-and-after outcome in their own words.", "cadence": "Monthly", "owner": "Founder", "why_it_matters": "A monopoly wedge compounds when proof travels through trusted peers rather than paid claims."},
    ]


def v2_summary(raw: object, brief: StructuredBusinessInput) -> dict:
    """Normalise a full operating playbook and derive dense SVG-friendly rows."""
    value = raw if isinstance(raw, dict) else {}
    fallback_zero, fallback_shoe = _fallback_tactical_moves(brief)
    fallback_metrics = _fallback_playbook_metrics(brief)

    def moves(key: str, fallback: list[dict], methodology: str) -> list[dict]:
        raw_moves = value.get(key) if isinstance(value.get(key), list) else []
        parsed: list[dict] = []
        for index, item in enumerate(raw_moves):
            if not isinstance(item, dict):
                continue
            action = clean_text(item.get("action"), 520)
            detail = clean_text(item.get("operating_detail"), 520)
            success = clean_text(item.get("success_signal"), 260)
            failure = clean_text(item.get("failure_trigger"), 260)
            if action and detail and success and failure:
                parsed.append({"sequence": index + 1 + (0 if methodology == "ZERO_TO_ONE" else 4), "methodology": methodology, "action": action, "operating_detail": detail, "success_signal": success, "failure_trigger": failure})
            if len(parsed) == 6:
                break
        return (parsed + fallback[len(parsed):])[:6] if len(parsed) < 4 else parsed[:6]

    def metrics() -> list[dict]:
        raw_metrics = value.get("metrics") if isinstance(value.get("metrics"), list) else []
        parsed: list[dict] = []
        for item in raw_metrics:
            if not isinstance(item, dict):
                continue
            row = {key: clean_text(item.get(key), 360 if key == "why_it_matters" else 180) for key in ("metric", "test_boundary", "cadence", "owner", "why_it_matters")}
            if all(row.values()):
                parsed.append(row)
            if len(parsed) == 12:
                break
        return (parsed + fallback_metrics[len(parsed):])[:12] if len(parsed) < 8 else parsed

    zero = moves("zero_to_one_moves", fallback_zero, "ZERO_TO_ONE")
    shoe = moves("shoe_dog_execution", fallback_shoe, "SHOE_DOG")
    metric_rows = metrics()
    concept = clean_text(brief.concept, 120)
    target = clean_text(brief.target_user, 120)
    thesis = clean_text(value.get("investment_thesis"), 1200) or f"{concept} earns a venture-scale case only if it owns one recurring, expensive decision for {target}, proves paid pull in a narrow beachhead, and converts manual delivery insight into a defensible operating advantage."
    first_30_days = [clean_text(item, 300) for item in value.get("first_30_days", []) if clean_text(item, 300)] if isinstance(value.get("first_30_days"), list) else []
    failure_conditions = [clean_text(item, 300) for item in value.get("failure_conditions", []) if clean_text(item, 300)] if isinstance(value.get("failure_conditions"), list) else []
    first_30_days = (first_30_days + [move["action"] for move in [*zero, *shoe] if move["action"] not in first_30_days])[:8]
    failure_conditions = (failure_conditions + [move["failure_trigger"] for move in [*zero, *shoe] if move["failure_trigger"] not in failure_conditions])[:6]
    display_metrics = [f"{row['metric']}: {row['test_boundary']}" for row in metric_rows[:6]]
    display_execution = [move["action"] for move in [*zero[:3], *shoe[:3]]]
    return {
        "investment_thesis": thesis,
        "zero_to_one_moves": zero,
        "shoe_dog_execution": shoe,
        "metrics": metric_rows,
        "first_30_days": first_30_days,
        "failure_conditions": failure_conditions,
        "capital_discipline": clean_text(value.get("capital_discipline"), 700) or "Do not scale acquisition, hiring, or automation until paid pilots cover direct delivery cost and the same narrow buyer repeats the use case without founder-led persuasion.",
        "core_kpis": display_metrics,
        "hard_data_metrics": [row["why_it_matters"] for row in metric_rows[2:8]],
        "tactical_execution": display_execution,
        "mvp_definition": clean_text(zero[0]["action"], 320),
        "north_star_metric": clean_text(metric_rows[0]["metric"], 240),
        "cheat_sheet_notes": first_30_days[:6],
    }


INDIAN_PERSONA_CITIES = (
    ("Gaya", "Bihar"), ("Indore", "Madhya Pradesh"), ("Surat", "Gujarat"), ("Coimbatore", "Tamil Nadu"),
    ("Ludhiana", "Punjab"), ("Jaipur", "Rajasthan"), ("Kochi", "Kerala"), ("Bhubaneswar", "Odisha"),
    ("Nagpur", "Maharashtra"), ("Mysuru", "Karnataka"), ("Mumbai", "Maharashtra"), ("Bengaluru", "Karnataka"),
    ("Hyderabad", "Telangana"), ("Chennai", "Tamil Nadu"), ("Pune", "Maharashtra"), ("Delhi NCR", "Delhi"),
    ("Ahmedabad", "Gujarat"), ("Lucknow", "Uttar Pradesh"), ("Guwahati", "Assam"), ("Visakhapatnam", "Andhra Pradesh"),
)
INDIAN_PERSONA_ROLES = (
    ("Kirana Store Owner", "B2B", "Keeps neighbourhood inventory, credit, and vendor relationships moving"),
    ("Gen-Z Value Shopper", "CONSUMER", "Influences peer purchases through price comparison and social proof"),
    ("Engineering Team Lead", "B2B", "Controls adoption of tools that affect a product squad's delivery speed"),
    ("Bootstrapped SME Founder", "B2B", "Approves every recurring expense from a tightly watched cash account"),
    ("Women-led Home Business Seller", "B2B", "Runs catalogue, payment follow-up, and repeat orders through mobile channels"),
    ("Tier-3 Distributor", "B2B", "Shapes downstream availability across dealer and retailer relationships"),
    ("UPI-first College Student", "CONSUMER", "Tests price-sensitive digital habits inside high-trust peer groups"),
    ("Apartment Association Treasurer", "B2B", "Can approve or block workflow changes for a dense resident community"),
    ("Private Clinic Administrator", "B2B", "Owns daily patient-flow and staff coordination friction"),
    ("D2C Beauty Buyer", "CONSUMER", "Spends selectively on recommendation-led personal-care discovery"),
    ("Fleet Operations Supervisor", "B2B", "Feels every dispatch exception and driver coordination delay"),
    ("Freelance Creative Professional", "CONSUMER", "Balances irregular income against software and service subscriptions"),
    ("Regional Procurement Manager", "B2B", "Controls vendor entry, payment terms, and operational proof requirements"),
    ("Affluent NRI Family Coordinator", "CONSUMER", "Makes high-trust remote decisions for family needs in India"),
    ("Manufacturing Shift Planner", "B2B", "Can expose whether a workflow survives factory-floor exceptions"),
    ("Local Tuition Centre Owner", "B2B", "Chooses tools only when they reduce parent communication and admin burden"),
    ("Quick-commerce Power User", "CONSUMER", "Sets a high bar for speed, convenience, and visible value"),
    ("Microfinance Field Officer", "B2B", "Operates at the intersection of trust, collections, and low-connectivity constraints"),
    ("Premium Wedding Planner", "B2B", "Purchases reliability and coordination leverage when reputational stakes are high"),
    ("First-generation Salaried Saver", "CONSUMER", "Evaluates every recurring payment against family obligations and savings goals"),
)
INDIAN_GIVEN_NAMES = ("Aarav", "Aditi", "Rohan", "Meera", "Karthik", "Sana", "Ishaan", "Nandini", "Vikram", "Pooja", "Arjun", "Kavya", "Ritesh", "Farah", "Nikhil", "Ananya", "Harsh", "Divya", "Manoj", "Zoya")
INDIAN_SURNAMES = ("Sharma", "Iyer", "Khan", "Patel", "Das")
INDIAN_TIERS = ("VALUE_CONSTRAINED", "MASS_MARKET", "ASPIRATIONAL", "AFFLUENT", "ENTERPRISE_BUDGET")
INDIAN_DECISION_CONTEXTS = (
    "credit-cycle gatekeeper",
    "household-budget decision maker",
    "implementation sign-off owner",
    "repeat-purchase influence node",
    "exception-handling operator",
)
INDIAN_VERDICT_OPENERS = (
    "Straight talk:", "My ledger says this:", "Look, yaar,", "Before I move a rupee,", "From the shop floor,", "As the one signing off,", "No jugaad can hide this:", "Here is the uncomfortable bit:", "My customers will decide only when", "On a Monday morning,", "The family budget test is simple:", "The procurement answer is blunt:", "I have seen this movie before:", "For my team, the dealbreaker is", "Bhai, the maths is not mathing unless", "The WhatsApp group will ignore it when", "I can back this only if", "My staff will mutiny if", "The market does not care about the pitch;", "The first invoice tells me whether",
)


def indian_persona_slots() -> list[dict]:
    """Create 100 India-specific simulation slots spanning tier, role, and geography."""
    slots: list[dict] = []
    for index in range(100):
        city, region = INDIAN_PERSONA_CITIES[index % len(INDIAN_PERSONA_CITIES)]
        role, segment, importance = INDIAN_PERSONA_ROLES[(index * 7) % len(INDIAN_PERSONA_ROLES)]
        tier = INDIAN_TIERS[index % len(INDIAN_TIERS)]
        decision_context = INDIAN_DECISION_CONTEXTS[index // len(INDIAN_PERSONA_CITIES)]
        slots.append({
            "id": f"india_persona_{index + 1:03d}",
            "name": f"{INDIAN_GIVEN_NAMES[index % len(INDIAN_GIVEN_NAMES)]} {INDIAN_SURNAMES[index // len(INDIAN_GIVEN_NAMES)]}",
            "designation": f"{tier.replace('_', ' ').title()} {role} — {city} {decision_context}",
            "market_importance": f"{importance} in {city} and acts as a {decision_context}; this is a simulated buying gatekeeper, not a claimed market-share statistic.",
            "purchasing_power_tier": tier,
            "segment_type": segment,
            "city": city,
            "state_or_region": region,
            "verdict_structure_id": f"india_voice_{index + 1:03d}",
            "voice_directive": INDIAN_VERDICT_OPENERS[index % len(INDIAN_VERDICT_OPENERS)],
        })
    return slots


def fallback_indian_personas(brief: StructuredBusinessInput) -> list[dict]:
    """Produce 100 individually-addressable recovery personas without copying node prose."""
    # Reserve enough room for the persona identity and a complete sentence;
    # otherwise a maximum-length founder brief could overflow IndianPersona's
    # 420-character verdict boundary during an outage recovery.
    concept = clean_text(brief.concept, 72)
    price = clean_text(professional_price(brief.expected_price_point), 48)
    channel = clean_text(brief.acquisition_channel, 64)
    personas: list[dict] = []
    for index, slot in enumerate(indian_persona_slots()):
        sentiments = ("CYNICAL", "SKEPTICAL", "NEUTRAL", "POSITIVE")
        # Recovery output is intentionally varied, too: the initial grammar,
        # decision test, and closing condition change with each profile rather
        # than emitting the same sentence 100 times when Ollama is unavailable.
        verdict_forms = (
            f"{slot['name']} in {slot['city']} will dismiss {concept} until the {price} spend replaces a costly daily workaround without breaking the {channel} habit.",
            f"For this {slot['designation'].lower()}, the question is whether {concept} removes one ugly hand-off; a prettier layer at {price} will not survive the current {channel} routine.",
            f"{slot['voice_directive']} the only believable case for {concept} is a visible win on a live {slot['city']} decision, otherwise the existing {channel} path keeps the money.",
            f"A switch happens here only after {concept} proves that its {price} commitment beats the hidden cost of the present workflow, not because its pitch sounds modern.",
            f"This buyer measures {concept} against the next real exception, so the product must earn trust before the familiar {channel} fallback quietly takes over.",
            f"If {concept} cannot show a repeatable result before the first invoice, this {slot['city']} operator will call the {price} ask unnecessary and move on.",
            f"The adoption vote is conditional: turn one recurring {slot['city']} frustration into an outcome people can verify, or expect the entrenched {channel} behaviour to win.",
            f"{slot['name']}'s rule is blunt—{concept} gets a trial only when its practical gain is clearer than both the {price} trade-off and the effort of changing habits.",
            f"No amount of founder enthusiasm changes this: the offer must outperform the trusted {channel} workaround in a stressful moment before this profile releases budget.",
            f"Here, {concept} is judged by whether the first use changes a real operating choice; vague promises leave the {price} amount parked with the current method.",
            f"This {slot['designation'].lower()} will listen once {concept} makes the cost of doing nothing painfully concrete, then compare it line by line with the existing {channel} route.",
            f"The deal turns on a simple field test in {slot['city']}: if {concept} needs hand-holding after the first outcome, its {price} claim has already lost.",
            f"{slot['voice_directive']} a product earns space in this workflow by solving the messy edge case, not by describing a future dashboard better than the {channel} status quo.",
            f"There is a narrow opening for {concept}, but it closes the instant the buyer sees more training, delay, or risk than the familiar {channel} process carries today.",
            f"From this seat, the product has to create paisa-vasool proof on a real task; otherwise the {price} outlay looks like another avoidable subscription.",
            f"The current routine wins by default, so {concept} needs an unmistakable first-week result before this persona will trade away the certainty of {channel}.",
            f"A credible answer for this buyer is operational, not inspirational: demonstrate that {concept} survives the hard case and the {price} decision becomes defensible.",
            f"{slot['name']} does not need another option; they need {concept} to eliminate a decision delay that the existing {channel} method repeatedly creates.",
            f"The founder gets one shot to prove that {concept} changes the economics of the next transaction; miss it and the buyer will preserve cash and familiar behaviour.",
            f"Call it a win only when this {slot['city']} profile can explain why {concept} is safer, faster, or more profitable than the workaround already embedded in {channel}.",
        )
        # Prefixing the speaker's unique operating identity keeps both the
        # recovery voice and its sentence fingerprint distinct across all 100
        # records, including slots that share a city or role family.
        verdict = clean_text(
            f"{slot['name']} — {slot['designation']}: {verdict_forms[index % len(verdict_forms)]}",
            416,
        ).rstrip(" ,;:-")
        if not verdict.endswith((".", "!", "?")):
            verdict = f"{verdict}."
        personas.append({**slot, "verdict": verdict, "sentiment": sentiments[index % len(sentiments)], "source": "Prudex India market simulator (recovery)"})
    return personas


def normalise_indian_personas(value: object, brief: StructuredBusinessInput) -> list[dict]:
    """Accept a full LLM pool only when it meets every diversity invariant."""
    raw_personas = value if isinstance(value, list) else []
    slots = {slot["id"]: slot for slot in indian_persona_slots()}
    parsed: list[dict] = []
    for item in raw_personas:
        if not isinstance(item, dict):
            continue
        slot = slots.get(clean_text(item.get("id"), 80))
        if not slot:
            continue
        verdict = clean_text(item.get("verdict"), 420)
        designation = clean_text(item.get("designation"), 180)
        importance = clean_text(item.get("market_importance"), 300)
        sentiment = clean_text(item.get("sentiment"), 20).upper()
        if not verdict or not designation or not importance or sentiment not in {"POSITIVE", "CYNICAL", "SKEPTICAL", "NEUTRAL"}:
            continue
        parsed.append({
            **slot,
            "name": clean_text(item.get("name"), 100) or slot["name"],
            "designation": designation,
            "market_importance": importance,
            "verdict": verdict,
            "sentiment": sentiment,
            "source": clean_text(item.get("source"), 120) or "Prudex India market simulator",
        })
    if len(parsed) != 100:
        return fallback_indian_personas(brief)
    try:
        # Validate the rich pool through the public response model's invariants.
        MarketSentiment.model_validate({"personas": parsed, "consumer_responses": [{"persona": item["name"], "response": item["verdict"], "source": item["source"]} for item in parsed[:10]], "reddit_insights": [{"thread": "India market simulation", "insight": "Persona pool generated for founder review.", "source": "Prudex India market simulator"} for _ in range(3)]})
    except ValidationError:
        return fallback_indian_personas(brief)
    return parsed


def v2_market_sentiment(raw: object, nodes: list[dict], brief: StructuredBusinessInput, personas: list[dict] | None = None) -> dict:
    """Expose a 100-person Indian panel and retain ten compact excerpts."""
    value = raw if isinstance(raw, dict) else {}
    panel = personas or normalise_indian_personas(value.get("personas"), brief)
    excerpts = [{"persona": item["name"], "response": item["verdict"], "source": item["source"]} for item in panel[:10]]
    insights: list[dict] = []
    raw_insights = value.get("reddit_insights") if isinstance(value.get("reddit_insights"), list) else []
    for item in raw_insights:
        if not isinstance(item, dict):
            continue
        thread = clean_text(item.get("thread"), 160)
        insight = clean_text(item.get("insight"), 420)
        if thread and insight:
            insights.append({"thread": thread, "insight": insight, "source": restricted_source_tag(item.get("source"))})
        if len(insights) == 6:
            break
    if len(insights) < 3:
        insights.extend([
            {"thread": "Indian buying friction", "insight": "Treat the simulator as a pressure test. Verify every pattern with live conversations before committing capital.", "source": "Prudex India market simulator"},
            {"thread": "Local alternative audit", "insight": "A workflow can look unsophisticated yet win because it is free, trusted, and already embedded in the buyer's day.", "source": "Prudex India market simulator"},
            {"thread": "Price and habit", "insight": "A paid offer is credible only when a specific buyer segment can name the cost of continuing with its current workaround.", "source": "Prudex India market simulator"},
        ][:3 - len(insights)])
    return {"personas": panel, "consumer_responses": excerpts, "reddit_insights": insights[:6]}


def validate_v2_shape(payload: object, brief: StructuredBusinessInput) -> None:
    """Reject every graph that violates the four-level Yin-Yang contract."""
    raw = payload if isinstance(payload, dict) else {}
    nodes = raw.get("nodes") if isinstance(raw.get("nodes"), list) else []
    edges = raw.get("edges") if isinstance(raw.get("edges"), list) else []
    by_id: dict[str, dict] = {}
    titles: set[str] = set()
    for node in nodes:
        if not isinstance(node, dict):
            raise ValueError("Each V2 node must be a JSON object.")
        missing = V2_REQUIRED_NODE_FIELDS.difference(node)
        if missing:
            raise ValueError(f"V2 node is missing required keys: {', '.join(sorted(missing))}.")
        node_id = clean_text(node.get("id"), 80)
        if not node_id or node_id in by_id:
            raise ValueError("V2 node ids must be present and unique.")
        try:
            level = int(node.get("level"))
        except (TypeError, ValueError) as error:
            raise ValueError("V2 node levels must be integers.") from error
        if level not in {1, 2, 3, 4}:
            raise ValueError("V2 graph must stop exactly at Level 4.")
        title = clean_text(node.get("node_title"), 100)
        if not 2 <= len(title.split()) <= 6 or V2_BANNED_TITLE_PATTERN.search(title):
            raise ValueError("V2 node titles must be concise business terminology without filler labels.")
        if int(node["level"]) > 1 and is_raw_brief_echo(title, brief):
            raise ValueError("V2 node titles must abstract rather than echo raw brief language or numbers.")
        if title.lower() in titles:
            raise ValueError("V2 node titles must be unique.")
        if clean_text(node.get("sentiment_type"), 16).lower() not in {"red", "green"}:
            raise ValueError("Every V2 node requires sentiment_type of red or green.")
        if clean_text(node.get("node_status"), 16).upper() not in {"GREEN", "RED", "GREY"}:
            raise ValueError("Every V2 node requires node_status of GREEN, RED, or GREY.")
        if not clean_text(node.get("problem_statement"), 1400) or not clean_text(node.get("suggested_solution"), 1400):
            raise ValueError("Every V2 node requires a problem_statement and a tactical suggested_solution.")
        profiles = node.get("persona_profiles")
        if not isinstance(profiles, list) or len(profiles) > 3 or any(not clean_text(profile, 120) for profile in profiles):
            raise ValueError("persona_profiles must be an array of up to three named stakeholders.")
        by_id[node_id] = node
        titles.add(title.lower())

    pillars = [node_id for node_id, node in by_id.items() if int(node["level"]) == 1]
    pillar_titles = {clean_text(by_id[pillar].get("node_title"), 100) for pillar in pillars}
    if len(pillars) != 3 or pillar_titles != set(V2_PILLAR_TITLES):
        raise ValueError("V2 graph requires exactly Commercial Viability, Customer Desirability, and Operational Feasibility at Level 1.")

    children: dict[str, list[str]] = {}
    for edge in edges:
        if not isinstance(edge, dict):
            raise ValueError("Each V2 edge must be a JSON object.")
        source = clean_text(edge.get("source"), 80)
        target = clean_text(edge.get("target"), 80)
        if source not in by_id or target not in by_id:
            raise ValueError("V2 edges must reference existing nodes.")
        if int(by_id[target]["level"]) != int(by_id[source]["level"]) + 1:
            raise ValueError("V2 edges may connect adjacent levels only.")
        children.setdefault(source, []).append(target)
    parents: dict[str, list[str]] = {}
    for source, targets in children.items():
        for target in targets:
            parents.setdefault(target, []).append(source)

    friction_profiles: list[str] = []
    for node_id, node in by_id.items():
        node_children = children.get(node_id, [])
        if len(node_children) > 3:
            raise ValueError("No V2 node may create more than three branches.")
        level = int(node["level"])
        if level == 1:
            if node_id in parents or clean_text(node.get("node_status"), 16).upper() != "GREY":
                raise ValueError("Level-1 pillars must be GREY roots.")
            if node["persona_profiles"]:
                raise ValueError("Level-1 pillars cannot carry persona pressure tests.")
            if not 1 <= len(node_children) <= 3:
                raise ValueError("Every Level-1 pillar needs one to three abstract strategic topics.")
        if level == 2:
            if len(parents.get(node_id, [])) != 1 or clean_text(node.get("node_status"), 16).upper() != "GREY":
                raise ValueError("Every Level-2 topic must be a GREY child of one pillar.")
            if node["persona_profiles"]:
                raise ValueError("Level-2 topics cannot carry persona pressure tests.")
            if not 1 <= len(node_children) <= 3:
                raise ValueError("Every Level-2 topic needs one to three validation advantages.")
        if level == 3:
            if (
                clean_text(node.get("sentiment_type"), 16).lower() != "green"
                or clean_text(node.get("node_status"), 16).upper() != "GREEN"
                or clean_text(node.get("node_type"), 32) != "solution"
                or len(parents.get(node_id, [])) != 1
            ):
                raise ValueError("Every Level-3 topic must be a green positive validation node.")
            if node["persona_profiles"]:
                raise ValueError("Level-3 validation nodes cannot carry persona pressure tests.")
            if len(node_children) != 1:
                raise ValueError("Every green validation topic must have exactly one red friction beneath it.")
        if level == 4 and node_children:
            raise ValueError("Level-4 V2 nodes must be terminal execution outcomes.")
        if level == 4:
            if (
                clean_text(node.get("sentiment_type"), 16).lower() != "red"
                or clean_text(node.get("node_status"), 16).upper() != "RED"
                or clean_text(node.get("node_type"), 32) != "drop_off"
                or len(parents.get(node_id, [])) != 1
            ):
                raise ValueError("Every Level-4 terminal outcome must be a red implementation friction.")
            profiles = [clean_text(profile, 120) for profile in node["persona_profiles"]]
            if not profiles or not clean_text(node.get("persona_name"), 120):
                raise ValueError("Every red friction needs named stakeholder pressure tests.")
            friction_profiles.extend(profiles)

    if len(friction_profiles) != 15 or len(set(friction_profiles)) != 15:
        raise ValueError("The red frictions must map exactly 15 distinct session personas.")

    try:
        CompetitorForesight.model_validate(raw.get("competitor_foresight"))
    except ValidationError as error:
        raise ValueError("V2 graph requires a complete competitor_foresight object.") from error


def normalise_v2_graph(payload: object, brief: StructuredBusinessInput, personas: list[dict] | None = None) -> dict:
    """Preserve a strict four-level graph and its explicit panel fields."""
    raw = payload if isinstance(payload, dict) else {}
    raw_nodes = raw.get("nodes") if isinstance(raw.get("nodes"), list) else []
    parsed: list[dict] = []
    seen_ids: set[str] = set()
    seen_labels: set[str] = set()
    raw_to_safe: dict[str, str] = {}
    for index, raw_node in enumerate(raw_nodes[:40]):
        if not isinstance(raw_node, dict):
            continue
        try:
            level = int(raw_node.get("level"))
        except (TypeError, ValueError):
            continue
        if not 1 <= level <= 4:
            continue
        label = v2_title(
            raw_node.get("node_title"), raw_node.get("label") or "Strategic Decision Architecture", brief, level
        )
        if label.lower() in seen_labels:
            continue
        node_id = safe_id(raw_node.get("id"), f"signal_{index + 1}")
        while node_id in seen_ids:
            node_id = f"{node_id}_{index + 1}"
        graph_type = clean_text(raw_node.get("type"), 32).lower().replace(" ", "_")
        if graph_type not in VALID_TYPES:
            graph_type = "risk" if clean_text(raw_node.get("node_type"), 40) == "drop_off" else "opportunity"
        resolved_node_type = classify_node_type(raw_node.get("node_type"), level, graph_type)
        problem_statement = clean_text(raw_node.get("problem_statement"), 1400)
        suggested_solution = clean_text(raw_node.get("suggested_solution"), 1400)
        detailed_analysis = clean_text(raw_node.get("detailed_analysis"), 1400) or problem_statement
        parsed.append({
            "id": node_id,
            "node_title": label,
            "label": label,
            "node_verdict": label,
            "type": graph_type,
            "node_type": resolved_node_type,
            "sentiment_type": v2_sentiment(raw_node.get("sentiment_type"), resolved_node_type, graph_type),
            "node_status": v2_node_status(raw_node.get("node_status"), level),
            "problem_statement": problem_statement,
            "summary": clean_text(raw_node.get("summary"), 360),
            "metric": clean_text(raw_node.get("metric"), 360),
            "detailed_analysis": detailed_analysis,
            "persona_name": clean_text(raw_node.get("persona_name"), 100),
            "persona_type": clean_text(raw_node.get("persona_type"), 140),
            "persona_profiles": [clean_text(profile, 120) for profile in raw_node.get("persona_profiles", []) if clean_text(profile, 120)][:3],
            "persona_icon": "",
            "first_person_sentiment": clean_text(raw_node.get("first_person_sentiment"), 700),
            "suggested_solution": suggested_solution,
            "source_tag": restricted_source_tag(raw_node.get("source_tag")),
            "level": level,
        })
        raw_id = clean_text(raw_node.get("id"), 80)
        if raw_id:
            raw_to_safe[raw_id] = node_id
        seen_ids.add(node_id)
        seen_labels.add(label.lower())
    id_map = {node["id"]: node for node in parsed}
    edges: list[dict] = []
    seen_edges: set[tuple[str, str]] = set()
    for edge in raw.get("edges", []):
        if not isinstance(edge, dict):
            continue
        source = raw_to_safe.get(clean_text(edge.get("source"), 80), clean_text(edge.get("source"), 80))
        target = raw_to_safe.get(clean_text(edge.get("target"), 80), clean_text(edge.get("target"), 80))
        if source not in id_map or target not in id_map or (source, target) in seen_edges:
            continue
        if id_map[target]["level"] != id_map[source]["level"] + 1:
            continue
        edges.append({"source": source, "target": target, "relationship": clean_text(edge.get("relationship"), 80) or "informs"})
        seen_edges.add((source, target))
    return {
        "nodes": parsed,
        "edges": edges,
        "board_summary": v2_summary(raw.get("board_summary"), brief),
        "market_sentiment": v2_market_sentiment(raw.get("market_sentiment"), parsed, brief, personas),
        "competitor_foresight": normalise_competitor_foresight(raw.get("competitor_foresight"), brief),
    }


BRANCH_CATEGORIES = ("Desirability", "Viability", "Feasibility")
CATEGORY_NODE_TYPES = {
    "Desirability": "market",
    "Viability": "projection",
    "Feasibility": "opportunity",
}


def dynamic_branch_fallback_label(brief: StructuredBusinessInput, category: str) -> str:
    """Derive a recovery title from the brief, never from a stock taxonomy."""
    source_by_category = {
        "Desirability": brief.core_problem,
        "Viability": f"{brief.expected_price_point} {brief.concept}",
        "Feasibility": brief.acquisition_channel,
    }
    return compact_label(
        source_by_category.get(category, brief.concept),
        compact_label(brief.concept, "Core Brief"),
    )


def serialise_business_brief(brief: StructuredBusinessInput) -> str:
    """Keep the exact five inputs consistently available to each small call."""
    return "\n".join((
        f"Concept: {clean_text(brief.concept, 500)}",
        f"Target User: {clean_text(brief.target_user, 500)}",
        f"Core Problem: {clean_text(brief.core_problem, 500)}",
        f"Expected Price Point: {clean_text(brief.expected_price_point, 200)}",
        f"Acquisition Channel: {clean_text(brief.acquisition_channel, 500)}",
    ))


def parse_llm_json(raw_response: object) -> dict:
    """Parse a JSON object even when Ollama accidentally wraps it in fences."""
    if not isinstance(raw_response, str):
        raise ValueError("Ollama did not return text.")
    response = raw_response.strip()
    if response.startswith("```"):
        response = re.sub(r"^```(?:json)?\s*", "", response, flags=re.IGNORECASE)
        response = re.sub(r"\s*```$", "", response).strip()
    try:
        parsed = json.loads(response)
    except json.JSONDecodeError:
        start = response.find("{")
        if start == -1:
            raise ValueError("Ollama response did not contain a JSON object.")
        try:
            parsed, _ = json.JSONDecoder().raw_decode(response[start:])
        except json.JSONDecodeError as error:
            raise ValueError(f"Ollama returned invalid JSON: {error.msg}") from error
    if not isinstance(parsed, dict):
        raise ValueError("Ollama JSON must be an object.")
    return parsed


def validate_branch_payload(
    payload: dict,
    category: str,
    sanitized_concept: str,
    *,
    allow_analysis_fallback: bool = False,
) -> dict:
    """Accept one executive pillar plus its compact reaction branch."""
    raw_nodes = payload.get("nodes")
    raw_edges = payload.get("edges")
    if not isinstance(raw_nodes, list) or not isinstance(raw_edges, list):
        raise ValueError("Branch JSON requires nodes and edges arrays.")

    pillars: list[dict] = []
    reactions: list[dict] = []
    outcomes: list[dict] = []
    for node in raw_nodes:
        if not isinstance(node, dict):
            continue
        try:
            level = int(node.get("level"))
        except (TypeError, ValueError):
            continue
        if level == 2:
            pillars.append(node)
        elif level == 3:
            reactions.append(node)
        elif level == 4:
            outcomes.append(node)
    if len(pillars) != 1 or len(reactions) < 2 or len(outcomes) < 2:
        raise ValueError(
            "Branch JSON must contain its Level-2 executive pillar, two Level-3 reactions, and two Level-4 outcomes."
        )

    root_payload = pillars[0]
    missing_root_fields = {
        field for field in ("id", "label", "type", "level")
        if not clean_text(root_payload.get(field), 80)
    }
    supplied_analysis = clean_text(root_payload.get("detailed_analysis"), 1400)
    if missing_root_fields:
        raise ValueError(
            f"The Level-2 executive pillar is missing required keys: {', '.join(sorted(missing_root_fields))}."
        )
    if not supplied_analysis and not allow_analysis_fallback:
        raise ValueError("The Level-2 executive pillar is missing detailed_analysis.")

    try:
        branch_root = BranchRootNode.model_validate(
            root_payload,
            context={"sanitized_concept": sanitized_concept, "category": category},
        ).model_dump()
    except ValidationError as error:
        raise ValueError(
            "The Level-2 executive pillar could not be validated."
        ) from error

    executive_summary = clean_text(branch_root["detailed_analysis"], 1400)
    sentence_count = len(re.findall(r"[.!?](?=\s|$)", executive_summary))
    banned_summaries = ("unavailable", "pending", "not available", "n/a", "tbd")
    if (
        branch_root["level"] != 2
        or len(re.findall(r"\S+", clean_text(branch_root["label"], 80))) < 2
        or clean_text(branch_root["label"], 80).lower() in FORBIDDEN_VISIBLE_BRANCH_LABELS
    ):
        raise ValueError("The Level-2 pillar has an invalid identity.")

    invalid_executive_summary = (
        sentence_count != 2
        or any(phrase in executive_summary.lower() for phrase in banned_summaries)
    )
    if invalid_executive_summary and not allow_analysis_fallback:
        raise ValueError(
            "The Level-2 pillar must include exactly two complete, LLM-generated executive-summary sentences."
        )
    if invalid_executive_summary:
        branch_root["detailed_analysis"] = BranchRootNode.model_validate(
            {**root_payload, "detailed_analysis": ""},
            context={"sanitized_concept": sanitized_concept, "category": category},
        ).detailed_analysis

    # Limit every call's payload before it can reach the master map. The final
    # normaliser enforces persona identities, fixes, and graph relationships.
    return {
        "nodes": [branch_root, *reactions[:2], *outcomes[:2]],
        "edges": [edge for edge in raw_edges if isinstance(edge, dict)][:4],
        "board_summary": payload.get("board_summary") if isinstance(payload.get("board_summary"), dict) else None,
    }


def recovery_branch(brief: StructuredBusinessInput, category: str) -> dict:
    """Return only a safe parent after both JSON attempts are unusable.

    normalise_graph supplies the existing contextual child structure, while
    this function ensures the Level-2 node still has a readable narrative.
    """
    pillar_label = dynamic_branch_fallback_label(brief, category)
    branch_root = BranchRootNode.model_validate(
        {
            "id": safe_id(pillar_label, f"{category.lower()}_branch"),
            "label": pillar_label,
            "type": CATEGORY_NODE_TYPES[category],
            "level": 2,
        },
        context={"sanitized_concept": brief.concept, "category": category},
    )
    return {"nodes": [branch_root.model_dump()], "edges": []}


def generate_category_branch(
    brief: StructuredBusinessInput,
    category: str,
    context: RelevantContext,
) -> dict:
    """Run one deliberately narrow Ollama call for one validation category."""
    branch_type = CATEGORY_NODE_TYPES[category]
    board_summary_contract = ""
    if category == "Desirability":
        board_summary_contract = """

Also return a top-level board_summary object. It is the founder's compact,
plainspoken war-room briefing. The JSON property names below are transport keys
only: NEVER repeat them as headings or phrases inside the generated values.
"board_summary": {
  "mvp_definition": "Direct initial execution advice written for this founder.",
  "north_star_metric": "A clear, observable sign that this idea is working.",
  "cheat_sheet_notes": ["Three or four direct moves the founder can make next."]
}
Use YC- and Mom-Test-style evidence discipline: describe what must be observed
or learned, never claim an unverified market fact as true.

Board-summary tone is NON-NEGOTIABLE:
- Speak directly to the founder about this exact concept, audience, price, and route to market, in a calm senior-consultant voice.
- Never use academic or theoretical startup jargon in any board_summary value, including: "MVP", "North Star Metric", "Ideal Customer Profile", "ICP", "product-market fit", "TAM", "SAM", "SOM", "hypothesis", or "framework".
- Do not write generic formulas or recycled templates. Make each line a specific piece of advice, expressed in natural conversational language.
- The first value should describe the initial execution focus without using a canned heading. The second should describe a concrete observable success signal. The notes should be short, specific founder moves.
"""
    branch_prompt = f"""You are the {category} branch of Prudex's business-validation engine.
Return JSON only with this schema: {{"nodes": [...], "edges": [...]}}.

--- BUSINESS BRIEF ---
{serialise_business_brief(brief)}

--- REQUIRED INTERNAL PRE-ANALYSIS (DO NOT OUTPUT THIS SECTION) ---
Before composing JSON, identify the industry and operating context from the five fields above (for example: enterprise hardware, consumer creator commerce, local medical delivery, developer infrastructure, or local services). Build a domain vocabulary from the actual product, buyer, buying motion, operating constraint, and route to market. Every node label, friction, quote, and Suggested Solution must use that domain vocabulary. Treat this as a hard vocabulary sandbox: a drone fleet product must sound like fleet operations and procurement; a clinical product must sound like care delivery and compliance; a creator product must sound like audience behaviour and distribution.

CRITICAL NEGATIVE CONSTRAINTS: DO NOT reuse generic SaaS frameworks. BAN the phrases "Runway Trade-off", "AI Wrapper", "Free Board Loyalty", and "Drop-off" from labels, summaries, metrics, detailed_analysis, and first_person_sentiment. Generate unique industry-specific node labels and friction points. Failure to adapt the vocabulary to this brief's industry is a critical failure.

CRITICAL ANTI-CONCATENATION RULE: NEVER copy, paste, quote, or concatenate the user's original prompt string into detailed_analysis, summaries, labels, or metrics. Write in natural, consultant-grade English. Synthesize the cleaned concept and its business implications; do not repeat the user's wording.

Evidence discipline: use the retrieved startup framework as the validation lens for every insight. Treat YC- and Mom-Test-style principles as decision rules, not proof of market facts; do not invent benchmarks, competitors, or customer evidence.

{context.to_prompt_block()}

Routing enforcement: the retrieved route above is a hard constraint, not a
decorative label. For a consumer viral-loop route, name the concrete sharing,
referral, creator-distribution, repeat-use, or purchase behaviour that creates
momentum. For a local niche-B2B route, name the actual operator, daily service
or staffing workflow, buyer authority, and paid operational result. Never use
consumer-growth language to explain a local B2B workflow, and never invent
enterprise procurement gates for a consumer product. If the retrieved persona
does not fit the route, use its stated domain lens and operating context to
write a specific alternative; do not emit generic placeholder prose.

Generate ONLY this {category} lens: exactly one Level-2 strategic branch, exactly two Level-3 persona reactions, and exactly one Level-4 outcome beneath each reaction. Do not generate the root, other branches, or any other category.
The Level-2 branch label and EVERY node title MUST be invented from this exact brief. Do not use, paraphrase, or output generic branch names such as "Customer Desirability", "Commercial Viability", "Operational Feasibility", "Market Analysis", "Business Opportunity", or "Growth Strategy". A title must name the actual buyer tension, product mechanism, price condition, channel constraint, or operating reality in this brief.
Balanced board contract: the two reactions must intentionally disagree. One is a negative red node_type="drop_off" describing a specific bottleneck; the other is a positive green node_type="solution" describing a concrete advantage or buyer pull. Their Level-4 children must use node_type="solution" and contain a specific response or way to amplify the positive signal. Do not generate two red branches or two negative reactions.
Each node must contain: id, label, node_verdict, detailed_analysis, type, summary, metric, persona_name, persona_type, persona_icon, first_person_sentiment, suggested_solution, level. Each edge must contain: source, target, relationship.
Every node must also include node_type, choosing exactly one of: core, icp, trade_off, drop_off, solution. Use core for the pillar, icp for audience insight, trade_off for a cost or competitive compromise, drop_off for an abandonment risk, and solution for a Define & Fix outcome.
{board_summary_contract}

EXPECTED OUTPUT FORMAT:
{{
  "label": "A brief-specific branch title",
  "detailed_analysis": "Your 2-sentence executive summary goes exactly here."
}}

Parent-node JSON template (copy the SHAPE exactly; replace the example prose with this brief's analysis):
{{
  "id": "brief_specific_branch_id",
  "label": "Brief-specific branch title",
  "node_verdict": "Same brief-specific title",
  "type": "{branch_type}",
  "node_type": "core",
  "level": 2,
  "detailed_analysis": "First executive sentence. Second executive sentence.",
  "summary": "Short supporting summary.",
  "metric": "[B] One contextual decision signal.",
  "persona_name": "",
  "persona_type": "",
  "persona_icon": "",
  "first_person_sentiment": "",
  "suggested_solution": ""
}}
Do not omit detailed_analysis or any other key in this parent node.

Level-2 root-node contract (NON-NEGOTIABLE):
- The dynamically named Level-2 node MUST include a non-empty detailed_analysis with EXACTLY two complete sentences.
- Those two sentences must be an executive summary written from the sanitized Concept in the business brief above; explain this pillar's central business challenge and its consequence for the founder.
- Never return "unavailable", "pending", "N/A", a blank string, a template, or a generic formula for this field. This analysis is required output, not an optional field.
- Never copy the literal example strings "A brief-specific branch title", "Brief-specific branch title", or "Same brief-specific title" into your JSON. They describe a shape only.

Canvas presentation contract:
- label and node_verdict are the same EXACT 2 or 3 punchy words. node_verdict is the only text visible on the canvas sticky note. Never place a sentence, persona name, persona type, emotional quote, or FIX in either field.
- Every Level-3 reaction and Level-4 outcome MUST have separate persona_name, persona_type, persona_icon, and first_person_sentiment fields. Use the exact retrieved persona name, persona type, and icon; never fold them into node_verdict.
- first_person_sentiment is a short, raw, emotionally honest first-person quote in the persona's voice, as though it came from a Reddit or X post. It must use "I", "I'm", "my", or "me". It MUST explicitly name one concrete feature, mechanic, output, integration, or delivery detail from the sanitized Concept, plus at least one of the stated price, target audience, or acquisition channel. A vague reference to "this tool" or "saving time" fails this contract. Bad: "I'm tired of paying for tools; if this does not save time, I'm out." Good: "I'm not paying $21 for another AI mapping screen unless it turns customer evidence into a pitch-deck slide I can show investors tomorrow; I can keep using Miro for free."
- The communication_tone supplied for each retrieved persona is a hard voice constraint. Match its rhythm, directness, and emotional register when writing that persona's first_person_sentiment. Do not blend two people into one generic founder voice: the two quotes in this branch must feel meaningfully different (for example, angry, skeptical, confused, or excited).
- detailed_analysis is the click-to-expand consultant narrative. It explains why the quoted friction matters for this founder. A Level-4 detailed_analysis must include the complete "Name (Role): objection. SUGGESTED SOLUTION: tactical action." outcome.
- For the Level-2 pillar, detailed_analysis MUST be a natural, flowing two-sentence executive summary of the core {category.lower()} challenge. Speak like a senior McKinsey consultant. Do not use generic formulas, sentence fragments, or phrasing such as "Whether [concept] solves [problem]". Synthesize the business implications instead.

Suggested Solution contract (NON-NEGOTIABLE):
- Each Level-4 outcome MUST set suggested_solution to EXACTLY a three-step markdown list using `1.`, `2.`, and `3.` on separate lines. Each step is an imperative, concrete founder action tied directly to this business brief. Name a specific product mechanism, prototype, offer, integration, or decision artifact AND a precise audience, channel, budget, price, timebox, or launch condition from the brief.
- The Level-4 metric must use exactly: "Name (Role): industry-specific objection. SUGGESTED SOLUTION: one-line rationale." The UI renders the complete three-step plan from suggested_solution, not from a generic sentence.
- STRICTLY FORBIDDEN generic advice includes: "Focus on user needs", "Consider pivoting", "Use the selected signal", "Improve the experience", "Build trust", "Validate demand", or "Test with users". Do not disguise these phrases with minor wording changes.
- Bad Suggested Solution: "Focus on user needs and consider a pivot." Good Suggested Solution step: "Build a clickable investor-export flow before the full dashboard, then spend $50 on LinkedIn ads aimed at Series-A founders and retain the $21/month offer only if those clicks produce export requests."
- Do not prescribe a broad research programme or a generic workflow. The outcome must read like a founder can execute it this week and see a binary signal.

Mandatory retrieval rules:
1. Use each retrieved persona exactly once. Every Level-3 summary must begin "Name (Role):" and directly incorporate that persona's core objection or drop_off_trigger. Its separate persona_name, persona_type, persona_icon, and first_person_sentiment fields must identify the same person.
2. Every Level-4 metric must use exactly: "Name (Role): their industry-specific objection. SUGGESTED SOLUTION: one-line rationale." It must use the SAME persona as its parent and directly adapt the retrieved framework's fix_application. Its separate suggested_solution value must be the required three-step tactical markdown list. Carry the parent's persona metadata and a first-person sentiment into the Level-4 node too. Do not copy these field names into prose fields.
3. The final edge for each outcome must be one of: "requires pivot", "mitigated by", "solved by", or "unlocked via".
4. Labels are exactly 2–3 concise, business-specific words. Level-3 metrics start with [C]. Level-4 metrics have no evidence prefix.
5. Never output a generic framework, an ungrounded statistic, a placeholder, or a numbered filler node. A focused prototype, ad spend, offer, or time-boxed action is allowed only when it is an explicit, product-specific FIX rather than a generic workflow. Do not introduce any persona, framework, or fact outside the retrieved context.
"""
    last_error: Exception | None = None
    for attempt in range(2):
        prompt = branch_prompt
        if attempt:
            prompt += """

JSON REPAIR RETRY: The previous response was malformed or omitted a required
parent-node field. Return the complete branch JSON again, with no Markdown or
explanation. Follow the parent-node template exactly, especially the
two-sentence detailed_analysis value.
"""
        try:
            response = requests.post(
                "http://localhost:11434/api/generate",
                json={
                    "model": "llama3.1",
                    "prompt": prompt,
                    "stream": False,
                    "format": "json",
                    "keep_alive": "10m",
                    "options": {
                        "temperature": 0.35,
                        "repeat_penalty": 1.14,
                        "num_predict": 900,
                        "num_ctx": 4096,
                    },
                },
                timeout=(5, 45),
            )
            response.raise_for_status()
            return validate_branch_payload(
                parse_llm_json(response.json().get("response")),
                category,
                brief.concept,
                allow_analysis_fallback=attempt == 1,
            )
        except (requests.RequestException, ValueError, TypeError, json.JSONDecodeError) as error:
            last_error = error
            print(
                f"Ollama {category} branch attempt {attempt + 1} failed: {error}"
            )

    # A rare double malformed response should not fail the complete map. The
    # generated parent carries an explicit, contextual safety summary; the
    # normaliser then supplies the remaining readable branch structure.
    print(f"Ollama {category} branch using safe recovery: {last_error}")
    return recovery_branch(brief, category)


def legacy_v2_recovery_graph(brief: StructuredBusinessInput) -> dict:
    """Build a complete brief-specific board only if both V2 model attempts fail."""
    root_label = compact_label(brief.concept, "Core Brief")
    drivers = (
        (brief.core_problem, "risk", "drop_off", "Problem pressure"),
        (brief.expected_price_point, "cost", "trade_off", "Price condition"),
        (brief.acquisition_channel, "opportunity", "solution", "Channel access"),
    )
    nodes: list[dict] = [{
        "id": "root", "label": root_label, "node_verdict": root_label,
        "type": "concept", "node_type": "core", "level": 1,
        "summary": f"{brief.concept} is being assessed against the stated buyer, problem, price, and route to market.",
        "metric": "[B] A structured board requires direct verification before commitment.",
        "detailed_analysis": f"The decision rests on whether {brief.concept} can remove {brief.core_problem} for {brief.target_user}. Each branch isolates a condition that can either support or constrain that case.",
        "source_tag": "Established startup books",
    }]
    edges: list[dict] = []
    for branch_index, (seed, graph_type, node_type, prefix) in enumerate(drivers, start=1):
        branch_label = compact_label(seed, f"{prefix} {branch_index}")
        branch_id = f"branch_{branch_index}"
        nodes.append({
            "id": branch_id, "label": branch_label, "node_verdict": branch_label,
            "type": graph_type, "node_type": "core", "level": 2,
            "summary": f"This branch evaluates how {seed} changes the case for {brief.concept}.",
            "metric": "[B] Founder decision condition.",
            "detailed_analysis": f"{branch_label} is a brief-specific condition rather than a generic business category. It determines whether the current plan can move from interest to a real buyer decision.",
            "source_tag": "Established startup books",
        })
        edges.append({"source": "root", "target": branch_id, "relationship": "defines condition"})
        for signal_index, signal_kind in enumerate(("Buyer evidence", "Execution pressure", "Support signal"), start=1):
            signal_label = compact_label(f"{signal_kind} {branch_label}", f"{signal_kind} {signal_index}")
            signal_id = f"signal_{branch_index}_{signal_index}"
            persona_name = f"{branch_label} evaluator {signal_index}"
            positive = signal_index == 3
            nodes.append({
                "id": signal_id, "label": signal_label, "node_verdict": signal_label,
                "type": "opportunity" if positive else "risk", "node_type": "solution" if positive else "drop_off", "level": 3,
                "summary": f"{persona_name}: evaluates {seed} against the actual buyer workflow.",
                "metric": "[C] Requires session-specific buyer evidence.",
                "detailed_analysis": f"This signal captures how {seed} affects the proposed {brief.concept} for {brief.target_user}.",
                "persona_name": persona_name, "persona_type": f"Session-specific {brief.target_user}",
                "first_person_sentiment": f"I need to see how {brief.concept} changes {seed} before I change the way I work.",
                "source_tag": "Reddit (simulated persona)",
            })
            edges.append({"source": branch_id, "target": signal_id, "relationship": "reveals signal"})
            consequence_id = f"consequence_{branch_index}_{signal_index}"
            consequence_label = compact_label(f"Cascade {signal_index} {branch_label}", f"Cascading condition {signal_index}")
            nodes.append({
                "id": consequence_id, "label": consequence_label, "node_verdict": consequence_label,
                "type": "bottleneck" if not positive else "opportunity", "node_type": "drop_off" if not positive else "solution", "level": 4,
                "summary": f"If unresolved, {seed} changes the likelihood of adoption or execution.",
                "metric": "[B] Cascading consequence to verify.",
                "detailed_analysis": f"The effect of {seed} compounds after the first buyer interaction and should be measured before the plan is expanded.",
                "persona_name": persona_name, "persona_type": f"Session-specific {brief.target_user}",
                "first_person_sentiment": f"I will only continue if the next step proves that {brief.concept} addresses {seed} in my real context.",
                "source_tag": "Established startup books",
            })
            edges.append({"source": signal_id, "target": consequence_id, "relationship": "creates consequence"})
            action_id = f"action_{branch_index}_{signal_index}"
            action_label = compact_label(f"Execute {signal_index} {branch_label}", f"Execution action {signal_index}")
            action = f"1. Put one {brief.concept} workflow in front of {brief.target_user} through {brief.acquisition_channel}.\n2. Measure the decision condition created by {seed} before asking for a larger commitment.\n3. Keep {brief.expected_price_point} only when the buyer can name the concrete result."
            nodes.append({
                "id": action_id, "label": action_label, "node_verdict": action_label,
                "type": "opportunity", "node_type": "solution", "level": 5,
                "summary": f"A bounded execution action for {branch_label}.",
                "metric": "[B] Direct action tied to the active condition.",
                "detailed_analysis": f"This action converts the {branch_label} condition into an observable buyer decision.",
                "persona_name": persona_name, "persona_type": f"Session-specific {brief.target_user}",
                "first_person_sentiment": f"I would reconsider if this action proves {brief.concept} handles {seed} without adding work for me.",
                "suggested_solution": action, "source_tag": "Established startup books",
            })
            edges.append({"source": consequence_id, "target": action_id, "relationship": "requires action"})
    return {"nodes": nodes, "edges": edges, "board_summary": {}, "market_sentiment": {}}


def recovery_title(seed: object, qualifier: str, fallback: object) -> str:
    """Create a short, brief-specific title without counters or stage names."""
    stop_words = {"the", "and", "for", "with", "from", "that", "this", "into", "your", "their", "about", "during", "through"}
    words = [word.capitalize() for word in re.findall(r"[A-Za-z0-9]+", clean_text(seed, 180)) if word.lower() not in stop_words]
    fallback_words = [word.capitalize() for word in re.findall(r"[A-Za-z0-9]+", clean_text(fallback, 180)) if word.lower() not in stop_words]
    base = (words or fallback_words)[:2]
    if len(base) == 1:
        base.append(qualifier)
    else:
        base.append(qualifier)
    return " ".join(base[:3])


def recovery_solution(brief: StructuredBusinessInput, focus: str) -> str:
    """Return a concrete plan derived from all five submitted fields."""
    return "\n".join((
        f"1. Configure one {focus.lower()} path inside {brief.concept} for {brief.target_user}.",
        f"2. Put that path in front of qualified buyers through {brief.acquisition_channel} and record the decision point.",
        f"3. Keep the {brief.expected_price_point} offer only when buyers can name the result it creates for {brief.core_problem}.",
    ))


def legacy_four_level_recovery_graph(brief: StructuredBusinessInput) -> dict:
    """Create a bounded, brief-derived four-level tree if the model response is unusable."""
    root_title = recovery_title(brief.concept, "Decision", brief.core_problem)
    branch_specs = (
        (brief.core_problem, "Constraint", "risk", "core", "red", "Friction", "Proof"),
        (brief.expected_price_point, "Commitment", "cost", "trade_off", "red", "Resistance", "Value"),
        (brief.acquisition_channel, "Reach", "opportunity", "solution", "green", "Friction", "Proof"),
    )
    nodes: list[dict] = []
    edges: list[dict] = []

    def add_node(
        *, node_id: str, title: str, level: int, graph_type: str, node_type: str,
        sentiment: str, problem: str, solution: str, source: str,
        persona_name: str = "", persona_type: str = "", sentiment_quote: str = "",
    ) -> None:
        nodes.append({
            "id": node_id,
            "node_title": title,
            "label": title,
            "node_verdict": title,
            "type": graph_type,
            "node_type": node_type,
            "sentiment_type": sentiment,
            "problem_statement": problem,
            "summary": problem,
            "metric": "[B] Needs direct observation before expansion.",
            "detailed_analysis": problem,
            "persona_name": persona_name,
            "persona_type": persona_type,
            "persona_icon": "",
            "first_person_sentiment": sentiment_quote,
            "suggested_solution": solution,
            "source_tag": source,
            "level": level,
        })

    add_node(
        node_id="root",
        title=root_title,
        level=1,
        graph_type="concept",
        node_type="core",
        sentiment="green",
        problem=(
            f"{brief.concept} must prove that it can resolve {brief.core_problem} for "
            f"{brief.target_user} at {brief.expected_price_point}."
        ),
        solution=recovery_solution(brief, root_title),
        source="The Mom Test",
    )

    for branch_index, (seed, branch_qualifier, graph_type, branch_node_type, branch_sentiment, red_qualifier, green_qualifier) in enumerate(branch_specs, start=1):
        branch_title = recovery_title(seed, branch_qualifier, brief.concept)
        branch_id = f"branch_{branch_index}"
        add_node(
            node_id=branch_id,
            title=branch_title,
            level=2,
            graph_type=graph_type,
            node_type=branch_node_type,
            sentiment=branch_sentiment,
            problem=f"{branch_title} can change whether {brief.target_user} accepts {brief.concept} through {brief.acquisition_channel}.",
            solution=recovery_solution(brief, branch_title),
            source="Zero to One",
        )
        edges.append({"source": "root", "target": branch_id, "relationship": "defines decision"})

        signal_specs = ((red_qualifier, "red", "risk", "drop_off"), (green_qualifier, "green", "opportunity", "solution"))
        for signal_index, (qualifier, sentiment, signal_type, signal_node_type) in enumerate(signal_specs, start=1):
            signal_title = recovery_title(seed, qualifier, brief.target_user)
            signal_id = f"signal_{branch_index}_{signal_index}"
            role = "Budget Owner" if signal_index == 1 else "Workflow Lead"
            persona_name = recovery_title(f"{seed} {brief.target_user}", role, branch_title)
            persona_type = f"{brief.target_user} exposed to {branch_title.lower()}"
            quote = (
                f"I need {brief.concept} to address {seed} before I change my process; "
                f"the {brief.expected_price_point} commitment has to make sense in my day-to-day work."
            )
            add_node(
                node_id=signal_id,
                title=signal_title,
                level=3,
                graph_type=signal_type,
                node_type=signal_node_type,
                sentiment=sentiment,
                problem=f"{persona_name} sees {seed} as the point where the proposed buyer journey can stall or gain traction.",
                solution=recovery_solution(brief, signal_title),
                source="Reddit (simulated persona)",
                persona_name=persona_name,
                persona_type=persona_type,
                sentiment_quote=quote,
            )
            edges.append({"source": branch_id, "target": signal_id, "relationship": "reveals pressure" if sentiment == "red" else "reveals advantage"})

            outcome_title = recovery_title(seed, "Remedy" if sentiment == "red" else "Leverage", brief.concept)
            outcome_id = f"outcome_{branch_index}_{signal_index}"
            add_node(
                node_id=outcome_id,
                title=outcome_title,
                level=4,
                graph_type="bottleneck" if sentiment == "red" else "opportunity",
                node_type="solution" if sentiment == "green" else "drop_off",
                sentiment=sentiment,
                problem=f"Without a specific response to {seed}, {brief.concept} cannot turn this buyer condition into a dependable decision.",
                solution=recovery_solution(brief, outcome_title),
                source="Lean Startup",
                persona_name=persona_name,
                persona_type=persona_type,
                sentiment_quote=quote,
            )
            edges.append({"source": signal_id, "target": outcome_id, "relationship": "requires response" if sentiment == "red" else "unlocks value"})

    return {"nodes": nodes, "edges": edges, "board_summary": {}, "market_sentiment": {}}


def v2_recovery_graph(brief: StructuredBusinessInput) -> dict:
    """Build the exact four-level graph when the local model is unavailable.

    This path deliberately keeps raw brief language out of canvas titles. The
    prose may discuss the founder's actual offer; the board labels remain
    abstract business terminology, as required by the anti-lazy contract.
    """
    pillar_specs = (
        ("Commercial Viability", "Contribution Margin Integrity", "Revenue Retention Durability", "Observable Buyer Pull", "Repeatable Economic Value", "Margin Erosion Exposure", "Renewal Resistance Exposure"),
        ("Customer Desirability", "Urgency Triggered Adoption", "Behavioral Switching Incentives", "Immediate Benefit Recognition", "Habitual Usage Potential", "Incumbent Habit Inertia", "Value Perception Gap"),
        ("Operational Feasibility", "Channel Conversion Reliability", "Delivery Capacity Resilience", "Distribution Access Strength", "Repeatable Service Execution", "Acquisition Dependency Exposure", "Implementation Load Creep"),
    )
    profile_roles = (
        "Budget Owner", "Daily Operator", "Technical Reviewer", "Team Lead", "Procurement Partner",
        "Finance Sponsor", "Implementation Owner", "Skeptical Buyer", "Workflow Champion", "Risk Owner",
        "Channel Partner", "Executive Sponsor", "Field Manager", "Customer Advocate", "Renewal Owner",
    )
    nodes: list[dict] = []
    edges: list[dict] = []
    profile_cursor = 0

    def solution_for(focus: str) -> str:
        return "\n".join((
            f"1. Build one {focus.lower()} decision path in {brief.concept} for {brief.target_user}.",
            f"2. Run it through {brief.acquisition_channel} and capture the buyer's yes-or-no condition.",
            f"3. Keep {brief.expected_price_point} only when the path directly reduces {brief.core_problem}.",
        ))

    def add_node(
        *, node_id: str, title: str, level: int, graph_type: str, node_type: str,
        sentiment: str, status: str, problem: str, source: str, profiles: list[str] | None = None,
    ) -> None:
        pressure_profiles = profiles or []
        nodes.append({
            "id": node_id,
            "node_title": title,
            "label": title,
            "node_verdict": title,
            "type": graph_type,
            "node_type": node_type,
            "sentiment_type": sentiment,
            "node_status": status,
            "problem_statement": problem,
            "summary": problem,
            "metric": "[B] Requires an observed buyer decision.",
            "detailed_analysis": problem,
            "persona_name": pressure_profiles[0] if pressure_profiles else "",
            "persona_type": f"{brief.target_user} stakeholder" if pressure_profiles else "",
            "persona_profiles": pressure_profiles,
            "persona_icon": "",
            "first_person_sentiment": (
                f"I need {brief.concept} to show a clear response to {problem.lower()} before I accept {brief.expected_price_point}."
                if pressure_profiles else ""
            ),
            "suggested_solution": solution_for(title),
            "source_tag": source,
            "level": level,
        })

    for pillar_index, (pillar_title, topic_one, topic_two, advantage_one, advantage_two, friction_one, friction_two) in enumerate(pillar_specs, start=1):
        pillar_id = f"pillar_{pillar_index}"
        add_node(
            node_id=pillar_id,
            title=pillar_title,
            level=1,
            graph_type="market" if pillar_index == 2 else "projection" if pillar_index == 1 else "opportunity",
            node_type="core",
            sentiment="green",
            status="GREY",
            problem=f"{pillar_title} determines whether {brief.concept} can turn the stated buyer, pain, price, and route to market into a dependable decision.",
            source="YC",
        )

        for topic_index, (topic_title, advantage_title, friction_title) in enumerate(
            ((topic_one, advantage_one, friction_one), (topic_two, advantage_two, friction_two)), start=1
        ):
            topic_id = f"topic_{pillar_index}_{topic_index}"
            add_node(
                node_id=topic_id,
                title=topic_title,
                level=2,
                graph_type="market",
                node_type="icp",
                sentiment="green",
                status="GREY",
                problem=f"{topic_title} is the strategic condition that must hold for {brief.concept} to earn adoption from {brief.target_user}.",
                source="Google (simulated market scan)",
            )
            edges.append({"source": pillar_id, "target": topic_id, "relationship": "frames strategic topic"})

            advantage_id = f"advantage_{pillar_index}_{topic_index}"
            add_node(
                node_id=advantage_id,
                title=advantage_title,
                level=3,
                graph_type="opportunity",
                node_type="solution",
                sentiment="green",
                status="GREEN",
                problem=f"{advantage_title} is the positive proof required before the founder can treat {brief.concept} as more than an attractive narrative.",
                source="The Mom Test",
            )
            edges.append({"source": topic_id, "target": advantage_id, "relationship": "requires validation"})

            profile_count = 3 if profile_cursor < 9 else 2
            profiles = [
                f"{profile_roles[profile_cursor + offset]} {profile_cursor + offset + 1}"
                for offset in range(profile_count)
            ]
            profile_cursor += profile_count
            friction_id = f"friction_{pillar_index}_{topic_index}"
            add_node(
                node_id=friction_id,
                title=friction_title,
                level=4,
                graph_type="bottleneck",
                node_type="drop_off",
                sentiment="red",
                status="RED",
                problem=(
                    f"{friction_title} can prevent the {topic_title.lower()} upside when "
                    f"{brief.target_user} compares {brief.concept} with their current approach."
                ),
                source="Reddit (simulated persona pressure test)",
                profiles=profiles,
            )
            edges.append({"source": advantage_id, "target": friction_id, "relationship": "exposes implementation friction"})

    return {
        "nodes": nodes,
        "edges": edges,
        "board_summary": {},
        "market_sentiment": {},
        "competitor_foresight": default_competitor_foresight(brief),
    }


def indian_market_grounding_packet(brief: StructuredBusinessInput) -> str:
    """Give every local-model call source-linked research lanes without faking facts."""
    grounding = default_competitor_foresight(brief)["market_grounding"]
    return json.dumps(grounding, ensure_ascii=False, indent=2)


def generate_indian_persona_engine(brief: StructuredBusinessInput) -> list[dict]:
    """Generate 100 genuinely separate Indian buying voices in bounded batches.

    Four 25-person calls are materially more reliable than asking a local model
    to emit a graph plus 100 rich records in one response. A strict recovery
    pool still preserves the public contract when Ollama is unavailable.
    """
    slots = indian_persona_slots()
    brief_text = serialise_business_brief(brief)
    grounding = indian_market_grounding_packet(brief)
    generated: list[dict] = []
    for batch_index in range(4):
        batch = slots[batch_index * 25:(batch_index + 1) * 25]
        prompt = f"""You are Prudex's Mirofish-style Indian market simulation engine. Return JSON only.

--- BUSINESS BRIEF ---
{brief_text}

--- INDIA MARKET RESEARCH LANES ---
{grounding}

Generate exactly the 25 assigned persona records below. Do not add, remove, rename, or reuse an ID.
{json.dumps(batch, ensure_ascii=False)}

Required JSON shape:
{{
  "personas": [
    {{
      "id": "assigned ID",
      "name": "unique Indian name",
      "designation": "hyper-specific buyer role and city",
      "market_importance": "specific decision authority or purchasing influence; never invent market-share statistics",
      "verdict": "one slang-aware, single-sentence Indian-market judgement about this exact brief",
      "sentiment": "POSITIVE | CYNICAL | SKEPTICAL | NEUTRAL",
      "purchasing_power_tier": "assigned tier exactly",
      "segment_type": "assigned segment exactly",
      "city": "assigned city exactly",
      "state_or_region": "assigned state or region exactly",
      "verdict_structure_id": "assigned structure ID exactly",
      "source": "Prudex India market simulator"
    }}
  ]
}}

Non-negotiable diversity contract:
- This is batch {batch_index + 1} of 4 in a 100-person panel. Treat every record as a different human with a distinct economic reality, vocabulary, and decision power.
- Preserve the assigned city, tier, segment, id, and verdict_structure_id. Make the designation and verdict specific to the role and city.
- No verdict may reuse the sentence structure, opener, cadence, metaphor, or closing move of another record. Do not begin two verdicts with the same words. The assigned voice directive is a constraint, not text to copy.
- Use Indian spoken register only where natural: examples include yaar, boss, paisa vasool, jugaad, or scene; never force slang into every person.
- A verdict must state a concrete purchase or adoption judgement tied to the product, price, local alternative, or channel. Ban template phrases including "I need to see", "I would pay if", "this tool", "saving time", and "it depends".
- Never claim that a person controls a percentage of a market, that a startup shipped something, or that Inc42/YC reports a fact unless it is explicitly in the research lanes. Mark only the provided research lanes as source-linked.
"""
        try:
            response = requests.post(
                "http://localhost:11434/api/generate",
                json={
                    "model": "llama3.1",
                    "prompt": prompt,
                    "stream": False,
                    "format": "json",
                    "keep_alive": "10m",
                    "options": {"temperature": 0.82, "repeat_penalty": 1.24, "num_predict": 3600, "num_ctx": 8192},
                },
                timeout=(5, 75),
            )
            response.raise_for_status()
            payload = parse_llm_json(response.json().get("response"))
            records = payload.get("personas") if isinstance(payload.get("personas"), list) else []
            if len(records) != 25:
                raise ValueError("Persona batch did not contain exactly 25 records.")
            generated.extend(records)
        except (requests.RequestException, ValueError, TypeError, json.JSONDecodeError) as error:
            print(f"Indian persona batch {batch_index + 1} recovery used: {error}")
            return fallback_indian_personas(brief)
    return normalise_indian_personas(generated, brief)


def _legacy_monolithic_generate_v2_graph(brief: StructuredBusinessInput) -> dict:
    """Deprecated pre-pipeline implementation kept only for migration reference."""
    brief_text = serialise_business_brief(brief)
    session_id = uuid4().hex[:10]
    try:
        assignments = get_persona_assignments(brief_text, panel_size=15)
        contexts = [
            get_relevant_context(brief_text, category, personas=assignments.get(category))
            for category in BRANCH_CATEGORIES
        ]
    except (RAGUnavailableError, ValueError) as error:
        print(f"V2 retrieval unavailable: {error}")
        return normalise_v2_graph(v2_recovery_graph(brief), brief, fallback_indian_personas(brief))

    retrieval = "\n\n".join(context.to_prompt_block() for context in contexts)
    # The panel has its own four-batch generation pass. Keeping it out of the
    # graph call prevents graph nodes from stealing tokens from 100 distinct
    # customer voices or producing a shallow one-sentence panel.
    indian_personas = generate_indian_persona_engine(brief)
    india_grounding = indian_market_grounding_packet(brief)
    prompt = f"""You generate one Prudex V2 decision graph. Return JSON only.

--- BUSINESS BRIEF ---
{brief_text}

--- SESSION ID ---
{session_id}

--- PERMITTED GROUNDING ONLY ---
For graph nodes, use only Reddit, Google, DuckDuckGo, Zero to One, Shoe Dog, The Psychology of Money, The Mom Test, and Lean Startup as simulated grounding categories. Never invent statistics, company facts, funding data, user counts, launches, funding rounds, or web results. Every node source_tag must begin with one of those categories.

For competitor_foresight only, YC and Inc42 may be used through the India source packet below. A listed URL is a research lane, not proof of a company-specific claim. Mark every unsourced move as HYPOTHESIS and say "No source-linked recent move supplied; founder verification required." instead of inventing a launch.

--- INDIA COMPETITOR RESEARCH LANES ---
{india_grounding}

--- RETRIEVAL CONTEXT ---
{retrieval}

The 15 retrieved profiles are behavioural input only. Do NOT reuse their names. Create exactly 15 new, unique, industry-specific graph-pressure personas for this session. Give each a distinct role, operating context, and first-person pressure point tied directly to the brief. Never use stock founder personas or repeat a persona name. The 100-person India panel is generated separately and must not be echoed in this graph payload.

You are a super-senior operator, not a generic accelerator mentor. Assess the brief through these three non-negotiable lenses:
1. Zero to One: identify whether the proposition creates monopoly-grade differentiation or is merely a 1-to-N clone.
2. Shoe Dog: expose operational grit, supply-chain, delivery, and execution failures that can kill a superficially attractive plan.
3. The Psychology of Money: distinguish stated enthusiasm from actual consumer or buyer spending behavior, loss aversion, and willingness to switch.
If the business is traditional or lacks a defensible wedge, say so plainly in the relevant analysis and foresight. Classify it as saturated; do not soften the verdict with accelerator clichés.

CRITICAL ANTI-LAZY EXTRACTION RULE: never copy a raw phrase, literal number, currency amount, audience label, channel label, or wording from the brief into node_title. node_title must be a 3–6 word professional abstraction of the commercial mechanism. Translate raw facts into strategic terminology: a low monthly price becomes "Low-Ticket Subscription Margins"; a campus collaboration becomes "Campus Network Effects". Raw details belong only in problem_statement, detailed_analysis, or suggested_solution.

Create EXACTLY this 4-level Yin-Yang tree. Never create Level 5:
- Level 1: EXACTLY these three GREY roots, with no parent and no other nodes: "Commercial Viability", "Customer Desirability", and "Operational Feasibility".
- Level 2: each root creates 1 to 3 GREY strategic sub-topics. Their titles must be abstracted, brief-specific business terminology.
- Level 3: every Level-2 topic creates 1 to 3 GREEN positive validation/advantage nodes. Every Level-3 topic has sentiment_type="green", node_status="GREEN", and node_type="solution".
- Level 4: every green Level-3 topic connects to EXACTLY one RED implementation friction. Every Level-4 node has sentiment_type="red", node_status="RED", and node_type="drop_off". It is terminal and contains the tactical suggested_solution.
- No node at any level may have more than 3 children.

Every node MUST contain these exact required keys: id, node_title, sentiment_type, node_status, problem_statement, suggested_solution, level, type, node_type, detailed_analysis, source_tag, persona_profiles. You may also include label, node_verdict, summary, metric, persona_name, persona_type, first_person_sentiment.
- node_title is the 3-6 word abstract title rendered on the canvas, except the three fixed Level-1 titles. Set label and node_verdict equal to node_title when you include them.
- node_status is exactly "GREY" for Levels 1–2, "GREEN" for Level 3, and "RED" for Level 4. sentiment_type remains "green" for neutral/positive nodes and "red" for frictions.
- problem_statement states the specific problem caused or exposed by this node.
- suggested_solution is a concrete, context-specific 2-3 step action that responds to that exact problem; it is mandatory for every node.
- persona_profiles is [] for Levels 1–3. Every red Level-4 friction contains 1–3 of the new session personas. Across all red frictions, distribute exactly 15 distinct persona profiles with no repeats. persona_name is the first profile on that red friction.

CRITICAL: Do not use generic looping labels including "Cascade 1", "Cascade", "Execute", "Execute 2", "Evaluator", "Signal", "Outcome", "Action", or numbered filler. Apart from the fixed pillars, titles must be 3-6 words of abstract business insight such as "Manual Verification Delay". A title must name a synthesized commercial mechanism, buyer condition, price constraint, channel condition, or operating issue without copying raw brief wording. Do not reuse titles or use generic software vocabulary.

Required node shape (copy the keys exactly; replace every value with brief-specific content):
{{
  "id": "manual_verification_delay",
  "node_title": "Manual Verification Delay",
  "sentiment_type": "red",
  "node_status": "RED",
  "problem_statement": "Specific business problem created by this condition.",
  "suggested_solution": "1. Concrete action.\n2. Concrete action.\n3. Concrete action.",
  "level": 4,
  "type": "bottleneck",
  "node_type": "drop_off",
  "detailed_analysis": "A concise explanation of the business consequence.",
  "source_tag": "Reddit (simulated persona)",
  "persona_name": "A new session-specific stakeholder",
  "persona_profiles": ["A new session-specific stakeholder", "A second distinct stakeholder"]
}}

Each edge requires source, target, relationship. Edges connect only adjacent levels.

Also return:
"board_summary": {{
  "investment_thesis": "A blunt, 2-4 sentence investment case or rejection case tailored to the brief. State the monopoly condition, the 1-to-N clone risk, and the operational proof still missing.",
  "zero_to_one_moves": [
    {{"sequence":1,"methodology":"ZERO_TO_ONE","action":"Concrete beachhead move tied to the exact buyer and job.","operating_detail":"Specific experiment, artifact, or sales motion.","success_signal":"Observable paid or behavioural proof.","failure_trigger":"Explicit condition that kills the thesis."}}
  ],
  "shoe_dog_execution": [
    {{"sequence":5,"methodology":"SHOE_DOG","action":"Concrete gritty delivery or supply-chain move.","operating_detail":"Exact manual operating process to shadow or run.","success_signal":"Observable operational proof.","failure_trigger":"Explicit delivery or margin failure."}}
  ],
  "metrics": [
    {{"metric":"Specific metric name","test_boundary":"A numeric threshold, target, or measurement rule; label it as a pilot target, never as a market fact.","cadence":"Daily|Weekly|Per pilot","owner":"Founder or named operating role","why_it_matters":"Why this changes the investment decision."}}
  ],
  "first_30_days": ["Six to ten ordered, brief-specific actions: customer access, concierge delivery, pricing test, operating instrumentation, and hard stop."],
  "failure_conditions": ["Four to eight concrete thesis-killing conditions, not generic risks."],
  "capital_discipline": "A specific cash, hiring, and acquisition gate tailored to this offer.",
  "core_kpis": ["Exactly six short visual KPI lines."],
  "hard_data_metrics": ["Exactly six short data-collection lines."],
  "tactical_execution": ["Exactly six short action lines."],
  "mvp_definition": "The smallest paid, manually deliverable promise.",
  "north_star_metric": "One metric that exposes repeat value.",
  "cheat_sheet_notes": ["Up to six founder reminders."]
}},
"market_sentiment": {{
  "reddit_insights": [{{"thread":"simulated Reddit-style thread title","insight":"specific, non-factual insight","source":"Reddit (simulated discussion)"}}]
}}
,
"competitor_foresight": {{
  "named_competitors": [
    {{"name":"A real, specific Indian startup or local alternative","category":"DIRECT|INDIRECT|LOCAL_ALTERNATIVE","market":"INDIA","alternative_type":"INDIAN_STARTUP|LOCAL_WORKFLOW|UNORGANISED_ALTERNATIVE|GLOBAL_INCUMBENT","competitive_pressure":"The precise substitute or incumbent advantage.","recent_product_or_market_move":"Source-linked current move, or the required founder-verification sentence.","india_relevance":"Why this alternative is credible in the Indian workflow.","evidence_status":"SOURCE_LINKED|HYPOTHESIS","evidence_source":"YC, Inc42, official company source, or founder field research","evidence_url":"Direct source URL when source-linked; otherwise empty."}}
  ],
  "market_grounding": [
    {{"id":"yc_or_inc42_or_local_identifier","source_family":"YC|INC42|LOCAL_WORKFLOW|FOUNDER_RESEARCH","source_reference":"Specific research lane or field observation","source_url":"Direct source URL when source-linked","claim_or_research_angle":"What must be checked before treating the competitor claim as true","evidence_status":"SOURCE_LINKED|HYPOTHESIS"}}
  ],
  "saturation_index": 0,
  "standout_wedge": "The microscopic, specific gap where this business can still win.",
  "foresight_timeline": {{
    "months_down_the_line": "Exact near-term prediction.",
    "years_down_the_line": "Exact medium-term prediction.",
    "decades_down_the_line": "Exact long-term prediction."
  }}
}}
Generate exactly 4 to 6 Zero to One moves, exactly 4 to 6 Shoe Dog moves, 8 to 12 metrics, 6 to 10 first_30_days actions, 4 to 8 failure_conditions, exactly 6 core_kpis, exactly 6 hard_data_metrics, exactly 6 tactical_execution lines, and 3 to 6 reddit_insights. Every playbook line must be tailored to the exact buyer, pain, price, and acquisition route in the brief. Use measurement thresholds such as a pilot CAC ceiling, paid-conversion count, time-to-outcome, delivery minutes, or contribution margin where appropriate. These are decision thresholds, not claimed market averages.

For named_competitors, return 3 to 8 entries. Do not return a generic Google/Microsoft-only list. Include at least one India-specific startup, local workflow, or unorganised alternative; name real companies only when recognized with high confidence. Include the YC and Inc42 research lanes plus a local workflow audit in market_grounding. saturation_index is an integer from 0 to 100 and must be brutally honest.
"""
    last_error: Exception | None = None
    for attempt in range(2):
        repair = "" if attempt == 0 else "\nJSON REPAIR: Return the complete four-level Yin-Yang graph again. Check all three fixed Level-1 pillars, GREY Level-2 strategic topics, GREEN Level-3 validation advantages, one RED Level-4 friction per advantage, exactly 15 distributed persona_profiles, the dense structured board_summary counts, 3-8 India-specific competitor entries with market_grounding, no raw brief echo in node_title, and every required node field."
        try:
            response = requests.post(
                "http://localhost:11434/api/generate",
                json={"model": "llama3.1", "prompt": prompt + repair, "stream": False, "format": "json", "keep_alive": "10m", "options": {"temperature": 0.4, "repeat_penalty": 1.2, "num_predict": 6500, "num_ctx": 16384}},
                timeout=(5, 180),
            )
            response.raise_for_status()
            payload = parse_llm_json(response.json().get("response"))
            validate_v2_shape(payload, brief)
            return normalise_v2_graph(payload, brief, indian_personas)
        except (requests.RequestException, ValueError, TypeError, json.JSONDecodeError) as error:
            last_error = error
            print(f"V2 graph attempt {attempt + 1} failed: {error}")
    print(f"V2 graph recovery used: {last_error}")
    return normalise_v2_graph(v2_recovery_graph(brief), brief, indian_personas)


def stitch_branch_payloads(brief: StructuredBusinessInput, branches: list[dict]) -> dict:
    """Merge three independently generated branches into the frontend graph."""
    raw_nodes: list[dict] = []
    raw_edges: list[dict] = []
    for branch in branches:
        raw_nodes.extend(branch.get("nodes", []))
        raw_edges.extend(branch.get("edges", []))
    board_summary = next(
        (
            branch.get("board_summary")
            for branch in branches
            if isinstance(branch.get("board_summary"), dict)
        ),
        None,
    )
    # normalise_graph owns the canonical root/pillars and rebuilds a strict,
    # readable four-tier hierarchy if a small model produces malformed links.
    return normalise_graph(
        {"nodes": raw_nodes, "edges": raw_edges, "board_summary": board_summary},
        brief,
    )


def intel_category_for_node(node: dict) -> str:
    """Map a selected board signal onto the narrowest useful RAG lens."""
    kind = clean_text(node.get("node_type"), 40).lower()
    graph_type = clean_text(node.get("type"), 40).lower()
    if kind in {"trade_off"} or graph_type in {"cost", "projection", "competitor"}:
        return "Viability"
    if kind in {"drop_off"} or graph_type in {"risk", "bottleneck"}:
        return "Feasibility"
    return "Desirability"


def fallback_live_intel(node: dict) -> LiveIntelResponse:
    """Return selected-node-specific telemetry if the local model is busy."""
    title = clean_text(node.get("node_verdict") or node.get("label"), 100) or "Selected signal"
    metric = clean_text(node.get("metric"), 360)
    narrative = clean_text(node.get("detailed_analysis") or node.get("summary"), 360)
    persona = clean_text(node.get("persona_name"), 100)
    severity = "warning" if clean_text(node.get("node_type"), 40) == "drop_off" else "watch"
    source = metric or narrative or "The selected board signal needs founder review before the next build decision."
    events = [
        LiveIntelEvent(
            code="SYS_WARN" if severity == "warning" else "SYS_WATCH",
            severity="warning" if severity == "warning" else "watch",
            source="Prudex inference",
            message=source,
        ),
    ]
    if persona:
        events.append(LiveIntelEvent(
            code="PERSONA",
            severity="watch",
            source="Simulated persona",
            message=f"{persona} is the active buyer lens for this signal; inspect their stated objection before choosing the next move.",
        ))
    return LiveIntelResponse(
        status="warning" if severity == "warning" else "watch",
        headline=f"{title}: telemetry is anchored to the active board signal.",
        events=events,
        generated_at=datetime.now(timezone.utc).strftime("%H:%M:%SZ"),
    )


def generate_live_intel(req: LiveIntelRequest) -> LiveIntelResponse:
    """Synthesize a short, evidence-disciplined warning stream for one node.

    This deliberately uses one RAG category and one compact Ollama call. It
    prevents the live UI from dumping the full board back into the model while
    still grounding the telemetry in the active persona and framework.
    """
    node = req.node if isinstance(req.node, dict) else {}
    if not node:
        raise ValueError("Live threat intel requires an active graph node.")

    try:
        brief = sanitize_input(parse_structured_brief(req.idea))
    except ValueError:
        brief = StructuredBusinessInput(
            concept=clean_text(node.get("label"), 120) or "the active business concept",
            target_user="the selected buyer",
            core_problem=clean_text(node.get("summary"), 260) or "the active operating constraint",
            expected_price_point="the stated offer",
            acquisition_channel="the active route to market",
        )

    category = intel_category_for_node(node)
    brief_text = serialise_business_brief(brief)
    active_board = "\n".join(
        f"- {clean_text(item.get('node_verdict') or item.get('label'), 80)} | "
        f"{clean_text(item.get('node_type') or item.get('type'), 32)}"
        for item in req.active_nodes
        if isinstance(item, dict)
    ) or "- No additional board nodes were supplied."

    # Ground the stream in real lookalike companies, not the generic persona KB.
    case_block = evidence_packet(lookalike_cases(brief)[:5])

    prompt = f"""You are Prudex's live threat-intelligence service. Return JSON only.

--- BUSINESS BRIEF ---
{brief_text}

--- ACTIVE NODE ---
Verdict: {clean_text(node.get('node_verdict') or node.get('label'), 120)}
Node type: {clean_text(node.get('node_type') or node.get('type'), 48)}
Known signal: {clean_text(node.get('metric'), 420)}
Analysis: {clean_text(node.get('detailed_analysis') or node.get('summary'), 900)}
Persona: {clean_text(node.get('persona_name'), 100)} ({clean_text(node.get('persona_type'), 140)})
Persona quote: {clean_text(node.get('first_person_sentiment'), 700)}

--- BOARD SNAPSHOT ---
{active_board}

{case_block}

Produce exactly this object shape:
{{
  "status": "warning" | "watch" | "active",
  "headline": "One direct, industry-specific sentence about the selected node.",
  "events": [
    {{"code": "SYS_WARN", "severity": "warning", "source": "YC directory [yc_id] or Prudex inference", "message": "A concrete market or execution warning tied to this node."}},
    {{"code": "BUYER_SIGNAL", "severity": "watch", "source": "Simulated persona", "message": "A precise buyer reaction or channel condition."}}
  ]
}}

Rules:
- Return two or three events, never more. Every line must be concise enough for a live telemetry panel.
- Use the selected node, its exact buyer, product mechanic, price, or channel. Do not write generic startup advice.
- Treat the real company cases as precedent, not proof of causes. NEVER invent a competitor, funding round, statistic, failure count, or claim such as "three startups failed" unless it is explicitly supplied above.
- Mark unverified concerns as a warning, watch, or condition; do not present speculation as market fact.
- The selected persona's communication tone must influence the buyer signal, but write telemetry—not a long quote.
- Every event MUST include a source: "YC directory [id]" when it rests on a supplied case, "Simulated persona" for buyer reactions, otherwise "Prudex inference". Never cite Reddit, Google, news, or a book: no such data was retrieved.
- Ban the generic phrases "Runway Trade-off", "AI Wrapper", "Free Board Loyalty", and "Drop-off".
"""

    try:
        response = requests.post(
            "http://localhost:11434/api/generate",
            json={
                "model": "llama3.1",
                "prompt": prompt,
                "stream": False,
                "format": "json",
                "keep_alive": "10m",
                "options": {"temperature": 0.25, "repeat_penalty": 1.12, "num_predict": 420, "num_ctx": 4096},
            },
            timeout=(5, 35),
        )
        response.raise_for_status()
        payload = parse_llm_json(response.json().get("response"))
        payload["generated_at"] = datetime.now(timezone.utc).strftime("%H:%M:%SZ")
        return LiveIntelResponse.model_validate(payload)
    except (requests.RequestException, ValueError, TypeError, ValidationError, json.JSONDecodeError) as error:
        print(f"Live intel synthesis fallback: {error}")
        return fallback_live_intel(node)


def panel_summary(graph: dict, limit: int = 12) -> str:
    """Compact view of the simulated customer panel for board-wide answers."""
    sentiment = graph.get("market_sentiment") if isinstance(graph.get("market_sentiment"), dict) else {}
    personas = [p for p in sentiment.get("personas") or [] if isinstance(p, dict)]
    if not personas:
        return "SIMULATED CUSTOMER PANEL: not available."
    counts: dict[str, int] = {}
    for persona in personas:
        counts[persona.get("sentiment", "?")] = counts.get(persona.get("sentiment", "?"), 0) + 1
    lines = [
        f"- {clean_text(p.get('personality_type') or p.get('designation'), 40)} / {clean_text(p.get('segment'), 50)} ({p.get('sentiment')}): {clean_text(p.get('top_issue') or p.get('verdict'), 120)}"
        for p in personas[:limit]
    ]
    return (
        f"SIMULATED CUSTOMER PANEL ({len(personas)} people; {', '.join(f'{v} {k.lower()}' for k, v in counts.items())}). "
        "Simulated, not survey data:\n" + "\n".join(lines)
    )


def board_snapshot(graph: dict) -> str:
    """Keep the board-wide chat prompt factual, compact, and bounded."""
    nodes = graph.get("nodes") if isinstance(graph.get("nodes"), list) else []
    edges = graph.get("edges") if isinstance(graph.get("edges"), list) else []
    node_rows = [
        " | ".join(filter(None, (
            clean_text(node.get("node_verdict") or node.get("label"), 90),
            clean_text(node.get("node_type") or node.get("type"), 32),
            clean_text(node.get("metric"), 180),
        )))
        for node in nodes[:30]
        if isinstance(node, dict)
    ]
    edge_rows = [
        f"{clean_text(edge.get('source'), 60)} --{clean_text(edge.get('relationship'), 60)}--> {clean_text(edge.get('target'), 60)}"
        for edge in edges[:40]
        if isinstance(edge, dict)
    ]
    return "Nodes:\n" + "\n".join(f"- {row}" for row in node_rows) + "\n\nConnections:\n" + "\n".join(f"- {row}" for row in edge_rows)


def fallback_market_oracle(graph: dict, question: str) -> str:
    """Give a board-derived answer if local retrieval or Ollama is unavailable."""
    nodes = graph.get("nodes") if isinstance(graph.get("nodes"), list) else []
    risks = [
        clean_text(node.get("node_verdict") or node.get("label"), 100)
        for node in nodes
        if isinstance(node, dict) and clean_text(node.get("node_type"), 40) == "drop_off"
    ][:2]
    positives = [
        clean_text(node.get("node_verdict") or node.get("label"), 100)
        for node in nodes
        if isinstance(node, dict) and clean_text(node.get("node_type"), 40) == "solution"
    ][:2]
    upside = ", ".join(positives) or "the board's positive validation signals"
    pressure = ", ".join(risks) or "the board's unresolved constraints"
    return (
        f"### **What supports the case**\n- {upside} are the strongest supportive signals currently on the board.\n\n"
        f"### **What could block it**\n- {pressure} still need direct evidence before the next commitment.\n\n"
        f"### **Decision**\n- Use this question to choose the next decision point: {clean_text(question, 220)}"
    )


def generate_market_oracle(req: MarketOracleRequest) -> str:
    """Answer a general graph question using all board context, never one persona."""
    brief = sanitize_input(parse_structured_brief(req.idea))
    brief_text = serialise_business_brief(brief)
    cases = lookalike_cases(brief)

    history = "\n".join(
        f"{clean_text(message.get('role'), 12).title()}: {clean_text(message.get('text'), 500)}"
        for message in req.history[-8:]
        if isinstance(message, dict)
    )
    context_block = f"{evidence_packet(cases)}\n\n{panel_summary(req.graph)}"
    prompt = f"""You are Prudex's Cumulative Market Synthesizer. You answer general questions about the whole decision board.

You are not a named persona. Do not mimic a hostile, emotional, or individual buyer voice. Aggregate the available buyer, cost, delivery, and channel evidence into a balanced answer.

--- BUSINESS BRIEF ---
{brief_text}

--- COMPLETE BOARD SNAPSHOT ---
{board_snapshot(req.graph)}

--- RESEARCH CONTEXT ---
{context_block}

Conversation so far:
{history or "No prior question."}

Founder question: {clean_text(req.user_message, 1000)}

Return Markdown only, in exactly this structure:
### **What supports the case**
- One to three concise bullets that name specific green board signals.

### **What could block it**
- One to three concise bullets that name specific red board frictions or missing proof.

### **Decision**
- One or two direct, concrete next decisions tied to the concept, buyer, price, or channel.

Rules: each section is limited to three or four sentences total. Use only headers and bullets—no preamble, no conclusion, no essay paragraphs. Cite the board's actual node titles where useful; never invent market facts, statistics, competitors, or source material; do not use generic software phrases; do not ask the founder to pick a node; do not adopt any individual persona tone.
"""
    try:
        response = requests.post(
            "http://localhost:11434/api/generate",
            json={
                "model": "llama3.1",
                "prompt": prompt,
                "stream": False,
                "keep_alive": "10m",
                "options": {"temperature": 0.32, "repeat_penalty": 1.12, "num_predict": 520, "num_ctx": 6000},
            },
            timeout=(5, 45),
        )
        response.raise_for_status()
        reply = clean_text(response.json().get("response"), 1800)
        return reply or fallback_market_oracle(req.graph, req.user_message)
    except requests.RequestException as error:
        print(f"Market oracle synthesis fallback: {error}")
        return fallback_market_oracle(req.graph, req.user_message)


@dataclass
class WarRoomPipelineState:
    """Explicit state hand-off between Stage 0 and the four generation stages."""

    brief: StructuredBusinessInput
    raw_brief: StructuredBusinessInput
    domain: DomainPhysics
    icps: list[dict] = field(default_factory=list)
    competitor_foresight: dict = field(default_factory=dict)
    friction_graph: dict = field(default_factory=dict)
    founder_playbook: dict = field(default_factory=dict)


DOMAIN_RULES: dict[str, dict] = {
    "QUICK_COMMERCE": {
        "customer_mode": "B2C", "business_model": "hyperlocal on-demand fulfilment", "unit_economic_law": "Order contribution must cover picker time, rider utilisation, dark-store fixed cost, refunds, and shrinkage.", "primary_constraint": "Dark-store density and rider utilisation determine whether speed creates margin or burns cash.",
        "friction_lenses": ["dark-store density", "picker throughput", "rider utilisation", "inventory accuracy", "basket contribution"], "metric_lenses": ["minutes from order to door", "items picked per labour hour", "rider orders per hour", "stock-out substitution rate", "contribution per order", "repeat order rate"], "competitor_lenses": ["quick-commerce networks", "neighbourhood kirana delivery", "food-delivery logistics"], "forbidden_mechanics": ["marketplace liquidity", "generic catalogue conversion"],
        "competitors": (("Zepto", 91), ("Blinkit", 94), ("Swiggy Instamart", 89), ("BigBasket Now", 78)),
        "blueprint": (("Dark Store Contribution", "Positive Basket Contribution", "Subsidy Dependent Orders"), ("Rider Utilisation Discipline", "Dense Delivery Batches", "Idle Rider Minutes"), ("Instant Need Reliability", "Accurate Item Promise", "Stockout Substitution Anger"), ("Habit Formation Timing", "Repeat Emergency Orders", "Delivery Fee Resistance"), ("Picker Throughput Control", "Fast Shelf Retrieval", "Mis Pick Refund Spiral"), ("Local Supply Resilience", "Reliable Replenishment Windows", "Night Shift Shrinkage")),
    },
    "B2B_SAAS": {
        "customer_mode": "B2B", "business_model": "recurring software workflow", "unit_economic_law": "Gross retention, expansion, CAC payback, and implementation cost decide whether subscriptions compound.", "primary_constraint": "A buyer must reach recurring workflow value before procurement, integration, and change fatigue stall adoption.",
        "friction_lenses": ["CAC payback", "gross retention", "implementation time", "seat activation", "procurement friction"], "metric_lenses": ["12-month CAC payback", "net revenue retention", "time to first value", "weekly active seats", "logo churn", "expansion rate"], "competitor_lenses": ["incumbent SaaS suites", "internal workflows", "budget-owner alternatives"], "forbidden_mechanics": ["dark-store throughput", "marketplace liquidity"],
        "competitors": (("Zoho", 89), ("Freshworks", 86), ("Keka", 74), ("Darwinbox", 82)),
        "blueprint": (("CAC Payback Discipline", "Recoverable Acquisition Spend", "Long Payback Runway"), ("Retention Margin Integrity", "Repeat Account Expansion", "Silent Seat Churn"), ("Operator Value Timing", "Fast First Workflow", "Spreadsheet Reversion"), ("Budget Owner Proof", "Visible Cost Avoidance", "Procurement Discount Pressure"), ("Implementation Ownership", "Reliable System Integration", "Security Review Stall"), ("Support Capacity Discipline", "Repeatable Account Setup", "Founder Escalation Load")),
    },
    "MARKETPLACE": {
        "customer_mode": "MULTI_SIDED", "business_model": "two-sided demand and supply network", "unit_economic_law": "Liquidity, fill rate, take rate, and trust must improve on both sides before network effects are real.", "primary_constraint": "Supply quality and demand density must meet in the same local or vertical market at the same time.",
        "friction_lenses": ["supply liquidity", "demand density", "match quality", "take rate", "trust and dispute resolution"], "metric_lenses": ["fill rate", "time to match", "active supply rate", "repeat demand rate", "take rate", "dispute resolution time"], "competitor_lenses": ["category marketplaces", "offline brokers", "direct bilateral trade"], "forbidden_mechanics": ["single-sided SaaS retention", "dark-store picker throughput"],
        "competitors": (("Urban Company", 86), ("Meesho", 87), ("IndiaMART", 83), ("Udaan", 79)),
        "blueprint": (("Take Rate Integrity", "Positive Match Contribution", "Subsidised Match Dependence"), ("Supply Density Control", "Reliable Active Supply", "Provider No Show"), ("Demand Trust Formation", "High Intent Match Requests", "Off Platform Bargaining"), ("Two Sided Liquidity", "Fast Qualified Matching", "Empty Search Results"), ("Quality Verification Control", "Predictable Service Standard", "First Transaction Dispute"), ("Dispute Recovery Speed", "Trusted Resolution Outcome", "Broker Relationship Override")),
    },
    "HARDWARE_CAPEX": {
        "customer_mode": "B2B", "business_model": "capital equipment deployment", "unit_economic_law": "BOM cost, yield, installation time, warranty exposure, and working capital determine deployment viability.", "primary_constraint": "A technical promise is worthless if manufacturing, field installation, or servicing fails at scale.",
        "friction_lenses": ["BOM cost", "yield", "supply chain lead time", "installation cycle", "warranty exposure"], "metric_lenses": ["BOM variance", "production yield", "installation lead time", "field failure rate", "warranty cost", "working-capital days"], "competitor_lenses": ["incumbent equipment vendors", "manual equipment workflows", "import alternatives"], "forbidden_mechanics": ["DAU MAU", "social viral loops"],
        "competitors": (("Ather Energy", 80), ("Ola Electric", 82), ("Tata Technologies", 78), ("Amber Enterprises", 74)),
        "blueprint": (("BOM Margin Discipline", "Repeatable Unit Contribution", "Component Cost Shock"), ("Capital Recovery Control", "Funded Deployment Cycles", "Inventory Cash Lockup"), ("Buyer Proof Threshold", "Measured Field Reliability", "Reference Site Failure"), ("Installation Trust", "Low Downtime Commissioning", "Operator Training Refusal"), ("Supply Chain Resilience", "Qualified Component Yield", "Single Supplier Delay"), ("Warranty Exposure Control", "Fast Field Repair", "Service Part Stockout")),
    },
    "DEEPTECH": {
        "customer_mode": "B2B", "business_model": "technical moat and long validation cycle", "unit_economic_law": "Technical performance, validation time, certification, and expensive deployment cycles determine survivability.", "primary_constraint": "The science must cross a buyer's validation and procurement threshold before capital runs out.",
        "friction_lenses": ["technical validation", "certification", "pilot cycle time", "procurement proof", "specialist talent"], "metric_lenses": ["validated performance delta", "pilot conversion time", "certification milestone", "deployment uptime", "technical support hours", "cash months per validation cycle"], "competitor_lenses": ["incumbent industrial systems", "research substitutes", "in-house engineering"], "forbidden_mechanics": ["instant consumer conversion", "generic CAC growth"],
        "competitors": (("Agnikul Cosmos", 75), ("Bellatrix Aerospace", 76), ("Detect Technologies", 78), ("Skyroot Aerospace", 80)),
        "blueprint": (("Validation Capital Discipline", "Buyer Verified Performance", "Lab Only Evidence"), ("Deployment Margin Control", "Repeatable Pilot Economics", "Custom Engineering Drain"), ("Technical Trust Threshold", "Reference Grade Results", "Procurement Proof Gap"), ("Adoption Cycle Patience", "Committed Design Partners", "Pilot Limbo Drift"), ("Certification Path Control", "Defined Compliance Milestones", "Regulatory Test Failure"), ("Specialist Delivery Capacity", "Reliable Field Commissioning", "Expert Bottleneck")),
    },
    "CONSUMER_SOCIAL": {
        "customer_mode": "B2C", "business_model": "consumer network and habit product", "unit_economic_law": "Retention, content or connection density, and organic referral must outrun paid acquisition.", "primary_constraint": "A user must encounter social value before novelty decays and the feed becomes empty.",
        "friction_lenses": ["Day-7 retention", "DAU MAU", "content density", "invitation loop", "trust and safety"], "metric_lenses": ["Day-7 retention", "DAU MAU", "weekly creator supply", "invites per active user", "feed session completion", "moderation response time"], "competitor_lenses": ["social networks", "creator platforms", "offline communities"], "forbidden_mechanics": ["enterprise procurement", "BOM supply chain"],
        "competitors": (("ShareChat", 80), ("Moj", 75), ("Koo", 60), ("Josh", 72)),
        "blueprint": (("Habit Loop Economics", "Repeat Weekly Sessions", "Paid Acquisition Churn"), ("Organic Growth Control", "Invites Per Active User", "Referral Incentive Abuse"), ("First Feed Value", "Immediate Social Relevance", "Empty Feed Exit"), ("Trust Formation Speed", "Safe Peer Interaction", "Spam Group Invasion"), ("Creator Supply Reliability", "Consistent Fresh Content", "Creator Posting Fatigue"), ("Safety Operations Control", "Fast Abuse Resolution", "Moderation Backlog")),
    },
    "HYPERLOCAL_LOGISTICS": {
        "customer_mode": "B2B", "business_model": "last-mile logistics and fleet operations", "unit_economic_law": "Trip contribution, route density, driver utilisation, and cash reconciliation set the cost floor.", "primary_constraint": "The network must retain drivers and complete dense routes without exceptions swallowing dispatch capacity.",
        "friction_lenses": ["route density", "driver utilisation", "fuel cost", "proof of delivery", "cash settlement"], "metric_lenses": ["orders per route", "driver hours per completed stop", "cost per drop", "first-attempt success", "cash variance", "proof-of-delivery disputes"], "competitor_lenses": ["logistics networks", "fleet aggregators", "phone-based dispatch"], "forbidden_mechanics": ["marketplace take rate", "consumer social DAU"],
        "competitors": (("Porter", 82), ("Delhivery", 88), ("Shadowfax", 78), ("BlackBuck", 78)),
        "blueprint": (("Trip Contribution Integrity", "Profitable Dense Routes", "Empty Return Miles"), ("Driver Utilisation Control", "Reliable Completed Stops", "Idle Driver Hours"), ("Dispatcher Trust Proof", "Live Exception Visibility", "Phone Call Dispatch Habit"), ("Payout Confidence", "Accurate Trip Settlement", "Cash Settlement Dispute"), ("Fleet Adoption Control", "Driver Workflow Compliance", "Driver App Abandonment"), ("Proof Of Delivery", "Verified Completion Evidence", "Recipient Signature Dispute")),
    },
    "D2C_BRAND": {
        "customer_mode": "B2C", "business_model": "direct consumer brand", "unit_economic_law": "Contribution margin, repeat rate, CAC payback, returns, and inventory turns determine whether brand demand compounds.", "primary_constraint": "The product must earn repeat purchase before discounting and returns consume gross margin.",
        "friction_lenses": ["gross margin", "repeat purchase", "CAC payback", "return rate", "inventory turns"], "metric_lenses": ["contribution after marketing", "60-day repeat rate", "CAC payback", "return-to-origin rate", "inventory turns", "refund rate"], "competitor_lenses": ["D2C brands", "marketplace sellers", "offline retail"], "forbidden_mechanics": ["two-sided liquidity", "BOM certification"],
        "competitors": (("Mamaearth", 82), ("boAt", 84), ("Wakefit", 76), ("Nykaa", 88)),
        "blueprint": (("Contribution Margin Integrity", "Profitable First Order", "Discount Coupon Erosion"), ("Repeat Purchase Economics", "Healthy Cohort Reorder", "Return To Origin Spike"), ("Product Trust Trigger", "Clear First Use Value", "Marketplace Price Comparison"), ("Brand Recall Formation", "Peer Recommendation Pull", "Free Alternative Habit"), ("Inventory Turn Control", "Reliable Stock Availability", "Forecasting Overstock"), ("Fulfilment Recovery Speed", "Fast Refund Resolution", "Courier Pickup Failure")),
    },
    "FINTECH": {
        "customer_mode": "B2B", "business_model": "regulated financial workflow", "unit_economic_law": "Trust, compliance cost, loss exposure, collection quality, and cost to serve determine margin.", "primary_constraint": "Regulatory and credit risk can erase apparent distribution progress overnight.",
        "friction_lenses": ["credit loss", "compliance", "collection quality", "fraud", "trust"], "metric_lenses": ["delinquency rate", "collection efficiency", "fraud loss", "cost per verified account", "time to settlement", "compliance exception rate"], "competitor_lenses": ["financial platforms", "banks", "manual ledger workflows"], "forbidden_mechanics": ["fashion conversion", "feed engagement"],
        "competitors": (("PhonePe", 92), ("Paytm", 88), ("Khatabook", 82), ("Pine Labs", 79)),
        "blueprint": (("Credit Loss Discipline", "Healthy Collection Quality", "Working Capital Default Exposure"), ("Compliance Cost Control", "Low Cost Verification", "KYC Exception Backlog"), ("Trust Trigger Design", "Verified Transaction Confidence", "Cash Ledger Habit"), ("Settlement Reliability", "Predictable Money Movement", "WhatsApp Proof Demand"), ("Field Collection Control", "Accurate Agent Reconciliation", "FOS Receipt Leakage"), ("Fraud Recovery Speed", "Fast Exception Containment", "Synthetic Account Abuse")),
    },
    "HEALTHTECH": {
        "customer_mode": "B2B", "business_model": "care delivery workflow", "unit_economic_law": "Staff time, care quality, patient retention, compliance, and reimbursement determine viability.", "primary_constraint": "A clinical workflow must reduce risk and delay without adding another front-desk burden.",
        "friction_lenses": ["care quality", "staff workflow", "patient trust", "data privacy", "no-show rate"], "metric_lenses": ["care turnaround time", "no-show rate", "staff minutes per patient", "follow-up completion", "record accuracy", "patient retention"], "competitor_lenses": ["health platforms", "hospital systems", "paper and WhatsApp workflows"], "forbidden_mechanics": ["generic marketplace liquidity", "dark-store density"],
        "competitors": (("Practo", 80), ("MediBuddy", 76), ("Eka Care", 70), ("Tata 1mg", 86)),
        "blueprint": (("Clinic Revenue Integrity", "Paid Appointment Recovery", "No Show Revenue Loss"), ("Staff Time Economics", "Lower Front Desk Load", "Manual Billing Rework"), ("Patient Trust Trigger", "Faster Care Clarity", "Doctor Advice WhatsApp"), ("Care Continuity Proof", "Follow Up Compliance", "Family Decision Delay"), ("Clinic Workflow Control", "Reliable Staff Handoffs", "Reception Queue Breakdown"), ("Record Exception Recovery", "Accurate Patient Context", "Prescription Data Mismatch")),
    },
    "EDTECH": {
        "customer_mode": "B2C", "business_model": "learning outcome and parent-funded adoption", "unit_economic_law": "Learning retention, payment completion, cohort engagement, and instructor efficiency determine durable demand.", "primary_constraint": "Parents and learners need proof of outcomes before free content and tuition substitutes win.",
        "friction_lenses": ["learning retention", "parent trust", "fee collection", "teacher workload", "free substitution"], "metric_lenses": ["lesson completion", "weekly learner retention", "parent renewal", "paid conversion", "teacher minutes per learner", "refund rate"], "competitor_lenses": ["edtech platforms", "tuition centres", "free content"], "forbidden_mechanics": ["enterprise seat expansion", "hardware BOM"],
        "competitors": (("Physics Wallah", 86), ("Unacademy", 82), ("Teachmint", 74), ("Classplus", 72)),
        "blueprint": (("Fee Collection Integrity", "Paid Cohort Commitment", "Parent Payment Delay"), ("Teacher Time Economics", "Repeat Lesson Completion", "Tutor Admin Overload"), ("Parent Trust Trigger", "Visible Learning Progress", "WhatsApp Homework Habit"), ("Student Retention Proof", "Weekly Learning Momentum", "Free Video Substitution"), ("Classroom Adoption Control", "Teacher Workflow Fit", "Teacher Tool Resistance"), ("Attendance Exception Recovery", "Reliable Parent Alerts", "Last Minute Schedule Changes")),
    },
    "GENERAL_BUSINESS": {
        "customer_mode": "B2B", "business_model": "validated operating business", "unit_economic_law": "A repeatable buyer problem must cover acquisition, delivery, and support before growth creates value.", "primary_constraint": "The founding team must find a concrete recurring workflow rather than sell a broad promise.",
        "friction_lenses": ["buyer urgency", "delivery cost", "repeat usage", "channel access", "support capacity"], "metric_lenses": ["paid pilot conversion", "time to first outcome", "cost to serve", "repeat workflow completion", "referral rate", "support minutes"], "competitor_lenses": ["local operating alternatives", "incumbent software", "manual coordination"], "forbidden_mechanics": ["generic ecommerce rules", "generic social metrics"],
        "competitors": (("Zoho", 89), ("Tally Solutions", 88), ("Khatabook", 82), ("Razorpay", 83)),
        "blueprint": (("Owner Margin Integrity", "Paid Workflow Renewal", "Discount Led Churn"), ("Service Cost Control", "Positive Contribution Proof", "Custom Setup Creep"), ("Daily Urgency Trigger", "Visible Rework Reduction", "WhatsApp Status Quo"), ("Switching Proof Threshold", "Faster Decision Outcome", "Owner Change Fatigue"), ("Channel Execution Control", "Repeatable Field Adoption", "Agent Followup Failure"), ("Exception Recovery Discipline", "Reliable Issue Resolution", "Founder Support Overload")),
    },
}


DOMAIN_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("QUICK_COMMERCE", ("quick commerce", "quick-commerce", "10 minute", "15 minute", "instant delivery", "ultra fast grocery", "grocery delivery", "daily essentials", "dark store", "darkstore")),
    ("HARDWARE_CAPEX", ("hardware", "device", "sensor", "robot", "manufacturing equipment", "capex", "bom", "battery", "industrial equipment", "cold chain")),
    ("DEEPTECH", ("deeptech", "deep tech", "semiconductor", "aerospace", "biotech", "quantum", "industrial ai", "computer vision", "satellite", "remote sensing", "advanced materials", "robotics")),
    ("MARKETPLACE", ("marketplace", "two sided", "two-sided", "buyers and sellers", "supply and demand", "matchmaking",
                     "on demand", "walker", "dog walking", "pet care", "home services", "service providers", "freelancers", "book a")),
    ("HYPERLOCAL_LOGISTICS", ("logistics", "fleet", "dispatch", "last mile", "warehouse", "shipment", "driver")),
    ("FINTECH", ("fintech", "upi", "payment", "lending", "credit", "ledger", "invoice", "wallet", "insurance")),
    ("HEALTHTECH", ("healthtech", "health tech", "clinic", "patient", "doctor", "pharmacy", "medical")),
    ("EDTECH", ("edtech", "ed tech", "education", "learning", "tuition", "classroom", "student")),
    ("D2C_BRAND", ("d2c", "direct to consumer", "consumer brand", "skincare", "fashion brand", "beauty brand")),
    ("CONSUMER_SOCIAL", ("social network", "community app", "creator network", "social app", "feed", "friends", "consumer app", "gen z", "young professionals")),
    ("B2B_SAAS", ("saas", "b2b software", "enterprise software", "workflow software", "api platform", "software", "procurement", "approval workflow", "dashboard", "subscription software",
                    "bookkeeping", "accounting", "reconciliation", "tally", "erp", "crm", "per month", "smes", "automation")),
)


def classify_domain_physics(
    brief: StructuredBusinessInput,
    *,
    domain_choice: str | None = None,
    intent: dict | None = None,
    intent_fields: dict | None = None,
) -> DomainPhysics:
    """STAGE 0: pick the domain.

    Order of authority: the user's own answer (domain_choice) > the embedding
    match from domain_intent (confidence = gap between the top two domains) >
    the older keyword + llama path, kept only as a fallback when embeddings are
    unavailable. Keywords never veto the embedding pick, and a traditional
    sector (dairy, food...) stays the buyer's industry instead of replacing it.
    """
    brief_text = serialise_business_brief(brief)
    sector, _sector_scores = detect_sector(brief)
    if domain_choice or intent:
        if domain_choice:
            detected = domain_choice
            rationale = f"The founder chose '{domain_intent.DOMAIN_LABELS[detected]}' when asked which description fits the idea best."
        else:
            detected = intent["domain"]
            rationale = (
                f"Matched by meaning to '{domain_intent.DOMAIN_LABELS[detected]}' (similarity {intent['top']:.2f}, "
                f"{intent['gap']:.2f} ahead of '{domain_intent.DOMAIN_LABELS[intent['runner_up']]}')."
            )
            if intent["level"] == "medium":
                # Llama only votes. If it disagrees with a middling pick, ask instead of guessing.
                vote_prompt = f"""SYSTEM: Return JSON only. Which ONE of these domains best describes what this business builds and sells? Judge the product, not the customer's industry.

BUSINESS BRIEF:
{brief_text}

DOMAINS: {json.dumps(domain_intent.DOMAIN_LABELS, ensure_ascii=False)}

Return only {{"domain":"one key from DOMAINS"}}."""
                vote = clean_text((stage_model_json("stage-0-vote", vote_prompt, num_predict=40, temperature=0.0) or {}).get("domain"), 40).upper()
                if vote in DOMAIN_RULES and vote != detected:
                    raise ClarificationNeeded(domain_intent.clarifying_question(intent_fields or brief.model_dump(), intent, [detected, vote]))
                if vote == detected:
                    rationale += " The local model agreed."
        rules = dict(DOMAIN_RULES[detected])
        if sector and SECTOR_META[sector]["domain"] == detected and sector in TRADITIONAL_SECTORS:
            # A traditional business run by the founder: use the sector's own economics.
            meta = SECTOR_META[sector]
            for key in ("customer_mode", "business_model", "unit_economic_law", "primary_constraint", "competitor_lenses"):
                if meta.get(key):
                    rules[key] = meta[key]
        elif sector and sector in TRADITIONAL_SECTORS:
            rationale += f" Buyer industry: {SECTOR_META[sector]['label'].lower()}."
        return DomainPhysics(
            domain=detected,
            customer_mode=rules["customer_mode"],
            business_model=rules["business_model"],
            unit_economic_law=rules["unit_economic_law"],
            primary_constraint=rules["primary_constraint"],
            friction_lenses=rules["friction_lenses"],
            metric_lenses=rules["metric_lenses"],
            competitor_lenses=rules["competitor_lenses"],
            forbidden_mechanics=rules["forbidden_mechanics"],
            classification_rationale=rationale,
            sector=sector,
            sector_label=SECTOR_META[sector]["label"] if sector else "",
        )
    # --- Fallback: keyword evidence + llama (used only if embeddings are unavailable). ---
    # Not normalise_title_text: that truncates to 160 chars and would hide later fields.
    normalized = " ".join(re.findall(r"[a-z0-9]+", " ".join(brief.model_dump().values()).lower()))
    keyword_scores = {
        # Whole words (plural allowed): "tally" must not match "totally", nor "feed" "feedback".
        domain: sum(1 for keyword in keywords if re.search(rf"\b{re.escape(' '.join(re.findall(r'[a-z0-9]+', keyword)))}s?\b", normalized))
        for domain, keywords in DOMAIN_KEYWORDS
    }
    # Traditional sectors (dairy, food service, retail, manufacturing, building
    # materials, local services) from competitor_pool.py, so non-startup briefs
    # are not forced into tech buckets. Each maps to a pipeline domain.
    sector, sector_scores = detect_sector(brief)
    sector_domain = SECTOR_META[sector]["domain"] if sector else ""
    best_tech_score = max(keyword_scores.values())
    traditional_wins = sector in TRADITIONAL_SECTORS and sector_scores[sector] >= best_tech_score
    if traditional_wins:
        keyword_scores[sector_domain] = max(keyword_scores.get(sector_domain, 0), sector_scores[sector])
    heuristic_domain, confidence = max(keyword_scores.items(), key=lambda item: item[1])
    if traditional_wins:
        heuristic_domain, confidence = sector_domain, keyword_scores[sector_domain]
    if confidence == 0:
        consumer_signals = {"consumer", "shopper", "student", "household", "family", "individual", "gen", "parent"}
        heuristic_domain = "CONSUMER_SOCIAL" if consumer_signals & set(normalized.split()) else "GENERAL_BUSINESS"
    prompt = f"""SYSTEM: You are Prudex's Domain Physics classifier. Return JSON only. Internally classify the business before analysing it. Do not apply generic E-commerce rules to every brief. If it is SaaS, focus on Churn & CAC Payback. If it is a Marketplace, focus on Liquidity & Supply constraints. If it is Hardware, focus on BOM & Supply Chain. The Competitors, Frictions, and Metrics MUST strictly obey the physical and economic laws of the classified domain.

BUSINESS BRIEF:
{brief_text}

VALID DOMAINS: {', '.join(DOMAIN_RULES)}
PYTHON EVIDENCE SCORES (a safety check, not a substitute for reasoning): {json.dumps(keyword_scores, ensure_ascii=False)}
SECTOR MATCH: {sector or "none"}{" (traditional sector; maps to " + sector_domain + ")" if traditional_wins else ""}
HEURISTIC FALLBACK: {heuristic_domain}

Return only {{"domain":"one valid domain","classification_rationale":"one or two concrete sentences explaining the governing unit economics and constraint."}}. Do not invent a new domain."""
    response = stage_model_json("stage-0-domain", prompt, num_predict=400, temperature=0.08) or {}
    llm_domain = clean_text(response.get("domain"), 40).upper()
    # An LLM may break a lexical tie or classify an otherwise unseen brief, but
    # cannot override strong contrary evidence or escape the closed domain set.
    if llm_domain in DOMAIN_RULES and (
        confidence == 0 or keyword_scores.get(llm_domain, 0) >= max(1, confidence - 1)
    ):
        detected = llm_domain
    else:
        detected = heuristic_domain
    rules = dict(DOMAIN_RULES[detected])
    if traditional_wins and detected == sector_domain:
        # The sector's own economics replace the generic domain wording.
        meta = SECTOR_META[sector]
        for key in ("customer_mode", "business_model", "unit_economic_law", "primary_constraint", "competitor_lenses"):
            if meta.get(key):
                rules[key] = meta[key]
    rationale = clean_text(response.get("classification_rationale"), 600) or (
        f"The evidence-gated classifier selected {rules['business_model']} because its economics are governed by {rules['unit_economic_law'].lower()}"
    )
    return DomainPhysics(
        domain=detected,
        customer_mode=rules["customer_mode"],
        business_model=rules["business_model"],
        unit_economic_law=rules["unit_economic_law"],
        primary_constraint=rules["primary_constraint"],
        friction_lenses=rules["friction_lenses"],
        metric_lenses=rules["metric_lenses"],
        competitor_lenses=rules["competitor_lenses"],
        forbidden_mechanics=rules["forbidden_mechanics"],
        classification_rationale=rationale,
        sector=sector,
        sector_label=SECTOR_META[sector]["label"] if sector else "",
    )


# Stage 1 deliberately starts with a deterministic 100-profile corpus. It is
# vector-like retrieval, not an LLM-invented list: tags and segment affinity
# are scored against the submitted brief before an LLM is allowed to enrich a
# selected person's wording.
ICP_ARCHETYPES = (
    ("Kirana Store Owner", "B2B", "VALUE_CONSTRAINED", "retail kirana grocery merchant inventory credit payment upi", "controls daily reorder, cash, and supplier-credit decisions"),
    ("Regional FMCG Wholesaler", "B2B", "MASS_MARKET", "wholesale distributor retail inventory invoice credit collection", "sets distributor terms and retailer availability"),
    ("Restaurant Outlet Manager", "B2B", "MASS_MARKET", "restaurant food delivery pos kitchen staff payments", "approves tools that affect peak-hour service"),
    ("Auto-rickshaw Fleet Operator", "B2B", "VALUE_CONSTRAINED", "mobility transport driver fleet fuel payments", "absorbs daily cash leakage and driver exceptions"),
    ("Private Clinic Administrator", "B2B", "ASPIRATIONAL", "health clinic patient appointment billing records", "owns patient-flow and front-desk adoption"),
    ("Manufacturing Shift Planner", "B2B", "ENTERPRISE_BUDGET", "manufacturing factory shift quality procurement workflow", "exposes whether a process survives shop-floor exceptions"),
    ("Bengaluru Engineering Lead", "B2B", "ENTERPRISE_BUDGET", "saas developer api engineering software integration", "can block tools that add implementation burden"),
    ("Bootstrapped SME Founder", "B2B", "MASS_MARKET", "sme business saas finance sales operations", "signs recurring spend from a tightly watched cash account"),
    ("Apartment Association Treasurer", "B2B", "MASS_MARKET", "housing society resident payment community maintenance", "controls trust-sensitive resident collection decisions"),
    ("Women-led Home Commerce Seller", "B2B", "VALUE_CONSTRAINED", "commerce seller catalogue whatsapp payment delivery", "runs repeat orders and payment follow-up from a phone"),
    ("South Mumbai Gen-Z Shopper", "CONSUMER", "AFFLUENT", "consumer shopping fashion beauty premium discovery", "sets a high bar for convenience and social proof"),
    ("Tier-3 College Student", "CONSUMER", "VALUE_CONSTRAINED", "student college education upi budget creator", "tests low-ticket products inside high-trust peer groups"),
    ("Household Budget Manager", "CONSUMER", "MASS_MARKET", "family household savings payment grocery health", "turns recurring spends into a family-budget trade-off"),
    ("First-generation Salaried Saver", "CONSUMER", "MASS_MARKET", "consumer savings finance investment insurance", "compares every subscription against savings obligations"),
    ("Quick-commerce Power User", "CONSUMER", "ASPIRATIONAL", "consumer commerce delivery grocery convenience", "notices every minute of friction after checkout"),
    ("Freelance Creative Professional", "CONSUMER", "ASPIRATIONAL", "creator freelance design content subscription", "pays only when irregular income gains a visible return"),
    ("Affluent NRI Family Coordinator", "CONSUMER", "AFFLUENT", "family premium health property concierge", "makes remote high-trust decisions for relatives in India"),
    ("Local Tuition Centre Owner", "B2B", "MASS_MARKET", "education tuition student parent classroom payment", "buys only when parent communication and collections improve"),
    ("Microfinance Field Officer", "B2B", "MASS_MARKET", "finance lending collection field agent rural", "operates where trust, cash collection, and patchy connectivity collide"),
    ("Regional Procurement Manager", "B2B", "ENTERPRISE_BUDGET", "procurement enterprise vendor approval compliance", "sets vendor-entry proof and payment terms"),
    ("D2C Brand Operations Lead", "B2B", "ASPIRATIONAL", "d2c ecommerce brand fulfilment retention marketing", "owns repeat-purchase economics and fulfilment exceptions"),
    ("Fleet Dispatch Supervisor", "B2B", "MASS_MARKET", "logistics fleet dispatch driver delivery route", "feels every missed hand-off and driver coordination delay"),
    ("Premium Wedding Planner", "B2B", "AFFLUENT", "events wedding vendor coordination premium", "pays for reliability when reputation is on the line"),
    ("Independent Pharmacy Owner", "B2B", "MASS_MARKET", "pharmacy health medicine inventory prescription", "balances fast fulfilment with stock and trust risk"),
    ("Rural Agri Input Dealer", "B2B", "VALUE_CONSTRAINED", "agri rural dealer credit inventory farmer", "controls seasonal credit and last-mile buyer trust"),
    ("Industrial Maintenance Manager", "B2B", "ENTERPRISE_BUDGET", "industrial maintenance equipment sensor capex warranty supply chain", "owns uptime, repair backlog, and equipment replacement decisions"),
    ("Capital Equipment Service Contractor", "B2B", "MASS_MARKET", "hardware installation commissioning field service spares warranty", "absorbs site-level installation delays and expensive service callbacks"),
    ("Diagnostic Network Operations Lead", "B2B", "ENTERPRISE_BUDGET", "diagnostic health laboratory patient records clinic workflow compliance", "sets turnaround-time and care-quality standards across collection centres"),
)
ICP_GIVEN_NAMES = ("Aarushi", "Bimal", "Charu", "Danish", "Esha", "Firoz", "Gauri", "Hemant", "Ira", "Javed", "Kavya", "Lobsang", "Meenal", "Naveen", "Oindrila", "Prakash", "Qamar", "Ritu", "Sanjay", "Tenzin", "Usha", "Varun", "Wafa", "Yamini", "Zubin")
ICP_SURNAMES = ("Agarwal", "Bora", "Chakraborty", "D'Souza", "Ekka", "Faruqi", "Gogoi", "Hegde", "Irani", "Jaiswal", "Koul", "Lal", "Munda", "Nair", "Oza", "Pillai", "Qureshi", "Reddy", "Sangma", "Tamang", "Uppal", "Varma", "Wadia", "Yadav", "Zamora")
ICP_DOMAIN_LINKS = {
    "Kirana Store Owner": "quick commerce hyperlocal logistics marketplace fintech",
    "Regional FMCG Wholesaler": "quick commerce marketplace hyperlocal logistics fintech",
    "Restaurant Outlet Manager": "quick commerce hyperlocal logistics fintech",
    "Auto-rickshaw Fleet Operator": "hyperlocal logistics fintech hardware capex",
    "Private Clinic Administrator": "healthtech b2b saas",
    "Manufacturing Shift Planner": "hardware capex deeptech b2b saas",
    "Bengaluru Engineering Lead": "b2b saas deeptech",
    "Bootstrapped SME Founder": "b2b saas fintech marketplace",
    "Apartment Association Treasurer": "fintech b2b saas",
    "Women-led Home Commerce Seller": "marketplace d2c quick commerce",
    "South Mumbai Gen-Z Shopper": "quick commerce d2c consumer social marketplace",
    "Tier-3 College Student": "quick commerce edtech consumer social",
    "Household Budget Manager": "quick commerce d2c fintech healthtech edtech",
    "First-generation Salaried Saver": "fintech consumer social edtech",
    "Quick-commerce Power User": "quick commerce d2c marketplace",
    "Freelance Creative Professional": "consumer social creator b2b saas edtech",
    "Affluent NRI Family Coordinator": "healthtech quick commerce d2c",
    "Local Tuition Centre Owner": "edtech b2b saas marketplace",
    "Microfinance Field Officer": "fintech deeptech",
    "Regional Procurement Manager": "b2b saas hardware capex deeptech",
    "D2C Brand Operations Lead": "d2c marketplace b2b saas",
    "Fleet Dispatch Supervisor": "hyperlocal logistics quick commerce hardware capex",
    "Premium Wedding Planner": "marketplace d2c b2b saas",
    "Independent Pharmacy Owner": "healthtech quick commerce fintech",
    "Rural Agri Input Dealer": "marketplace fintech hyperlocal logistics",
    "Industrial Maintenance Manager": "hardware capex deeptech",
    "Capital Equipment Service Contractor": "hardware capex deeptech",
    "Diagnostic Network Operations Lead": "healthtech",
}
ICP_MARKETS = (
    ("Lucknow", "Uttar Pradesh"), ("Coimbatore", "Tamil Nadu"), ("Guwahati", "Assam"), ("Kochi", "Kerala"),
    ("Indore", "Madhya Pradesh"), ("Ranchi", "Jharkhand"), ("Bengaluru", "Karnataka"), ("Surat", "Gujarat"),
    ("Jaipur", "Rajasthan"), ("Patna", "Bihar"), ("Mumbai", "Maharashtra"), ("Bhubaneswar", "Odisha"),
    ("Hyderabad", "Telangana"), ("Pune", "Maharashtra"), ("Chandigarh", "Punjab"), ("Visakhapatnam", "Andhra Pradesh"),
    ("Delhi NCR", "Delhi"), ("Mysuru", "Karnataka"), ("Nagpur", "Maharashtra"), ("Siliguri", "West Bengal"),
)


def stage_model_json(stage: str, prompt: str, *, num_predict: int, temperature: float, read_timeout: float = 120) -> dict | None:
    """Run one isolated local-model stage; stage callers own deterministic recovery.

    The read timeout covers queueing too: a single-GPU Ollama runs requests one
    at a time, and the first call after idle also pays the model load.
    """
    try:
        response = requests.post(
            "http://localhost:11434/api/generate",
            json={
                "model": "llama3.1",
                "prompt": prompt,
                "stream": False,
                "format": "json",
                "keep_alive": "10m",
                "options": {"temperature": temperature, "repeat_penalty": 1.22, "num_predict": num_predict, "num_ctx": 8192},
            },
            timeout=(5, read_timeout),
        )
        response.raise_for_status()
        return parse_llm_json(response.json().get("response"))
    except (requests.RequestException, ValueError, TypeError, json.JSONDecodeError) as error:
        print(f"{stage} stage recovery used: {error}")
        return None


def build_icp_vector_pool() -> list[dict]:
    """Materialise exactly 100 diverse retrieval records from curated India archetypes."""
    pool: list[dict] = []
    for index in range(100):
        role, segment, tier, tags, importance = ICP_ARCHETYPES[index % len(ICP_ARCHETYPES)]
        city, region = ICP_MARKETS[(index * 7) % len(ICP_MARKETS)]
        cohort = (index // len(ICP_ARCHETYPES)) + 1
        # A Latin-square rotation guarantees each of the 100 simulated people
        # has a distinct full name while retaining surname diversity in every
        # contiguous retrieval slice.
        identity_round = index // len(ICP_GIVEN_NAMES)
        given_name = ICP_GIVEN_NAMES[index % len(ICP_GIVEN_NAMES)]
        surname = ICP_SURNAMES[(index * 7 + identity_round) % len(ICP_SURNAMES)]
        pool.append({
            "id": f"icp_{index + 1:03d}",
            "name": f"{given_name} {surname}",
            "designation": f"{tier.replace('_', ' ').title()} {role} - {city}",
            "market_importance": f"{importance} in {city}; simulated as a decision-maker or adoption blocker, never as a claimed market-share statistic.",
            "purchasing_power_tier": tier,
            "segment_type": segment,
            "city": city,
            "state_or_region": region,
            "semantic_tags": f"{tags} {ICP_DOMAIN_LINKS.get(role, '')}",
            "cohort": cohort,
        })
    return pool


def rank_icp_vector_pool(brief: StructuredBusinessInput, physics: DomainPhysics) -> list[dict]:
    """Select ten profiles only after hard segment and domain-evidence gates pass."""
    terms = set(normalise_title_text(" ".join(brief.model_dump().values())).split())
    physics_terms = set(normalise_title_text(" ".join([
        physics.domain.replace("_", " "), physics.business_model, physics.unit_economic_law, physics.primary_constraint,
        *physics.friction_lenses, *physics.metric_lenses,
    ])).split())
    allowed_segments = {"B2B"} if physics.customer_mode == "B2B" else {"CONSUMER"} if physics.customer_mode == "B2C" else {"B2B", "CONSUMER"}
    scored: list[tuple[int, dict]] = []
    for profile in build_icp_vector_pool():
        if profile["segment_type"] not in allowed_segments:
            # A cross-segment profile is allowed only when a retrieval record
            # explicitly carries a domain link. The curated corpus currently
            # has no implied cross-segment escape hatch.
            if physics.domain not in set(profile.get("indirect_domains", ())):
                continue
        profile_terms = set(profile["semantic_tags"].split()) | set(normalise_title_text(profile["designation"]).split())
        direct_matches = len(terms & profile_terms)
        domain_matches = len(physics_terms & profile_terms)
        if direct_matches == 0 and domain_matches == 0:
            continue
        score = direct_matches * 16 + domain_matches * 7 + 40
        if profile["purchasing_power_tier"] == "ENTERPRISE_BUDGET" and physics.domain in {"B2B_SAAS", "HARDWARE_CAPEX", "DEEPTECH"}:
            score += 10
        if profile["purchasing_power_tier"] == "VALUE_CONSTRAINED" and physics.domain in {"QUICK_COMMERCE", "FINTECH", "EDTECH"}:
            score += 8
        scored.append((score, profile))
    chosen: list[dict] = []
    surnames: set[str] = set()
    if not scored:
        raise ValueError(f"No domain-relevant ICP records found for {physics.domain}.")
    highest_score = max(score for score, _ in scored)
    semantic_threshold = max(40, int(highest_score * 0.45))
    for score, profile in sorted(scored, key=lambda item: (-item[0], item[1]["id"])):
        if score < semantic_threshold:
            continue
        surname = profile["name"].split()[-1].lower()
        if surname in surnames:
            continue
        chosen.append(profile)
        surnames.add(surname)
        if len(chosen) == 10:
            break
    if len(chosen) != 10:
        raise ValueError(f"The ICP corpus could not provide ten high-relevance, surname-distinct profiles for {physics.domain}.")
    return chosen


def fallback_icp_verdict(slot: dict, physics: DomainPhysics, index: int, sentiment: str) -> str:
    """Compose a buyer judgment from retrieved identity and domain physics, never brief fragments."""
    name = slot["name"]
    role = slot["designation"]
    city = slot["city"]
    metric = physics.metric_lenses[index % len(physics.metric_lenses)]
    constraint = physics.friction_lenses[(index + 1) % len(physics.friction_lenses)]
    verdicts = {
        0: f"{name}, a {role}, says the familiar jugaad is already paid for; until {metric} improves in {city}, a new {physics.business_model} pitch is noise.",
        1: f"For {name}, boss, a slide deck is irrelevant: prove that the next {constraint} exception is resolved without adding staff or chasing, then the budget conversation starts.",
        2: f"{name} will keep a neutral scorecard and compare the current workaround against a measurable {metric} outcome before changing a routine that already gets the job done.",
        3: f"{name} is willing to sponsor a trial if the first operating cycle makes {metric} visible to the person carrying the loss, not merely to the founder presenting it.",
        4: f"{name} is blunt: another tool that creates a fresh {constraint} headache is dead on arrival, however polished the promise sounds.",
        5: f"In {city}, {name} treats claimed efficiency as founder theatre until the product survives the ugliest real-world {constraint} hand-off without a rescue call.",
        6: f"{name} will listen only after the team prices the hidden effort around {metric}; otherwise the existing habit remains the safer bet.",
        7: f"{name}'s question is not whether the system looks modern but whether it prevents the next {constraint} mess when everyone is busy and no one is available to explain it.",
        8: f"{name} is cautiously ready to champion the offer if the first cohort gains a repeatable {metric} advantage that peers can notice without a discount being dangled.",
        9: f"{name} will reject the change if adopting it means training people around another {constraint} ritual before a single real outcome is delivered.",
    }
    return verdicts[index]


def fallback_icp_personas(slots: list[dict], physics: DomainPhysics) -> list[dict]:
    """Return ten distinct, Mom-Test-style buyer voices when the persona stage is unavailable."""
    sentiments = ("CYNICAL", "SKEPTICAL", "NEUTRAL", "POSITIVE", "NEGATIVE", "CYNICAL", "NEUTRAL", "SKEPTICAL", "POSITIVE", "NEGATIVE")
    personas: list[dict] = []
    for index, slot in enumerate(slots):
        verdict = clean_text(fallback_icp_verdict(slot, physics, index, sentiments[index]), 416).rstrip(" ,;:-")
        if not verdict.endswith((".", "!", "?")):
            verdict = f"{verdict}."
        personas.append({
            **slot,
            "verdict": verdict,
            "sentiment": sentiments[index],
            "verdict_structure_id": f"icp_voice_{index + 1:02d}",
            "source": f"Prudex ranked India ICP simulator — {physics.domain}",
        })
    return personas


def normalise_icp_personas(value: object, slots: list[dict], physics: DomainPhysics) -> list[dict]:
    """Allow the model to enrich voices, never identities or retrieval relevance."""
    raw = value if isinstance(value, list) else []
    by_id = {clean_text(item.get("id"), 80): item for item in raw if isinstance(item, dict)}
    if len(by_id) != 10 or any(slot["id"] not in by_id for slot in slots):
        return fallback_icp_personas(slots, physics)
    records: list[dict] = []
    for index, slot in enumerate(slots):
        candidate = by_id[slot["id"]]
        verdict = clean_text(candidate.get("verdict"), 416)
        sentiment = clean_text(candidate.get("sentiment"), 20).upper()
        if len(verdict) < 28 or sentiment not in {"POSITIVE", "CYNICAL", "SKEPTICAL", "NEGATIVE", "NEUTRAL"}:
            return fallback_icp_personas(slots, physics)
        records.append({
            **slot,
            "verdict": verdict,
            "sentiment": sentiment,
            "verdict_structure_id": f"icp_voice_{index + 1:02d}",
            "source": f"Prudex ranked India ICP simulator — {physics.domain}",
        })
    try:
        MarketSentiment.model_validate({
            "personas": records,
            "consumer_responses": [{"persona": item["name"], "response": item["verdict"], "source": item["source"]} for item in records],
            "reddit_insights": [{"thread": "Field reality check", "insight": "Treat every simulated response as a research hypothesis to test in live conversations.", "source": "Prudex ranked ICP simulator"}] * 3,
        })
    except ValidationError:
        return fallback_icp_personas(slots, physics)
    if sum(item["sentiment"] in {"CYNICAL", "SKEPTICAL", "NEGATIVE"} for item in records) < 6:
        return fallback_icp_personas(slots, physics)
    return records


PERSONA_TIERS = ("VALUE_CONSTRAINED", "MASS_MARKET", "ASPIRATIONAL", "AFFLUENT", "ENTERPRISE_BUDGET")
OBJECTOR_SENTIMENTS = {"CYNICAL", "SKEPTICAL", "NEGATIVE"}
OPEN_SENTIMENTS = {"POSITIVE", "NEUTRAL"}
ALL_SENTIMENTS = OBJECTOR_SENTIMENTS | OPEN_SENTIMENTS
# Ten buyer personality types. Every segment gets one person of each type, so
# the 50-person panel differs by both situation (segment) and temperament.
# lean: objector -> must be CYNICAL/SKEPTICAL/NEGATIVE, open -> POSITIVE/NEUTRAL,
# either -> the model decides from the facts.
PERSONALITY_TYPES = (
    ("price_hawk", "Price hawk", "Compares every rupee against the current option and counts hidden fees.", "objector"),
    ("habit_loyalist", "Habit loyalist", "Sticks with what already works and distrusts change for its own sake.", "objector"),
    ("risk_avoider", "Risk avoider", "Worries about what breaks, who is liable, and how to undo the switch.", "objector"),
    ("evidence_skeptic", "Evidence skeptic", "Wants numbers, references, or a trial before believing any claim.", "objector"),
    ("trust_guardian", "Trust guardian", "Cares about privacy, safety, and whether the company will still exist next year.", "objector"),
    ("early_tinkerer", "Early tinkerer", "Enjoys trying new things first and forgives rough edges if the idea is right.", "open"),
    ("convenience_maximiser", "Convenience maximiser", "Pays for anything that removes effort or waiting from the routine.", "open"),
    ("status_seeker", "Status seeker", "Adopts what feels premium, modern, or worth showing to peers.", "open"),
    ("time_starved", "Time-starved juggler", "Has no time to learn a new tool; judges it in the first two minutes.", "either"),
    ("community_connector", "Community connector", "Decides with friends, family, or a peer group and spreads the word either way.", "either"),
)
PANEL_GIVEN_NAMES = (
    "Aarushi", "Bimal", "Charu", "Danish", "Esha", "Firoz", "Gauri", "Hemant", "Ira", "Javed",
    "Kavya", "Lobsang", "Meenal", "Naveen", "Oindrila", "Prakash", "Qamar", "Ritu", "Sanjay", "Tenzin",
    "Usha", "Varun", "Wafa", "Yamini", "Zubin", "Abhay", "Bhavna", "Chetan", "Deepa", "Eshan",
    "Fatima", "Gopal", "Harini", "Imran", "Jaya", "Kunal", "Lata", "Mohit", "Nisha", "Omkar",
    "Pallavi", "Rahul", "Shreya", "Tarun", "Uma", "Vivek", "Anjali", "Siddharth", "Rekha", "Aditya",
)
PANEL_SURNAMES = (
    "Agarwal", "Bora", "Chakraborty", "D'Souza", "Ekka", "Faruqi", "Gogoi", "Hegde", "Irani", "Jaiswal",
    "Koul", "Lal", "Munda", "Nair", "Oza", "Pillai", "Qureshi", "Reddy", "Sangma", "Tamang",
    "Uppal", "Varma", "Wadia", "Yadav", "Zaidi", "Ahluwalia", "Bhatt", "Chauhan", "Deshmukh", "Fernandes",
    "Ganguly", "Hussain", "Iyengar", "Joshi", "Kulkarni", "Lepcha", "Mehra", "Naidu", "Ojha", "Pandey",
    "Rao", "Saxena", "Thakur", "Upadhyay", "Vaidya", "Walia", "Bhowmik", "Kapoor", "Menon", "Sethi",
)
CITY_ALIASES = {"bangalore": "Bengaluru", "gurgaon": "Delhi NCR", "gurugram": "Delhi NCR", "noida": "Delhi NCR",
                "delhi": "Delhi NCR", "bombay": "Mumbai", "vizag": "Visakhapatnam"}
PANEL_SOURCE = "Simulated buyer (segment from the brief x personality type). Assumption until verified in real interviews."


def brief_markets(brief: StructuredBusinessInput) -> list[tuple[str, str]]:
    """Cities named in the brief; personas stay there instead of touring India."""
    text = " ".join(brief.model_dump().values()).lower()
    regions = dict(ICP_MARKETS)
    found: list[str] = []
    for city in regions:
        if city.lower() in text and city not in found:
            found.append(city)
    for alias, city in CITY_ALIASES.items():
        if re.search(rf"\b{alias}\b", text) and city not in found:
            found.append(city)
    return [(city, regions[city]) for city in found]


def fallback_segments(brief: StructuredBusinessInput, physics: DomainPhysics) -> list[dict]:
    """Brief-derived segments when the model is unavailable: one target user seen from five decision roles."""
    target = clean_text(brief.target_user, 120) or "the target user"
    problem = clean_text(brief.core_problem, 160) or "the stated problem"
    price = clean_text(brief.expected_price_point, 60) or "the stated price"
    rows = (
        ("primary buyer", f"Core {target}", f"Feels {problem} most often and pays for the fix."),
        ("daily user", f"Heavy-use {target}", f"Runs into {problem} in daily routine and judges the product on effort saved."),
        ("budget holder", f"Price-sensitive {target}", f"Compares {price} against what the current workaround costs."),
        ("early adopter", f"Already-switching {target}", "Has tried alternatives and knows where they break."),
        ("blocker", f"Habit-bound {target}", "Gets by with the current workaround and sees switching as a risk."),
    )
    tier = "ENTERPRISE_BUDGET" if physics.customer_mode == "B2B" and physics.domain in {"B2B_SAAS", "HARDWARE_CAPEX", "DEEPTECH"} else "MASS_MARKET"
    return [{
        "label": label, "decision_role": role, "situation": situation,
        "current_workaround": "Not stated in the brief; find out what they use today in the first interviews.",
        "current_spend": "Unknown; ask what they pay today in money and time.",
        "switching_trigger": f"A visible, first-week reduction in {problem}.",
        "deal_breaker": f"Paying {price} without beating the current workaround.",
        "purchasing_power_tier": tier, "basis": "assumption",
    } for role, label, situation in rows]


def normalise_segments(value: object, brief: StructuredBusinessInput, physics: DomainPhysics, case_ids: set[str]) -> list[dict]:
    raw = value if isinstance(value, list) else []
    segments: list[dict] = []
    labels: set[str] = set()
    for item in raw:
        if not isinstance(item, dict):
            continue
        label = clean_text(item.get("label"), 70).rstrip(".")
        workaround = clean_text(item.get("current_workaround"), 260)
        deal_breaker = clean_text(item.get("deal_breaker"), 260)
        if len(label) < 4 or len(workaround) < 8 or len(deal_breaker) < 8 or label.lower() in labels:
            continue
        basis = clean_text(item.get("basis"), 200)
        cited = set(re.findall(r"yc_\d+", basis))
        if cited - case_ids:  # a citation to a case we never supplied is invented
            basis = "assumption"
        tier = clean_text(item.get("purchasing_power_tier"), 30).upper()
        segments.append({
            "label": label,
            "decision_role": clean_text(item.get("decision_role"), 40).lower() or "primary buyer",
            "situation": clean_text(item.get("situation"), 260),
            "current_workaround": workaround,
            "current_spend": clean_text(item.get("current_spend"), 200) or "Unknown; ask in interviews.",
            "switching_trigger": clean_text(item.get("switching_trigger"), 260),
            "deal_breaker": deal_breaker,
            "purchasing_power_tier": tier if tier in PERSONA_TIERS else "MASS_MARKET",
            "basis": basis or "assumption",
        })
        labels.add(label.lower())
        if len(segments) == 5:
            break
    if len(segments) < 5:
        # Keep what the model gave and fill the remainder from the brief.
        for extra in fallback_segments(brief, physics):
            if len(segments) == 5:
                break
            if extra["label"].lower() not in labels:
                segments.append(extra)
                labels.add(extra["label"].lower())
    return segments


def generate_segments(brief: StructuredBusinessInput, physics: DomainPhysics, cases: list[CaseMatch]) -> list[dict]:
    """STAGE 1a — split the brief's target user into five concrete buying segments."""
    prompt = f"""SYSTEM: You are Prudex's customer-segmentation stage. Return JSON only. Split the TARGET USER in the brief into exactly five concrete, mutually distinct segments of real people who would buy or block this product. Describe what they actually do today, not opinions about the idea (The Mom Test).

BUSINESS BRIEF:
{serialise_business_brief(brief)}

DOMAIN PHYSICS:
{physics.model_dump_json()}

{evidence_packet(cases)}

Return {{"segments":[{{"label":"2-6 word segment name","decision_role":"primary buyer|daily user|budget holder|early adopter|influencer|blocker","situation":"when and how the problem shows up for them","current_workaround":"what they use or do today instead (a named product, a person, a manual habit, or nothing)","current_spend":"what that workaround costs them in money or time, or 'unknown'","switching_trigger":"the concrete event that would make them switch","deal_breaker":"the specific condition that makes them say no","purchasing_power_tier":"VALUE_CONSTRAINED|MASS_MARKET|ASPIRATIONAL|AFFLUENT|ENTERPRISE_BUDGET","basis":"'brief', a case id like [yc_123] whose customers match this segment, or 'assumption'"}}]}}
Rules: every segment must be a slice of the stated target user, not a different market.{" This is a consumer product: every segment is individuals or households, never businesses, enterprises, or corporate buyers." if physics.customer_mode == "B2C" else ""} State money in Indian rupees (INR), never dollars. Do not invent statistics, survey results, or market sizes. If you do not know what something costs, say 'unknown'. Mark basis 'assumption' unless the brief or a supplied case supports it."""
    result = stage_model_json("stage-1a-segments", prompt, num_predict=1400, temperature=0.3) or {}
    return normalise_segments(result.get("segments"), brief, physics, {case.id for case in cases})


def segment_persona_slots(segments: list[dict], brief: StructuredBusinessInput, physics: DomainPhysics) -> list[dict]:
    """5 segments x 10 personality types = 50 distinct people."""
    markets = brief_markets(brief) or list(ICP_MARKETS)
    segment_type = "CONSUMER" if physics.customer_mode == "B2C" else "B2B"
    slots: list[dict] = []
    for segment_index, segment in enumerate(segments):
        for type_index, (type_key, type_label, trait, lean) in enumerate(PERSONALITY_TYPES):
            index = segment_index * len(PERSONALITY_TYPES) + type_index
            city, region = markets[index % len(markets)]
            # 13 is coprime with 50, so given name and surname never repeat.
            name = f"{PANEL_GIVEN_NAMES[index]} {PANEL_SURNAMES[(index * 13) % len(PANEL_SURNAMES)]}"
            slots.append({
                "id": f"persona_{index + 1:02d}",
                "name": name,
                "designation": f"{type_label}, {segment['label']}",
                "market_importance": f"{segment['decision_role'].capitalize()} in the '{segment['label']}' segment. {segment['situation']}".strip()[:400],
                "purchasing_power_tier": segment["purchasing_power_tier"],
                "segment_type": segment_type,
                "city": city,
                "state_or_region": region,
                "lean": lean,
                "segment_index": segment_index,
                "segment": segment["label"],
                "situation": segment["situation"],
                "current_workaround": segment["current_workaround"],
                "current_spend": segment["current_spend"],
                "switching_trigger": segment["switching_trigger"],
                "deal_breaker": segment["deal_breaker"],
                "evidence_basis": segment["basis"],
                "personality_type": type_label,
                "personality_trait": trait,
            })
    return slots


def allowed_sentiments(lean: str) -> set[str]:
    return OBJECTOR_SENTIMENTS if lean == "objector" else OPEN_SENTIMENTS if lean == "open" else ALL_SENTIMENTS


def fallback_segment_voice(slot: dict) -> dict:
    """Plain, labelled facts when the model is down; opens with the unique name so openings never collide."""
    head = f"{slot['name']} ({slot['personality_type'].lower()}, {slot['segment']}, {slot['city']}). Today: {slot['current_workaround'].rstrip('.')}."
    if slot["lean"] == "open":
        return {"verdict": f"{head} Would switch if: {slot['switching_trigger'].rstrip('.')}.", "sentiment": "NEUTRAL",
                "top_issue": "Unclear first-week benefit", "would_win_me": slot["switching_trigger"]}
    return {"verdict": f"{head} Says no if: {slot['deal_breaker'].rstrip('.')}.", "sentiment": "SKEPTICAL",
            "top_issue": clean_text(slot["deal_breaker"], 90), "would_win_me": slot["switching_trigger"]}


def finalise_personas(slots: list[dict], voiced: dict[str, dict]) -> list[dict]:
    records: list[dict] = []
    openings: set[str] = set()
    reasons: dict[str, int] = {}
    for index, slot in enumerate(slots):
        candidate = voiced.get(slot["id"], {})
        voice = {
            "verdict": clean_text(candidate.get("verdict"), 416),
            "sentiment": clean_text(candidate.get("sentiment"), 20).upper(),
            "top_issue": clean_text(candidate.get("top_issue"), 120),
            "would_win_me": clean_text(candidate.get("would_win_me"), 200),
        }
        opening = " ".join(normalise_title_text(voice["verdict"]).split()[:6])
        reason = (
            "missing" if not candidate else "short" if len(voice["verdict"]) < 28
            # The lean is a target, not a fact: keep a real verdict with its own valid sentiment.
            else "sentiment" if voice["sentiment"] not in ALL_SENTIMENTS
            else "opening" if opening in openings else ""
        )
        if reason:
            reasons[reason] = reasons.get(reason, 0) + 1
            voice = fallback_segment_voice(slot)
        verdict = clean_text(voice["verdict"], 416).rstrip(" ,;:-")
        if not verdict.endswith((".", "!", "?")):
            verdict = f"{verdict}."
        openings.add(" ".join(normalise_title_text(verdict).split()[:6]))
        record = {key: value for key, value in slot.items() if key not in {"lean", "segment_index"}}
        records.append({
            **record,
            "verdict": verdict,
            "sentiment": voice["sentiment"],
            "top_issue": voice["top_issue"] or "Not stated",
            "would_win_me": voice["would_win_me"] or slot["switching_trigger"],
            "verdict_structure_id": f"icp_voice_{index + 1:02d}",
            "source": PANEL_SOURCE,
        })
    # Stage 3 needs six objectors for its RED nodes; top up from objector-lean slots if the model was too kind.
    for index, slot in enumerate(slots):
        if sum(r["sentiment"] in OBJECTOR_SENTIMENTS for r in records) >= 6:
            break
        if slot["lean"] == "objector" and records[index]["sentiment"] not in OBJECTOR_SENTIMENTS:
            voice = fallback_segment_voice(slot)
            records[index].update(verdict=voice["verdict"], sentiment=voice["sentiment"], top_issue=voice["top_issue"])
            reasons["objector-topup"] = reasons.get("objector-topup", 0) + 1
    if reasons:
        print(f"stage-1b-voices fallback used for {sum(reasons.values())}/{len(slots)} personas: {reasons}")
    return records


def spread_by_segment(personas: list[dict]) -> list[dict]:
    """Round-robin across segments so the first N picks are not all one segment."""
    buckets: dict[str, list[dict]] = {}
    for persona in personas:
        buckets.setdefault(persona.get("segment", ""), []).append(persona)
    ordered: list[dict] = []
    while any(buckets.values()):
        for bucket in buckets.values():
            if bucket:
                ordered.append(bucket.pop(0))
    return ordered


def panel_digest(personas: list[dict], size: int = 10) -> list[dict]:
    """A small cross-section for downstream prompts: objectors first, spread over segments."""
    objectors = spread_by_segment([p for p in personas if p["sentiment"] in OBJECTOR_SENTIMENTS])
    others = spread_by_segment([p for p in personas if p["sentiment"] not in OBJECTOR_SENTIMENTS])
    return (objectors[: size - 3] + others[:3])[:size] if len(objectors) >= size - 3 else (objectors + others)[:size]


def voice_segment(brief: StructuredBusinessInput, segment_slots: list[dict]) -> dict[str, dict]:
    """One model call voices the ten personality types of one segment."""
    segment = segment_slots[0]
    people = [
        {"id": slot["id"], "name": slot["name"], "personality": f"{slot['personality_type']}: {slot['personality_trait']}",
         "allowed_sentiment": sorted(allowed_sentiments(slot["lean"]))}
        for slot in segment_slots
    ]
    prompt = f"""SYSTEM: You are simulating a customer-feedback panel. Return JSON only. Ten people from the SAME customer segment react to this product after hearing about it. They share the segment's situation but have different personalities, so their feelings and complaints must differ. Speak as real customers giving honest feedback in a Mom Test interview: talk about what they do today, what it costs them, how the product makes them feel, and the exact thing that would make them pay or walk away. No hype and no invented statistics.

BUSINESS BRIEF:
{serialise_business_brief(brief)}

SEGMENT: {segment['segment']}
Situation: {segment['situation']}
What they use today: {segment['current_workaround']}
What it costs them today: {segment['current_spend']}
Typical switching trigger: {segment['switching_trigger']}
Typical deal-breaker: {segment['deal_breaker']}

PEOPLE:
{json.dumps(people, ensure_ascii=False)}

Return exactly {{"personas":[{{"id":"given id","verdict":"1-2 first-person sentences in this person's own voice and temperament","sentiment":"one of that person's allowed_sentiment values","top_issue":"the single issue they raise, max 10 words","would_win_me":"what would change their mind, max 20 words"}}]}}.
Rules: return all ten ids once. Each person's top_issue must be different. Money is in rupees (INR), never dollars. The product has no brand name; never call it "Prudex". Do not start two verdicts with the same words. Ban "it depends", "I need to see", "this tool", "game changer"."""
    # Five of these are sent at once; on a one-request-at-a-time Ollama the last
    # waits for the other four, so allow the whole queue to drain.
    result = stage_model_json(f"stage-1b-voices-{segment['segment_index'] + 1}", prompt, num_predict=1500, temperature=0.75, read_timeout=360)
    raw = result.get("personas") if isinstance(result, dict) and isinstance(result.get("personas"), list) else []
    return {clean_text(item.get("id"), 80): item for item in raw if isinstance(item, dict)}


def generate_icp_personas(brief: StructuredBusinessInput, physics: DomainPhysics) -> list[dict]:
    """STAGE 1 — segment the brief's target user, then voice 50 people (5 segments x 10 personality types)."""
    cases = lookalike_cases(brief)
    segments = generate_segments(brief, physics, cases)
    slots = segment_persona_slots(segments, brief, physics)
    by_segment: dict[int, list[dict]] = {}
    for slot in slots:
        by_segment.setdefault(slot["segment_index"], []).append(slot)
    voiced: dict[str, dict] = {}
    with ThreadPoolExecutor(max_workers=len(by_segment)) as pool:
        for result in pool.map(lambda group: voice_segment(brief, group), by_segment.values()):
            voiced.update(result)
    return finalise_personas(slots, voiced)


def default_wedge(category: str) -> str:
    wedges = {
        "quick_commerce": "Win one dense micro-market by reducing stock-out substitutions and rider idle time without subsidising every order.",
        "b2b_saas": "Own the approval-to-outcome workflow where incumbent suites require costly setup before a team sees value.",
        "marketplace": "Win one constrained local match where supply reliability matters more than listing volume.",
        "hardware_capex": "Win the deployment step where field uptime, not a feature checklist, determines buyer payback.",
        "deeptech": "Win the validation bottleneck where measured technical proof shortens a buyer's expensive approval cycle.",
        "consumer_social": "Win the first retained social loop before paid traffic reaches an empty or unsafe network.",
        "hyperlocal_logistics": "Win one high-density route exception where dispatchers currently lose completed stops and cash visibility.",
        "d2c_brand": "Win repeat purchase through a product moment that marketplaces cannot commoditise with a lower price.",
        "fintech": "Win a regulated exception where verified trust and loss containment matter more than generic payment acceptance.",
        "healthtech": "Win the care hand-off where lost context creates staff delay and patient trust damage.",
        "edtech": "Win the parent-visible learning moment where free content cannot demonstrate sustained progress.",
        "payments": "Own same-day exception reconciliation for one merchant cohort; do not compete for generic QR acceptance.",
        "commerce": "Own the post-order exception where catalogue, payment, and fulfilment hand-offs currently require owner intervention.",
        "logistics": "Own one dispatch exception that costs a fleet operator a completed trip, not broad route-management software.",
        "health": "Own one staff-to-patient hand-off where missed context creates a measurable delay or repeat visit.",
        "education": "Own the parent-payment or lesson-completion moment that a tuition operator currently chases manually.",
        "creator": "Own a repeatable monetisation decision after a creator publishes, not generic audience analytics.",
        "workplace": "Own the single approval or hand-off that creates measurable rework inside one operating team.",
    }
    return wedges.get(category, "Own one high-frequency operating exception that incumbent suites leave to calls, spreadsheets, or WhatsApp.")


DOMAIN_DENSITY_FACTORS = {
    "QUICK_COMMERCE": 38,
    "B2B_SAAS": 36,
    "MARKETPLACE": 36,
    "HARDWARE_CAPEX": 18,
    "DEEPTECH": 14,
    "CONSUMER_SOCIAL": 35,
    "HYPERLOCAL_LOGISTICS": 30,
    "D2C_BRAND": 33,
    "FINTECH": 38,
    "HEALTHTECH": 28,
    "EDTECH": 32,
    "GENERAL_BUSINESS": 26,
}


DOMAIN_NUMERIC_BENCHMARKS: dict[str, tuple[str, ...]] = {
    "QUICK_COMMERCE": (
        "< 12 minutes at the 90th percentile", ">= 70 items per labour-hour", ">= 2.5 orders per rider-hour",
        "< 5% of order lines substituted", "> ₹15 contribution per completed order", ">= 35% repeat purchase within 30 days",
    ),
    "B2B_SAAS": (
        "< 9 months fully loaded CAC payback", ">= 110% net revenue retention", "< 14 days to first completed workflow",
        ">= 60% of purchased seats active weekly", "< 2% monthly logo churn", ">= 15% annual account expansion",
    ),
    "MARKETPLACE": (
        ">= 70% qualified-request fill rate", "< 30 minutes median time to match", ">= 60% of verified supply active monthly",
        ">= 35% demand-side repeat rate", ">= 12% realised take rate", "< 24 hours to close a dispute",
    ),
    "HARDWARE_CAPEX": (
        "< 5% BOM variance from quote", ">= 92% first-pass production yield", "< 7 days from site readiness to commissioning",
        "< 2% field failures in the first 90 days", "< 4% of revenue spent on warranty", "< 90 working-capital days",
    ),
    "DEEPTECH": (
        ">= 20% independently measured performance delta", "< 120 days from pilot start to contract decision", ">= 1 certification milestone per quarter",
        ">= 99% deployment uptime", "< 8 specialist-support hours per site per week", ">= 18 months of cash per validation cycle",
    ),
    "CONSUMER_SOCIAL": (
        ">= 35% Day-7 retention", ">= 35% DAU/MAU", ">= 3 weekly posts per retained creator",
        ">= 0.4 invitations per active user", ">= 65% feed-session completion", "< 30 minutes median moderation response",
    ),
    "HYPERLOCAL_LOGISTICS": (
        ">= 18 completed orders per route", "< 0.35 driver-hours per completed stop", "< ₹45 direct cost per drop",
        ">= 95% first-attempt delivery success", "< 0.5% cash-settlement variance", "< 1% proof-of-delivery disputes",
    ),
    "D2C_BRAND": (
        "> ₹150 contribution after marketing per first order", ">= 28% repeat purchase within 60 days", "< 90 days CAC payback",
        "< 8% return-to-origin rate", ">= 4 inventory turns per year", "< 4% refund rate",
    ),
    "FINTECH": (
        "< 3% delinquency in the target cohort", ">= 96% collection efficiency", "< 0.25% fraud loss as a share of GMV",
        "< ₹120 cost per verified account", "settlement completed by T+1", "< 1% compliance-exception rate",
    ),
    "HEALTHTECH": (
        "< 20 minutes clinical turnaround for the target hand-off", "< 10% no-show rate", "< 7 staff minutes per patient",
        ">= 70% follow-up completion", ">= 99% record accuracy", ">= 65% returning-patient retention",
    ),
    "EDTECH": (
        ">= 70% lesson completion", ">= 55% weekly learner retention", ">= 60% parent renewal",
        ">= 12% paid conversion from qualified learners", "< 8 teacher minutes per learner per week", "< 5% refund rate",
    ),
    "GENERAL_BUSINESS": (
        ">= 15% paid-pilot conversion", "< 7 days to first useful outcome", "< 40% of contract value spent on delivery",
        ">= 2 repeat workflow completions per account per week", ">= 20% referral rate", "< 15 support minutes per delivered outcome",
    ),
}


def numeric_benchmark_specs(physics: DomainPhysics) -> list[dict[str, str]]:
    """Return explicit founder test thresholds aligned one-to-one with domain physics metrics."""
    targets = DOMAIN_NUMERIC_BENCHMARKS[physics.domain]
    metric_specs = [
        {
            "metric": lens.title(),
            "target": targets[index],
            "cadence": ("Daily" if index in {0, 2, 3} else "Weekly"),
            "owner": ("Operations lead" if index in {0, 2, 3, 4} else "Commercial lead"),
        }
        for index, lens in enumerate(physics.metric_lenses)
    ]
    metric_specs.extend((
        {
            "metric": "Beachhead paid commitment",
            "target": ">= 3 paid or contracted commitments from the first 20 qualified conversations",
            "cadence": "Weekly",
            "owner": "Founder",
        },
        {
            "metric": "Critical exception recurrence",
            "target": "<= 1 repeated critical failure per 50 completed operating cycles",
            "cadence": "Per operating cycle",
            "owner": "Operations lead",
        },
    ))
    return metric_specs


DOMAIN_OPERATIONAL_CONTEXT = {
    "QUICK_COMMERCE": "dark-store, picker, and rider loop",
    "B2B_SAAS": "buyer onboarding, workflow adoption, and renewal loop",
    "MARKETPLACE": "supply-demand matching and dispute loop",
    "HARDWARE_CAPEX": "BOM, factory, installation, and warranty loop",
    "DEEPTECH": "technical validation, pilot, and procurement loop",
    "CONSUMER_SOCIAL": "first-session, creator-supply, and moderation loop",
    "HYPERLOCAL_LOGISTICS": "dispatch, driver, proof-of-delivery, and settlement loop",
    "D2C_BRAND": "product trial, reorder, fulfilment, and returns loop",
    "FINTECH": "verification, collection, settlement, and loss-control loop",
    "HEALTHTECH": "care hand-off, staff workflow, and follow-up loop",
    "EDTECH": "lesson, parent-proof, and learner-retention loop",
    "GENERAL_BUSINESS": "buyer delivery, repeat-use, and support loop",
}


TACTIC_OPENERS = (
    "instrument", "audit", "reconcile", "time-box", "sample", "escalate",
    "cross-check", "shadow", "stress-test", "ring-fence", "score", "triage",
    "calibrate", "rehearse", "verify", "quarantine", "rate-limit", "trace",
    "gate", "compare", "inspect", "simulate", "log", "certify",
)
TACTIC_REMEDIATIONS = (
    "assign a named response owner", "run a two-person review", "block the next hand-off", "publish an exception alert",
    "require a signed counter-check", "separate the failure queue", "attach an evidence record", "route an escalation ticket",
    "freeze the affected workflow", "schedule a field verification", "force an approval checkpoint", "open a root-cause review",
    "tag the loss source", "call the accountable operator", "cap the live exposure", "schedule a corrective run",
    "isolate the failed cohort", "trigger a recovery workflow", "hold the release train", "book a finance review",
    "require an operator attestation", "send a buyer-visible alert", "create a daily variance report", "close the control loop",
)
TACTIC_EVIDENCE_GATES = (
    "three consecutive clean cycles", "two audited shifts", "five completed buyer workflows", "a 30-order operating sample",
    "one full weekly cohort", "a signed incident postmortem", "four straight days inside target", "a 20-case exception sample",
    "two buyer renewals", "a verified field-installation batch", "a 14-day retention window", "a 50-transaction ledger",
    "one procurement committee review", "a seven-day quality run", "a second supplier check", "a 90-day failure cohort",
    "a 25-user activation sample", "a 10-route dispatch sample", "three paid account expansions", "a 48-hour dispute log",
    "a 40-session learning cohort", "a 15-site deployment sample", "two cash-collection cycles", "a weekly executive review",
)


COMPETITOR_BUSINESS_FOCUS = {
    "Agnikul Cosmos": "small-satellite launch systems", "Amber Enterprises": "electronics manufacturing services",
    "Ather Energy": "electric two-wheeler hardware and charging", "Bellatrix Aerospace": "in-space propulsion systems",
    "BigBasket Now": "grocery inventory and rapid fulfilment", "BlackBuck": "truck operator networks and freight finance",
    "Blinkit": "dense dark-store quick commerce", "Classplus": "coaching-centre operating software",
    "Darwinbox": "enterprise HR workflow software", "Delhivery": "parcel-network scale and delivery operations",
    "Detect Technologies": "industrial inspection and asset-monitoring software", "Eka Care": "health-record and care-coordination infrastructure",
    "Freshworks": "customer-service and IT workflow software", "IndiaMART": "B2B supplier discovery",
    "Josh": "Indian short-video consumption", "Keka": "payroll and HR operations",
    "Khatabook": "merchant ledgers and credit records", "Koo": "vernacular social-network positioning",
    "Mamaearth": "mass-premium personal-care distribution", "MediBuddy": "employer-linked digital healthcare",
    "Meesho": "value-led marketplace distribution", "Moj": "short-video creator distribution",
    "Nykaa": "beauty discovery and commerce", "Ola Electric": "electric-vehicle manufacturing and distribution",
    "Paytm": "merchant payments and financial-services distribution", "PhonePe": "UPI-led payment habit and merchant reach",
    "Physics Wallah": "outcome-led mass-market education", "Pine Labs": "merchant checkout and POS infrastructure",
    "Porter": "intra-city vehicle and driver supply", "Practo": "care discovery and provider workflow",
    "Razorpay": "online payments and business-finance infrastructure", "Shadowfax": "last-mile delivery capacity",
    "ShareChat": "vernacular community and creator distribution", "Skyroot Aerospace": "private launch-vehicle development",
    "Swiggy Instamart": "food-delivery-adjacent rapid commerce", "Tally Solutions": "business accounting workflows",
    "Tata 1mg": "digital health commerce and pharmacy fulfilment", "Tata Technologies": "engineering and product-development services",
    "Teachmint": "classroom and institute operating software", "Udaan": "B2B trade distribution",
    "Unacademy": "digital test-prep and educator supply", "Urban Company": "managed home-service supply",
    "Wakefit": "direct furniture and sleep-product retail", "Zepto": "dense dark-store quick commerce",
    "Zoho": "broad business-software suites", "boAt": "consumer electronics branding and retail reach",
}


def fallback_competitor_pressure(name: str, physics: DomainPhysics, index: int) -> str:
    """Give each incumbent a distinct, evidence-cautious threat thesis instead of a proxy score."""
    focus = COMPETITOR_BUSINESS_FOCUS.get(name, physics.competitor_lenses[index % len(physics.competitor_lenses)])
    lenses = physics.competitor_lenses
    threats = (
        f"{name} is built around {focus}; it can set a harsh buyer expectation for {lenses[0]} before a newcomer earns trust.",
        f"The danger from {name} is distribution inertia: its {focus} position makes switching friction visible before product novelty matters.",
        f"A challenger loses to {name} when its {focus} workflow makes the incumbent alternative feel operationally safer than an unproven wedge.",
        f"{name} can compress the venture's room to experiment because {focus} already shapes the buyer's reference point for {lenses[index % len(lenses)]}.",
    )
    return threats[index % len(threats)]


def fallback_competitor_research_note(name: str, physics: DomainPhysics, index: int) -> str:
    modes = (
        f"Verify {name}'s present pricing and service boundary before treating it as a direct alternative.",
        f"Audit where {name}'s buyer journey stops short of the {physics.primary_constraint.lower()} constraint.",
        f"Check whether {name} solves the same operating hand-off or only an adjacent purchase decision.",
        f"Review customer-switching evidence around {name} rather than inferring feature parity from its brand.",
    )
    return modes[index % len(modes)]


def fallback_competitor_relevance(name: str, physics: DomainPhysics, index: int) -> str:
    modes = (
        f"{name} matters because it anchors the Indian buyer's comparison around {physics.competitor_lenses[0]}.",
        f"{name} is relevant only if its existing workflow overlaps the venture's narrowest operating moment.",
        f"{name} represents a local reference point for the {physics.business_model} buying decision.",
        f"{name} should be pressure-tested against the wedge, not assumed to be a feature-for-feature rival.",
    )
    return modes[index % len(modes)]


def model_competitor_threats(value: object, candidate_names: list[str]) -> dict[str, str]:
    """Accept LLM threat prose only when it covers the closed candidate set without templates."""
    rows = value if isinstance(value, list) else []
    by_name = {
        clean_text(row.get("name"), 100): clean_text(row.get("competitive_pressure"), 700)
        for row in rows if isinstance(row, dict)
    }
    # Per competitor: keep each valid model line; callers fall back only for the rest.
    return {
        name: entry
        for name in candidate_names
        if (entry := by_name.get(name, ""))
        and len(entry) >= 40
        and len(semantic_atoms(entry)) in {1, 2}
        and not contains_banned_semantic_template(entry)
        and not semantic_template_evasion_detected([entry])
    }


def model_competitor_signals(value: object, candidate_names: list[str]) -> dict[str, str]:
    """Accept only concise founder field checks; otherwise keep the safe fallback."""
    rows = value if isinstance(value, list) else []
    by_name = {
        clean_text(row.get("name"), 100): clean_text(row.get("current_signal"), 420)
        for row in rows if isinstance(row, dict)
    }
    field_verification_verbs = re.compile(
        r"\b(?:ask|audit|call|check|compare|confirm|inspect|interview|measure|review|shadow|test|verify)\b",
        re.IGNORECASE,
    )
    # Per competitor: keep each valid model line; callers fall back only for the rest.
    return {
        name: entry
        for name in candidate_names
        if (entry := by_name.get(name, ""))
        and 6 <= len(entry.split()) <= 42
        and len(semantic_atoms(entry)) == 1
        and field_verification_verbs.search(entry)
        and not contains_banned_semantic_template(entry)
    }


def domain_market_grounding(physics: DomainPhysics) -> list[dict]:
    """Return research lanes tied to the selected economic model, never generic competitors."""
    domain_label = physics.domain.replace("_", " ").title()
    return [
        {
            "id": f"yc_{physics.domain.lower()}",
            "source_family": "YC",
            "source_reference": f"YC India company directory — screen companies sharing the {physics.business_model} mechanism.",
            "source_url": "https://www.ycombinator.com/companies/location/india",
            "claim_or_research_angle": f"Verify whether any adjacent company changes the {physics.primary_constraint.lower()} constraint before citing a market move.",
            "evidence_status": "SOURCE_LINKED",
        },
        {
            "id": f"inc42_{physics.domain.lower()}",
            "source_family": "INC42",
            "source_reference": f"Inc42 reporting index — review current Indian {domain_label} coverage before claiming launches, funding, or pivots.",
            "source_url": "https://inc42.com/buzz/",
            "claim_or_research_angle": f"Track the incumbents that change {physics.competitor_lenses[0]} dynamics; mark every unsourced move as a hypothesis.",
            "evidence_status": "SOURCE_LINKED",
        },
        {
            "id": f"field_{physics.domain.lower()}",
            "source_family": "LOCAL_WORKFLOW",
            "source_reference": f"Founder-led {domain_label} workflow audit.",
            "claim_or_research_angle": f"Shadow the failure mode behind {physics.primary_constraint.lower()} and quantify the local substitute before pricing the wedge.",
            "evidence_status": "HYPOTHESIS",
        },
    ]


LIVE_STATUSES = {"Active", "Public", "Acquired"}


def case_strength(case: CaseMatch) -> int:
    """Competitive-strength proxy from real directory facts (status, team size).

    Public 90, acquired 70; an operating company scales 45-85 with team size.
    Shut-down companies are precedent, never competitors.
    """
    if case.status == "Public":
        return 90
    if case.status == "Acquired":
        return 70
    team = case.team_size or 1
    return min(85, 45 + round(10 * math.log10(max(team, 1)) * 1.3))


def strip_unknown_case_ids(text: str, valid_ids: set[str]) -> tuple[str, list[str]]:
    """Drop [yc_N] citations the model invented; return the text and the real ids cited."""
    cited: list[str] = []
    def keep(match: re.Match) -> str:
        # llama3.1 often shortens [yc_1266] to [1266]; restore the canonical form.
        case_id = f"yc_{match.group(1)}"
        if case_id in valid_ids:
            if case_id not in cited:
                cited.append(case_id)
            return f"[{case_id}]"
        return ""
    cleaned = re.sub(r"\[(?:yc[_ ]?)?(\d+)\]", keep, text, flags=re.IGNORECASE)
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
            "source": f"YC directory [{case['id']}] {case.get('source_url') or ''}".strip(),
        })
    padding = (
        ("No close real-company precedent", "The YC corpus has no close analog for this idea. Treat demand as untested until real buyers confirm it."),
        ("Check non-YC players", "Search for local and non-YC companies doing this before assuming the space is empty."),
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


def select_competitor_set(cases: list[CaseMatch], physics: DomainPhysics, limit: int = 5) -> list[dict]:
    """Live lookalikes first; top up with the domain's incumbents to reach 3+ and keep an Indian anchor."""
    chosen: list[dict] = [
        {"name": case.name, "strength": case_strength(case), "case": case}
        for case in cases if case.status in LIVE_STATUSES
    ][: limit - 1]
    has_indian = any("India" in " ".join(entry["case"].regions) for entry in chosen)
    names = {entry["name"].lower() for entry in chosen}
    if physics.domain == "GENERAL_BUSINESS":
        # No domain match: the honest rivals are the status quo, not random incumbents.
        for name, kind in (("Current manual workaround", "LOCAL_WORKFLOW"), ("Unorganised local providers", "UNORGANISED_ALTERNATIVE"), ("Doing nothing", "LOCAL_WORKFLOW")):
            if len(chosen) >= 3 and has_indian:
                break
            chosen.append({"name": name, "strength": 55, "case": None, "alternative_type": kind})
            has_indian = True
        return chosen[: max(limit, 3)]
    for name, score in DOMAIN_RULES[physics.domain]["competitors"]:
        if len(chosen) >= 3 and has_indian:
            break
        if name.lower() in names:
            continue
        chosen.append({"name": name, "strength": score, "case": None})
        names.add(name.lower())
        has_indian = True
    return chosen[: max(limit, 3)]


TIER_ALTERNATIVE_TYPE = {
    TIER_MNC: "GLOBAL_INCUMBENT",
    TIER_TRAD: "UNORGANISED_ALTERNATIVE",
    TIER_HABIT: "LOCAL_WORKFLOW",
    TIER_STARTUP: "INDIAN_STARTUP",
}


DANGLING_TAIL_WORDS = {"and", "or", "to", "for", "of", "with", "in", "on", "at", "by", "the", "a", "an", "from", "&"}


def one_clause(value: object, limit: int = 170) -> str:
    """One clean clause: first sentence only, cut at a word boundary, no dangling 'and…'."""
    text = clean_text(value, 600).replace("…", " ").replace("...", " ")
    text = re.split(r"(?<=[.!?])\s+", text, maxsplit=1)[0]
    text = re.sub(r"[.!?;:,\s]+$", "", text).replace("(", ", ").replace(")", "")
    text = " ".join(text.split())
    if len(text) > limit:
        text = text[:limit].rsplit(" ", 1)[0]
    words = text.split()
    while words and words[-1].lower().strip(",;") in DANGLING_TAIL_WORDS:
        words.pop()
    text = " ".join(words).rstrip(",; ")
    return text[:1].upper() + text[1:] if text else ""


def tier_pressure(row: dict) -> str:
    """Plain two-sentence threat: what it is, then why it matters (grammar-safe for any description)."""
    name = row["name"]
    what = one_clause(row.get("what_it_does")) or "An existing option for the same buyer"
    case = row.get("case")
    if case is not None:
        return f"{name} ({case.outcome}): {what}. A funded team already works in this space, so the buyer may have an option for the same need."
    if row["tier"] == TIER_MNC:
        return f"{name}: {what}. Brand, reach and buyer trust here set the bar every newcomer is compared against."
    if row["tier"] == TIER_TRAD:
        return f"{name}: {what}. The buyer relationship already sits here, often with credit or a personal touch you must beat."
    if row["tier"] == TIER_HABIT:
        return f"{name}: {what}. This costs the buyer almost nothing extra, so your offer must save clear time or money to replace it."
    return f"{name}: {what}. This is a funded team chasing the same buyers with investor money."


def tier_relevance(row: dict) -> str:
    if row.get("case") is not None:
        return f"Close real-company lookalike (similarity {row['case'].similarity:.2f}) from the YC directory."
    if row.get("matched_words"):
        return f"Matched to your brief on: {', '.join(row['matched_words'][:4])}."
    return f"No word in your brief matched it; shown so the {TIER_LABELS[row['tier']].lower()} lane is not empty."


def generate_competitor_foresight(brief: StructuredBusinessInput, physics: DomainPhysics) -> dict:
    """STAGE 2 — four-tier competitors from competitor_pool.py plus real lookalikes, with computed scores."""
    category = physics.domain.lower()
    cases = lookalike_cases(brief)
    read = market_read(brief, cases)
    selected = [row for tier in COMPETITOR_TIERS for row in read["tiers"][tier]]
    incumbent_strength = read["incumbent_strength"]
    category_density = read["category_density"]
    saturation = read["saturation_index"]
    candidate_names = [entry["name"] for entry in selected]
    # llama writes prose for at most five competitors (matched first, strongest first);
    # the rest keep deterministic text. Ten at once overran the token budget.
    llm_rows = sorted(selected, key=lambda row: (not row.get("matched"), -int(row.get("strength") or 0)))[:5]
    llm_names = [row["name"] for row in llm_rows]
    tier_lines = "\n".join(
        f"- {TIER_LABELS[tier]}: " + ", ".join(row["name"] for row in read["tiers"][tier])
        for tier in COMPETITOR_TIERS
    )
    prompt = f"""SYSTEM: You are Prudex's India competitor-reality stage. Apply Blue Ocean Strategy: identify the precise non-consumption, cost, complexity, or workflow boundary that incumbents leave open. Return JSON only. Never invent a funding round, a product launch, a YC batch outcome, or an Inc42 article. Write competitor_threats only for these competitors: {', '.join(llm_names)}.

ALL COMPETITORS BY TIER (context) (large incumbents, traditional businesses, local habits, startups):
{tier_lines}

{evidence_packet(cases)}
Use the shut-down and acquired cases as precedent: say what the brief shares with them and what it does differently. Ground the standout_wedge and the timeline in these cases, citing [id].

NATURAL-SYNTHESIS RULE (NON-NEGOTIABLE): You are an elite VC. Your output MUST flow naturally. DO NOT awkwardly copy-paste phrases or full sentences into the middle of other sentences. SYNTHESIZE your thoughts. A competitor threat, relevance note, and current signal must each add different information.

BUSINESS BRIEF:
{serialise_business_brief(brief)}

DOMAIN PHYSICS (immutable):
{physics.model_dump_json()}

COMPUTED MARKET PRESSURE (immutable): {read['saturation_formula']} Evidence level: {read['evidence_level']}. {read['evidence_note']}

Return {{"competitor_threats":[{{"name":"one supplied competitor","competitive_pressure":"unique 1-2 sentence plain analysis of its actual business model and the precise threat","current_signal":"one concise natural-English sentence telling the founder what to verify in the field"}}],"standout_wedge":"one microscopic exploitable gap consistent with the domain physics","months_down_the_line":"specific near-term outcome","years_down_the_line":"specific medium-term outcome","decades_down_the_line":"durable long-term outcome"}}. Cover each of these once: {', '.join(llm_names)}. Keep every string short. If the evidence level is low, say plainly that the market picture is uncertain. Ban generic filler and unverified claims of a recent release. No phrase such as 'AI-powered differentiation'."""
    result = stage_model_json("stage-2-competitor", prompt, num_predict=1600, temperature=0.28)
    if result is None:
        # llama3.1 sometimes breaks the JSON mid-string; one cooler retry usually parses.
        result = stage_model_json("stage-2-competitor-retry", prompt, num_predict=1600, temperature=0.1)
    result = result or {}
    grounding = domain_market_grounding(physics)
    llm_threats = model_competitor_threats(result.get("competitor_threats"), llm_names)
    llm_signals = model_competitor_signals(result.get("competitor_threats"), llm_names)
    if result:
        print(f"stage-2-competitor: llama lines kept for threats {len(llm_threats)}/{len(llm_names)}, signals {len(llm_signals)}/{len(llm_names)}")
    competitors = []
    for index, entry in enumerate(selected):
        name = entry["name"]
        case: CaseMatch | None = entry.get("case")
        current_signal = llm_signals.get(name) or fallback_competitor_research_note(name, physics, index)
        if case is not None:
            evidence = {
                "alternative_type": "INDIAN_STARTUP" if "India" in " ".join(case.regions) else "GLOBAL_INCUMBENT",
                "evidence_status": "SOURCE_LINKED",
                "evidence_source": f"YC directory [{case.id}]: {case.batch or 'YC'}, {case.outcome}. {case.one_liner}"[:300],
                "evidence_url": case.source_url or case.website,
            }
        else:
            evidence = {
                "alternative_type": TIER_ALTERNATIVE_TYPE[entry["tier"]],
                "evidence_status": "HYPOTHESIS",
                "evidence_source": "Prudex India competitor pool; strength is a planning estimate, verify with a primary source.",
                "evidence_url": "",
            }
        if entry["tier"] == TIER_HABIT:
            competitor_category = "LOCAL_ALTERNATIVE"
        elif entry["tier"] in {TIER_MNC, TIER_STARTUP} and entry.get("matched"):
            competitor_category = "DIRECT"
        else:
            competitor_category = "INDIRECT"
        competitors.append({
            "name": name,
            "category": competitor_category,
            "market": "INDIA",
            "competitive_pressure": llm_threats.get(name) or tier_pressure(entry),
            "current_signal": current_signal,
            # Retain this legacy API field until all persisted board payloads
            # and clients read `current_signal` directly.
            "recent_product_or_market_move": current_signal,
            "india_relevance": tier_relevance(entry),
            "tier": entry["tier"],
            "strength": entry["strength"],
            "what_it_does": one_clause(entry.get("what_it_does"), 240),
            "matched_to_brief": bool(entry.get("matched")),
            **evidence,
        })
    fallback = default_wedge(category)
    return {
        "named_competitors": competitors,
        "market_grounding": grounding,
        "incumbent_strength": incumbent_strength,
        "category_density": category_density,
        "saturation_index": saturation,
        "saturation_formula": read["saturation_formula"],
        "confidence": read["confidence"],
        "evidence_level": read["evidence_level"],
        "evidence_note": read["evidence_note"],
        "evidence_counts": read["evidence_counts"],
        "sector": read["sector"],
        "sector_label": read["sector_label"],
        "durability": read["durability"],
        "timeline_plain": read["timeline"],
        "standout_wedge": clean_text(result.get("standout_wedge"), 500) or fallback,
        "foresight_timeline": {
            "months_down_the_line": clean_text(result.get("months_down_the_line"), 500) or read["timeline"]["year_1"],
            "years_down_the_line": clean_text(result.get("years_down_the_line"), 500) or read["timeline"]["year_5"],
            "decades_down_the_line": clean_text(result.get("decades_down_the_line"), 500) or read["timeline"]["year_10_plus"],
        },
        "real_cases": [case.to_dict() for case in cases],
    }


def domain_solution_for(physics: DomainPhysics, sequence: int, title: str) -> str:
    """Create a varied, readable recovery plan when Stage 3 has no usable prose."""
    metric = physics.metric_lenses[sequence % len(physics.metric_lenses)]
    friction = physics.friction_lenses[sequence % len(physics.friction_lenses)]
    workstream = title.lower()
    owner = (
        "operations lead", "field supervisor", "commercial lead", "product owner",
        "finance controller", "customer-success lead",
    )[sequence % 6]
    sample = TACTIC_EVIDENCE_GATES[sequence % len(TACTIC_EVIDENCE_GATES)]
    response_window = 20 + (sequence % 4) * 10
    review_days = 5 + (sequence % 5)
    styles = (
        (
            f"Instrument {metric} across {sample}; the {owner} owns the variance review if {friction} weakens {workstream}.",
            f"Route every {friction} exception to a {workstream} responder within {response_window} minutes; log the customer impact against {metric} before service resumes.",
            f"Compare a {review_days}-day {workstream} ledger against the prior cohort and document which decision moved {metric} despite {friction}.",
        ),
        (
            f"Run a {review_days}-day field check for {workstream}, with {owner} sampling {metric} at the start and end of each shift.",
            f"Quarantine the affected {workstream} case after the first {friction} breach and require a two-person {metric} review before volume resumes.",
            f"Publish the recovery outcome after {sample}, including the customer impact, the cost of the fix, and the resulting {metric} reading.",
        ),
        (
            f"Build a daily exception board around {friction}; {owner} must attach a measured {metric} reading to every unresolved case.",
            f"Test the corrective change in {response_window} live {workstream} cases and compare {metric} against the {friction} baseline.",
            f"Escalate the pattern after {review_days} days if the same {friction} root cause appears in two separate customer journeys.",
        ),
        (
            f"Give the {owner} a {response_window}-minute service-recovery clock whenever {friction} threatens the {workstream} promise.",
            f"Reconcile {metric} against a {sample} sample before approving another {workstream} cohort or channel.",
            f"Record the failed {friction} assumption, customer consequence, and owner decision in a weekly {workstream} review.",
        ),
        (
            f"Shadow {review_days} consecutive operating days and capture how {friction} changes {metric} in the live {workstream} flow.",
            f"Assign one {owner} to close the highest-cost {friction} exception within {response_window} minutes and log the recovery cost.",
            f"Use {sample} as the evidence pack for the next founder decision about {metric}, not a general activity report.",
        ),
        (
            f"Create a customer-visible control for {workstream} and check {metric} after each of the next {response_window} events.",
            f"Have the {owner} review every {friction} breach with the affected {workstream} operator within {review_days} days.",
            f"Keep the intervention only if {sample} shows fewer {metric}-related repeat exceptions without shifting cost elsewhere.",
        ),
    )
    return "\n".join(f"{index}. {step}" for index, step in enumerate(styles[sequence % len(styles)], start=1))


def safe_domain_solution(value: object, fallback: str) -> str:
    candidate = serialise_suggested_solution(value)
    normalized = normalise_solution_text(candidate)
    banned = (
        "observe the live", "with one icp", "run a paid or operational test", "stop expansion if",
    )
    return fallback if (
        not candidate
        or any(phrase in normalized for phrase in banned)
        or contains_banned_semantic_template(candidate)
        or semantic_template_evasion_detected(solution_steps(candidate))
    ) else candidate


MAX_SELF_HEALING_ATTEMPTS = 3


def validation_repair_message(error: Exception) -> str:
    """Create a compact repair turn without echoing malformed model input."""
    if isinstance(error, ValidationError):
        try:
            details = error.errors(include_url=False, include_input=False)
        except TypeError:
            details = error.errors()
        explanations = []
        for item in details[:8]:
            location = ".".join(str(part) for part in item.get("loc", ())) or "payload"
            message = clean_text(item.get("msg"), 280)
            if message:
                explanations.append(f"{location}: {message}")
        summary = "; ".join(explanations)
    else:
        summary = clean_text(str(error), 1400)
    summary = summary or "The response did not meet the required JSON schema."
    return (
        "Your previous JSON output failed validation with this error: "
        f"{summary}. Please fix the exact issue and regenerate the JSON."
    )


def repair_prompt_suffix(validation_feedback: str) -> str:
    """Ollama /generate has no messages API, so encode the retry as a user turn."""
    feedback = clean_text(validation_feedback, 1800)
    return f"\n\nUSER: {feedback}" if feedback else ""


class FrictionEnrichment(BaseModel):
    """Raw Stage 3 LLM record, validated before any deterministic fallback masks it."""

    id: str
    problem_statement: str = ""
    detailed_analysis: str = ""
    suggested_solution: list[str] | str

    @model_validator(mode="after")
    def enforce_solution_shape_and_shells(self) -> "FrictionEnrichment":
        steps = solution_steps(serialise_suggested_solution(self.suggested_solution))
        if len(steps) < 3:
            # llama3.1 often returns the three sentences as one string.
            steps = semantic_atoms(self.suggested_solution)
        steps = steps[:3]
        self.suggested_solution = steps
        solution = serialise_suggested_solution(steps)
        if len(steps) != 3:
            raise ValueError("Each Stage 3 suggested_solution must contain exactly three operational sentences.")
        if len({normalise_solution_text(step) for step in steps}) != len(steps):
            raise ValueError(
                "Boilerplate template detected. You must generate uniquely tailored tactical advice based on Lenny's Newsletter and High Growth Handbook."
            )
        if contains_banned_semantic_template(solution) or repeated_terminal_suffix_detected(steps):
            raise ValueError(SEMANTIC_TEMPLATE_EVASION_ERROR)
        return self


class FrictionEnrichmentBatch(BaseModel):
    frictions: list[FrictionEnrichment]

    @model_validator(mode="after")
    def reject_cross_friction_cloning(self) -> "FrictionEnrichmentBatch":
        ids = [entry.id for entry in self.frictions]
        if len(ids) != len(set(ids)):
            raise ValueError("Stage 3 friction enrichments must use unique IDs.")
        rendered = [serialise_suggested_solution(entry.suggested_solution) for entry in self.frictions]
        for index, solution in enumerate(rendered):
            if any(solutions_share_boilerplate(solution, prior) for prior in rendered[:index]):
                raise ValueError(
                    "Boilerplate template detected. You must generate uniquely tailored tactical advice based on Lenny's Newsletter and High Growth Handbook."
                )
        return self


def _generate_friction_graph_once(
    brief: StructuredBusinessInput,
    icps: list[dict],
    competitor_foresight: dict,
    physics: DomainPhysics,
    validation_feedback: str = "",
) -> dict:
    """STAGE 3 — lock graph structure first, then enrich only ground-level friction prose."""
    blueprint = DOMAIN_RULES[physics.domain]["blueprint"]
    red_ids = [f"friction_{index + 1}" for index in range(6)]
    eligible_red_icps = spread_by_segment([icp for icp in icps if icp["sentiment"] in {"CYNICAL", "SKEPTICAL", "NEGATIVE"}])
    if len(eligible_red_icps) < len(red_ids):
        raise ValueError("Domain graph needs six CYNICAL, SKEPTICAL, or NEGATIVE ICPs for RED frictions.")
    repair_turn = repair_prompt_suffix(validation_feedback)
    prompt = f"""SYSTEM: You are Prudex's brutal operating-friction stage. Return JSON only. The Domain Physics contract is binding: do not apply generic E-commerce rules to every brief. If it is SaaS, focus on churn and CAC payback. If it is a marketplace, focus on liquidity and supply constraints. If it is hardware, focus on BOM and supply chain. You may enrich prose for the fixed red nodes below, but you must not add corporate jargon, change node titles, create a fifth level, or introduce a competitor not supplied.

NATURAL-SYNTHESIS RULE (NON-NEGOTIABLE): You are an elite VC. Your output MUST flow naturally. DO NOT awkwardly copy-paste phrases or full sentences into the middle of other sentences. SYNTHESIZE your thoughts. If you use a metric like 'TCO < 18 months', do not just repeat that exact phrase five times; discuss the operational reality behind it, such as maintenance savings, battery longevity, support burden, working capital, or the specific hand-off that fails. Each suggested-solution bullet must explain a distinct mechanism, owner, or failure mode rather than reciting the same metric.

BUSINESS BRIEF:
{serialise_business_brief(brief)}

DOMAIN PHYSICS (immutable):
{physics.model_dump_json()}

TOP ICP EVIDENCE:
{json.dumps([{key: icp[key] for key in ('name', 'designation', 'verdict')} for icp in panel_digest(icps)], ensure_ascii=False)}

COMPETITIVE WEDGE:
{competitor_foresight['standout_wedge']}

{real_case_block(competitor_foresight)}
Where a real case is relevant to a friction, cite it as [id] inside detailed_analysis. A citation may only support what that case's line says (what the company does, its outcome). Never attribute problems, losses, subsidies, or a cause of shutdown to a company unless its line states it. Only for a case whose line says "shut down" may you add "cause not recorded". Cite only cases in the same business as the brief; ignore unrelated ones. The founder's product is unnamed: call it "the venture", never "Prudex".

FIXED RED FRICTIONS:
{json.dumps([{ 'id': red_ids[index], 'title': row[2] } for index, row in enumerate(blueprint)], ensure_ascii=False)}

{GRAPH_SOLUTION_FEW_SHOT}

Return {{"frictions":[{{"id":"fixed id","problem_statement":"specific domain-grounded reality","detailed_analysis":"why it kills adoption or margin under the stated economic laws","suggested_solution":["first domain-specific operational sentence","second structurally distinct operational sentence","third structurally distinct operational sentence"]}}]}}. Every `suggested_solution` MUST be a JSON array of exactly 3 complete sentences. Across each three-sentence array, cover a concrete operating mechanism, a numeric guardrail or sampling window, an accountable owner or control, and the exact failure prevented; distribute those details naturally rather than forcing the same grammar into every sentence. Never use 'Observe the live', 'with one ICP', 'Run a paid or operational test', 'Stop expansion if', 'Contain the [node] incident that inflates', 'Map the [node] trigger, owner', 'explicit release gate', 'synergy', 'digital transformation', or 'seamless experience'. Do not write fill-in-the-blank sentence structures.{repair_turn}"""
    enrichment = stage_model_json("stage-3-friction", prompt, num_predict=1800, temperature=0.36) or {}
    # Validate each friction on its own: one weak entry falls back to the domain
    # template instead of discarding all six and forcing a full-pipeline retry.
    raw_enrichments: list[dict] = []
    accepted_solutions: list[str] = []
    rejected: list[str] = []
    for item in enrichment.get("frictions") or [] if isinstance(enrichment, dict) else []:
        try:
            entry = FrictionEnrichment.model_validate(item)
        except ValidationError as error:
            rejected.append(f"{clean_text(item.get('id') if isinstance(item, dict) else '?', 40)}: {error.errors()[0].get('msg', '')}")
            continue
        rendered = serialise_suggested_solution(entry.suggested_solution)
        if entry.id in {e["id"] for e in raw_enrichments} or any(solutions_share_boilerplate(rendered, prior) for prior in accepted_solutions):
            rejected.append(f"{entry.id}: duplicate or cloned solution")
            continue
        accepted_solutions.append(rendered)
        raw_enrichments.append(entry.model_dump())
    if rejected:
        print(f"stage-3-friction kept {len(raw_enrichments)}/6 enrichments; template used for: {'; '.join(rejected)[:500]}")
    enrichment_by_id = {clean_text(item.get("id"), 80): item for item in raw_enrichments if isinstance(item, dict)}
    valid_case_ids = {case.get("id") for case in competitor_foresight.get("real_cases") or []}
    nodes: list[dict] = []
    edges: list[dict] = []
    accepted_tactical_bullets: list[str] = []
    pillars = ("Commercial Viability", "Customer Desirability", "Operational Feasibility")
    def add_node(node_id: str, title: str, level: int, graph_type: str, node_type: str, status: str, problem: str, source: str, sequence: int, persona: dict | None = None) -> None:
        assigned = [persona["name"]] if persona else []
        fallback_solution = domain_solution_for(physics, sequence, title)
        enriched = enrichment_by_id.get(node_id, {})
        candidate_solution = safe_domain_solution(enriched.get("suggested_solution"), fallback_solution)
        candidate_bullets = solution_steps(candidate_solution)
        if repeated_terminal_suffix_detected([*accepted_tactical_bullets, *candidate_bullets]):
            candidate_solution = fallback_solution
            candidate_bullets = solution_steps(candidate_solution)
        accepted_tactical_bullets.extend(candidate_bullets)
        analysis = (clean_text(enriched.get("detailed_analysis"), 1400) or problem) if level == 4 else problem
        analysis, cited = strip_unknown_case_ids(analysis, valid_case_ids)
        nodes.append({
            "id": node_id,
            "node_title": title,
            "label": title,
            "node_verdict": title,
            "type": graph_type,
            "node_type": node_type,
            "sentiment_type": "red" if level == 4 else "green",
            "node_status": status,
            "problem_statement": (clean_text(enriched.get("problem_statement"), 1400) or problem) if level == 4 else problem,
            "summary": problem,
            "metric": "Founder must observe this condition before allocating growth capital.",
            "detailed_analysis": analysis,
            "persona_name": persona["name"] if persona else "",
            "persona_type": persona["designation"] if persona else "",
            "persona_profiles": assigned,
            "persona_icon": "",
            "first_person_sentiment": persona["verdict"] if persona else "",
            "suggested_solution": candidate_solution,
            # Used to be a book name chosen by graph level. Now says where the claim came from.
            "source_tag": (
                f"YC directory [{', '.join(cited)}]" if cited
                else "Simulated persona + Prudex inference" if persona
                else f"Prudex {physics.domain.replace('_', ' ').lower()} template"
            ),
            "level": level,
        })

    for pillar_index, pillar in enumerate(pillars):
        pillar_id = f"pillar_{pillar_index + 1}"
        add_node(pillar_id, pillar, 1, "projection" if pillar_index == 0 else "market" if pillar_index == 1 else "opportunity", "core", "GREY", f"{pillar} determines whether the {physics.business_model} survives its stated economic laws.", "Zero to One", pillar_index)
        pillar_rows = blueprint[pillar_index * 2:(pillar_index + 1) * 2]
        for local_index, (topic, advantage, friction) in enumerate(pillar_rows):
            sequence = pillar_index * 2 + local_index
            topic_id = f"topic_{sequence + 1}"
            advantage_id = f"advantage_{sequence + 1}"
            friction_id = red_ids[sequence]
            add_node(topic_id, topic, 2, "market", "icp", "GREY", f"{topic} is a domain-specific condition that must hold before early interest becomes economic demand.", "The Psychology of Money", sequence + 6)
            add_node(advantage_id, advantage, 3, "opportunity", "solution", "GREEN", f"{advantage} is the positive proof that the product obeys the {physics.domain.lower()} physics rather than a generic growth narrative.", "The Mom Test", sequence + 12)
            fallback_problem = f"{friction} is a ground-level failure point that can defeat a compelling product demonstration. {physics.primary_constraint}"
            add_node(friction_id, friction, 4, "bottleneck", "drop_off", "RED", fallback_problem, "Shoe Dog", sequence + 18, eligible_red_icps[sequence])
            edges.extend((
                {"source": pillar_id, "target": topic_id, "relationship": "frames operating condition"},
                {"source": topic_id, "target": advantage_id, "relationship": "requires validation"},
                {"source": advantage_id, "target": friction_id, "relationship": "exposes ground friction"},
            ))
    insights = enrichment.get("reddit_insights") if isinstance(enrichment.get("reddit_insights"), list) else []
    graph = {"nodes": nodes, "edges": edges, "reddit_insights": insights}
    validate_stage_friction_graph(graph, icps)
    return graph


def generate_friction_graph(
    brief: StructuredBusinessInput,
    icps: list[dict],
    competitor_foresight: dict,
    physics: DomainPhysics,
    *,
    validation_feedback: str = "",
    max_attempts: int = MAX_SELF_HEALING_ATTEMPTS,
) -> dict:
    """Generate Stage 3 with up to three corrective model attempts.

    Standalone calls get three tries. The master orchestrator supplies one try
    per outer attempt so the whole payload never turns into a 3×3 request fanout.
    """
    attempts = max(1, min(max_attempts, MAX_SELF_HEALING_ATTEMPTS))
    repair_feedback = validation_feedback
    last_error: Exception | None = None
    for attempt in range(attempts):
        try:
            return _generate_friction_graph_once(
                brief,
                icps,
                competitor_foresight,
                physics,
                validation_feedback=repair_feedback,
            )
        except (ValidationError, ValueError) as error:
            last_error = error
            repair_feedback = validation_repair_message(error)
            print(f"stage-3-friction self-healing retry {attempt + 1}/{attempts}: {repair_feedback}")
    if last_error is not None:
        raise last_error
    raise RuntimeError("Stage 3 exhausted without a graph or a validation error.")


def validate_stage_friction_graph(graph: dict, icps: list[dict]) -> None:
    """Stage-local graph validation: graph physics and red-persona sentiment stay aligned."""
    nodes = graph.get("nodes") if isinstance(graph.get("nodes"), list) else []
    edges = graph.get("edges") if isinstance(graph.get("edges"), list) else []
    by_id = {node.get("id"): node for node in nodes if isinstance(node, dict)}
    if len(by_id) != len(nodes):
        raise ValueError("Stage 3 graph nodes need unique IDs.")
    for node in nodes:
        GraphNode.model_validate(node)
    roots = [node for node in nodes if node["level"] == 1]
    if {node["node_title"] for node in roots} != {"Commercial Viability", "Customer Desirability", "Operational Feasibility"}:
        raise ValueError("Stage 3 requires the three fixed Level-1 pillars.")
    children: dict[str, list[str]] = {}
    for edge in edges:
        GraphEdge.model_validate(edge)
        if edge["source"] not in by_id or edge["target"] not in by_id:
            raise ValueError("Stage 3 edge references an unknown node.")
        if by_id[edge["target"]]["level"] != by_id[edge["source"]]["level"] + 1:
            raise ValueError("Stage 3 edges must connect adjacent levels.")
        children.setdefault(edge["source"], []).append(edge["target"])
    if any(len(targets) > 3 for targets in children.values()):
        raise ValueError("Stage 3 permits at most three branches per node.")
    red = [node for node in nodes if node["level"] == 4]
    if any(node["node_status"] != "RED" or node["node_type"] != "drop_off" for node in red):
        raise ValueError("Stage 3 Level-4 nodes must be RED drop-offs.")
    assigned = [name for node in red for name in node["persona_profiles"]]
    persona_sentiments = {icp["name"]: icp["sentiment"] for icp in icps}
    eligible = {name for name, sentiment in persona_sentiments.items() if sentiment in {"CYNICAL", "SKEPTICAL", "NEGATIVE"}}
    if len(assigned) != len(set(assigned)) or not set(assigned).issubset(eligible):
        raise ValueError("RED implementation frictions may only use unique CYNICAL, SKEPTICAL, or NEGATIVE ICPs.")


def domain_playbook_fallback(physics: DomainPhysics) -> dict:
    """Dense numerical recovery plan that remains readable when the model misses schema."""
    specs = numeric_benchmark_specs(physics)
    primary = specs[:6]
    context = DOMAIN_OPERATIONAL_CONTEXT[physics.domain]
    constraint = physics.primary_constraint.rstrip(".")

    zero_moves = [
        {
            "sequence": 1,
            "methodology": "ZERO_TO_ONE",
            "action": f"Use 20 buyer conversations to isolate the moment where {primary[0]['metric'].lower()} changes the purchase decision; open a paid pilot only after the cohort demonstrates {primary[0]['target']}.",
            "operating_detail": f"The founder records the current workaround, its cost, and the observed result inside one {context} scorecard.",
            "success_signal": "At least 3 buyers turn the pain into a paid or contracted commitment without a bespoke feature promise.",
            "failure_trigger": "The first 20 conversations produce compliments but fewer than 3 budgeted commitments.",
        },
        {
            "sequence": 2,
            "methodology": "ZERO_TO_ONE",
            "action": f"Give the buyer a weekly view of {primary[1]['metric'].lower()} and require {primary[1]['target']} before selling a second workflow.",
            "operating_detail": f"Trace the result back to the operating rule: {constraint}.",
            "success_signal": "A renewal or expansion request arrives without a discount, custom integration, or founder-side rescue.",
            "failure_trigger": "The outcome disappears whenever the founding team manually intervenes.",
        },
        {
            "sequence": 3,
            "methodology": "ZERO_TO_ONE",
            "action": f"Make {primary[2]['metric'].lower()} the proof point for one narrow cohort and hold it at {primary[2]['target']} through two comparable operating cycles.",
            "operating_detail": "Reject adjacent buyers until the same job, delivery path, and economic argument repeat without a new product exception.",
            "success_signal": "Buyers can name the replaced alternative and quantify the gained result in their own language.",
            "failure_trigger": "Every qualified prospect needs a different implementation route or price justification.",
        },
        {
            "sequence": 4,
            "methodology": "ZERO_TO_ONE",
            "action": f"Capture the exception data behind {primary[3]['metric'].lower()} until the cohort can sustain {primary[3]['target']} without hiding edge cases.",
            "operating_detail": "Store the decision, owner, recovery time, and customer consequence in the product instead of a founder-only spreadsheet.",
            "success_signal": "The second cohort reaches the result with fewer interventions than the first.",
            "failure_trigger": "An incumbent could reproduce the visible feature while the team still lacks the operating evidence.",
        },
    ]
    shoe_moves = [
        {
            "sequence": 5,
            "methodology": "SHOE_DOG",
            "action": f"Run 30 live {context} cycles and keep {primary[4]['metric'].lower()} inside {primary[4]['target']} before adding delivery headcount.",
            "operating_detail": "A named operator logs each exception at the moment it occurs and closes the customer loop within one business day.",
            "success_signal": "The leading failure type declines in the second 15-cycle sample without weakening quality.",
            "failure_trigger": "The result holds only because a founder manually rescues every difficult case.",
        },
        {
            "sequence": 6,
            "methodology": "SHOE_DOG",
            "action": f"Reconcile labour, recovery, fulfilment, support, and incentives each Friday until {primary[5]['metric'].lower()} reaches {primary[5]['target']}.",
            "operating_detail": "Put every direct cost and promised value event in one operating ledger so the buyer outcome and cash outcome can be compared.",
            "success_signal": "The contribution result remains intact after a second cohort enters the same operating loop.",
            "failure_trigger": "Growth adds hidden service cost faster than the paid value captured.",
        },
        {
            "sequence": 7,
            "methodology": "SHOE_DOG",
            "action": f"Pause the affected workflow when critical exception recurrence breaches {specs[7]['target']} and give one owner 24 hours to document the root cause.",
            "operating_detail": "Keep a customer-impact log, an explicit reversal option, and a follow-up sample of 50 completed cycles.",
            "success_signal": "The same exception does not recur in the next 50 completed operating cycles.",
            "failure_trigger": "The team patches visible symptoms while the original hand-off stays broken.",
        },
        {
            "sequence": 8,
            "methodology": "SHOE_DOG",
            "action": f"Limit expansion to 20 qualified conversations until the beachhead proves {specs[6]['target']} in a paid setting.",
            "operating_detail": "Every Friday, the founder reviews cash use, delivery quality, and the buyer's renewal evidence before approving the next cohort.",
            "success_signal": "A second cohort starts without eroding the first cohort's measured outcome.",
            "failure_trigger": "Headcount or paid acquisition rises before repeatable delivery is proven.",
        },
    ]
    why_templates = (
        "It tests whether the buyer-facing result survives the first live operating cycle.",
        "It shows whether value persists after the initial implementation effort fades.",
        "It exposes the capacity constraint that can erase the promised buyer outcome.",
        "It catches reliability damage before it becomes a margin or reputation leak.",
        "It quantifies the hidden operating cost that a polished demo conceals.",
        "It distinguishes a repeatable buyer habit from a short-lived subsidised spike.",
        "It turns polite demand into a commercial commitment the founder can price.",
        "It prevents a known exception from consuming the next growth budget.",
    )
    metrics = [
        {
            "metric": spec["metric"],
            "test_boundary": f"In the next live cohort: {spec['target']}.",
            "cadence": spec["cadence"],
            "owner": spec["owner"],
            "why_it_matters": why_templates[index],
        }
        for index, spec in enumerate(specs)
    ]
    core_kpis = (
        f"Review {primary[0]['metric'].lower()} across 20 qualified buyer conversations before funding another acquisition experiment.",
        f"Give {primary[1]['metric'].lower()} a weekly buyer scorecard; the commercial lead must explain any 2-week deterioration.",
        f"Inspect {primary[2]['metric'].lower()} across 2 comparable cohorts before calling the delivery path repeatable.",
        f"Escalate {primary[3]['metric'].lower()} within 24 hours whenever an exception changes the customer promise.",
        f"Finance reviews {primary[4]['metric'].lower()} after every 30 live cycles before approving added capacity.",
        f"Hold a 14-day distribution pause whenever {primary[5]['metric'].lower()} weakens in two consecutive reviews.",
    )
    hard_data_metrics = (
        f"Record {primary[0]['metric'].lower()} after every dispatch or delivery event; audit a 30-case sample each week.",
        f"Publish a 7-day cohort view of {primary[1]['metric'].lower()} with a named commercial owner.",
        f"Compare {primary[2]['metric'].lower()} across 2 matched buyer cohorts, not aggregate sign-ups.",
        f"Require a 24-hour incident note for any deterioration in {primary[3]['metric'].lower()}.",
        f"Reconcile finance and operations against {primary[4]['metric'].lower()} every Friday for 4 consecutive weeks.",
        f"Do not add a channel until {primary[5]['metric'].lower()} holds through a 14-day observation window.",
    )
    first_30_days = (
        f"Days 1-3: baseline the current {context} with 5 live buyer or operator observations.",
        f"Days 4-7: interview 20 qualified prospects and log the exact workaround they would replace.",
        f"Days 8-11: run one paid workflow with a single accountable delivery owner.",
        f"Days 12-15: review the first 15 exceptions and remove the largest repeat source.",
        f"Days 16-20: compare two buyer cohorts against the same operating scorecard.",
        f"Days 21-24: reconcile cash, service recovery, and support time in one ledger.",
        f"Days 25-27: ask 3 paying users to describe the switched-from alternative without prompting.",
        f"Days 28-30: decide whether the measured {primary[0]['metric'].lower()} justifies a second cohort.",
    )
    tactical = (
        f"Founder: own the first 20 conversations and tag each budget objection by workflow stage.",
        f"Operations: assign one person to close a 24-hour exception loop for every live customer impact.",
        f"Commercial: publish a 7-day buyer scorecard instead of promising a broad product roadmap.",
        f"Finance: reconcile the first 30 live cycles before releasing another acquisition tranche.",
        f"Product: preserve the decision trail from 15 early exceptions before automating edge cases.",
        f"Leadership: approve a second cohort only after 2 comparable operating cycles show the same buyer outcome.",
    )
    return {
        "investment_thesis": f"This is investable only if {physics.unit_economic_law.lower()} The first beachhead must turn 20 qualified conversations into paid evidence, then reproduce the result for 2 comparable cohorts.",
        "zero_to_one_moves": zero_moves,
        "shoe_dog_execution": shoe_moves,
        "metrics": metrics[:8],
        "first_30_days": list(first_30_days),
        "failure_conditions": [move["failure_trigger"] for move in [*zero_moves[:2], *shoe_moves[:3]]],
        "capital_discipline": "Release the next capital tranche only after 2 controlled operating cycles, a 14-day cohort review, and a Friday ledger show that service recovery is not quietly consuming gross margin.",
        "core_kpis": core_kpis,
        "hard_data_metrics": list(hard_data_metrics),
        "tactical_execution": list(tactical),
        "mvp_definition": f"The smallest paid {context} workflow that produces a buyer-visible result across 30 live cases without founder-only intervention.",
        "north_star_metric": f"{primary[0]['metric']} — {primary[0]['target']}",
        "cheat_sheet_notes": [physics.primary_constraint, *physics.friction_lenses[:5]],
    }


def generate_founder_playbook(
    brief: StructuredBusinessInput,
    icps: list[dict],
    competitor_foresight: dict,
    graph: dict,
    physics: DomainPhysics,
    raw_brief_fragments: list[str],
    *,
    validation_feedback: str = "",
) -> dict:
    """STAGE 4 — dense domain metrics; reject raw brief copies rather than repair them."""
    red_titles = [node["node_title"] for node in graph["nodes"] if node["level"] == 4]
    repair_turn = repair_prompt_suffix(validation_feedback)
    prompt = f"""SYSTEM: You are Prudex's founder-playbook stage. Return JSON only. Apply Zero to One for monopoly beachhead choices, Shoe Dog for gritty delivery control, and Lenny's Newsletter plus Reforge for measurable growth systems. Every line must name a domain-specific metric, owner, and stop condition; ban 'growth strategy', 'synergy', 'leverage AI', 'establish a domain-specific release threshold', 'is a governing metric', and generic filler. Do not copy any phrase longer than 30 characters from the business brief; synthesize professional metrics instead.

NATURAL-SYNTHESIS RULE (NON-NEGOTIABLE): You are an elite VC. Your output MUST flow naturally. DO NOT awkwardly copy-paste phrases or full sentences into the middle of other sentences. SYNTHESIZE your thoughts. If you use a metric like 'TCO < 18 months', do not just repeat that exact phrase five times; discuss the operational reality behind it, such as maintenance savings, battery longevity, support load, cash conversion, or implementation effort. When a benchmark recurs, explain its distinct operational consequence instead of restating its full numeric wording.

BUSINESS BRIEF:
{serialise_business_brief(brief)}

DOMAIN PHYSICS (immutable):
{physics.model_dump_json()}

SELECTED ICP EVIDENCE:
{json.dumps([{key: item[key] for key in ('designation', 'verdict')} for item in panel_digest(icps)], ensure_ascii=False)}

COMPETITIVE WEDGE: {competitor_foresight['standout_wedge']}
{real_case_block(competitor_foresight)}
Base failure_conditions on the shut-down cases above where they apply, citing [id].
RED FRICTIONS: {', '.join(red_titles)}

Return exactly this JSON shape (these keys only; strings are plain text, not objects):
{{"investment_thesis":"2-3 sentences","zero_to_one_moves":[{{"sequence":1,"methodology":"ZERO_TO_ONE","action":"...","operating_detail":"...","success_signal":"...","failure_trigger":"..."}}],"shoe_dog_execution":[{{"sequence":5,"methodology":"SHOE_DOG","action":"...","operating_detail":"...","success_signal":"...","failure_trigger":"..."}}],"metrics":[{{"metric":"name","test_boundary":"threshold with a number","cadence":"weekly","owner":"role","why_it_matters":"one sentence"}}],"first_30_days":["Days 1-3: ..."],"failure_conditions":["..."],"capital_discipline":"one sentence","core_kpis":["..."],"hard_data_metrics":["..."],"tactical_execution":["Owner: ..."],"mvp_definition":"one sentence","north_star_metric":"metric — threshold","cheat_sheet_notes":["..."]}}
Counts: zero_to_one_moves 4-6 (sequence 1-6); shoe_dog_execution 4-6 (sequence 5-12); metrics 8-12; first_30_days 6-10; failure_conditions 4-8; core_kpis exactly 6; hard_data_metrics exactly 6; tactical_execution exactly 6; cheat_sheet_notes up to 6. Every `metrics[].test_boundary`, `core_kpis`, and `hard_data_metrics` entry MUST contain an explicit numeral, unit, percentage, currency amount, sample size, or time horizon. Use estimated founder test thresholds grounded in the classified domain: e.g. TCO payback < 14 months, battery degradation < 15% over 3 years, CAC payback < 6 months. Choose metrics strictly from the domain physics: SaaS requires churn and CAC payback; marketplace requires liquidity and supply; hardware requires BOM, yield, and supply chain; quick commerce requires picker throughput, rider utilisation, shrinkage, and contribution per order; consumer social requires retention and DAU/MAU. Reuse a real metric only where it genuinely connects two decisions; never use a generic sentence shell or placeholder language. Label all numbers as founder test thresholds, not market facts.{repair_turn}"""
    result = stage_model_json("stage-4-playbook", prompt, num_predict=3200, temperature=0.3)
    fallback = domain_playbook_fallback(physics)
    if not isinstance(result, dict):
        return fallback
    # llama often drops one field (e.g. failure_trigger) from a move; fill it from
    # the domain template's move at the same position rather than lose the move.
    for key, methodology in (("zero_to_one_moves", "ZERO_TO_ONE"), ("shoe_dog_execution", "SHOE_DOG")):
        moves = result.get(key)
        template = fallback.get(key) or []
        if not isinstance(moves, list) or not template:
            continue
        for index, move in enumerate(moves):
            if not isinstance(move, dict):
                continue
            spare = template[index % len(template)]
            move.setdefault("methodology", methodology)
            move.setdefault("sequence", spare.get("sequence"))
            for field_name in ("action", "operating_detail", "success_signal", "failure_trigger"):
                if not clean_text(move.get(field_name), 600):
                    move[field_name] = spare.get(field_name, "")
    context = {"raw_brief_fragments": raw_brief_fragments}
    try:
        return FounderPlaybook.model_validate(result, context=context).model_dump()
    except ValidationError as error:
        first_error = clean_text(str(error), 300)
    # Salvage: keep each model-written field that validates on top of the domain template.
    merged = dict(fallback)
    kept: list[str] = []
    for key in FounderPlaybook.model_fields:
        if key not in result:
            continue
        candidate = {**merged, key: result[key]}
        try:
            FounderPlaybook.model_validate(candidate, context=context)
        except ValidationError:
            continue
        merged = candidate
        kept.append(key)
    print(f"stage-4-playbook partial recovery: kept model fields {kept or 'none'}; first error: {first_error}")
    try:
        return FounderPlaybook.model_validate(merged, context=context).model_dump()
    except ValidationError:
        return fallback


def compile_war_room_payload(
    brief: StructuredBusinessInput,
    raw_brief: StructuredBusinessInput | None = None,
    *,
    domain_choice: str | None = None,
    intent: dict | None = None,
) -> WarRoomPayload:
    """Execute the pipeline with bounded validation-aware self-healing retries."""
    original = raw_brief or brief
    physics = classify_domain_physics(
        brief, domain_choice=domain_choice, intent=intent, intent_fields=original.model_dump()
    )
    state = WarRoomPipelineState(brief=brief, raw_brief=original, domain=physics)
    raw_fragments = [str(value) for value in original.model_dump().values()]
    state.icps = generate_icp_personas(state.brief, state.domain)
    state.competitor_foresight = generate_competitor_foresight(state.brief, state.domain)
    repair_feedback = ""
    last_error: Exception | None = None

    for attempt in range(MAX_SELF_HEALING_ATTEMPTS):
        try:
            # The outer loop owns the complete payload budget. Restrict Stage 3
            # to one attempt here so a failed board costs at most three model
            # completions, not a nested 3×3 fanout.
            state.friction_graph = generate_friction_graph(
                state.brief,
                state.icps,
                state.competitor_foresight,
                state.domain,
                validation_feedback=repair_feedback,
                max_attempts=1,
            )
            state.founder_playbook = generate_founder_playbook(
                state.brief,
                state.icps,
                state.competitor_foresight,
                state.friction_graph,
                state.domain,
                raw_fragments,
                validation_feedback=repair_feedback,
            )
            # These used to be model-written "Reddit" notes with no Reddit data
            # behind them. They are now factual precedents from real companies.
            insights = real_case_precedents(state.competitor_foresight)
            payload = {
                "domain_physics": state.domain.model_dump(),
                "nodes": state.friction_graph["nodes"],
                "edges": state.friction_graph["edges"],
                "board_summary": state.founder_playbook,
                "market_sentiment": {
                    "personas": state.icps,
                    "consumer_responses": [{"persona": item["name"], "response": item["verdict"], "source": item["source"]} for item in state.icps],
                    "reddit_insights": insights,
                },
                "competitor_foresight": state.competitor_foresight,
                "warnings": [notice for notice in (india_warning(original),) if notice],
            }
            return WarRoomPayload.model_validate(payload, context={"raw_brief_fragments": raw_fragments})
        except (ValidationError, ValueError) as error:
            last_error = error
            repair_feedback = validation_repair_message(error)
            print(f"war-room self-healing retry {attempt + 1}/{MAX_SELF_HEALING_ATTEMPTS}: {repair_feedback}")

    if last_error is not None:
        raise last_error
    raise RuntimeError("War-room compilation exhausted without a payload or a validation error.")


def generate_v2_graph(brief: StructuredBusinessInput) -> dict:
    """Legacy entry point retained for callers; it now delegates to the four-stage pipeline."""
    return compile_war_room_payload(brief).model_dump()


@app.get("/")
def read_root():
    return {"status": "Prudex API is active"}


def domain_gate(raw_brief: StructuredBusinessInput, choice: str | None) -> tuple[dict | None, dict | None]:
    """Confidence check before any llama call, on the raw text (sanitize_input rewrites "app").

    Returns (intent, question). A question means: do not build a board, ask the user.
    """
    if choice:
        return None, None
    fields = raw_brief.model_dump()
    try:
        intent = domain_intent.score(fields)
    except Exception as error:  # embedding model unavailable: keyword + llama fallback
        print(f"domain_intent unavailable, using keyword picker: {error}")
        return None, None
    if intent["level"] == "low" or brief_quality(raw_brief)["specificity"] < 45:
        if not intent["reason"]:
            intent = {**intent, "reason": "too_thin"}
        return intent, domain_intent.clarifying_question(fields, intent)
    return intent, None


@app.post("/api/generate-graph", response_model=WarRoomPayload)
def generate_graph(req: GraphRequest) -> WarRoomPayload:
    if not req.prompt.strip():
        raise HTTPException(status_code=400, detail="Prompt cannot be empty")
    raw_brief = parse_structured_brief(req.prompt)
    unclear = unclear_idea(raw_brief)
    if unclear is not None:
        # Gibberish or a very vague brief: ask for detail instead of building a board.
        raise HTTPException(status_code=422, detail=unclear["message"])
    choice = (req.domain_choice or "").strip().upper() or None
    if choice and choice not in DOMAIN_RULES:
        raise HTTPException(status_code=422, detail=f"Unknown domain choice: {req.domain_choice}")
    intent, question = domain_gate(raw_brief, choice)
    if question is not None:
        return JSONResponse(question)
    brief = sanitize_input(raw_brief)
    try:
        return compile_war_room_payload(brief, raw_brief, domain_choice=choice, intent=intent)
    except ClarificationNeeded as question:
        return JSONResponse(question.payload)
    except HTTPException:
        raise
    except Exception as error:
        raise HTTPException(status_code=500, detail=f"Unable to create the knowledge map: {error}") from error


@app.post("/api/live-intel", response_model=LiveIntelResponse)
def live_intel(req: LiveIntelRequest) -> LiveIntelResponse:
    """Return short, RAG-grounded telemetry for the currently selected node."""
    try:
        return generate_live_intel(req)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    except Exception as error:
        raise HTTPException(status_code=500, detail=f"Unable to synthesize live threat intel: {error}") from error


@app.post("/api/market-oracle")
def market_oracle(req: MarketOracleRequest):
    """Board-wide, balanced chat endpoint; intentionally not persona-scoped."""
    try:
        return {"reply": generate_market_oracle(req)}
    except HTTPException:
        raise
    except Exception as error:
        raise HTTPException(status_code=500, detail=f"Unable to synthesize the market view: {error}") from error


def persona_profile_block(context: object) -> str:
    """Extra character facts for 50-panel personas; empty for older boards."""
    if not isinstance(context, dict):
        return ""
    fields = (
        ("Personality", "personality_type"), ("Temperament", "personality_trait"), ("Segment", "segment"),
        ("Situation", "situation"), ("What you use today", "current_workaround"), ("What that costs you", "current_spend"),
        ("Your main issue with this product", "top_issue"), ("What would win you over", "would_win_me"),
        ("Your deal-breaker", "deal_breaker"), ("City", "city"),
    )
    lines = [f"{label}: {clean_text(context.get(key), 300)}" for label, key in fields if clean_text(context.get(key), 300)]
    if not lines:
        return ""
    return "Your character (stay consistent with it; let the personality shape tone and priorities):\n" + "\n".join(lines) + "\nYou are a simulated customer. Never claim real purchase history or statistics beyond these facts.\n"


@app.post("/api/chat-node")
def chat_node(req: NodeChatRequest):
    node = req.node
    if not clean_text(node.get("persona_name"), 100) or not clean_text(node.get("first_person_sentiment"), 700):
        raise HTTPException(
            status_code=400,
            detail="Persona chat is available only after selecting a persona avatar on the board.",
        )
    history = "\n".join(
        f"{clean_text(message.get('role'), 12).title()}: {clean_text(message.get('text'), 500)}"
        for message in req.history[-8:] if isinstance(message, dict)
    )
    system_prompt = f"""You are the specific selected buyer persona in a one-to-one Prudex conversation.
The founder deliberately clicked this persona avatar. Reply in first person as this individual, using their tone and stated concern. Never ask the user to select a node or repeat a generic instruction.
Answer in 2-4 concise sentences. Explain what would change your mind about this idea, what still concerns you, and a useful next step if appropriate.
Before writing, infer the specific industry from the business idea and use its actual operating vocabulary. Never answer with generic SaaS language or reuse the phrases "Runway Trade-off", "AI Wrapper", "Free Board Loyalty", or "Drop-off". Name a concrete product mechanism, buyer constraint, or channel condition from this particular idea so the reply is useful enough to add to the flowchart.

Original business idea: {clean_text(req.idea, 600)}
Active map point: {clean_text(node.get('label'), 80)}
Selected persona: {clean_text(node.get('persona_name'), 100)} ({clean_text(node.get('persona_type'), 140)})
Persona's original voice: {clean_text(node.get('first_person_sentiment'), 700)}
{persona_profile_block(node.get('persona_context'))}Type: {clean_text(node.get('type'), 32)}
Hierarchy level: {clean_text(node.get('level'), 4)}
Data stamp: {clean_text(node.get('metric'), 120)}
Brief: {clean_text(node.get('summary'), 500)}
Detailed analysis: {clean_text(node.get('detailed_analysis'), 1400)}

Conversation so far:
{history or "The user has just opened this point."}

User's follow-up: {clean_text(req.user_message, 800)}
"""
    try:
        response = requests.post(
            "http://localhost:11434/api/generate",
            json={"model": "llama3.1", "prompt": system_prompt, "stream": False},
            timeout=60,
        )
        if response.status_code != 200:
            raise HTTPException(status_code=500, detail="Ollama returned an error")
        return {"reply": clean_text(response.json().get("response"), 1800) or "I could not generate a response for this point."}
    except HTTPException:
        raise
    except Exception as error:
        raise HTTPException(status_code=500, detail=f"Unable to continue this node conversation: {error}")
