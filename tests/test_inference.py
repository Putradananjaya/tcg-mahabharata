"""Unit tests for src.metrics.inference against known reference values (Aturan 7).

Reference sources:
- Student t quantiles: standard t tables (e.g. t_{0.975, 9} = 2.262), to full
  precision from scipy.stats.t.ppf 1.18.1.
- Student t CDF and the t interval: scipy.stats.t.cdf / t.interval 1.18.1.
- Exact Wilcoxon p-values: scipy.stats.wilcoxon(method="exact") 1.18.1,
  including the example in scipy's own documentation
  (d = [6, 8, 14, ..., 75], statistic 24, p = 0.041259765625). For 10 pairs
  without ties the exact two-sided p is 2 * #{W+ <= w} / 2^10, so W = 0, 5, 8
  give 2/1024, 20/1024 and 50/1024. With tied |d|, the reference is an
  independent brute-force enumeration of all 2^n sign patterns in this file.
- Holm: statsmodels.stats.multitest.multipletests(method="holm") 0.15.0;
  the first case is the usual textbook example.
"""
import itertools

import pytest

from src.metrics.inference import (
    holm_adjust,
    mean_ci_t,
    paired_comparison,
    regularized_incomplete_beta,
    t_cdf,
    t_ppf,
    wilcoxon_signed_rank_exact,
)

TOL = 1e-9


class TestTDistribution:
    @pytest.mark.parametrize("q, df, expected", [
        (0.975, 9, 2.262157162798205),
        (0.975, 1, 12.706204736174694),
        (0.975, 4, 2.7764451051977934),
        (0.975, 29, 2.045229642132703),
        (0.95, 9, 1.833112932656237),
        (0.995, 9, 3.249835541592126),
        (0.025, 9, -2.262157162798205),
    ])
    def test_ppf_matches_reference(self, q, df, expected):
        assert t_ppf(q, df) == pytest.approx(expected, abs=TOL)

    def test_ppf_median_is_zero(self):
        assert t_ppf(0.5, 9) == 0.0

    @pytest.mark.parametrize("t, df, expected", [
        (1.0, 3, 0.8044988905221148),
        (-2.5, 9, 0.016930913841492867),
        (0.3, 1, 0.5927735790777423),
        (10.0, 9, 0.999998210881284),
    ])
    def test_cdf_matches_reference(self, t, df, expected):
        assert t_cdf(t, df) == pytest.approx(expected, abs=1e-12)

    def test_ppf_inverts_cdf(self):
        assert t_cdf(t_ppf(0.975, 9), 9) == pytest.approx(0.975, abs=1e-12)

    def test_incomplete_beta_edges_and_symmetry(self):
        assert regularized_incomplete_beta(2.0, 3.0, 0.0) == 0.0
        assert regularized_incomplete_beta(2.0, 3.0, 1.0) == 1.0
        # I_x(a, b) = 1 - I_{1-x}(b, a)
        assert regularized_incomplete_beta(2.5, 0.5, 0.3) == pytest.approx(
            1.0 - regularized_incomplete_beta(0.5, 2.5, 0.7), abs=1e-12)

    def test_rejects_invalid_arguments(self):
        with pytest.raises(ValueError):
            t_ppf(1.0, 9)
        with pytest.raises(ValueError):
            t_cdf(1.0, 0)


class TestMeanCiT:
    def test_matches_scipy_interval_small(self):
        result = mean_ci_t([1, 2, 3, 4, 5])
        assert result["mean"] == 3.0
        assert result["ci_lower"] == pytest.approx(1.0367568385224428, abs=TOL)
        assert result["ci_upper"] == pytest.approx(4.963243161477557, abs=TOL)
        assert result["t_critical"] == pytest.approx(2.7764451051977934, abs=TOL)

    def test_matches_scipy_interval_ten_values(self):
        values = [13.91, 34.835, 20.1, 15.5, 49.7, 11.2, 18.0, 25.3, 30.4, 14.45]
        result = mean_ci_t(values)
        assert result["n"] == 10
        assert result["ci_lower"] == pytest.approx(14.753610300652298, abs=TOL)
        assert result["ci_upper"] == pytest.approx(31.925389699347704, abs=TOL)

    def test_wider_than_normal_interval_for_ten_values(self):
        values = [1, 3, 2, 5, 4, 6, 8, 7, 9, 10]
        result = mean_ci_t(values)
        assert result["t_critical"] > 1.96

    def test_needs_two_values(self):
        with pytest.raises(ValueError):
            mean_ci_t([1.0])


