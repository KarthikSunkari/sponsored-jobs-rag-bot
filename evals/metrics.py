"""Ranking and agreement metrics for the two-stage RAG pipeline.

Pure standard library so the evals run anywhere the tests run. Every function takes
a ranked list of job ids (best first) and a set of relevant job ids, where
"relevant" means the person actually chose to apply.
"""
from __future__ import annotations

import math
from typing import Dict, Iterable, List, Sequence, Set, Tuple


def recall_at_k(ranked: Sequence, relevant: Set, k: int) -> float:
    """Share of relevant items that appear in the top k. 0.0 when nothing is relevant."""
    if not relevant:
        return 0.0
    hits = sum(1 for item in ranked[:k] if item in relevant)
    return hits / len(relevant)


def precision_at_k(ranked: Sequence, relevant: Set, k: int) -> float:
    """Share of the top k that are relevant. Divides by k, or by the list length if shorter."""
    top = ranked[:k]
    if not top:
        return 0.0
    return sum(1 for item in top if item in relevant) / len(top)


def ndcg_at_k(ranked: Sequence, relevant: Set, k: int) -> float:
    """Binary-relevance nDCG@k."""
    dcg = sum(
        1.0 / math.log2(rank + 2)
        for rank, item in enumerate(ranked[:k])
        if item in relevant
    )
    ideal_hits = min(len(relevant), k)
    idcg = sum(1.0 / math.log2(rank + 2) for rank in range(ideal_hits))
    return dcg / idcg if idcg else 0.0


def average_precision(ranked: Sequence, relevant: Set) -> float:
    """Mean of precision at each rank where a relevant item appears."""
    if not relevant:
        return 0.0
    hits, total = 0, 0.0
    for rank, item in enumerate(ranked, start=1):
        if item in relevant:
            hits += 1
            total += hits / rank
    return total / len(relevant)


def cohen_kappa(predicted: Sequence[bool], actual: Sequence[bool]) -> float:
    """Agreement between two binary raters, corrected for chance."""
    if len(predicted) != len(actual):
        raise ValueError("predicted and actual must be the same length")
    n = len(actual)
    if n == 0:
        return 0.0
    observed = sum(1 for p, a in zip(predicted, actual) if p == a) / n
    p_yes = sum(predicted) / n
    a_yes = sum(actual) / n
    expected = p_yes * a_yes + (1 - p_yes) * (1 - a_yes)
    if expected == 1.0:
        return 1.0 if observed == 1.0 else 0.0
    return (observed - expected) / (1 - expected)


def calibration_table(
    scores: Iterable[float], labels: Iterable[bool], bins: int = 5, max_score: float = 100.0
) -> List[Tuple[str, int, float]]:
    """Bucket LLM scores and report how often the person applied in each bucket.

    A well-calibrated scorer shows apply rate rising with score. Returns
    (bucket label, count, observed apply rate) for non-empty buckets.
    """
    width = max_score / bins
    counts: Dict[int, List[int]] = {}
    for score, label in zip(scores, labels):
        bucket = min(int(score // width), bins - 1)
        counts.setdefault(bucket, [0, 0])
        counts[bucket][0] += 1
        counts[bucket][1] += int(bool(label))
    table = []
    for bucket in sorted(counts):
        n, positives = counts[bucket]
        low, high = bucket * width, (bucket + 1) * width
        table.append((f"{low:.0f}-{high:.0f}", n, positives / n))
    return table


def expected_calibration_error(
    scores: Iterable[float], labels: Iterable[bool], bins: int = 5, max_score: float = 100.0
) -> float:
    """ECE treating score/max_score as the predicted probability of applying."""
    scores, labels = list(scores), list(labels)
    if not scores:
        return 0.0
    width = max_score / bins
    buckets: Dict[int, List[Tuple[float, bool]]] = {}
    for score, label in zip(scores, labels):
        buckets.setdefault(min(int(score // width), bins - 1), []).append((score, label))
    total = len(scores)
    ece = 0.0
    for items in buckets.values():
        confidence = sum(s for s, _ in items) / len(items) / max_score
        accuracy = sum(1 for _, l in items if l) / len(items)
        ece += len(items) / total * abs(confidence - accuracy)
    return ece
