"""Unit tests for src.agents_llm.balance_designer (Fase IDEAHCI-1, design v2).

The LLM and the evaluator are fixtures: scripted replies and a deterministic
fake evaluation keyed on rjs_karna_hp, so no Ollama server and no long
simulation is needed. All fixture data is prefixed fixture_.
"""
import json

import pytest

from src.agents_llm.balance_designer import (
    N_VALIDATE, VALIDATION_SEED_OFFSET, changed_parameters, context_limit_reached,
    run_balance_designer, select_best,
)
from src.agents_llm.ollama_client import OllamaError
from src.constraints.lore import feasibility_report
from src.simulator.fitness import SMART_START

NAMES = ("SATWIKA", "RAJASIKA", "TAMASIKA")
FIXTURE_BALANCED_KARNA_HP = 100  # the fake evaluator measures deviation from this value
FIXTURE_BAND = 2                 # fake "balanced": within 2 of it (SMART_START has 90, so it is not)
FIXTURE_RUN_SEED = 777


def fixture_reply(**overrides) -> str:
    """A complete reply: SMART_START (lore-feasible on this branch) with overrides."""
    return json.dumps({"rationale": "fixture rationale", **dict(SMART_START, **overrides)})


class FixtureLLM:
    """Returns scripted replies in order and records every call."""

    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []

    def __call__(self, system, prompt, seed):
        self.calls.append({"system": system, "prompt": prompt, "seed": seed})
        reply = self.replies[len(self.calls) - 1]
        if isinstance(reply, BaseException):
            raise reply
        return {"response": reply, "prompt_eval_count": 2000, "eval_count": 400, "wall_latency_s": 0.0}


class FixtureEvaluator:
    """Deterministic fake evaluate_theta: balance depends only on rjs_karna_hp."""

    def __init__(self):
        self.calls = []

    def __call__(self, theta, n_per_cell, base_seed):
        self.calls.append({"theta": dict(theta), "n_per_cell": n_per_cell, "base_seed": base_seed})
        deviation_pp = abs(theta["rjs_karna_hp"] - FIXTURE_BALANCED_KARNA_HP)
        rate = 0.5 + deviation_pp / 100.0
        return {
            "n_per_cell": n_per_cell,
            "payoff_matrix": {f"{r}_vs_{c}": {"win_rate": rate if r != c else 0.5} for r in NAMES for c in NAMES},
            "marginal_win_rates": {name: rate for name in NAMES},
            "parity_band_pp": 10.0,
            "balanced": deviation_pp <= FIXTURE_BAND,
            "max_cell_deviation_pp": float(deviation_pp),
            "parity_score": deviation_pp / 100.0,
        }


def run(mode, replies, checkpoint_path=None, **kwargs):
    llm, evaluator = FixtureLLM(replies), FixtureEvaluator()
    record = run_balance_designer(SMART_START, mode, llm, evaluator, FIXTURE_RUN_SEED,
                                  checkpoint_path=checkpoint_path, log=lambda *_: None, **kwargs)
    return record, llm, evaluator


class TestStopping:
    def test_stops_early_when_accepted(self):
        replies = [fixture_reply(rjs_karna_hp=80), fixture_reply(rjs_karna_hp=100), fixture_reply()]
        record, llm, _ = run("sim", replies)
        assert record["stop_reason"] == "accepted"
        assert record["n_iterations"] == 2
        assert len(llm.calls) == 2

    def test_never_exceeds_k_max(self):
        record, llm, _ = run("sim", [fixture_reply(rjs_karna_hp=70)] * 5, k_max=3)
        assert record["stop_reason"] == "k_max_reached"
        assert len(llm.calls) == 3

    def test_balanced_but_lore_infeasible_does_not_stop(self):
        replies = [fixture_reply(rjs_karna_hp=100, stw_arjuna_pasupati_cost=2), fixture_reply(rjs_karna_hp=100)]
        record, _, _ = run("sim", replies, k_max=2)
        first = record["iterations"][0]
        assert first["evaluation"]["balanced"] is True and first["lore"]["feasible"] is False
        assert record["stop_reason"] == "accepted"
        assert record["n_iterations"] == 2

    def test_none_mode_calls_the_llm_once(self):
        record, llm, _ = run("none", [fixture_reply(rjs_karna_hp=70), fixture_reply(rjs_karna_hp=100)])
        assert len(llm.calls) == 1
        assert record["stop_reason"] == "single_proposal"
        assert record["n_iterations_allowed"] == 1

    def test_llm_error_leaves_the_run_incomplete(self):
        record, _, _ = run("sim", [fixture_reply(rjs_karna_hp=70), OllamaError("fixture timeout")])
        assert record["stop_reason"] == "llm_error"
        assert record["status"] == "in_progress"
        assert record["iterations"][1]["llm_error"] == "fixture timeout"

    def test_unknown_mode_is_rejected(self):
        with pytest.raises(ValueError):
            run("fixture_mode", [fixture_reply()])


