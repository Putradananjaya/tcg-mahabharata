"""Small-sample inference for Fase IDEAHCI-2 (docs/FASE_IDEAHCI_2_SPEC.md 4.2-4.3).

Pure Python (no scipy in the repo venv), each function checked in
tests/test_inference.py against reference values from statistical tables
and scipy/statsmodels (Aturan 7):

- `t_cdf`, `t_ppf`: Student t distribution, via the regularized incomplete
  beta function (continued fraction, modified Lentz) and bisection.
- `mean_ci_t`: mean +/- t-based confidence interval (df = n - 1). With n = 10
  seeds the critical value is ~2.262, not the 1.96 used by exp07/E9's
  `mean_ci95`; those older helpers are left unchanged.
- `wilcoxon_signed_rank_exact`: two-sided Wilcoxon signed-rank test with an
  EXACT p-value: the null distribution of W+ is enumerated over all 2^n
  sign assignments of the observed ranks (average ranks for tied |d|, so the
  p-value is exact conditional on the ties), by dynamic programming over
  doubled ranks. Zero differences are dropped. Same direction convention as
  src.metrics.nonparametric.wilcoxon_signed_rank (d = x - y, rank-biserial r
  > 0 when x tends to exceed y), whose normal approximation is left
  unchanged because exp07 and E9 use it.
- `holm_adjust`: Holm (1979) step-down adjusted p-values for one family.
- `paired_comparison`: the per-comparison bundle of spec 4.3.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

DEFAULT_CONFIDENCE = 0.95
DEFAULT_ALPHA = 0.05

# Numerical settings of the t distribution (not statistical choices).
_BETACF_MAX_ITER = 500
_BETACF_EPS = 1e-15
_BETACF_TINY = 1e-300
_PPF_TOL = 1e-12
_PPF_MAX_ITER = 500


# ---------------------------------------------------------------- t distribution

def _betacf(a: float, b: float, x: float) -> float:
    """Continued fraction of the incomplete beta function (modified Lentz)."""
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c = 1.0
    d = 1.0 - qab * x / qap
    if abs(d) < _BETACF_TINY:
        d = _BETACF_TINY
    d = 1.0 / d
    h = d
    for m in range(1, _BETACF_MAX_ITER + 1):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        if abs(d) < _BETACF_TINY:
            d = _BETACF_TINY
        c = 1.0 + aa / c
        if abs(c) < _BETACF_TINY:
            c = _BETACF_TINY
        d = 1.0 / d
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        if abs(d) < _BETACF_TINY:
            d = _BETACF_TINY
        c = 1.0 + aa / c
        if abs(c) < _BETACF_TINY:
            c = _BETACF_TINY
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < _BETACF_EPS:
            return h
    raise ArithmeticError("incomplete beta continued fraction did not converge")


def regularized_incomplete_beta(a: float, b: float, x: float) -> float:
    """I_x(a, b) for a, b > 0 and 0 <= x <= 1."""
    if not 0.0 <= x <= 1.0:
        raise ValueError("x must lie in [0, 1]")
    if x == 0.0 or x == 1.0:
        return x
    log_front = (math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
                 + a * math.log(x) + b * math.log1p(-x))
    front = math.exp(log_front)
    if x < (a + 1.0) / (a + b + 2.0):
        return front * _betacf(a, b, x) / a
    return 1.0 - front * _betacf(b, a, 1.0 - x) / b


def t_cdf(t: float, df: float) -> float:
    """P(T <= t) for Student's t with df > 0 degrees of freedom."""
    if df <= 0:
        raise ValueError("df must be positive")
    tail = 0.5 * regularized_incomplete_beta(df / 2.0, 0.5, df / (df + t * t))
    return 1.0 - tail if t >= 0 else tail


def t_ppf(q: float, df: float) -> float:
    """Quantile of Student's t: the t with t_cdf(t, df) = q, for 0 < q < 1."""
    if not 0.0 < q < 1.0:
        raise ValueError("q must lie strictly between 0 and 1")
    if q == 0.5:
        return 0.0
    if q < 0.5:
        return -t_ppf(1.0 - q, df)
    low, high = 0.0, 1.0
    while t_cdf(high, df) < q:
        low, high = high, high * 2.0
    for _ in range(_PPF_MAX_ITER):
        mid = 0.5 * (low + high)
        if t_cdf(mid, df) < q:
            low = mid
        else:
            high = mid
        if high - low < _PPF_TOL * max(1.0, high):
            break
    return 0.5 * (low + high)


# ---------------------------------------------------------------- mean and CI

