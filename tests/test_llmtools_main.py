"""Unit tests for the main experiment (docs/FASE_LLMTOOLS_4_SPEC.md): blocks, health, runner checks, merge.

Runs are made with the fixtures of tests/test_llmtools_tool_designer.py (scripted
LLM replies, fake evaluator); no Ollama, no simulation.
"""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "experiments" / "llmtools"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import main  # noqa: E402
import main_merge  # noqa: E402
import main_status  # noqa: E402
from test_llmtools_tool_designer import call, propose, run  # noqa: E402

from src.infrastructure import llmtools_blocks as blocks  # noqa: E402
from src.infrastructure import llmtools_health as health  # noqa: E402
from src.infrastructure.llmtools_seeds import main_seeds  # noqa: E402

SEEDS = main_seeds()
FIXTURE_SETTINGS = {"main_experiment_seeds": {str(a): (SEEDS[:10] if a in (4, 6) else SEEDS)
                                              for a in (1, 2, 3, 4, 5, 6)}}
PLAN = blocks.seeds_by_arm(FIXTURE_SETTINGS)
OUTCOME_KEYS = ("max_cell_deviation_pp", "balanced", "lore", "selected_iteration", "final_validation",
                "accepted", "evaluation")


class TestBlocks:
    def test_seed_and_arms_of_each_block(self):
        assert blocks.n_blocks() == 50
        assert blocks.seed_of_block(1) == 50_000_000 and blocks.seed_of_block(50) == 59_800_000
        assert blocks.arms_of_block(1, PLAN) == [1, 3, 5, 2, 4, 6]
        assert blocks.arms_of_block(10, PLAN) == [1, 3, 5, 2, 4, 6]
        assert blocks.arms_of_block(11, PLAN) == [1, 3, 5, 2]
        assert sum(len(blocks.arms_of_block(b, PLAN)) for b in range(1, 51)) == 220
        with pytest.raises(ValueError):
            blocks.seed_of_block(51)

    def test_seed_plan_must_be_a_prefix_of_the_main_seeds(self):
        bad = {"main_experiment_seeds": dict(FIXTURE_SETTINGS["main_experiment_seeds"], **{"4": SEEDS[1:11]})}
        with pytest.raises(ValueError, match="first 10"):
            blocks.seeds_by_arm(bad)
        with pytest.raises(ValueError, match="cover arms"):
            blocks.seeds_by_arm({"main_experiment_seeds": {"1": SEEDS}})

    def test_timeout_rule(self):
        turns = [{"eval_count": 100, "eval_duration_s": 50.0, "wall_latency_s": 60.0},
                 {"eval_count": 300, "eval_duration_s": 100.0, "wall_latency_s": 130.0}]
        # slowest 2 tok/s, longest non-generation part 30 s: 1.5 x (1000 / 2 + 30) = 795
        assert blocks.call_timeout_s(turns, 1000) == 795

    def test_settings_from_the_pilot_artifacts(self):
        results = ROOT / "results" / "llmtools"
        settings = main.main_settings(json.loads((results / "pilot_settings.json").read_text()),
                                      [json.loads((results / f"pilot_stage_{s}.json").read_text()) for s in "ab"])
        assert settings == {"transport": "json", "num_predict": 24576, "num_ctx": 32541, "timeout_s": 14524,
                            "temperature": 0.7, "keep_alive": "10m"}


def fixture_record(arm=3, seed=SEEDS[0], replies=None):
    record, _, _ = run(arm, "json", replies or [call(rjs_karna_hp=95), propose(rjs_karna_hp=100)])
    record["run_seed"] = seed
    return record


class TestHealth:
    def test_summary_has_no_outcomes(self):
        summary = health.technical_summary(fixture_record())
        assert not any(key in summary for key in OUTCOME_KEYS)
        assert summary["stop"] == "finished" and summary["n_tool_calls"] == 1
        line = health.format_line(summary)
        assert "max_dev" not in line and "balanced" not in line and "accepted" not in line

    def test_flags(self):
        summary = health.technical_summary(fixture_record(replies=["not json"] + [propose()] * 9))
        longest = {False: 0.5, True: 10.0}
        assert health.flags(summary, longest) == ["1 format failure(s) not cut at the limit"]
        summary = dict(summary, n_format_failures_other=0, n_interruptions=2, context_limit_reached=True, hours=1.5)
        assert health.flags(summary, longest) == ["2 interruptions", "context limit reached",
                                                  "run took 1.5 h (> 1.0 h)"]

    def test_remaining_hours_from_finished_runs_or_pilot(self):
        pilot = {"timing": {"run_hours": {"a": {"think": False, "hours": 1.0}, "b": {"think": True, "hours": 8.0}}}}
        done = [{"think": False, "hours": 2.0}]
        assert health.remaining_hours(done, {False: 3, True: 2}, pilot) == pytest.approx(3 * 2.0 + 2 * 8.0)


