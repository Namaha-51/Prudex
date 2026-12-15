"""Stage 3 (Pass 2): the idea-first, four-level board.

Pillar (fixed category) -> topic -> advantage -> friction. Everything below the pillars
is generated from this pitch's Pass-1 mechanics and the panel's merged objections; the
domain only contributes a blind-spot checklist the model must audit against. Branches
the model gets wrong are rebuilt from the brief's own mechanics and objections, never
from a per-domain title template. Near-duplicate branches and titles are removed with
the embedding de-duplicator before the board is assembled.
"""
from __future__ import annotations

from pydantic import ValidationError

from core import llm_stage
from core.config import (
    BOARD_PILLARS, BRANCHES_PER_PILLAR, DOMAIN_RULES, MAX_SELF_HEALING_ATTEMPTS, MECHANIC_LABELS, NODE_DUPLICATE_JACCARD,
    NODE_DUPLICATE_SIMILARITY, NODE_TITLE_MAX_CHARS, NODE_TITLE_MAX_WORDS, OBJECTION_MERGE_JACCARD, OBJECTION_MERGE_SIMILARITY,
    OBJECTOR_SENTIMENTS, PILLAR_MECHANICS, TACTIC_EVIDENCE_GATES,
)
from core.schemas import BoardBranch, DomainPhysics, ExtractedMechanics, GraphEdge, GraphNode, StructuredBusinessInput
from core.validators import (
    clean_text, compact_title, contains_banned_semantic_template, node_title_problem, normalise_solution_text,
    normalise_title_text, repair_prompt_suffix, repeated_terminal_suffix_detected, semantic_template_evasion_detected,
    serialise_suggested_solution, solution_steps, validation_repair_message,
)
from engines.dedup import duplicate_pairs, similarity
from prompts.board import board_prompt
from stages.evidence import strip_unknown_case_ids
from stages.objections import consensus_label
from stages.personas import spread_by_segment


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


def title_problem(title: str, grounding: str) -> str | None:
    return node_title_problem(title, grounding, max_words=NODE_TITLE_MAX_WORDS, max_chars=NODE_TITLE_MAX_CHARS)


def advantage_from_mechanic(mechanic: str, mechanics: ExtractedMechanics) -> str:
    short = compact_title(getattr(mechanics, mechanic), max_words=4, max_chars=34)
    return compact_title(f"{ADVANTAGE_LEADS[mechanic]} {short[:1].lower() + short[1:]}", max_words=NODE_TITLE_MAX_WORDS, max_chars=NODE_TITLE_MAX_CHARS)


def parse_branches(raw: object, grounding: str, mechanics: ExtractedMechanics) -> tuple[list[BoardBranch], list[str]]:
    """Model branches that pass the schema and the title rules, plus why the rest were dropped.

    Over-long titles are shortened. The topic and friction must name this pitch's mechanics or the branch is
    dropped; a generic advantage title alone is rewritten from the branch's mechanic instead of losing the branch."""
    accepted: list[BoardBranch] = []
    rejected: list[str] = []
    for item in raw if isinstance(raw, list) else []:
        try:
            branch = BoardBranch.model_validate(item)
        except ValidationError as error:
            rejected.append(f"branch schema: {error.errors()[0].get('loc')} {error.errors()[0].get('msg', '')}")
            continue
        topic, advantage, friction = (
            compact_title(clean_text(title, 120).strip(" ."), max_words=NODE_TITLE_MAX_WORDS, max_chars=NODE_TITLE_MAX_CHARS)
            for title in (branch.topic_title, branch.advantage_title, branch.friction_title)
        )
        problems = [problem for title in (topic, friction) if (problem := title_problem(title, grounding))]
        if problems:
            rejected.extend(problems)
            continue
        if title_problem(advantage, grounding):
            advantage = advantage_from_mechanic(branch.mechanic, mechanics)
        branch.topic_title, branch.advantage_title, branch.friction_title = topic, advantage, friction
        accepted.append(branch)
    return accepted, rejected


