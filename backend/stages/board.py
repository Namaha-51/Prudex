"""Stage 3 (Pass 2): the four-level board, built from this brief.

Pillar -> what must be true -> what helps -> what could go wrong. There are six branches and six issue
areas (core/config.ISSUE_AREAS), one each, so every branch answers a different question. The model writes
the text of every card. A branch that is missing, generic or a repeat is asked for once more; if that
fails it is written from the brief (stages/board_text.py). Duplicates are checked again on the finished
board, after all gaps are filled and the plain-English pass has run.
"""
from __future__ import annotations

import re

from pydantic import ValidationError

from core import llm_stage
from core.brief_facts import BriefFacts, brief_facts
from core.config import (
    BOARD_PILLARS, BRANCHES_PER_PILLAR, DOMAIN_RULES, ISSUE_AREAS, MAX_SELF_HEALING_ATTEMPTS, NODE_DUPLICATE_JACCARD,
    NODE_DUPLICATE_SIMILARITY, NODE_TITLE_MAX_CHARS, NODE_TITLE_MAX_WORDS, OBJECTION_MERGE_JACCARD, OBJECTION_MERGE_SIMILARITY,
    OBJECTOR_SENTIMENTS, STEP_DUPLICATE_JACCARD, STEP_DUPLICATE_SIMILARITY,
)
from core.plain_language import plain_texts
from core.schemas import BoardBranch, DomainPhysics, ExtractedMechanics, GraphEdge, GraphNode, StructuredBusinessInput
from core.validators import (
    clean_text, compact_title, contains_banned_semantic_template, normalise_solution_text, normalise_title_text,
    repair_prompt_suffix, serialise_suggested_solution, solution_steps, title_tokens, validation_repair_message,
)
from engines.dedup import duplicate_pairs, similarity
from prompts.board import board_gap_prompt, board_prompt
from stages.board_text import brief_branch, brief_pillar, cluster_for_area, number_to_watch
from stages.evidence import strip_unknown_case_ids
from stages.objections import consensus_label
from stages.personas import spread_by_segment

TITLE_KEYS = ("topic_title", "advantage_title", "friction_title")
# The three cards of a branch: level, title field, note field, steps field, most steps shown.
CARDS = ((2, "topic_title", "topic_note", "topic_steps", 2), (3, "advantage_title", "advantage_note", "advantage_steps", 2),
         (4, "friction_title", "problem_statement", "suggested_solution", 3))
FROM_MODEL = "AI analysis of your brief"
FROM_MODEL_AND_PANEL = "AI analysis and simulated buyers"
FROM_BRIEF = "Written from your brief (the AI answer was missing or unclear)"


def clean_title(value: object) -> str:
    """A title without the panel's internal ids ("obj_2") or the word 'objection' left behind."""
    text = re.sub(r"[\s,(\[-]*\bobj_\d+\b[)\]]?", "", clean_text(value, 160))
    return re.sub(r"\s+objection$", "", text, flags=re.IGNORECASE).strip(" .,;:-")


def clean_steps(value: object, limit: int) -> list[str]:
    """Usable steps: whole sentences, no known boilerplate, no repeats."""
    steps: list[str] = []
    for step in solution_steps(value):
        step = clean_text(step, 420)
        if len(step.split()) >= 4 and not contains_banned_semantic_template(step) and step not in steps:
            steps.append(step)
    return steps[:limit]


def parse_branches(raw: object, grounding: str) -> tuple[list[BoardBranch], list[str]]:
    """Model branches that fit the schema and name something from this pitch, one per issue area,
    plus why the rest were dropped. Long titles are kept here and shortened by the plain-English pass."""
    accepted: list[BoardBranch] = []
    rejected: list[str] = []
    for item in raw if isinstance(raw, list) else []:
        try:
            branch = BoardBranch.model_validate(item)
        except ValidationError as error:
            rejected.append(f"branch schema: {error.errors()[0].get('loc')} {error.errors()[0].get('msg', '')}")
            continue
        for key in TITLE_KEYS:
            setattr(branch, key, clean_title(getattr(branch, key)))
        if any(len(getattr(branch, key).split()) < 2 for key in TITLE_KEYS):
            rejected.append(f"title too short in {branch.issue_area}")
        elif not title_tokens(branch.topic_title) & title_tokens(grounding):
            rejected.append(f"generic topic in {branch.issue_area}: '{branch.topic_title}'")
        elif not title_tokens(f"{branch.friction_title} {branch.problem_statement}") & title_tokens(grounding):
            rejected.append(f"generic risk in {branch.issue_area}: '{branch.friction_title}'")
        elif any(branch.issue_area == earlier.issue_area for earlier in accepted):
            rejected.append(f"second branch for {branch.issue_area}")
        else:
            accepted.append(branch)
    return accepted, rejected


