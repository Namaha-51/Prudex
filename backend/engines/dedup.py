"""Semantic de-duplication: cluster near-identical texts and flag duplicate board nodes.

Similarity is cosine on the MiniLM sentence embeddings the domain picker already loads
(no extra model, ~10 ms for a board). If that model is unavailable, a token-overlap
(Jaccard) score is used instead, so de-duplication never blocks a board.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import re
from typing import Callable

import numpy as np

STOPWORDS = frozenset(
    "a an and are as at be by for from has have in into is it its of on or that the their them this to was "
    "were will with without not no our we you your they he she his her i my me".split()
)


def tokens(text: str) -> set[str]:
    return {word for word in re.findall(r"[a-z0-9₹]+", text.lower()) if word not in STOPWORDS and len(word) > 1}


def jaccard_matrix(texts: list[str]) -> np.ndarray:
    sets = [tokens(text) for text in texts]
    size = len(texts)
    matrix = np.eye(size, dtype=np.float32)
    for i in range(size):
        for j in range(i + 1, size):
            union = sets[i] | sets[j]
            score = len(sets[i] & sets[j]) / len(union) if union else 0.0
            matrix[i, j] = matrix[j, i] = score
    return matrix


def _default_embedder() -> Callable[[list[str]], np.ndarray] | None:
    try:
        from engines.domain_intent import embed
        return embed
    except Exception:  # pragma: no cover - import guard only
        return None


@dataclass
class Similarity:
    """Pairwise similarity with the threshold that matches the method actually used."""

    matrix: np.ndarray
    method: str  # "embedding" or "jaccard"

    def threshold(self, embedding_bar: float, jaccard_bar: float) -> float:
        return embedding_bar if self.method == "embedding" else jaccard_bar


def similarity(texts: list[str], embedder: Callable[[list[str]], np.ndarray] | None = None) -> Similarity:
    if not texts:
        return Similarity(np.zeros((0, 0), dtype=np.float32), "jaccard")
    embed = embedder if embedder is not None else _default_embedder()
    if embed is not None:
        try:
            vectors = np.asarray(embed(texts), dtype=np.float32)
            norms = np.clip(np.linalg.norm(vectors, axis=1, keepdims=True), 1e-9, None)
            vectors = vectors / norms
            return Similarity(vectors @ vectors.T, "embedding")
        except Exception as error:  # model missing or failed to load: degrade, never block
            print(f"dedup: embeddings unavailable, using token overlap ({error})")
    return Similarity(jaccard_matrix(texts), "jaccard")


@dataclass
class Cluster:
    members: list[int] = field(default_factory=list)
    canonical: int = 0  # index of the member closest to the cluster centre


def cluster_indices(matrix: np.ndarray, threshold: float, order: list[int] | None = None) -> list[Cluster]:
    """Greedy average-link clustering: an item joins the cluster it is, on average, most similar to.

    Average link (not single link) stops chains like A~B, B~C pulling unrelated A and C together.
    """
    clusters: list[Cluster] = []
    for index in order if order is not None else range(matrix.shape[0]):
        best, best_score = None, threshold
        for cluster in clusters:
            score = float(np.mean([matrix[index, member] for member in cluster.members]))
            if score >= best_score:
                best, best_score = cluster, score
        if best is None:
            clusters.append(Cluster(members=[index], canonical=index))
        else:
            best.members.append(index)
    for cluster in clusters:
        if len(cluster.members) > 2:
            cluster.canonical = max(cluster.members, key=lambda i: float(np.mean([matrix[i, j] for j in cluster.members])))
    return clusters


def duplicate_pairs(matrix: np.ndarray, threshold: float) -> list[tuple[int, int, float]]:
    """Every pair (i < j) at or above the threshold, most similar first."""
    pairs = [(i, j, float(matrix[i, j])) for i in range(matrix.shape[0]) for j in range(i + 1, matrix.shape[0]) if matrix[i, j] >= threshold]
    return sorted(pairs, key=lambda pair: -pair[2])