def drop_duplicate_branches(branches: list[BoardBranch], embedder=None) -> tuple[list[BoardBranch], list[str]]:
    """Keep the first of any two branches that describe the same friction (issue h)."""
    if len(branches) < 2:
        return branches, []
    sim = similarity([f"{b.friction_title}. {b.problem_statement}" for b in branches], embedder)
    bar = sim.threshold(NODE_DUPLICATE_SIMILARITY, NODE_DUPLICATE_JACCARD)
    drop = {j for _, j, _ in duplicate_pairs(sim.matrix, bar)}
    titles = [normalise_title_text(t) for b in branches for t in (b.topic_title, b.advantage_title, b.friction_title)]
    for index, branch in enumerate(branches):  # exact title clash with an earlier branch
        own = {normalise_title_text(t) for t in (branch.topic_title, branch.advantage_title, branch.friction_title)}
        if own & set(titles[: index * 3]):
            drop.add(index)
    kept = [branch for index, branch in enumerate(branches) if index not in drop]
    return kept, [f"duplicate of an earlier branch: {branches[index].friction_title}" for index in sorted(drop)]


# How the positive proof reads for each mechanic when the model's branch is missing.
ADVANTAGE_LEADS = {
    "core_value_prop": "Chosen over the workaround:",
    "target_buyer": "Confirmed need at",
    "acquisition_channel": "Paying buyers via",
    "monetization_mechanism": "Buyers accept",
    "primary_operational_bottleneck": "Holds at volume:",
}


def fallback_branch(pillar: str, mechanic: str, mechanics: ExtractedMechanics, cluster: dict | None, blind_spot: str,
                    physics: DomainPhysics, *, repeated: bool = False) -> BoardBranch:
    """A branch built from this brief's own mechanics and the panel's objection, used only when the model's is missing.

    A mechanic already used by another branch is approached through a domain blind spot instead, so no two
    branches share a topic."""
    value = getattr(mechanics, mechanic)
    short = compact_title(value, max_words=4, max_chars=34)
    size = dict(max_words=NODE_TITLE_MAX_WORDS, max_chars=NODE_TITLE_MAX_CHARS)
    if repeated and blind_spot:
        topic = compact_title(f"{MECHANIC_LABELS[mechanic].capitalize()} at scale: {short}", **size)
        advantage = compact_title(f"Cleared before scale: {compact_title(blind_spot, max_words=4, max_chars=34)}", **size)
    else:
        topic = compact_title(value, **size)
        advantage = advantage_from_mechanic(mechanic, mechanics)
    friction_source = (
        cluster["issue"] if cluster
        else blind_spot if repeated and blind_spot
        else f"{blind_spot} for {short}" if blind_spot
        else mechanics.primary_operational_bottleneck
    )
    friction = compact_title(friction_source, **size)
    voices = f" Raised by {cluster['weight']} of {cluster['panel_size']} panel voices." if cluster else ""
    problem = clean_text(f"{friction_source}.{voices} The pitch depends on its {MECHANIC_LABELS[mechanic]}: {value}.", 600)
    return BoardBranch(
        pillar=pillar, mechanic=mechanic, objection_id=cluster["id"] if cluster else "", blind_spot=blind_spot,
        topic_title=topic, advantage_title=advantage, friction_title=friction,
        problem_statement=problem, detailed_analysis=clean_text(f"{problem} {physics.primary_constraint}", 900), suggested_solution=[],
    )


