"""Pydantic request, response and board models, including the cross-node checks on the final payload."""
import re
from typing import Literal

from pydantic import BaseModel, Field, ValidationInfo, model_validator

from engines.case_engine import source_type_for
from engines.confidence import ConfidenceInputs, ConfidencePart, score as confidence_score
from core.validators import SEMANTIC_TEMPLATE_EVASION_ERROR, contains_banned_semantic_template, contains_explicit_numeric_benchmark, contains_raw_brief_substring, normalise_solution_text, normalise_title_text, repeated_terminal_suffix_detected, semantic_atoms, semantic_template_evasion_detected, serialise_suggested_solution, solution_steps, solutions_share_boilerplate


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
    # How many panel voices raised this friction (0 = not tied to the panel), and their words.
    consensus_weight: int = Field(default=0, ge=0)
    consensus_label: str = ""
    evidence: list[str] = Field(default_factory=list, max_length=3)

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


class GraphEdge(BaseModel):
    source: str
    target: str
    relationship: str


class FounderPlaybook(BaseModel):
    """Founder operating plan, written by the model for this board only (no template fallback)."""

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
    # One step per top-weighted friction on the board; target_node_id links the advice to that node.
    steps: list["PlaybookStep"] = Field(min_length=3, max_length=5)

    @model_validator(mode="after")
    def enforce_grounded_numeric_unbranded(self, info: ValidationInfo) -> "FounderPlaybook":
        problems = [problem for key in type(self).model_fields for problem in playbook_field_problems(key, getattr(self, key), info.context or {})]
        if problems:
            raise ValueError(" ".join(problems))
        return self


BRAND_PATTERN = re.compile(r"\bprudex\b", re.IGNORECASE)
PLACEHOLDER_NUMBER_PATTERN = re.compile(r"\b[XNY]\s*(?:%|percent|days?|weeks?|months?|hours?)\b|\[[a-z _]+\]|\bTBD\b|\bX+\b", re.IGNORECASE)


def _texts(value: object) -> list[str]:
    if isinstance(value, BaseModel):
        return _texts(value.model_dump())
    if isinstance(value, dict):
        return [text for item in value.values() for text in _texts(item)]
    if isinstance(value, (list, tuple)):
        return [text for item in value for text in _texts(item)]
    return [value] if isinstance(value, str) else []


def playbook_field_problems(key: str, value: object, context: dict) -> list[str]:
    """Content rules for one playbook field. Used by the model validator and by the stage to keep
    good fields from one attempt while re-asking only for the bad ones."""
    problems: list[str] = []
    texts = _texts(value)
    if any(BRAND_PATTERN.search(text) for text in texts):
        problems.append(f"{key}: never mention the tool's own name; advise the founder directly.")
    if any(PLACEHOLDER_NUMBER_PATTERN.search(text) for text in texts):
        problems.append(f"{key}: replace placeholder numbers (X%, N days, [metric]) with concrete founder test thresholds.")
    raw_fragments = context.get("raw_brief_fragments") or []
    if key in {"tactical_execution", "core_kpis"} and any(contains_raw_brief_substring(text, raw_fragments) for text in value):
        problems.append(f"{key}: raw input copy-pasting detected; synthesize instead of quoting the brief.")
    groups = {
        "core_kpis": value, "hard_data_metrics": value, "tactical_execution": value, "first_30_days": value, "failure_conditions": value,
        "zero_to_one_moves": [move.action for move in value] if key == "zero_to_one_moves" else None,
        "shoe_dog_execution": [move.action for move in value] if key == "shoe_dog_execution" else None,
        "metrics": [metric.test_boundary for metric in value] if key == "metrics" else None,
    }
    if key in groups and groups[key] is not None and semantic_template_evasion_detected(groups[key]):
        problems.append(f"{key}: {SEMANTIC_TEMPLATE_EVASION_ERROR}")
    numeric = (
        list(value) if key in {"core_kpis", "hard_data_metrics"}
        else [metric.test_boundary for metric in value] if key == "metrics"
        else [text for step in value for text in (step.validation_metric, step.timeframe)] if key == "steps"
        else []
    )
    if any(not contains_explicit_numeric_benchmark(text) for text in numeric):
        problems.append(f"{key}: every threshold and timeframe needs an explicit number, unit, percentage, amount or time horizon.")
    if key == "metrics":
        names = [normalise_title_text(metric.metric) for metric in value]
        if len(set(names)) != len(names):
            problems.append("metrics: each metric must be measured once; merge or replace repeated metric names.")
    if key == "steps":
        targets = [step.target_node_id for step in value]
        valid = set(context.get("valid_node_ids") or [])
        if valid and not set(targets) <= valid:
            problems.append(f"steps: target_node_id must be one of {sorted(valid)}.")
        if len(set(targets)) != len(targets):
            problems.append("steps: give each step a different target_node_id.")
    return problems


