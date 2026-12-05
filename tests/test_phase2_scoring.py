"""Unit tests for src.metrics.phase2_scoring (spec decision 5 and section 4).

All records are fixtures (fixture_ / FIXTURE_ prefix): small hand-made dicts
with the fields the artifacts carry; no result data is used.
"""
import pytest

from src.metrics.phase2_scoring import (
    FALLBACK_LORE,
    FALLBACK_NO_PROPOSAL,
    best_so_far_curve,
    compare_family,
    score_run,
    summarize_arm,
)

FIXTURE_REFERENCE = {"max_cell_deviation_pp": 49.8, "balanced": False}


def fixture_record(iteration, deviation, feasible=True, parity=0.5):
    return {"iteration": iteration, "usable": True,
            "lore": {"feasible": feasible, "total_violation": 0.0 if feasible else 1.0},
            "evaluation": {"max_cell_deviation_pp": deviation, "parity_score": parity}}


class TestScoreRun:
    def test_feasible_pick_keeps_its_value(self):
        score = score_run({"max_cell_deviation_pp": 8.0, "balanced": True}, True, FIXTURE_REFERENCE)
        assert score["fallback"] is None
        assert score["max_cell_deviation_pp"] == 8.0
        assert score["balanced"] is True

    def test_no_proposal_scores_the_reference(self):
        score = score_run(None, None, FIXTURE_REFERENCE)
        assert score["fallback"] == FALLBACK_NO_PROPOSAL
        assert score["max_cell_deviation_pp"] == 49.8
        assert score["raw_max_cell_deviation_pp"] is None
        assert score["balanced"] is False

    def test_lore_infeasible_pick_scores_the_reference_even_if_balanced(self):
        score = score_run({"max_cell_deviation_pp": 3.0, "balanced": True}, False, FIXTURE_REFERENCE)
        assert score["fallback"] == FALLBACK_LORE
        assert score["raw_max_cell_deviation_pp"] == 3.0
        assert score["max_cell_deviation_pp"] == 49.8
        assert score["balanced"] is False


class TestBestSoFarCurve:
    def test_tracks_the_selection_rule_and_carries_on(self):
        start = fixture_record(0, 50.0)
        evaluated = [fixture_record(1, 40.0), fixture_record(2, 45.0), fixture_record(3, 30.0)]
        assert best_so_far_curve(start, evaluated, 5) == [50.0, 40.0, 40.0, 30.0, 30.0, 30.0]

    def test_infeasible_pick_counts_as_the_start(self):
        start = fixture_record(0, 50.0)
        evaluated = [fixture_record(1, 5.0, feasible=False), fixture_record(2, 45.0)]
        # Deb: the feasible 45.0 beats the infeasible 5.0 as soon as it exists.
        assert best_so_far_curve(start, evaluated, 2) == [50.0, 50.0, 45.0]

    def test_no_evaluations(self):
        assert best_so_far_curve(fixture_record(0, 50.0), [], 2) == [50.0, 50.0, 50.0]


class TestSummaries:
    def test_summarize_arm(self):
        scores = [score_run({"max_cell_deviation_pp": v, "balanced": v <= 10}, True, FIXTURE_REFERENCE)
                  for v in (5.0, 15.0, 25.0, 35.0)] + [score_run(None, None, FIXTURE_REFERENCE)]
        summary = summarize_arm(scores)
        assert summary["n"] == 5
        assert summary["primary"]["mean"] == pytest.approx((5 + 15 + 25 + 35 + 49.8) / 5)
        assert summary["balanced"]["count"] == 1
        assert summary["selected_lore_feasible"]["count"] == 4
        assert summary["fallbacks"] == {FALLBACK_NO_PROPOSAL: 1, FALLBACK_LORE: 0}
        low, high = summary["balanced"]["wilson_95"]
        assert low < 0.2 < high

    def test_compare_family_direction_and_holm(self):
        seeds = list(range(10))
        better = {str(s): {"max_cell_deviation_pp": 10.0 + s} for s in seeds}
        worse = {str(s): {"max_cell_deviation_pp": 20.0 + 2 * s} for s in seeds}
        same = {str(s): {"max_cell_deviation_pp": 10.0 + s} for s in seeds}
        scores = {"fixture_a": better, "fixture_b": worse, "fixture_c": same}
        results = compare_family(scores, seeds, [("X1", "fixture_a", "fixture_b"), ("X2", "fixture_a", "fixture_c")])
        x1, x2 = results
        assert x1["lower_mean_deviation"] == "fixture_a"
        assert x1["n_seeds_a_lower"] == 10
        assert x1["wilcoxon_exact"]["p_value"] == pytest.approx(2 / 1024)
        assert x1["p_holm"] == pytest.approx(2 * 2 / 1024)
        assert x1["significant_holm_0_05"] is True
        assert x2["wilcoxon_exact"]["n_pairs"] == 0
        assert x2["p_holm"] == 1.0 and x2["significant_holm_0_05"] is False