def match_clusters(branches: list[BoardBranch], clusters: list[dict], embedder=None) -> list[dict | None]:
    """The panel objection behind each branch: the one the model named, else the most similar one."""
    by_id = {cluster["id"]: cluster for cluster in clusters}
    matched: list[dict | None] = [by_id.get(branch.objection_id) for branch in branches]
    open_rows = [index for index, cluster in enumerate(matched) if cluster is None]
    if open_rows and clusters:
        texts = [f"{branches[i].friction_title}. {branches[i].problem_statement}" for i in open_rows] + [c["issue"] for c in clusters]
        sim = similarity(texts, embedder)
        bar = sim.threshold(OBJECTION_MERGE_SIMILARITY, OBJECTION_MERGE_JACCARD)
        for row, index in enumerate(open_rows):
            scores = sim.matrix[row, len(open_rows):]
            best = int(scores.argmax())
            if scores[best] >= bar:
                matched[index] = clusters[best]
    return matched


def assemble_branches(model_branches: list[BoardBranch], mechanics: ExtractedMechanics, clusters: list[dict], physics: DomainPhysics) -> list[tuple[BoardBranch, bool]]:
    """Exactly BRANCHES_PER_PILLAR branches per pillar, model first, gaps rebuilt from the brief. (branch, from_model)"""
    used_objections = {branch.objection_id for branch in model_branches if branch.objection_id}
    spare_clusters = [cluster for cluster in clusters if cluster["id"] not in used_objections]
    blind_spots = list(DOMAIN_RULES[physics.domain].get("blind_spots", []))
    used_mechanics = [branch.mechanic for branch in model_branches]
    final: list[tuple[BoardBranch, bool]] = []
    for pillar in BOARD_PILLARS:
        own = [branch for branch in model_branches if branch.pillar == pillar][:BRANCHES_PER_PILLAR]
        final.extend((branch, True) for branch in own)
        for _ in range(len(own), BRANCHES_PER_PILLAR):
            # Least-used mechanic, the pillar's own preference breaking ties, so gaps do not repeat one topic.
            preference = [*PILLAR_MECHANICS[pillar], *(key for key in MECHANIC_LABELS if key not in PILLAR_MECHANICS[pillar])]
            mechanic = min(preference, key=lambda key: (used_mechanics.count(key), preference.index(key)))
            repeated = mechanic in used_mechanics
            used_mechanics.append(mechanic)
            cluster = spare_clusters.pop(0) if spare_clusters and not (repeated and blind_spots) else None
            blind_spot = blind_spots.pop(0) if blind_spots and cluster is None else ""
            final.append((fallback_branch(pillar, mechanic, mechanics, cluster, blind_spot, physics, repeated=repeated), False))
    return final


def unique_titles(nodes: list[dict], embedder=None) -> None:
    """Last guard against two cards in one row saying the same thing (issue h).

    The later card takes a title from its own problem statement; if that would clash too, it is left alone
    rather than given a made-up name."""
    for level in sorted({node["level"] for node in nodes}):
        row = [node for node in nodes if node["level"] == level]
        sim = similarity([node["node_title"] for node in row], embedder)
        clashes = {j for _, j, _ in duplicate_pairs(sim.matrix, sim.threshold(NODE_DUPLICATE_SIMILARITY, NODE_DUPLICATE_JACCARD))}
        seen: set[str] = set()
        for index, node in enumerate(row):
            key = normalise_title_text(node["node_title"])
            if index in clashes or key in seen:
                replacement = compact_title(node["problem_statement"].split(":", 1)[-1], max_words=NODE_TITLE_MAX_WORDS, max_chars=NODE_TITLE_MAX_CHARS)
                if len(replacement.split()) >= 2 and normalise_title_text(replacement) not in seen | {key}:
                    node["node_title"] = node["label"] = node["node_verdict"] = replacement
                    key = normalise_title_text(replacement)
            seen.add(key)