class PlaybookStep(BaseModel):
    """One concrete move against one friction on the board."""

    target_node_id: str
    concrete_action: str = Field(min_length=20)
    validation_metric: str = Field(min_length=8)
    timeframe: str = Field(min_length=2)


class PlaybookUnavailable(Exception):
    """The model could not produce a valid playbook after every retry; the API answers 502."""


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


class MarketPrecedent(BaseModel):
    """A market note copied from one real company in the corpus, never written by the model."""

    case_id: str
    title: str
    insight: str
    source: str
    source_type: Literal["YC", "Wikidata"]
    source_url: str = ""


class MarketSentiment(BaseModel):
    """The ten most relevant ICPs selected from the 100-profile retrieval pool."""

    personas: list[IndianPersona] = Field(min_length=10, max_length=60)
    consumer_responses: list[SentimentResponse] = Field(min_length=10, max_length=60)
    # Empty when the corpus has no close lookalike: no filler notes are invented.
    market_precedents: list[MarketPrecedent] = Field(default_factory=list, max_length=6)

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
    # Prudex's own estimate; empty for options suggested by the model.
    strength: int | None = None
    # Plain answers for this buyer. Empty on boards saved before they existed.
    why_buyers_pick_it: str = ""
    where_it_falls_short: str = ""
    founder_move: str = ""
    what_it_does: str = ""
    matched_to_brief: bool = False
    # Online check (engines/competitor_check.py), set by code. "not_checked" on boards saved before it existed.
    web_status: Literal["found", "not_found", "not_checked"] = "not_checked"
    web_url: str = ""
    web_checked_on: str = ""
    web_note: str = ""
    # A price copied exactly from the company's own page at web_url.
    web_price: str = ""

    @model_validator(mode="after")
    def web_claims_need_a_link(self) -> "CompetitorProfile":
        if (self.web_status == "found") != bool(self.web_url) or (self.web_price and not self.web_url):
            raise ValueError("A company found online needs its link, and a price needs the page it came from.")
        return self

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
            raise ValueError("Competitor pressure must be one or two sentences.")
        if self.current_signal:
            signal_sentences = semantic_atoms(self.current_signal)
            signal_words = self.current_signal.split()
            if len(signal_sentences) != 1 or not 6 <= len(signal_words) <= 42:
                raise ValueError(
                    "Competitor current_signal must be one concise, natural founder field-verification sentence."
                )
        return self


class IndiaMarketGrounding(BaseModel):
    id: str
    source_family: Literal["YC", "INC42", "LOCAL_WORKFLOW", "FOUNDER_RESEARCH", "WEB_PAGE"]
    source_reference: str
    source_url: str = ""
    claim_or_research_angle: str
    evidence_status: Literal["SOURCE_LINKED", "HYPOTHESIS"]


class ForesightTimeline(BaseModel):
    months_down_the_line: str
    years_down_the_line: str
    decades_down_the_line: str


class RealCase(BaseModel):
    """One real company from the corpus that resembles the idea (engines/case_engine.CaseMatch)."""

    id: str
    name: str
    one_liner: str = ""
    description: str = ""
    status: Literal["Active", "Acquired", "Inactive", "Public"]
    outcome: str
    batch: str = ""
    launched_year: int | None = None
    industry: str = ""
    subindustry: str = ""
    regions: list[str] = Field(default_factory=list)
    team_size: int | None = None
    website: str = ""
    source_url: str = ""
    similarity: float = Field(ge=-1.0, le=1.0)
    source: str
    source_kind: Literal["startup", "established"] = "startup"
    source_type: Literal["YC", "Wikidata"]

    @model_validator(mode="before")
    @classmethod
    def derive_source_type(cls, value):
        # The source is read from the corpus id, never taken from model output.
        if isinstance(value, dict) and value.get("id"):
            value = {**value, "source_type": source_type_for(str(value["id"]))}
        return value


