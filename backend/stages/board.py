import json
from pydantic import BaseModel, ValidationError, model_validator

from core import llm_stage
from core.brief import serialise_business_brief
from core.config import DOMAIN_RULES, MAX_SELF_HEALING_ATTEMPTS, TACTIC_EVIDENCE_GATES
from core.schemas import DomainPhysics, GraphEdge, GraphNode, StructuredBusinessInput
from core.validators import SEMANTIC_TEMPLATE_EVASION_ERROR, clean_text, contains_banned_semantic_template, normalise_solution_text, repair_prompt_suffix, repeated_terminal_suffix_detected, semantic_atoms, semantic_template_evasion_detected, serialise_suggested_solution, solution_steps, solutions_share_boilerplate, validation_repair_message
from stages.evidence import real_case_block, strip_unknown_case_ids
from stages.personas import panel_digest, spread_by_segment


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
            # The model often returns the three sentences as one string.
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
    enrichment = llm_stage.stage_model_json("stage-3-friction", prompt, num_predict=1800, temperature=0.36) or {}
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
