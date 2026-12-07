"""Unit tests for src.infrastructure.artifact_compare (Fase LLMTOOLS-0)."""
import math

import pytest

from src.infrastructure.artifact_compare import MAX_REPORTED_MISMATCHES, compare_values

TOL = 1e-9


def test_identical_values_have_no_mismatch():
    value = {"wins": 1024, "rate": 0.512, "ok": True, "name": "rs", "none": None, "xs": [1, 2.5, "a"]}
    result = compare_values(value, dict(value), TOL)
    assert result.n_mismatches == 0
    assert result.n_values == 8
    assert result.n_floats == 2
    assert result.n_floats_exact == 2
    assert result.max_float_abs_diff == 0.0


def test_float_within_tolerance_is_accepted_and_recorded():
    result = compare_values({"lower": 0.0}, {"lower": 2.7755575615628914e-17}, TOL)
    assert result.n_mismatches == 0
    assert result.n_floats_exact == 0
    assert result.max_float_abs_diff == pytest.approx(2.7755575615628914e-17)


def test_float_beyond_tolerance_is_a_mismatch():
    result = compare_values({"rate": 0.5}, {"rate": 0.5 + 1e-6}, TOL, path="cell")
    assert result.n_mismatches == 1
    assert result.mismatches[0]["path"] == "cell/rate"
    assert result.mismatches[0]["kind"] == "float"


def test_integers_must_match_exactly():
    result = compare_values({"wins": 1024}, {"wins": 1025}, TOL)
    assert result.n_mismatches == 1
    assert result.mismatches[0]["kind"] == "value"


def test_bool_never_equals_int_and_int_never_equals_float():
    assert compare_values(True, 1, TOL).n_mismatches == 1
    assert compare_values(1, 1.0, TOL).n_mismatches == 1


def test_nan_is_a_mismatch():
    assert compare_values(math.nan, math.nan, TOL).n_mismatches == 1


def test_missing_key_and_list_length_are_mismatches():
    keys = compare_values({"a": 1, "b": 2}, {"a": 1, "c": 2}, TOL)
    assert keys.n_mismatches == 1
    assert keys.mismatches[0] == {"path": "", "kind": "keys", "stored": ["b"], "rerun": ["c"]}
    length = compare_values([1, 2, 3], [1, 2], TOL)
    assert length.n_mismatches == 1
    assert length.mismatches[0]["kind"] == "length"


def test_count_is_complete_but_listed_examples_are_capped():
    n = MAX_REPORTED_MISMATCHES + 7
    result = compare_values(list(range(n)), [x + 1 for x in range(n)], TOL)
    assert result.n_mismatches == n
    assert len(result.mismatches) == MAX_REPORTED_MISMATCHES


def test_negative_tolerance_is_rejected():
    with pytest.raises(ValueError):
        compare_values(1.0, 1.0, -1.0)