def repeated_branches(branches: list[BoardBranch], embedder=None) -> list[tuple[int, int]]:
    """Pairs (earlier, later) of branches about the same problem, or sharing a title at any level."""
    if len(branches) < 2:
        return []
    sim = similarity([f"{b.friction_title}. {b.problem_statement}" for b in branches], embedder)
    pairs = {(i, j) for i, j, _ in duplicate_pairs(sim.matrix, sim.threshold(NODE_DUPLICATE_SIMILARITY, NODE_DUPLICATE_JACCARD))}
    titles = [{normalise_title_text(getattr(branch, key)) for key in TITLE_KEYS} for branch in branches]
    pairs |= {(i, j) for i in range(len(branches)) for j in range(i + 1, len(branches)) if titles[i] & titles[j]}
    return sorted(pairs)


def drop_duplicate_branches(branches: list[BoardBranch], embedder=None) -> tuple[list[BoardBranch], list[str]]:
    """Keep the first of any two branches that describe the same problem."""
    drop: set[int] = set()
    for earlier, later in repeated_branches(branches, embedder):
        if earlier not in drop:
            drop.add(later)
    kept = [branch for index, branch in enumerate(branches) if index not in drop]
    return kept, [f"duplicate of an earlier branch: {branches[index].friction_title}" for index in sorted(drop)]


def assemble_branches(model_branches: list[BoardBranch], facts: BriefFacts, clusters: list[dict], watch_out: str,
                      embedder=None) -> list[tuple[BoardBranch, bool]]:
    """One branch per issue area in board order: the model's, or one written from the brief. (branch, from_model)

    Duplicates are looked for again here, on the full set. The model's branch gives way to the brief's
    own text for that area, which never repeats another area."""
    used = {branch.objection_id for branch in model_branches if branch.objection_id}

    def from_brief(area: str) -> BoardBranch:
        cluster = cluster_for_area(area, clusters, used)
        if cluster:
            used.add(cluster["id"])
        return brief_branch(area, facts, watch_out, cluster)

    by_area = {branch.issue_area: branch for branch in model_branches}
    final = [(by_area[area], True) if area in by_area else (from_brief(area), False) for area in ISSUE_AREAS]
    for _ in ISSUE_AREAS:
        replace = next((index for earlier, later in repeated_branches([branch for branch, _ in final], embedder)
                        for index in (later, earlier) if final[index][1]), None)
        if replace is None:
            break
        final[replace] = (from_brief(final[replace][0].issue_area), False)
    return final


def match_clusters(branches: list[BoardBranch], clusters: list[dict], embedder=None) -> list[dict | None]:
    """The buyers' complaint behind each branch: the one it names, else the most similar one. Each is used once."""
    by_id = {cluster["id"]: cluster for cluster in clusters}
    matched: list[dict | None] = []
    for branch in branches:
        matched.append(by_id.pop(branch.objection_id, None))
    open_rows = [index for index, cluster in enumerate(matched) if cluster is None]
    spare = list(by_id.values())
    if open_rows and spare:
        sim = similarity([f"{branches[i].friction_title}. {branches[i].problem_statement}" for i in open_rows] + [c["issue"] for c in spare], embedder)
        bar = sim.threshold(OBJECTION_MERGE_SIMILARITY, OBJECTION_MERGE_JACCARD)
        scores = sorted(((float(sim.matrix[row, len(open_rows) + column]), index, column)
                         for row, index in enumerate(open_rows) for column in range(len(spare))), reverse=True)
        taken: set[int] = set()
        for score, index, column in scores:
            if score >= bar and matched[index] is None and column not in taken:
                matched[index] = spare[column]
                taken.add(column)
    return matched


