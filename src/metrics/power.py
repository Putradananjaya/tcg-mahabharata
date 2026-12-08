"""Simulated power of the exact Wilcoxon signed-rank test (Fase LLMTOOLS-0, spec 5).

Used to check the number of seeds of the follow-up study against its smallest
effect size of interest (SESOI). Each function is checked in tests/test_power.py
against reference values (Aturan 7).

- `wilcoxon_null_counts(n)`: exact null distribution of W+ for n untied,
  non-zero differences (ranks 1..n): counts[w] is the number of the 2^n sign
  assignments whose positive-rank sum is w.
- `two_sided_p_table(n)`: exact two-sided p-value for every W+ = 0..n(n+1)/2,
  computed exactly as src.metrics.inference.wilcoxon_signed_rank_exact does
  (2 * smaller tail, capped at 1), so a lookup gives the same float.
- `silverman_bandwidth(values)`: 0.9 * min(sd, IQR / 1.34) * n^(-1/5)
  (Silverman 1986, eq. 3.31; sd with ddof = 1, IQR with numpy's default
  linear quantiles).
- `smoothed_bootstrap(...)`: variance-preserving smoothed bootstrap of
  centred values (Silverman 1986, sec. 6.4): (c_J + h * eps) * sqrt(s^2 / (v0 + h^2)),
  with c the centred values, v0 = mean(c^2), s^2 their sample variance
  (ddof = 1), J uniform, eps ~ N(0, 1). Mean 0, variance s^2.
- `simulated_power(...)`: share of replicates with exact p <= alpha, with a
  Wilson interval. Rows with tied |d| or a zero difference (probability zero
  for continuous draws) fall back to wilcoxon_signed_rank_exact itself.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from src.metrics.inference import wilcoxon_signed_rank_exact
from src.metrics.winrate import wilson_ci

SILVERMAN_FACTOR = 0.9          # Silverman (1986) eq. 3.31
IQR_TO_SD = 1.34                # IQR of a normal distribution in SD units
SILVERMAN_EXPONENT = -0.2       # n^(-1/5)
DEFAULT_CI_ALPHA = 0.05         # Wilson interval of the power estimate


def wilcoxon_null_counts(n: int) -> list:
    """Exact null counts of W+ for ranks 1..n (Python ints; they sum to 2^n)."""
    if n < 1:
        raise ValueError("n must be >= 1")
    total = n * (n + 1) // 2
    counts = [0] * (total + 1)
    counts[0] = 1
    reach = 0
    for rank in range(1, n + 1):
        for s in range(reach, -1, -1):
            if counts[s]:
                counts[s + rank] += counts[s]
        reach += rank
    return counts


def two_sided_p_table(n: int) -> list:
    """Exact two-sided p-value for each W+ = 0..n(n+1)/2 (untied, non-zero differences)."""
    counts = wilcoxon_null_counts(n)
    total = 2 ** n
    lower, running = [], 0
    for c in counts:
        running += c
        lower.append(running)                    # #(W+ <= w)
    p = []
    for w in range(len(counts)):
        upper = total - (lower[w - 1] if w > 0 else 0)   # #(W+ >= w)
        p.append(min(1.0, 2.0 * min(lower[w] / total, upper / total)))
    return p


def silverman_bandwidth(values) -> float:
    """Silverman's rule-of-thumb bandwidth for a 1-D sample."""
    x = np.asarray(values, dtype=float)
    if x.size < 2:
        raise ValueError("need at least 2 values")
    sd = float(np.std(x, ddof=1))
    q75, q25 = np.percentile(x, [75, 25])
    spread = min(sd, float(q75 - q25) / IQR_TO_SD)
    if spread <= 0:
        spread = sd
    return SILVERMAN_FACTOR * spread * x.size ** SILVERMAN_EXPONENT


def smoothed_bootstrap(values, size: tuple, rng: np.random.Generator,
                       bandwidth: float | None = None) -> np.ndarray:
    """Draws with mean 0 and variance equal to the sample variance (ddof = 1) of `values`."""
    x = np.asarray(values, dtype=float)
    centred = x - x.mean()
    h = silverman_bandwidth(x) if bandwidth is None else float(bandwidth)
    v0 = float(np.mean(centred ** 2))
    s2 = float(np.var(x, ddof=1))
    scale = math.sqrt(s2 / (v0 + h * h))
    picks = centred[rng.integers(0, x.size, size=size)]
    return (picks + h * rng.standard_normal(size)) * scale


@dataclass(frozen=True)
class PowerEstimate:
    n_pairs: int
    n_reps: int
    n_reject: int
    power: float
    wilson_lower: float
    wilson_upper: float
    n_fallback: int          # replicates with ties or zeros, tested by wilcoxon_signed_rank_exact


def rejections_exact_wilcoxon(diffs: np.ndarray, alpha: float) -> tuple:
    """For each row of paired differences: reject H0 (two-sided, exact) at alpha?

    Returns (boolean array, number of rows that needed the tie/zero fallback).
    """
    d = np.asarray(diffs, dtype=float)
    n_reps, n = d.shape
    table = np.array(two_sided_p_table(n))
    absd = np.abs(d)
    order = np.argsort(absd, axis=1)
    ranks = np.empty_like(order)
    np.put_along_axis(ranks, order, np.arange(1, n + 1)[None, :].repeat(n_reps, axis=0), axis=1)
    w_plus = np.where(d > 0, ranks, 0).sum(axis=1)
    p = table[w_plus]
    sorted_abs = np.take_along_axis(absd, order, axis=1)
    special = (np.diff(sorted_abs, axis=1) == 0).any(axis=1) | (d == 0).any(axis=1)
    for row in np.flatnonzero(special):
        p[row] = wilcoxon_signed_rank_exact(d[row].tolist(), [0.0] * n).p_value
    return p <= alpha, int(special.sum())


def simulated_power(draws: np.ndarray, shift: float, alpha: float,
                    ci_alpha: float = DEFAULT_CI_ALPHA) -> PowerEstimate:
    """Power of the exact two-sided Wilcoxon test when the true paired difference is `shift`.

    draws: array (n_reps, n_pairs) of centred differences (mean-zero noise).
    """
    reject, n_fallback = rejections_exact_wilcoxon(np.asarray(draws) + shift, alpha)
    n_reps, n_pairs = np.shape(draws)
    k = int(reject.sum())
    ci = wilson_ci(k, n_reps, ci_alpha)
    return PowerEstimate(n_pairs, n_reps, k, k / n_reps, ci.lower, ci.upper, n_fallback)