class TestChangeLimit:
    def test_counts_changes_against_the_anchor(self):
        assert changed_parameters(dict(SMART_START, rjs_karna_hp=95), SMART_START) == {"rjs_karna_hp": [90, 95]}

    def test_more_than_max_changes_is_unusable_and_not_simulated(self):
        many = {k: SMART_START[k] + 1 for k in ("rjs_karna_hp", "rjs_karna_dmg", "rjs_balarama_hp",
                                                 "tms_sengkuni_hp", "tms_duryodana_hp", "stw_arjuna_hp")}
        record, llm, evaluator = run("sim", [fixture_reply(**many), fixture_reply(rjs_karna_hp=100)])
        first = record["iterations"][0]
        assert first["validation"]["within_bounds"] is True
        assert first["n_changes"] == 6 and first["usable"] is False and first["evaluation"] is None
        assert "it changed 6 parameters" in llm.calls[1]["prompt"]
        assert len(evaluator.calls) == 3  # start + iteration 2 + final validation

    def test_exactly_max_changes_is_usable(self):
        five = {k: SMART_START[k] + 1 for k in ("rjs_karna_dmg", "rjs_balarama_hp", "tms_sengkuni_hp",
                                                 "tms_duryodana_hp", "stw_arjuna_hp")}
        record, _, _ = run("sim", [fixture_reply(**five)], k_max=1)
        assert record["iterations"][0]["usable"] is True

    def test_next_proposal_starts_from_the_best_so_far(self):
        # iteration 1 beats SMART_START (karna 95: dev 5 < 10) -> anchor for iteration 2; iteration 2
        # is counted against it, so moving karna 95 -> 100 is ONE change, not compared to SMART_START.
        replies = [fixture_reply(rjs_karna_hp=95), fixture_reply(rjs_karna_hp=100)]
        record, llm, _ = run("sim", replies)
        second = record["iterations"][1]
        assert second["anchor_iteration"] == 1
        assert second["changes"] == {"rjs_karna_hp": [95, 100]}
        assert "Start from your best proposal so far (Proposal 1)" in llm.calls[1]["prompt"]

    def test_worse_proposal_does_not_become_the_anchor(self):
        # SMART_START has karna 90 (dev 10); a proposal with karna 70 (dev 30) is worse.
        record, llm, _ = run("sim", [fixture_reply(rjs_karna_hp=70), fixture_reply(rjs_karna_hp=101)], k_max=2)
        assert record["iterations"][1]["anchor_iteration"] == 0
        assert "None of your proposals is better than the current parameters yet." in llm.calls[1]["prompt"]


class TestUnusableReplies:
    def test_invalid_replies_are_not_simulated_but_count(self):
        replies = ["fixture: not json", fixture_reply(rjs_karna_hp=999), fixture_reply(rjs_karna_hp=100)]
        record, llm, evaluator = run("sim", replies)
        first, second = record["iterations"][0], record["iterations"][1]
        assert first["validation"]["json_valid"] is False and first["evaluation"] is None
        assert second["validation"]["out_of_bounds_keys"] == ["rjs_karna_hp"] and second["evaluation"] is None
        assert record["n_iterations"] == 3
        assert len(evaluator.calls) == 3  # start + iteration 3 + final validation

    def test_no_usable_reply_means_nothing_selected(self):
        record, _, _ = run("sim", ["fixture: not json"] * 2, k_max=2)
        assert record["selected_iteration"] is None
        assert record["final_validation"] is None