def _brute_force_p(diffs):
    """Independent reference: enumerate every sign pattern over average ranks."""
    nonzero = [d for d in diffs if d != 0]
    abs_sorted = sorted(abs(d) for d in nonzero)
    ranks = []
    for d in nonzero:
        positions = [i + 1 for i, a in enumerate(abs_sorted) if a == abs(d)]
        ranks.append(sum(positions) / len(positions))
    observed = sum(r for r, d in zip(ranks, nonzero) if d > 0)
    lower = upper = 0
    for signs in itertools.product((0, 1), repeat=len(nonzero)):
        w = sum(r for r, s in zip(ranks, signs) if s)
        lower += w <= observed + 1e-9
        upper += w >= observed - 1e-9
    return min(1.0, 2 * min(lower, upper) / 2 ** len(nonzero))


class TestWilcoxonExact:
    @pytest.mark.parametrize("diffs, w, p", [
        (list(range(1, 11)), 0.0, 0.001953125),
        ([1, 2, 3, 4, -5, 6, 7, 8, 9, 10], 5.0, 0.01953125),
        ([1, 2, 3, 4, 5, 6, 7, -8, 9, 10], 8.0, 0.048828125),
        ([6, 8, 14, 16, 23, 24, 28, 29, 41, -48, 49, 56, 60, -67, 75], 24.0, 0.041259765625),
        ([3.1, -1.2, 4.5, 2.2, -0.7, 5.9, 1.8, -2.6, 3.3, 0.4], 11.0, 0.10546875),
    ])
    def test_matches_scipy_exact(self, diffs, w, p):
        result = wilcoxon_signed_rank_exact(diffs, [0] * len(diffs))
        assert result.w_statistic == w
        assert result.p_value == pytest.approx(p, abs=1e-15)

    def test_ties_match_brute_force(self):
        diffs = [2, -2, 3, 3, -1, 4, 4, 4, -5, 1]
        result = wilcoxon_signed_rank_exact(diffs, [0] * len(diffs))
        assert result.p_value == pytest.approx(_brute_force_p(diffs), abs=1e-15)
        assert result.p_value == pytest.approx(0.232421875, abs=1e-15)
        assert result.w_plus == 40.0

    def test_zero_differences_are_dropped(self):
        x = [5, 3, 4, 7, 9]
        y = [5, 1, 4, 2, 1]
        result = wilcoxon_signed_rank_exact(x, y)
        assert result.n_zero_dropped == 2
        assert result.n_pairs == 3
        assert result.p_value == pytest.approx(_brute_force_p([0, 2, 0, 5, 8]), abs=1e-15)

    def test_direction_convention(self):
        larger = [10, 11, 12, 13, 14]
        smaller = [1, 2, 3, 4, 5]
        assert wilcoxon_signed_rank_exact(larger, smaller).rank_biserial_r == 1.0
        assert wilcoxon_signed_rank_exact(smaller, larger).rank_biserial_r == -1.0

    def test_all_pairs_equal(self):
        result = wilcoxon_signed_rank_exact([1, 2, 3], [1, 2, 3])
        assert result.n_pairs == 0
        assert result.p_value == 1.0
        assert result.rank_biserial_r == 0.0

    def test_rejects_unpaired_input(self):
        with pytest.raises(ValueError):
            wilcoxon_signed_rank_exact([1, 2], [1])


class TestHolm:
    @pytest.mark.parametrize("p, adjusted, reject", [
        ([0.01, 0.04, 0.03, 0.005], [0.03, 0.06, 0.06, 0.02], [True, False, False, True]),
        ([0.2, 0.6, 0.01], [0.4, 0.6, 0.03], [False, False, True]),
        ([0.03, 0.03], [0.06, 0.06], [False, False]),
    ])
    def test_matches_statsmodels(self, p, adjusted, reject):
        result = holm_adjust(p, alpha=0.05)
        assert result["adjusted"] == pytest.approx(adjusted, abs=1e-12)
        assert result["reject"] == reject

    def test_adjusted_values_are_capped_at_one(self):
        assert holm_adjust([0.6, 0.7])["adjusted"] == [1.0, 1.0]

    def test_single_test_is_unadjusted(self):
        assert holm_adjust([0.04])["adjusted"] == [0.04]


class TestPairedComparison:
    def test_bundle_is_consistent_with_parts(self):
        x = [3.0, 5.0, 4.0, 6.0, 8.0, 7.0, 9.0, 5.5, 6.5, 7.5]
        y = [2.0, 4.5, 4.5, 3.0, 6.0, 7.0, 4.0, 5.0, 3.5, 5.0]
        result = paired_comparison(x, y)
        diffs = [a - b for a, b in zip(x, y)]
        assert result["difference"]["mean"] == pytest.approx(sum(diffs) / len(diffs))
        assert result["wilcoxon_exact"]["p_value"] == pytest.approx(_brute_force_p(diffs), abs=1e-15)
        assert result["wilcoxon_exact"]["n_zero_dropped"] == 1
        assert result["rank_biserial_r"] > 0