def build_cards(branches: list[tuple[BoardBranch, bool]], pillars: object, facts: BriefFacts, watch_out: str) -> dict[str, dict]:
    """Text for all 21 cards, each with its brief-only spare text. Empty model fields take the spare."""
    rows = pillars if isinstance(pillars, list) else []
    written = {row.get("pillar"): row for row in rows if isinstance(row, dict)}
    cards: dict[str, dict] = {}
    for index, pillar in enumerate(BOARD_PILLARS, start=1):
        spare_note, spare_steps = brief_pillar(pillar, facts)
        row = written.get(pillar, {})
        note = clean_text(row.get("note"), 600)
        cards[f"pillar_{index}"] = {
            "branch": 0, "level": 1, "title": pillar, "note": note if len(note.split()) >= 5 else spare_note, "analysis": "",
            "steps": clean_steps(row.get("steps"), 2) or spare_steps, "spare_title": pillar, "spare_note": spare_note, "spare_steps": spare_steps,
        }
    for number, (branch, _) in enumerate(branches, start=1):
        spare = brief_branch(branch.issue_area, facts, watch_out)
        for level, title_key, note_key, steps_key, limit in CARDS:
            note = clean_text(getattr(branch, note_key), 1400)
            cards[f"{title_key.split('_')[0]}_{number}"] = {
                "branch": number, "level": level, "title": getattr(branch, title_key),
                "note": note if len(note.split()) >= 4 else getattr(spare, note_key),
                "analysis": clean_text(branch.detailed_analysis, 1400) if level == 4 else "",
                "steps": clean_steps(getattr(branch, steps_key), limit) or list(getattr(spare, steps_key)),
                "spare_title": getattr(spare, title_key), "spare_note": getattr(spare, note_key),
                "spare_steps": list(getattr(spare, steps_key)),
            }
    return cards


def drop_company_claims(cards: dict[str, dict], cases: list[dict], brief_text: str) -> None:
    """Real companies may be cited only in a red card's analysis, where the id is checked.

    A title, note or step that leans on one usually claims something its record does not say, so the
    card's own brief-only text takes its place. Companies the founder named in the brief are fine."""
    words = [str(case.get(key) or "") for case in cases for key in ("id", "name")]
    words = [word for word in words if len(word) >= 4 and word.lower() not in brief_text.lower()]
    if not words:
        return
    named = re.compile(r"(?<!\w)(?:" + "|".join(re.escape(word) for word in words) + r")(?!\w)")
    for card in cards.values():
        if named.search(card["title"]):
            card["title"] = card["spare_title"]
        if named.search(card["note"]):
            card["note"] = card["spare_note"]
        if card["level"] < 4:
            card["steps"] = [step for step in card["steps"] if not named.search(step)] or list(card["spare_steps"])


def make_cards_plain(cards: dict[str, dict], brief_text: str, known_places: str = "") -> None:
    """Run the jargon and place checks over everything the founder reads on the cards."""
    texts: dict[str, str] = {}
    for card_id, card in cards.items():
        if card["level"] > 1:
            texts[f"{card_id}.title"] = card["title"]
        texts[f"{card_id}.note"] = card["note"]
        if card["analysis"]:
            texts[f"{card_id}.analysis"] = card["analysis"]
        texts.update({f"{card_id}.step{n}": step for n, step in enumerate(card["steps"])})
    limits = {key: NODE_TITLE_MAX_WORDS for key in texts if key.endswith(".title")}
    plain = plain_texts("stage-3-board", texts, allowed=brief_text, max_words=limits, known_places=known_places)
    for card_id, card in cards.items():
        if card["level"] > 1:
            title = clean_title(plain[f"{card_id}.title"])
            if len(title.split()) > NODE_TITLE_MAX_WORDS or len(title) > NODE_TITLE_MAX_CHARS:
                title = compact_title(title, max_words=NODE_TITLE_MAX_WORDS, max_chars=NODE_TITLE_MAX_CHARS)
            card["title"] = title[:1].upper() + title[1:] if len(title.split()) >= 2 else card["spare_title"]
        card["note"] = plain[f"{card_id}.note"]
        card["analysis"] = plain.get(f"{card_id}.analysis", "")
        card["steps"] = [plain[f"{card_id}.step{n}"] for n in range(len(card["steps"]))]