def _generate_friction_graph_once(
    brief: StructuredBusinessInput,
    icps: list[dict],
    competitor_foresight: dict,
    physics: DomainPhysics,
    mechanics: ExtractedMechanics,
    clusters: list[dict],
    validation_feedback: str = "",
) -> dict:
    """STAGE 3: generate branches from the mechanics, de-duplicate, then lock the four-level structure."""
    eligible_red_icps = spread_by_segment([icp for icp in icps if icp["sentiment"] in OBJECTOR_SENTIMENTS])
    branch_count = len(BOARD_PILLARS) * BRANCHES_PER_PILLAR
    if len(eligible_red_icps) < branch_count:
        raise ValueError(f"The board needs {branch_count} CYNICAL, SKEPTICAL, or NEGATIVE ICPs for RED frictions.")
    prompt = board_prompt(
        brief=brief, physics=physics, mechanics=mechanics, clusters=clusters[:8],
        blind_spots=DOMAIN_RULES[physics.domain].get("blind_spots", []), competitor_foresight=competitor_foresight, icps=icps,
        pillars=BOARD_PILLARS, per_pillar=BRANCHES_PER_PILLAR, title_max_words=NODE_TITLE_MAX_WORDS,
        repair_turn=repair_prompt_suffix(validation_feedback),
    )
    result = llm_stage.stage_model_json("stage-3-board", prompt, num_predict=3200, temperature=0.4, read_timeout=300) or {}
    grounding = " ".join([*mechanics.as_prompt_dict().values(), *brief.model_dump().values(), *(c["issue"] for c in clusters)])
    model_branches, rejected = parse_branches(result.get("branches") if isinstance(result, dict) else None, grounding, mechanics)
    model_branches, duplicates = drop_duplicate_branches(model_branches)
    rejected += duplicates
    branches = assemble_branches(model_branches, mechanics, clusters, physics)
    rebuilt = sum(1 for _, from_model in branches if not from_model)
    if rejected or rebuilt:
        print(f"stage-3-board kept {branch_count - rebuilt}/{branch_count} model branches; rebuilt from the brief: {rebuilt}; dropped: {'; '.join(rejected)[:400]}")
    matched = match_clusters([branch for branch, _ in branches], clusters)

    valid_case_ids = {case.get("id") for case in competitor_foresight.get("real_cases") or []}
    nodes: list[dict] = []
    edges: list[dict] = []
    accepted_tactical_bullets: list[str] = []
    used_personas: set[str] = set()

    def pick_persona(cluster: dict | None) -> dict:
        names = set(cluster["persona_names"]) if cluster else set()
        for icp in eligible_red_icps:  # a voice from this objection's cluster first
            if icp["name"] in names and icp["name"] not in used_personas:
                used_personas.add(icp["name"])
                return icp
        for icp in eligible_red_icps:
            if icp["name"] not in used_personas:
                used_personas.add(icp["name"])
                return icp
        raise ValueError("Not enough distinct objecting personas for the RED frictions.")

    def add_node(node_id: str, title: str, level: int, graph_type: str, node_type: str, status: str, problem: str,
                 sequence: int, *, origin: str, persona: dict | None = None, branch: BoardBranch | None = None,
                 cluster: dict | None = None) -> None:
        fallback_solution = domain_solution_for(physics, sequence, title)
        candidate_solution = safe_domain_solution(branch.suggested_solution if branch is not None and level == 4 else None, fallback_solution)
        candidate_bullets = solution_steps(candidate_solution)
        if repeated_terminal_suffix_detected([*accepted_tactical_bullets, *candidate_bullets]):
            candidate_solution = fallback_solution
            candidate_bullets = solution_steps(candidate_solution)
        accepted_tactical_bullets.extend(candidate_bullets)
        analysis = clean_text(branch.detailed_analysis, 1400) if branch is not None and level == 4 else problem
        analysis, cited = strip_unknown_case_ids(analysis, valid_case_ids)
        weight = cluster["weight"] if cluster and level == 4 else 0
        nodes.append({
            "id": node_id,
            "node_title": title,
            "label": title,
            "node_verdict": title,
            "type": graph_type,
            "node_type": node_type,
            "sentiment_type": "red" if level == 4 else "green",
            "node_status": status,
            "problem_statement": problem,
            "summary": problem,
            "metric": "Founder must observe this condition before allocating growth capital.",
            "detailed_analysis": analysis,
            "persona_name": persona["name"] if persona else "",
            "persona_type": persona["designation"] if persona else "",
            "persona_profiles": [persona["name"]] if persona else [],
            "persona_icon": "",
            "first_person_sentiment": persona["verdict"] if persona else "",
            "suggested_solution": candidate_solution,
            "source_tag": f"Real company cases [{', '.join(cited)}]" if cited else origin,
            "level": level,
            "consensus_weight": weight,
            "consensus_label": consensus_label(weight, cluster["panel_size"]) if weight else "",
            "evidence": list(cluster["evidence"]) if weight else [],
        })

    for pillar_index, pillar in enumerate(BOARD_PILLARS):
        pillar_id = f"pillar_{pillar_index + 1}"
        graph_type = ("projection", "market", "opportunity")[pillar_index]
        add_node(pillar_id, pillar, 1, graph_type, "core", "GREY",
                 f"{pillar} of this pitch: {mechanics.core_value_prop}, sold to {mechanics.target_buyer}.", pillar_index, origin="Board structure")
        for local_index in range(BRANCHES_PER_PILLAR):
            sequence = pillar_index * BRANCHES_PER_PILLAR + local_index
            branch, from_model = branches[sequence]
            cluster = matched[sequence]
            origin = "Model analysis of this pitch's mechanics" if from_model else "Built from the brief and panel objections (model branch unavailable)"
            mechanic_text = getattr(mechanics, branch.mechanic)
            topic_id, advantage_id, friction_id = f"topic_{sequence + 1}", f"advantage_{sequence + 1}", f"friction_{sequence + 1}"
            add_node(topic_id, branch.topic_title, 2, "market", "icp", "GREY",
                     f"Depends on the {MECHANIC_LABELS[branch.mechanic]}: {mechanic_text}.", sequence + 6, origin=origin)
            add_node(advantage_id, branch.advantage_title, 3, "opportunity", "solution", "GREEN",
                     f"{branch.advantage_title} is the proof that {branch.topic_title.lower()} holds for {mechanics.target_buyer}.", sequence + 12, origin=origin)
            persona = pick_persona(cluster)
            add_node(friction_id, branch.friction_title, 4, "bottleneck", "drop_off", "RED", clean_text(branch.problem_statement, 1400),
                     sequence + 18, origin="Simulated persona + model analysis" if from_model else origin, persona=persona, branch=branch, cluster=cluster)
            edges.extend((
                {"source": pillar_id, "target": topic_id, "relationship": "frames operating condition"},
                {"source": topic_id, "target": advantage_id, "relationship": "requires validation"},
                {"source": advantage_id, "target": friction_id, "relationship": "exposes ground friction"},
            ))
    unique_titles([node for node in nodes if node["level"] > 1])
    graph = {"nodes": nodes, "edges": edges, "reddit_insights": []}
    validate_stage_friction_graph(graph, icps)
    return graph


def generate_friction_graph(
    brief: StructuredBusinessInput,
    icps: list[dict],
    competitor_foresight: dict,
    physics: DomainPhysics,
    mechanics: ExtractedMechanics,
    clusters: list[dict],
    *,
    validation_feedback: str = "",
    max_attempts: int = MAX_SELF_HEALING_ATTEMPTS,
) -> dict:
    """Stage 3 with up to three corrective attempts (the pipeline passes one per outer attempt)."""
    attempts = max(1, min(max_attempts, MAX_SELF_HEALING_ATTEMPTS))
    repair_feedback = validation_feedback
    last_error: Exception | None = None
    for attempt in range(attempts):
        try:
            return _generate_friction_graph_once(brief, icps, competitor_foresight, physics, mechanics, clusters, validation_feedback=repair_feedback)
        except (ValidationError, ValueError) as error:
            last_error = error
            repair_feedback = validation_repair_message(error)
            print(f"stage-3-board self-healing retry {attempt + 1}/{attempts}: {repair_feedback}")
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
    if {node["node_title"] for node in roots} != set(BOARD_PILLARS):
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
