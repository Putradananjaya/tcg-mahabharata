"""Unit tests for the pure parts of experiments/llmtools/pilot.py (docs/FASE_LLMTOOLS_3_SPEC.md 4-5)."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "experiments" / "llmtools"))
import pilot  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_llmtools_tool_designer import call, propose, run  # noqa: E402

SEED_1, SEED_2 = 70_000_000, 70_200_000


class TestPlans:
    def test_stage_a_alternates_the_transport_order(self):
        assert pilot.stage_a_plan() == [(3, "json", SEED_1), (3, "native", SEED_1),
                                        (3, "native", SEED_2), (3, "json", SEED_2)]

    def test_stage_b_is_arm_2_then_arm_4(self):
        assert pilot.stage_b_plan(SEED_1, "native") == [(2, "native", SEED_1), (4, "native", SEED_1)]

    def test_run_stem_names_stage_arm_transport_seed(self):
        assert pilot.run_stem("A", 3, "json", SEED_1) == \
            "stageA_arm3_mechanics_calculator_think_off_json_seed70000000"


def summary(transport, n_turns, failures) -> dict:
    return {"transport": transport, "n_turns": n_turns, "n_format_failures": failures}


class TestCompareTransports:
    def test_lower_rate_is_chosen(self):
        result = pilot.compare_transports([summary("json", 30, 3), summary("json", 30, 0),
                                           summary("native", 40, 2), summary("native", 20, 0)])
        assert result["per_transport"]["json"]["n_format_failures"] == 3
        assert result["per_transport"]["native"]["n_turns"] == 60
        assert result["chosen_transport"] == "native" and not result["tie"]

    def test_exact_tie_goes_to_json(self):
        result = pilot.compare_transports([summary("json", 30, 3), summary("native", 60, 6)])
        assert result["tie"] and result["chosen_transport"] == "json"

    def test_wilson_interval_is_reported(self):
        row = pilot.compare_transports([summary("json", 20, 0), summary("native", 20, 20)])["per_transport"]
        assert row["json"]["rate"] == 0.0 and row["json"]["wilson95"][0] == 0.0
        assert 0.0 < row["json"]["wilson95"][1] < 0.2
        assert row["native"]["wilson95"][1] == 1.0


class TestCheckServer:
    def test_expected_version_and_build_pass(self):
        pilot.check_server(pilot.EXPECTED_OLLAMA_VERSION, {"digest": pilot.EXPECTED_MODEL_ID + "0" * 52})

    def test_other_version_model_or_build_stops(self):
        with pytest.raises(SystemExit, match="0.40.21"):
            pilot.check_server("0.41.0", {"digest": pilot.EXPECTED_MODEL_ID})
        with pytest.raises(SystemExit, match="not pulled"):
            pilot.check_server(pilot.EXPECTED_OLLAMA_VERSION, None)
        with pytest.raises(SystemExit, match="digest"):
            pilot.check_server(pilot.EXPECTED_OLLAMA_VERSION, {"digest": "d63f830f28d5"})


class TestRunSummary:
    def test_counts_turns_failures_and_tool_calls(self):
        record, _, _ = run(3, "json", ["not json", call(no_such_parameter=1), call(rjs_karna_hp=95),
                                       propose(rjs_karna_hp=100)])
        result = pilot.run_summary(record)
        assert result["arm"] == 3 and result["transport"] == "json" and result["status"] == "complete"
        assert result["n_iterations"] == 2 and result["n_turns"] == 4
        assert result["n_format_failures"] == 1 and result["n_unreadable"] == 1
        assert result["n_tool_calls_per_iteration"] == [0, 2] and result["n_invalid_tool_calls"] == 1
        assert result["n_usable"] == 1 and result["llm_time_s"] == pytest.approx(2.0)
        assert result["max_prompt_eval_count"] == 2000 and result["max_thinking_chars"] == 0
        assert result["max_cell_deviation_pp"] == 0.0 and result["balanced"] is True
