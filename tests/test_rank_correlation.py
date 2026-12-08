"""Reference-value tests of src.metrics.rank_correlation.spearman (Aturan 7)."""
import math

import pytest

from src.metrics.rank_correlation import spearman


def test_reference_value_from_the_scipy_documentation():
    # scipy.stats.spearmanr([1, 2, 3, 4, 5], [5, 6, 7, 8, 7]) -> 0.8207826816681233
    assert spearman([1, 2, 3, 4, 5], [5, 6, 7, 8, 7]) == pytest.approx(0.8207826816681233, abs=1e-12)


def test_ties_use_average_ranks_by_hand():
    # ranks x = [1, 2.5, 2.5, 4], y = [1, 2, 3, 4]: rho = 4.5 / sqrt(4.5 * 5) = 0.9486832980505138
    assert spearman([1, 2, 2, 3], [1, 2, 3, 4]) == pytest.approx(0.9486832980505138, abs=1e-12)


def test_monotone_and_reversed():
    assert spearman([1, 5, 9, 20], [0.1, 0.2, 7.0, 100.0]) == pytest.approx(1.0)
    assert spearman([1, 5, 9, 20], [4, 3, 2, 1]) == pytest.approx(-1.0)


def test_constant_sample_is_nan_and_bad_input_raises():
    assert math.isnan(spearman([1, 1, 1], [1, 2, 3]))
    with pytest.raises(ValueError):
        spearman([1, 2], [1])
    with pytest.raises(ValueError):
        spearman([1], [1])