def mean_ci_t(values: list, confidence: float = DEFAULT_CONFIDENCE) -> dict:
    """Mean with a two-sided t-based confidence interval (df = n - 1); needs n >= 2."""
    n = len(values)
    if n < 2:
        raise ValueError("a t interval needs at least 2 values")
    mean = sum(values) / n
    std = math.sqrt(sum((v - mean) ** 2 for v in values) / (n - 1))
    sem = std / math.sqrt(n)
    t_crit = t_ppf(0.5 + confidence / 2.0, n - 1)
    half_width = t_crit * sem
    return {
        "n": n, "mean": mean, "std": std, "sem": sem,
        "confidence": confidence, "t_critical": t_crit,
        "ci_lower": mean - half_width, "ci_upper": mean + half_width,
        "values": list(values),
    }


# ---------------------------------------------------------------- exact Wilcoxon

@dataclass(frozen=True)
class ExactWilcoxonResult:
    n_pairs: int            # non-zero differences used
    n_zero_dropped: int     # pairs with x_i == y_i, excluded
    w_plus: float           # rank sum of d = x - y > 0
    w_minus: float          # rank sum of d < 0
    w_statistic: float      # min(W+, W-)
    p_value: float          # two-sided, exact
    rank_biserial_r: float  # (W+ - W-) / (W+ + W-), in [-1, 1]


def _average_ranks(abs_values: list) -> list:
    order = sorted(range(len(abs_values)), key=lambda i: abs_values[i])
    ranks = [0.0] * len(abs_values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and abs_values[order[j + 1]] == abs_values[order[i]]:
            j += 1
        average = (i + 1 + j + 1) / 2.0
        for k in range(i, j + 1):
            ranks[order[k]] = average
        i = j + 1
    return ranks


def wilcoxon_signed_rank_exact(x: list, y: list) -> ExactWilcoxonResult:
    """Two-sided Wilcoxon signed-rank test on paired x, y with an exact p-value."""
    if len(x) != len(y):
        raise ValueError("x and y must be the same length (paired samples)")
    diffs = [xi - yi for xi, yi in zip(x, y)]
    nonzero = [d for d in diffs if d != 0]
    n_zero = len(diffs) - len(nonzero)
    n = len(nonzero)
    if n == 0:
        return ExactWilcoxonResult(0, n_zero, 0.0, 0.0, 0.0, 1.0, 0.0)

    ranks = _average_ranks([abs(d) for d in nonzero])
    w_plus = sum(r for r, d in zip(ranks, nonzero) if d > 0)
    w_minus = sum(r for r, d in zip(ranks, nonzero) if d < 0)

    # Average ranks are multiples of 0.5, so doubled ranks are integers.
    doubled = [int(round(2 * r)) for r in ranks]
    counts = [0] * (sum(doubled) + 1)
    counts[0] = 1
    reach = 0
    for r2 in doubled:
        for s in range(reach, -1, -1):
            if counts[s]:
                counts[s + r2] += counts[s]
        reach += r2
    total = 2 ** n
    observed = int(round(2 * w_plus))
    p_lower = sum(counts[: observed + 1]) / total
    p_upper = sum(counts[observed:]) / total
    p_value = min(1.0, 2.0 * min(p_lower, p_upper))

    r = (w_plus - w_minus) / (w_plus + w_minus)
    return ExactWilcoxonResult(n, n_zero, w_plus, w_minus, min(w_plus, w_minus), p_value, r)


# ---------------------------------------------------------------- Holm

def holm_adjust(p_values: list, alpha: float = DEFAULT_ALPHA) -> dict:
    """Holm step-down adjusted p-values (original order) and rejections at alpha."""
    m = len(p_values)
    order = sorted(range(m), key=lambda i: p_values[i])
    adjusted = [0.0] * m
    running_max = 0.0
    for position, index in enumerate(order):
        running_max = max(running_max, (m - position) * p_values[index])
        adjusted[index] = min(1.0, running_max)
    return {"alpha": alpha, "p_values": list(p_values), "adjusted": adjusted,
            "reject": [p <= alpha for p in adjusted]}


# ---------------------------------------------------------------- bundle

def paired_comparison(x: list, y: list, confidence: float = DEFAULT_CONFIDENCE) -> dict:
    """Paired-by-seed comparison of spec 4.3: mean of d = x - y with a t interval,
    exact Wilcoxon signed-rank p-value and rank-biserial r."""
    diffs = [xi - yi for xi, yi in zip(x, y)]
    test = wilcoxon_signed_rank_exact(x, y)
    return {
        "difference": mean_ci_t(diffs, confidence),
        "wilcoxon_exact": {
            "n_pairs": test.n_pairs, "n_zero_dropped": test.n_zero_dropped,
            "w_plus": test.w_plus, "w_minus": test.w_minus, "w_statistic": test.w_statistic,
            "p_value": test.p_value,
        },
        "rank_biserial_r": test.rank_biserial_r,
    }
