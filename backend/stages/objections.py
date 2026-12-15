"""Merge the panel's objections into weighted clusters (issue h at the source).

Fifty simulated buyers repeat the same few complaints in different words. Clustering
their top issues turns that repetition into a signal: a cluster's weight is how many
voices raised it ("Flagged by 7/50 voices"), and Stage 3 builds frictions from the
heaviest clusters instead of six paraphrases of one complaint.
"""
from __future__ import annotations

from collections import Counter

from core.config import OBJECTION_MERGE_JACCARD, OBJECTION_MERGE_SIMILARITY, OBJECTOR_SENTIMENTS
from core.validators import clean_text
from engines.dedup import cluster_indices, similarity

UNSTATED = {"", "not stated", "none", "unknown", "n/a"}


def objection_clusters(personas: list[dict], embedder=None) -> list[dict]:
    """Clusters of objector top issues, heaviest first. Each carries the voices behind it."""
    objectors = [
        persona for persona in personas
        if persona.get("sentiment") in OBJECTOR_SENTIMENTS and clean_text(persona.get("top_issue"), 160).lower().rstrip(".") not in UNSTATED
    ]
    if not objectors:
        return []
    texts = [clean_text(persona["top_issue"], 160) for persona in objectors]
    sim = similarity(texts, embedder)
    groups = cluster_indices(sim.matrix, sim.threshold(OBJECTION_MERGE_SIMILARITY, OBJECTION_MERGE_JACCARD))
    clusters: list[dict] = []
    for group in groups:
        members = [objectors[index] for index in group.members]
        evidence: list[str] = []
        for persona in members:
            quote = clean_text(persona.get("verdict"), 240)
            if quote and quote not in evidence:
                evidence.append(quote)
        wins = Counter(clean_text(persona.get("would_win_me"), 160) for persona in members if clean_text(persona.get("would_win_me"), 160))
        clusters.append({
            "issue": texts[group.canonical],
            "weight": len(members),
            "panel_size": len(personas),
            "persona_names": [persona["name"] for persona in members],
            "segments": sorted({persona.get("segment", "") for persona in members if persona.get("segment")}),
            "evidence": evidence[:3],
            "would_win_me": wins.most_common(1)[0][0] if wins else "",
            "method": sim.method,
        })
    clusters.sort(key=lambda cluster: (-cluster["weight"], cluster["issue"]))
    for index, cluster in enumerate(clusters, start=1):
        cluster["id"] = f"obj_{index}"
    return clusters


def consensus_label(weight: int, panel_size: int) -> str:
    return f"Flagged by {weight}/{panel_size} voices" if weight and panel_size else ""
