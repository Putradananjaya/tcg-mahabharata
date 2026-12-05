"""Unit tests for src.agents_llm.balance_designer (Fase IDEAHCI-1, Langkah 3-4).

The LLM and the evaluator are fixtures: scripted replies and a deterministic
fake evaluation keyed on rjs_karna_hp, so no Ollama server and no long
simulation is needed. All fixture data is prefixed fixture_.
"""
import json

import pytest

from src.agents_llm.balance_designer import (
    N_VALIDATE, VALIDATION_SEED_OFFSET, context_limit_reached, run_balance_designer, select_best,
)
from src.agents_llm.ollama_client import OllamaError
from src.constraints.lore import feasibility_report
from src.simulator.fitness import SMART_START

NAMES = ("SATWIKA", "RAJASIKA", "TAMASIKA")
FIXTURE_BALANCED_KARNA_HP = 100  # the fake evaluator calls exactly this value "balanced"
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
        if isinstance(reply, Exception):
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
            "balanced": deviation_pp <= 10,
            "max_cell_deviation_pp": float(deviation_pp),
            "parity_score": deviation_pp / 100.0,
        }


def run(mode, replies, **kwargs):
    llm, evaluator = FixtureLLM(replies), FixtureEvaluator()
    record = run_balance_designer(SMART_START, mode, llm, evaluator, FIXTURE_RUN_SEED,
                                  log=lambda *_: None, **kwargs)
    return record, llm, evaluator


class TestStopping:
    def test_stops_early_when_accepted(self):
        replies = [fixture_reply(rjs_karna_hp=70), fixture_reply(rjs_karna_hp=100), fixture_reply(rjs_karna_hp=100)]
        record, llm, _ = run("sim", replies)
        assert record["stop_reason"] == "accepted"
        assert record["n_iterations"] == 2
        assert len(llm.calls) == 2

    def test_never_exceeds_k_max(self):
        replies = [fixture_reply(rjs_karna_hp=70)] * 5
        record, llm, _ = run("sim", replies, k_max=3)
        assert record["stop_reason"] == "k_max_reached"
        assert len(llm.calls) == 3

    def test_balanced_but_lore_infeasible_does_not_stop(self):
        replies = [fixture_reply(rjs_karna_hp=100, stw_arjuna_pasupati_cost=2), fixture_reply(rjs_karna_hp=100)]
        record, _, _ = run("sim", replies, k_max=2)
        assert record["iterations"][0]["evaluation"]["balanced"] is True
        assert record["iterations"][0]["lore"]["feasible"] is False
        assert record["stop_reason"] == "accepted"
        assert record["n_iterations"] == 2

    def test_none_mode_calls_the_llm_once(self):
        record, llm, _ = run("none", [fixture_reply(rjs_karna_hp=70), fixture_reply(rjs_karna_hp=100)])
        assert len(llm.calls) == 1
        assert record["stop_reason"] == "single_proposal"
        assert record["n_iterations_allowed"] == 1

    def test_llm_error_is_recorded_and_stops_the_run(self):
        record, _, _ = run("sim", [fixture_reply(rjs_karna_hp=70), OllamaError("fixture timeout")])
        assert record["stop_reason"] == "llm_error"
        assert record["iterations"][1]["llm_error"] == "fixture timeout"
        assert record["selected_iteration"] == 1

    def test_unknown_mode_is_rejected(self):
        with pytest.raises(ValueError):
            run("fixture_mode", [fixture_reply()])


class TestUnusableReplies:
    def test_unusable_reply_is_not_simulated_but_counts(self):
        replies = ["fixture: not json", fixture_reply(rjs_karna_hp=999), fixture_reply(rjs_karna_hp=100)]
        record, llm, evaluator = run("sim", replies)
        first, second = record["iterations"][0], record["iterations"][1]
        assert first["validation"]["json_valid"] is False and first["evaluation"] is None
        assert second["validation"]["out_of_bounds_keys"] == ["rjs_karna_hp"] and second["evaluation"] is None
        assert record["n_iterations"] == 3
        # start evaluation + iteration 3 + final validation; nothing for the unusable replies
        assert len(evaluator.calls) == 3

    def test_errors_become_feedback(self):
        replies = [fixture_reply(rjs_karna_hp=999), fixture_reply(rjs_karna_hp=100)]
        _, llm, _ = run("sim", replies)
        assert "values outside their allowed range: rjs_karna_hp" in llm.calls[1]["prompt"]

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

    def test_opening_prompt_is_identical_across_modes(self):
        prompts = [run(mode, [fixture_reply()])[1].calls[0]["prompt"] for mode in ("none", "sim", "sim_lore")]
        assert prompts[0] == prompts[1] == prompts[2]


class TestSeeds:
    def test_every_in_loop_evaluation_uses_the_same_seed(self):
        replies = [fixture_reply(rjs_karna_hp=70), fixture_reply(rjs_karna_hp=80), fixture_reply(rjs_karna_hp=100)]
        record, _, evaluator = run("sim", replies)
        in_loop = evaluator.calls[:-1]  # last call is the final validation
        assert {call["base_seed"] for call in in_loop} == {FIXTURE_RUN_SEED}

    def test_final_validation_uses_n_validate_and_an_independent_seed(self):
        record, _, evaluator = run("sim", [fixture_reply(rjs_karna_hp=100)])
        final = evaluator.calls[-1]
        assert final["n_per_cell"] == N_VALIDATE
        assert final["base_seed"] == FIXTURE_RUN_SEED + VALIDATION_SEED_OFFSET
        assert record["validation_seed"] == FIXTURE_RUN_SEED + VALIDATION_SEED_OFFSET

    def test_llm_seed_differs_per_iteration(self):
        _, llm, _ = run("sim", [fixture_reply(rjs_karna_hp=70)] * 3, k_max=3)
        assert len({call["seed"] for call in llm.calls}) == 3


class TestDebSelection:
    @staticmethod
    def fixture_record(iteration, karna_hp, feasible, total_violation=0.0, usable=True):
        return {
            "iteration": iteration,
            "validation": {"within_bounds": usable},
            "theta": {"rjs_karna_hp": karna_hp},
            "lore": {"feasible": feasible, "total_violation": total_violation} if usable else None,
            "evaluation": {"parity_score": abs(karna_hp - 100) / 100.0} if usable else None,
        }

    def test_feasible_beats_better_balanced_infeasible(self):
        history = [self.fixture_record(1, 100, feasible=False, total_violation=1.0),
                   self.fixture_record(2, 70, feasible=True)]
        assert select_best(history)["iteration"] == 2

    def test_among_feasible_lowest_parity_score(self):
        history = [self.fixture_record(1, 70, True), self.fixture_record(2, 95, True), self.fixture_record(3, 80, True)]
        assert select_best(history)["iteration"] == 2

    def test_among_infeasible_lowest_total_violation(self):
        history = [self.fixture_record(1, 100, False, total_violation=9.0),
                   self.fixture_record(2, 70, False, total_violation=2.0)]
        assert select_best(history)["iteration"] == 2

    def test_tie_goes_to_earliest(self):
        history = [self.fixture_record(1, 90, True), self.fixture_record(2, 110, True)]
        assert select_best(history)["iteration"] == 1

    def test_unusable_never_selected(self):
        history = [self.fixture_record(1, 100, True, usable=False), self.fixture_record(2, 70, False, 5.0)]
        assert select_best(history)["iteration"] == 2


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
