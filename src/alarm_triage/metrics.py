"""Evaluation metrics. Standard library only. y = 1 means `substantial`, 0 means `routine`."""
from __future__ import annotations

import random


def auc(scores: list[float], y: list[int]) -> float:
    """Area under the ROC curve (rank-sum method, ties get average rank)."""
    pos = sum(y)
    neg = len(y) - pos
    if pos == 0 or neg == 0:
        return float("nan")
    order = sorted(range(len(scores)), key=lambda i: scores[i])
    ranks = [0.0] * len(scores)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and scores[order[j + 1]] == scores[order[i]]:
            j += 1
        avg = (i + j) / 2 + 1
        for t in range(i, j + 1):
            ranks[order[t]] = avg
        i = j + 1
    rank_sum_pos = sum(r for r, label in zip(ranks, y) if label == 1)
    return (rank_sum_pos - pos * (pos + 1) / 2) / (pos * neg)


def bootstrap_auc_diff(s1: list[float], s2: list[float], y: list[int], n_boot: int = 1000,
                       seed: int = 0) -> tuple[float, float]:
    """95% bootstrap interval for AUC(s1) - AUC(s2) on the same alarms."""
    rng = random.Random(seed)
    n = len(y)
    diffs = []
    for _ in range(n_boot):
        idx = [rng.randrange(n) for _ in range(n)]
        yy = [y[i] for i in idx]
        if sum(yy) in (0, n):
            continue
        diffs.append(auc([s1[i] for i in idx], yy) - auc([s2[i] for i in idx], yy))
    diffs.sort()
    return diffs[int(0.025 * len(diffs))], diffs[max(int(0.975 * len(diffs)) - 1, 0)]


def deprioritization_table(scores: list[float], y: list[int], fractions=(0.2, 0.3, 0.4, 0.5)) -> list[dict]:
    """If the lowest-scored `fraction` of alarms were deprioritized, what happens?

    miss_rate: share of all substantial alarms that landed in the deprioritized group.
    routine_captured: share of all routine alarms that landed in it (the workload benefit).
    """
    n_pos = sum(y)
    n_neg = len(y) - n_pos
    order = sorted(range(len(scores)), key=lambda i: scores[i])
    rows = []
    for f in fractions:
        m = round(f * len(y))
        bottom = order[:m]
        missed = sum(y[i] for i in bottom)
        rows.append({
            "fraction": f,
            "miss_rate": missed / n_pos if n_pos else float("nan"),
            "routine_captured": (m - missed) / n_neg if n_neg else float("nan"),
        })
    return rows
