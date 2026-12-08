"""Spearman rank correlation (Fase LLMTOOLS-2 gate, docs/FASE_LLMTOOLS_2_SPEC.md 5).

Pure Python (no scipy in the repo venv): the Pearson correlation of the
average ranks, so tied values share their mean rank (the same definition as
scipy.stats.spearmanr). Checked in tests/test_rank_correlation.py against
reference values (Aturan 7).
"""
from __future__ import annotations

import math

from src.metrics.inference import _average_ranks


def _pearson(a: list, b: list) -> float:
    n = len(a)
    mean_a, mean_b = sum(a) / n, sum(b) / n
    cov = sum((x - mean_a) * (y - mean_b) for x, y in zip(a, b))
    var_a = sum((x - mean_a) ** 2 for x in a)
    var_b = sum((y - mean_b) ** 2 for y in b)
    if var_a == 0 or var_b == 0:
        return math.nan
    return cov / math.sqrt(var_a * var_b)


def spearman(x: list, y: list) -> float:
    """Spearman's rho of paired samples; NaN when either sample is constant."""
    if len(x) != len(y):
        raise ValueError("x and y must be the same length")
    if len(x) < 2:
        raise ValueError("need at least 2 pairs")
    return _pearson(_average_ranks(list(x)), _average_ranks(list(y)))