def remove_repeats(cards: dict[str, dict], embedder=None) -> int:
    """The last duplicate check, over the finished board and across all levels. Returns how many texts changed.

    A title that says the same as a card in another branch, or a step that appears anywhere else, is
    replaced with the card's own brief-only text."""
    changed = 0
    ids = [card_id for card_id, card in cards.items() if card["level"] > 1]
    sim = similarity([cards[card_id]["title"] for card_id in ids], embedder)
    close = {(i, j) for i, j, _ in duplicate_pairs(sim.matrix, sim.threshold(NODE_DUPLICATE_SIMILARITY, NODE_DUPLICATE_JACCARD))
             if cards[ids[i]]["branch"] != cards[ids[j]]["branch"]}
    clashing = {j for _, j in close}
    seen: set[str] = set()
    for index, card_id in enumerate(ids):
        card = cards[card_id]
        if (index in clashing or normalise_title_text(card["title"]) in seen) and card["title"] != card["spare_title"]:
            card["title"] = card["spare_title"]
            changed += 1
        seen.add(normalise_title_text(card["title"]))

    places = [(card_id, step) for card_id, card in cards.items() for step in card["steps"]]
    sim = similarity([step for _, step in places], embedder)
    repeated = {j for _, j, _ in duplicate_pairs(sim.matrix, sim.threshold(STEP_DUPLICATE_SIMILARITY, STEP_DUPLICATE_JACCARD))}
    used = {normalise_solution_text(step) for index, (_, step) in enumerate(places) if index not in repeated}
    kept: dict[str, list[str]] = {card_id: [] for card_id in cards}
    for index, (card_id, step) in enumerate(places):
        if index in repeated:
            changed += 1
            step = next((spare for spare in cards[card_id]["spare_steps"] if normalise_solution_text(spare) not in used), "")
            used.add(normalise_solution_text(step))
        if step:
            kept[card_id].append(step)
    for card_id, steps in kept.items():
        cards[card_id]["steps"] = steps or cards[card_id]["spare_steps"]
    return changed