class TestFeedbackByMode:
    def test_sim_feedback_has_no_lore_but_sim_lore_does(self):
        replies = [fixture_reply(rjs_karna_hp=70, stw_arjuna_pasupati_cost=2), fixture_reply(rjs_karna_hp=100)]
        _, llm_sim, _ = run("sim", replies)
        _, llm_lore, _ = run("sim_lore", replies)
        assert "Lore constraints violated" not in llm_sim.calls[1]["prompt"]
        assert "Lore constraints violated" in llm_lore.calls[1]["prompt"]

    def test_opening_prompt_is_identical_for_the_revising_modes(self):
        sim = run("sim", [fixture_reply()], k_max=1)[1].calls[0]["prompt"]
        sim_lore = run("sim_lore", [fixture_reply()], k_max=1)[1].calls[0]["prompt"]
        assert sim == sim_lore


class TestSeeds:
    def test_every_in_loop_evaluation_uses_the_same_seed(self):
        replies = [fixture_reply(rjs_karna_hp=70), fixture_reply(rjs_karna_hp=80), fixture_reply(rjs_karna_hp=100)]
        _, _, evaluator = run("sim", replies)
        assert {call["base_seed"] for call in evaluator.calls[:-1]} == {FIXTURE_RUN_SEED}

    def test_final_validation_uses_n_validate_and_an_independent_seed(self):
        record, _, evaluator = run("sim", [fixture_reply(rjs_karna_hp=100)])
        assert evaluator.calls[-1]["n_per_cell"] == N_VALIDATE
        assert evaluator.calls[-1]["base_seed"] == FIXTURE_RUN_SEED + VALIDATION_SEED_OFFSET
        assert record["validation_seed"] == FIXTURE_RUN_SEED + VALIDATION_SEED_OFFSET

    def test_llm_seed_differs_per_iteration(self):
        _, llm, _ = run("sim", [fixture_reply(rjs_karna_hp=70)] * 3, k_max=3)
        assert len({call["seed"] for call in llm.calls}) == 3


class TestDebSelection:
    @staticmethod
    def fixture_record(iteration, max_dev, parity, feasible, total_violation=0.0, usable=True):
        return {
            "iteration": iteration,
            "usable": usable,
            "theta": {"fixture": iteration},
            "lore": {"feasible": feasible, "total_violation": total_violation} if usable else None,
            "evaluation": {"max_cell_deviation_pp": max_dev, "parity_score": parity} if usable else None,
        }

    def test_feasible_beats_better_balanced_infeasible(self):
        history = [self.fixture_record(1, 5.0, 0.01, feasible=False, total_violation=1.0),
                   self.fixture_record(2, 40.0, 0.9, feasible=True)]
        assert select_best(history)["iteration"] == 2

    def test_among_feasible_smallest_worst_deviation_beats_lower_parity(self):
        # the pilot case: 100/0 in one matchup (dev 50, parity 0.67) vs every matchup ~34 off (parity 0.75)
        history = [self.fixture_record(1, 50.0, 0.67, True), self.fixture_record(2, 33.6, 0.75, True)]
        assert select_best(history)["iteration"] == 2

    def test_parity_breaks_ties_on_worst_deviation(self):
        history = [self.fixture_record(1, 20.0, 0.5, True), self.fixture_record(2, 20.0, 0.3, True)]
        assert select_best(history)["iteration"] == 2

    def test_among_infeasible_lowest_total_violation(self):
        history = [self.fixture_record(1, 1.0, 0.1, False, total_violation=9.0),
                   self.fixture_record(2, 30.0, 0.5, False, total_violation=2.0)]
        assert select_best(history)["iteration"] == 2

    def test_full_tie_goes_to_earliest(self):
        history = [self.fixture_record(1, 20.0, 0.4, True), self.fixture_record(2, 20.0, 0.4, True)]
        assert select_best(history)["iteration"] == 1

    def test_unusable_never_selected(self):
        history = [self.fixture_record(1, 0.0, 0.0, True, usable=False),
                   self.fixture_record(2, 30.0, 0.5, False, total_violation=5.0)]
        assert select_best(history)["iteration"] == 2


