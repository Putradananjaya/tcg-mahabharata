"""Unit tests for experiments/llmtools/pilot_settings.py (docs/FASE_LLMTOOLS_3_SPEC.md 5.3)."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "experiments" / "llmtools"))
import pilot_settings as ps  # noqa: E402

FIXTURE_LIMIT = 16384


def row(eval_count, prompt, done="stop"):
    return {"eval_count": eval_count, "prompt_eval_count": prompt, "done_reason": done}


def fixture_run(arm, transport, think, iterations, status="complete",
                started="2026-12-15T00:00:00+00:00", completed="2026-12-15T02:30:00+00:00"):
    return {"arm": {"number": arm, "think": think}, "transport": transport, "run_seed": 70_000_000,
            "status": status, "completed_at": completed,
            "iterations": [dict(it, started_at=started if i == 0 else completed) for i, it in enumerate(iterations)]}


class TestSettingsRule:
    def test_rule_with_room_for_the_output(self):
        result = ps.settings_rule([row(16384, 5310, "length"), row(568, 2161)], FIXTURE_LIMIT)
        assert result["num_predict"] == 24576
        assert result["num_ctx"] == 7965 + 24576
        assert result["longest_output_cut_at_pilot_limit"] is True
        assert result["num_ctx_by_rule_as_written"] == 7965
        assert result["turns_stopped_by_rule_as_written"] == 2

    def test_rounds_up(self):
        result = ps.settings_rule([row(1001, 101)], FIXTURE_LIMIT)
        assert result["num_predict"] == 1502 and result["num_ctx"] == 152 + 1502
        assert result["longest_output_cut_at_pilot_limit"] is False


class TestRate:
    def test_wilson_interval(self):
        result = ps.rate(5, 35)
        assert result["rate"] == pytest.approx(5 / 35)
        assert result["wilson95"][0] == pytest.approx(0.0626, abs=1e-4)
        assert result["wilson95"][1] == pytest.approx(0.2938, abs=1e-4)


class TestRunsAndTools:
    def test_run_hours_only_complete_runs_of_the_transport(self):
        artifact = {"runs": {
            "x": fixture_run(2, "json", True, [{}]),
            "y": fixture_run(3, "native", False, [{}]),
            "z": fixture_run(4, "json", True, [{}], status="in_progress"),
        }}
        hours = ps.run_hours(artifact, "json")
        assert list(hours) == ["x"] and hours["x"]["hours"] == pytest.approx(2.5)

    def test_tool_use_counts(self):
        iterations = [{"tool_calls": [{"valid": True}, {"valid": False}], "tool_calls_not_run": [{}]},
                      {"tool_calls": [], "tool_calls_not_run": []}]
        result = ps.tool_use({"runs": {"x": fixture_run(3, "native", False, iterations)}})["x"]
        assert result["n_tool_calls"] == 2 and result["n_invalid_tool_calls"] == 1
        assert result["n_iterations_with_a_call"] == 1 and result["n_tool_calls_not_run"] == 1


class TestProjection:
    def test_days_per_option(self):
        options = {"one": {2: 2}, "none": {2: 0}}
        result = ps.projection([1.0, 1.0], [4.0, 8.0], 1.0, 24, options)
        assert result["none"]["days_mean"] == pytest.approx(1.0)
        assert result["one"]["days_mean"] == pytest.approx((24 + 2 * 6) / 24)
        assert result["one"]["days_low"] == pytest.approx((24 + 2 * 4) / 24)
        assert result["one"]["days_high"] == pytest.approx((24 + 2 * 9) / 24)

    def test_chosen_option_and_seed_plan(self):
        assert ps.CHOSEN_OPTION in ps.OPTIONS
        assert ps.OPTIONS[ps.CHOSEN_OPTION] == {2: 50, 4: 10, 6: 10}