def _generate_friction_graph_once(
    brief: StructuredBusinessInput,
    icps: list[dict],
    competitor_foresight: dict,
    physics: DomainPhysics,
    mechanics: ExtractedMechanics,
    clusters: list[dict],
    validation_feedback: str = "",
) -> dict:
    """STAGE 3: one branch per issue area, checked for repeats, then locked into the four-level structure."""
    eligible_red_icps = spread_by_segment([icp for icp in icps if icp["sentiment"] in OBJECTOR_SENTIMENTS])
    if len(eligible_red_icps) < len(ISSUE_AREAS):
        raise ValueError(f"The board needs {len(ISSUE_AREAS)} CYNICAL, SKEPTICAL, or NEGATIVE ICPs for RED frictions.")
    blind_spots = DOMAIN_RULES[physics.domain].get("blind_spots", [])
    facts = brief_facts(brief)
    brief_text = " ".join(brief.model_dump().values())
    watch_out = blind_spots[0] if blind_spots else "licences and taxes you have not checked"
    prompt = board_prompt(
        brief=brief, mechanics=mechanics, clusters=clusters[:8], blind_spots=blind_spots, competitor_foresight=competitor_foresight,
        icps=icps, pillars=BOARD_PILLARS, title_max_words=NODE_TITLE_MAX_WORDS - 1, repair_turn=repair_prompt_suffix(validation_feedback),
    )
    result = llm_stage.stage_model_json("stage-3-board", prompt, num_predict=4000, temperature=0.4, read_timeout=300)
    result = result if isinstance(result, dict) else {}
    grounding = " ".join([*mechanics.as_prompt_dict().values(), brief_text, *(c["issue"] for c in clusters)])
    model_branches, rejected = parse_branches(result.get("branches"), grounding)
    model_branches, duplicates = drop_duplicate_branches(model_branches)
    rejected += duplicates
    missing = [area for area in ISSUE_AREAS if area not in {branch.issue_area for branch in model_branches}]
    if model_branches and missing:  # the model is up: ask once more, only for the gaps
        gap_prompt = board_gap_prompt(brief=brief, areas=missing, title_max_words=NODE_TITLE_MAX_WORDS - 1,
                                      taken=[f"{branch.friction_title}: {branch.problem_statement}" for branch in model_branches])
        extra = llm_stage.stage_model_json("stage-3-board-gaps", gap_prompt, num_predict=300 + 600 * len(missing), temperature=0.4, read_timeout=300)
        added, more_rejected = parse_branches(extra.get("branches") if isinstance(extra, dict) else None, grounding)
        model_branches, more_duplicates = drop_duplicate_branches([*model_branches, *(b for b in added if b.issue_area in missing)])
        rejected += more_rejected + more_duplicates
    branches = assemble_branches(model_branches, facts, clusters, watch_out)
    rebuilt = sum(1 for _, from_model in branches if not from_model)
    if rejected or rebuilt:
        print(f"stage-3-board kept {len(branches) - rebuilt}/{len(branches)} model branches; written from the brief: {rebuilt}; dropped: {'; '.join(rejected)[:400]}")
    cards = build_cards(branches, result.get("pillars"), facts, watch_out)
    drop_company_claims(cards, competitor_foresight.get("real_cases") or [], brief_text)
    make_cards_plain(cards, brief_text, known_places=str([competitor_foresight.get("real_cases"), competitor_foresight.get("named_competitors")]))
    changed = remove_repeats(cards)
    if changed:
        print(f"stage-3-board: replaced {changed} repeated titles or steps on the finished board")
    matched = match_clusters([branch for branch, _ in branches], clusters)

    valid_case_ids = {case.get("id") for case in competitor_foresight.get("real_cases") or []}
    nodes: list[dict] = []
    edges: list[dict] = []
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

    def add_node(node_id: str, graph_type: str, node_type: str, status: str, metric: str, *, origin: str,
                 persona: dict | None = None, cluster: dict | None = None) -> None:
        card = cards[node_id]
        note = strip_unknown_case_ids(card["note"], valid_case_ids)[0]
        analysis, cited = strip_unknown_case_ids(card["analysis"] or card["note"], valid_case_ids)
        weight = cluster["weight"] if cluster else 0
        nodes.append({
            "id": node_id,
            "node_title": card["title"],
            "label": card["title"],
            "node_verdict": card["title"],
            "type": graph_type,
            "node_type": node_type,
            "sentiment_type": "red" if card["level"] == 4 else "green",
            "node_status": status,
            "problem_statement": note,
            "summary": note,
            "metric": metric,
            "detailed_analysis": analysis,
            "persona_name": persona["name"] if persona else "",
            "persona_type": persona["designation"] if persona else "",
            "persona_profiles": [persona["name"]] if persona else [],
            "persona_icon": "",
            "first_person_sentiment": persona["verdict"] if persona else "",
            "suggested_solution": serialise_suggested_solution(card["steps"]),
            "source_tag": f"Real company cases [{', '.join(cited)}]" if cited else origin,
            "level": card["level"],
            "consensus_weight": weight,
            "consensus_label": consensus_label(weight, cluster["panel_size"]) if weight else "",
            "evidence": list(cluster["evidence"]) if weight else [],
        })

    for pillar_index, pillar in enumerate(BOARD_PILLARS):
        pillar_id = f"pillar_{pillar_index + 1}"
        add_node(pillar_id, ("projection", "market", "opportunity")[pillar_index], "core", "GREY",
                 "This card groups the questions below it.", origin="Board structure")
        for local_index in range(BRANCHES_PER_PILLAR):
            sequence = pillar_index * BRANCHES_PER_PILLAR + local_index
            branch, from_model = branches[sequence]
            cluster = matched[sequence]
            metric = number_to_watch(branch.issue_area, facts)
            origin = FROM_MODEL if from_model else FROM_BRIEF
            topic_id, advantage_id, friction_id = f"topic_{sequence + 1}", f"advantage_{sequence + 1}", f"friction_{sequence + 1}"
            add_node(topic_id, "market", "icp", "GREY", metric, origin=origin)
            add_node(advantage_id, "opportunity", "solution", "GREEN", metric, origin=origin)
            add_node(friction_id, "bottleneck", "drop_off", "RED", metric, origin=FROM_MODEL_AND_PANEL if from_model else origin,
                     persona=pick_persona(cluster), cluster=cluster)
            edges.extend((
                {"source": pillar_id, "target": topic_id, "relationship": "depends on"},
                {"source": topic_id, "target": advantage_id, "relationship": "what helps"},
                {"source": advantage_id, "target": friction_id, "relationship": "what could go wrong"},
            ))
    graph = {"nodes": nodes, "edges": edges}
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
    titles = [normalise_title_text(node["node_title"]) for node in nodes]
    if len(set(titles)) != len(titles):
        raise ValueError("Every Stage 3 card needs its own title.")
    red = [node for node in nodes if node["level"] == 4]
    if any(node["node_status"] != "RED" or node["node_type"] != "drop_off" for node in red):
        raise ValueError("Stage 3 Level-4 nodes must be RED drop-offs.")
    assigned = [name for node in red for name in node["persona_profiles"]]
    persona_sentiments = {icp["name"]: icp["sentiment"] for icp in icps}
    eligible = {name for name, sentiment in persona_sentiments.items() if sentiment in {"CYNICAL", "SKEPTICAL", "NEGATIVE"}}
    if len(assigned) != len(set(assigned)) or not set(assigned).issubset(eligible):
        raise ValueError("RED implementation frictions may only use unique CYNICAL, SKEPTICAL, or NEGATIVE ICPs.")
