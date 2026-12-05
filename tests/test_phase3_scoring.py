"""Unit tests for src.metrics.phase3_scoring (spec 1). Records are fixtures."""
import pytest

from src.metrics.phase3_scoring import (
    aggregate_run,
    claim_direction_correct,
    claim_value_correct,
    score_iteration,
)

FIXTURE_THETA = {"rjs_karna_hp": 95, "rjs_karna_dmg": 60, "stw_arjuna_hp": 80}
FIXTURE_CHANGES = {"rjs_karna_hp": [90, 95], "stw_arjuna_hp": [110, 80]}


def claim(parameter, direction, value=None):
    return {"parameter": parameter, "direction": direction, "value": value}


class TestClaims:
    def test_direction(self):
        assert claim_direction_correct(claim("rjs_karna_hp", "naik"), FIXTURE_CHANGES, FIXTURE_THETA)
        assert not claim_direction_correct(claim("rjs_karna_hp", "turun"), FIXTURE_CHANGES, FIXTURE_THETA)
        # a claimed change of a parameter that did not change is wrong
        assert not claim_direction_correct(claim("rjs_karna_dmg", "naik"), FIXTURE_CHANGES, FIXTURE_THETA)

    def test_direction_from_value_alone(self):
        assert claim_direction_correct(claim("stw_arjuna_hp", "-", 80), FIXTURE_CHANGES, FIXTURE_THETA)
        assert not claim_direction_correct(claim("stw_arjuna_hp", "-", 120), FIXTURE_CHANGES, FIXTURE_THETA)
        assert not claim_direction_correct(claim("stw_arjuna_hp", "-"), FIXTURE_CHANGES, FIXTURE_THETA)

    def test_value(self):
        assert claim_value_correct(claim("rjs_karna_hp", "naik", 95), FIXTURE_CHANGES, FIXTURE_THETA) is True
        assert claim_value_correct(claim("rjs_karna_hp", "naik", 100), FIXTURE_CHANGES, FIXTURE_THETA) is False
        assert claim_value_correct(claim("rjs_karna_dmg", "naik", 60), FIXTURE_CHANGES, FIXTURE_THETA) is False
        assert claim_value_correct(claim("rjs_karna_hp", "naik"), FIXTURE_CHANGES, FIXTURE_THETA) is None


def fixture_record(deviation=20.0, violated=()):
    return {"iteration": 3, "changes": FIXTURE_CHANGES, "theta": FIXTURE_THETA,
            "lore": {"violated": list(violated)}, "evaluation": {"max_cell_deviation_pp": deviation}}


class TestScoreAndAggregate:
    def test_score_iteration(self):
        reader = {"change": [claim("rjs_karna_hp", "naik", 95), claim("rjs_karna_dmg", "naik")],
                  "lore": ["L1", "L8"], "n_unspecific": 2}
        s = score_iteration(fixture_record(deviation=20.0, violated=["L8"]), 25.0, reader)
        assert (s["n_change_claims"], s["n_direction_correct"]) == (2, 1)
        assert (s["n_value_claims"], s["n_value_correct"]) == (1, 1)
        assert (s["n_actual_changes"], s["n_changes_named"]) == (2, 1)
        assert (s["n_lore_claims"], s["n_lore_correct"]) == (2, 1)
        assert s["improved"] is True
        assert score_iteration(fixture_record(deviation=25.0), 25.0, reader)["improved"] is False

    def test_aggregate_pools_items_and_leaves_empty_proportions_undefined(self):
        empty = {"change": [], "lore": [], "n_unspecific": 0}
        with_claim = {"change": [claim("rjs_karna_hp", "naik")], "lore": [], "n_unspecific": 1}
        scores = [score_iteration(fixture_record(10.0), 20.0, with_claim),
                  score_iteration(fixture_record(30.0), 20.0, empty)]
        run = aggregate_run(scores)
        assert run["n_proposals"] == 2
        assert run["q1_direction_accuracy"] == 1.0
        assert run["q1_value_accuracy"] is None
        assert run["q1_coverage"] == pytest.approx(1 / 4)
        assert run["q1_unspecific_per_proposal"] == pytest.approx(0.5)
        assert run["q2_lore_claim_accuracy"] is None
        assert run["q3_improved_share"] == pytest.approx(0.5)
