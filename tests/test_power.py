"""Unit tests for src.metrics.power (Fase LLMTOOLS-0, spec 5; Aturan 7)."""
import numpy as np
import pytest

from src.metrics.inference import wilcoxon_signed_rank_exact
from src.metrics.power import (
    rejections_exact_wilcoxon,
    silverman_bandwidth,
    simulated_power,
    smoothed_bootstrap,
    two_sided_p_table,
    wilcoxon_null_counts,
)


def test_null_counts_small_n_by_hand():
    # n = 3: subsets of {1, 2, 3} by sum 0..6 -> 1, 1, 1, 2, 1, 1, 1
    assert wilcoxon_null_counts(3) == [1, 1, 1, 2, 1, 1, 1]


@pytest.mark.parametrize("n", [1, 5, 10, 45])
def test_null_counts_sum_to_2_power_n_and_are_symmetric(n):
    counts = wilcoxon_null_counts(n)
    assert sum(counts) == 2 ** n
    assert counts == counts[::-1]


def test_two_sided_p_reference_table_value_n10():
    # Standard table: n = 10, two-sided alpha = 0.05, critical W = 8.
    # Exact p = 2 * 25 / 1024 = 0.048828125 at W = 8; 2 * 33 / 1024 = 0.064453125 at W = 9.
    table = two_sided_p_table(10)
    assert table[8] == pytest.approx(0.048828125, abs=1e-15)
    assert table[9] == pytest.approx(0.064453125, abs=1e-15)
    assert table[27] == 1.0           # middle of the distribution (n(n+1)/4 = 27.5)


@pytest.mark.parametrize("n", [6, 10, 20, 45])
def test_lookup_equals_repo_exact_wilcoxon_for_untied_samples(n):
    rng = np.random.default_rng(1234 + n)          # fixture data, not results
    table = two_sided_p_table(n)
    for _ in range(25):
        d = rng.normal(3.0, 10.0, size=n)
        ranks = np.argsort(np.argsort(np.abs(d))) + 1
        w_plus = int(ranks[d > 0].sum())
        assert table[w_plus] == wilcoxon_signed_rank_exact(d.tolist(), [0.0] * n).p_value


def test_rejections_match_repo_function_including_ties_and_zeros():
    fixture_rows = np.array([
        [1.0, -2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0],     # untied
        [1.0, -1.0, 2.0, 2.0, 3.0, 4.0, 5.0, 6.0],     # tied |d|
        [0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0],      # a zero difference
    ])
    for alpha in (0.0125, 0.05):
        reject, n_fallback = rejections_exact_wilcoxon(fixture_rows, alpha)
        expected = [wilcoxon_signed_rank_exact(r.tolist(), [0.0] * 8).p_value <= alpha
                    for r in fixture_rows]
        assert reject.tolist() == expected
        assert n_fallback == 2


def test_silverman_bandwidth_reference_value():
    # values 1..10: sd = 3.0276504, IQR = 7.75 - 3.25 = 4.5 -> 4.5/1.34 = 3.3582 > sd,
    # h = 0.9 * 3.0276504 * 10^(-1/5) = 2.7248854 * 0.6309573 = 1.7192864
    assert silverman_bandwidth(np.arange(1, 11)) == pytest.approx(1.7192864, abs=1e-6)


def test_smoothed_bootstrap_has_mean_zero_and_the_sample_variance():
    fixture_values = np.array([12.0, -30.5, 4.2, 25.0, -8.8, 17.1, 0.4, -14.6, 33.3, -2.0])
    draws = smoothed_bootstrap(fixture_values, (400_000,), np.random.default_rng(7))
    assert draws.mean() == pytest.approx(0.0, abs=0.1)
    assert draws.var() == pytest.approx(np.var(fixture_values, ddof=1), rel=0.01)


def test_power_without_effect_stays_at_or_below_alpha():
    rng = np.random.default_rng(11)
    estimate = simulated_power(rng.normal(0.0, 15.0, size=(20_000, 20)), shift=0.0, alpha=0.05)
    assert estimate.power <= 0.05 + 0.005
    assert estimate.n_fallback == 0
    assert estimate.wilson_lower <= estimate.power <= estimate.wilson_upper


def test_power_grows_with_the_number_of_pairs():
    rng = np.random.default_rng(12)
    small = simulated_power(rng.normal(0.0, 17.8, size=(5_000, 10)), shift=10.0, alpha=0.0125)
    large = simulated_power(rng.normal(0.0, 17.8, size=(5_000, 45)), shift=10.0, alpha=0.0125)
    assert large.power > small.power