class CompetitorForesight(BaseModel):
    """The standalone, deliberately blunt competitive outlook for the board."""

    # One is enough: a short honest list beats a padded one. competitor_note says when it is short.
    named_competitors: list[CompetitorProfile] = Field(min_length=1, max_length=12)
    competitor_note: str = ""
    market_grounding: list[IndiaMarketGrounding] = Field(min_length=3, max_length=8)
    incumbent_strength: int = Field(ge=0, le=100)
    category_density: int = Field(ge=0, le=100)
    saturation_index: int = Field(ge=0, le=100)
    saturation_formula: str
    standout_wedge: str
    foresight_timeline: ForesightTimeline
    # Closest real companies (YC startups + Wikidata businesses) with factual outcomes and links.
    real_cases: list[RealCase] = Field(default_factory=list)
    # How much real evidence is behind the board (engines/confidence.py). Not the chance of success.
    confidence: int = Field(default=20, ge=0, le=100)
    evidence_level: Literal["low", "medium", "high"] = "low"
    evidence_note: str = "Scores were not computed from brief evidence; treat them as a rough guess."
    evidence_counts: dict = Field(default_factory=dict)
    # The facts the confidence is computed from, and the parts that add up to it.
    confidence_inputs: ConfidenceInputs | None = None
    confidence_parts: list[ConfidencePart] = Field(default_factory=list)
    web_check: dict = Field(default_factory=dict)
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
        if len({entry.name.lower() for entry in self.named_competitors}) != len(self.named_competitors):
            raise ValueError("Each competitor may be listed once.")
        if any(entry.evidence_status == "HYPOTHESIS" and entry.evidence_url for entry in self.named_competitors):
            raise ValueError("An unchecked competitor cannot carry a source link.")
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

    @model_validator(mode="after")
    def confidence_comes_from_the_facts(self) -> "CompetitorForesight":
        """The guard: whatever score arrives is replaced by the one computed from the facts."""
        result = confidence_score(self.confidence_inputs or ConfidenceInputs())
        self.confidence = result["confidence"]
        self.evidence_level = result["evidence_level"]
        self.evidence_note = result["evidence_note"]
        self.confidence_parts = [ConfidencePart(**part) for part in result["confidence_parts"]]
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
    # How likely the picked type is: measured by engines/business_type.py, never by a language model.
    type_probability: float | None = None
    type_source: Literal["model", "founder", "unknown"] = "unknown"
    # competitor_pool sector (e.g. AGRI_DAIRY) behind the domain, if any.
    sector: str = ""
    sector_label: str = ""


class ExtractedMechanics(BaseModel):
    """Pass 1: the atomic business mechanics of this pitch. Every board branch hangs off one of them."""

    core_value_prop: str = Field(min_length=8, max_length=220)
    target_buyer: str = Field(min_length=4, max_length=220)
    acquisition_channel: str = Field(min_length=4, max_length=220)
    monetization_mechanism: str = Field(min_length=3, max_length=220)
    primary_operational_bottleneck: str = Field(min_length=8, max_length=220)
    source: Literal["model", "brief"] = "model"

    def as_prompt_dict(self) -> dict[str, str]:
        return self.model_dump(exclude={"source"})


class BoardBranch(BaseModel):
    """Pass 2: one branch (what must be true -> what helps -> what could go wrong) about one issue area.

    Each card has its own note and steps; an empty one is filled from the brief."""

    issue_area: Literal["price", "reaching_buyers", "switching", "trust", "daily_delivery", "rules_and_cash"]
    objection_id: str = ""
    topic_title: str
    topic_note: str = ""
    topic_steps: list[str] | str = Field(default_factory=list)
    advantage_title: str
    advantage_note: str = ""
    advantage_steps: list[str] | str = Field(default_factory=list)
    friction_title: str
    problem_statement: str = Field(min_length=30)
    detailed_analysis: str = Field(min_length=30)
    suggested_solution: list[str] | str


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