class TestRunnerChecks:
    def test_blocks_run_in_order(self):
        main.check_order(1, {})
        main.check_order(3, {1: {}, 2: {}})
        with pytest.raises(SystemExit, match="Block 2 is not complete"):
            main.check_order(3, {1: {}})

    def test_guard_must_match_every_block(self):
        guard = {"model": "m", "settings": {"num_ctx": 1}}
        main.check_guards({1: {"guard": dict(guard)}}, guard)
        with pytest.raises(SystemExit, match="settings differ"):
            main.check_guards({1: {"guard": {"model": "m", "settings": {"num_ctx": 2}}}}, guard)

    def test_existing_blocks_and_names(self, tmp_path):
        (tmp_path / "block_02.json").write_text(json.dumps({"block": 2}))
        assert main.existing_blocks(tmp_path) == {2: {"block": 2}}
        assert main.run_stem(1, 5, SEEDS[0]) == "block01_arm5_surrogate_think_off_seed50000000"


def fixture_block(block, guard=None, drop_arm=None, incomplete=False):
    seed = blocks.seed_of_block(block)
    arms = blocks.arms_of_block(block, PLAN)
    runs = {}
    for arm in arms:
        if arm == drop_arm:
            continue
        record = fixture_record(arm=3, seed=seed)
        record["arm"] = dict(record["arm"], number=arm)
        if incomplete:
            record["status"] = "in_progress"
        runs[main.run_stem(block, arm, seed)] = record
    return {"block": block, "run_seed": seed, "arms": arms, "guard": guard or {"g": 1}, "runs": runs}


class TestMerge:
    def test_merges_runs_in_block_and_arm_order(self):
        merged = main_merge.merge({1: fixture_block(1), 2: fixture_block(2)}, PLAN, [1, 2])
        assert [(r["block"], r["arm"]) for r in merged["runs"]] == [(1, a) for a in (1, 3, 5, 2, 4, 6)] + \
            [(2, a) for a in (1, 3, 5, 2, 4, 6)]
        first = merged["runs"][0]
        assert first["final_validation"] is not None and first["iterations"][0]["n_tool_calls"] == 1
        assert set(merged["blocks"]) == {"1", "2"}

    def test_refuses_missing_block_other_guard_missing_run_or_incomplete_run(self):
        with pytest.raises(SystemExit, match="missing"):
            main_merge.merge({1: fixture_block(1)}, PLAN, [1, 2])
        with pytest.raises(SystemExit, match="another guard"):
            main_merge.merge({1: fixture_block(1), 2: fixture_block(2, guard={"g": 2})}, PLAN, [1, 2])
        with pytest.raises(SystemExit, match="runs differ"):
            main_merge.merge({1: fixture_block(1, drop_arm=6)}, PLAN, [1])
        with pytest.raises(SystemExit, match="not complete"):
            main_merge.merge({1: fixture_block(1, incomplete=True)}, PLAN, [1])


class TestStatus:
    def test_reports_finished_and_remaining_runs(self, tmp_path):
        block_dir, checkpoint_dir = tmp_path / "main", tmp_path / "checkpoints"
        block_dir.mkdir()
        checkpoint_dir.mkdir()
        (block_dir / "block_01.json").write_text(json.dumps(fixture_block(1)))
        stem = main.run_stem(2, 1, blocks.seed_of_block(2))
        (checkpoint_dir / f"{stem}.json").write_text(json.dumps(fixture_record(seed=blocks.seed_of_block(2))))
        pilot = {"timing": {"run_hours": {"a": {"think": False, "hours": 1.0}, "b": {"think": True, "hours": 8.0}}}}
        lines = []
        result = main_status.report(main_status.collect(PLAN, block_dir, checkpoint_dir), pilot, block_dir,
                                    log=lines.append)
        assert result["blocks_complete"] == 1 and result["runs_complete"] == 7 and result["runs"] == 220
        text = "\n".join(lines)
        assert "Block 01 (seed 50000000): complete" in text and "Block 02 (seed 50200000): running" in text
        assert "max_dev" not in text and "balanced" not in text