class TestCheckpointResume:
    def test_stop_and_resume_gives_the_same_result_as_one_session(self, tmp_path):
        replies = [fixture_reply(rjs_karna_hp=70), fixture_reply(rjs_karna_hp=80), fixture_reply(rjs_karna_hp=100)]
        uninterrupted, _, _ = run("sim", replies)

        checkpoint = tmp_path / "fixture_run.json"
        with pytest.raises(KeyboardInterrupt):
            run("sim", replies[:2] + [KeyboardInterrupt()], checkpoint_path=checkpoint)
        saved = json.loads(checkpoint.read_text())
        assert saved["status"] == "in_progress" and len(saved["iterations"]) == 2

        resumed, llm, _ = run("sim", replies[2:], checkpoint_path=checkpoint)
        assert len(llm.calls) == 1                      # only the missing iteration
        assert llm.calls[0]["seed"] == FIXTURE_RUN_SEED + 3
        assert resumed["status"] == "complete"
        assert resumed["sessions"][1]["resumed_from_iteration"] == 3
        assert [r["theta"] for r in resumed["iterations"]] == [r["theta"] for r in uninterrupted["iterations"]]
        assert resumed["selected_iteration"] == uninterrupted["selected_iteration"]

    def test_failed_call_is_logged_as_interruption_and_retried(self, tmp_path):
        checkpoint = tmp_path / "fixture_run.json"
        run("sim", [fixture_reply(rjs_karna_hp=70), OllamaError("fixture: laptop slept")], checkpoint_path=checkpoint)
        resumed, llm, _ = run("sim", [fixture_reply(rjs_karna_hp=100)], checkpoint_path=checkpoint)
        assert resumed["interruptions"][0]["iteration"] == 2
        assert resumed["interruptions"][0]["llm_error"] == "fixture: laptop slept"
        assert resumed["iterations"][1]["iteration"] == 2 and "llm_error" not in resumed["iterations"][1]
        assert resumed["stop_reason"] == "accepted"

    def test_complete_checkpoint_is_returned_without_new_calls(self, tmp_path):
        checkpoint = tmp_path / "fixture_run.json"
        first, _, _ = run("sim", [fixture_reply(rjs_karna_hp=100)], checkpoint_path=checkpoint)
        again, llm, evaluator = run("sim", [], checkpoint_path=checkpoint)
        assert again == first and llm.calls == [] and evaluator.calls == []

    def test_checkpoint_with_other_settings_is_refused(self, tmp_path):
        checkpoint = tmp_path / "fixture_run.json"
        run("sim", [fixture_reply(rjs_karna_hp=100)], checkpoint_path=checkpoint)
        with pytest.raises(ValueError):
            run("sim_lore", [fixture_reply()], checkpoint_path=checkpoint)


class TestContextGuard:
    def test_flags_when_prompt_plus_output_exceeds_window(self):
        assert context_limit_reached(11300, num_ctx=12288, num_predict=1024) is True
        assert context_limit_reached(11264, num_ctx=12288, num_predict=1024) is False
        assert context_limit_reached(None) is False

    def test_run_stops_when_the_guard_trips(self):
        class LongPromptLLM(FixtureLLM):
            def __call__(self, system, prompt, seed):
                out = super().__call__(system, prompt, seed)
                out["prompt_eval_count"] = 12000
                return out
        llm, evaluator = LongPromptLLM([fixture_reply(rjs_karna_hp=70)] * 3), FixtureEvaluator()
        record = run_balance_designer(SMART_START, "sim", llm, evaluator, FIXTURE_RUN_SEED, log=lambda *_: None)
        assert record["stop_reason"] == "context_limit_reached"
        assert record["n_iterations"] == 1


def test_fixture_reply_is_lore_feasible_by_default():
    # The stopping tests rely on SMART_START satisfying all 18 lore constraints.
    theta = {k: v for k, v in json.loads(fixture_reply()).items() if k != "rationale"}
    assert feasibility_report(theta)["feasible"] is True
