"""Unit tests for src.optim.ideahci_baselines (Fase IDEAHCI-2, step 2).

The evaluator is a fixture: a deterministic fake balance measure keyed on two
parameters, so no simulation runs. Lore checks are the real
src.constraints.lore. All fixture data is prefixed fixture_ / FIXTURE_.
Acceptance list: docs/FASE_IDEAHCI_2_SPEC.md section 5, step 2.
"""
import random

import pytest

from src.agents_llm.balance_designer import MAX_CHANGES, N_FEEDBACK, select_best, selection_key
from src.constraints.lore import feasibility_report
from src.optim.ideahci_baselines import (
    ARMS,
    local_move,
    run_baseline,
    select_within_budget,
)
from src.simulator.fitness import BOUNDS, SMART_START

FIXTURE_RUN_SEED = 4242
FIXTURE_RNG_SEED = 4243
FIXTURE_TARGET = {"rjs_karna_hp": 100, "stw_yudhistira_hp": 110}
FULL_BUDGET = {"rs": 100, "rls": 100, "nsga2": 99}


class FixtureEvaluator:
    """Fake evaluate_theta: deviation = weighted distance to FIXTURE_TARGET; records calls."""

    def __init__(self, balanced_within=None, disturb_global_random=False, assert_feasible=True):
        self.balanced_within = balanced_within
        self.disturb_global_random = disturb_global_random
        self.assert_feasible = assert_feasible
        self.calls = []

    def __call__(self, theta, n_per_cell, base_seed):
        if self.assert_feasible:
            assert feasibility_report(theta)["feasible"], "a lore-infeasible candidate was simulated"
        self.calls.append({"theta": dict(theta), "n_per_cell": n_per_cell, "base_seed": base_seed})
        if self.disturb_global_random:
            # The simulator re-seeds the global RNG for every game; imitate that.
            random.seed(len(self.calls) * 7919)
            random.random()
        deviation = sum(abs(theta[k] - v) for k, v in FIXTURE_TARGET.items())
        balanced = self.balanced_within is not None and deviation <= self.balanced_within
        return {"max_cell_deviation_pp": float(deviation), "parity_score": deviation / 100.0,
                "balanced": balanced}


def fixture_run(arm, budget=None, **kwargs):
    evaluator = kwargs.pop("evaluator", None) or FixtureEvaluator()
    record = run_baseline(arm, SMART_START, evaluator, FIXTURE_RUN_SEED, kwargs.pop("rng_seed", FIXTURE_RNG_SEED),
                          budget if budget is not None else FULL_BUDGET[arm], **kwargs)
    return record, evaluator


def _trace(record):
    return [(c["theta"], c["evaluation"]) for c in record["candidates"]]


class TestProtocol:
    @pytest.mark.parametrize("arm", ARMS)
    def test_lore_infeasible_candidates_are_never_simulated(self, arm):
        record, evaluator = fixture_run(arm)  # the evaluator asserts feasibility on every call
        assert len(evaluator.calls) == record["n_evaluations"] + 1  # + the free start evaluation
        assert all(c["lore"]["feasible"] for c in record["candidates"])

    def test_random_search_does_redraw(self):
        record, _ = fixture_run("rs")
        assert sum(c["draws"] for c in record["candidates"]) > record["n_evaluations"]

    @pytest.mark.parametrize("arm", ARMS)
    def test_evaluation_count_equals_budget(self, arm):
        record, _ = fixture_run(arm)
        assert record["n_evaluations"] == FULL_BUDGET[arm]
        assert record["stop_reason"] == "budget_exhausted"

    @pytest.mark.parametrize("arm", ARMS)
    def test_common_random_numbers_and_feedback_size(self, arm):
        record, evaluator = fixture_run(arm)
        assert {c["base_seed"] for c in evaluator.calls} == {FIXTURE_RUN_SEED}
        assert {c["n_per_cell"] for c in evaluator.calls} == {N_FEEDBACK}
        assert record["eval_seed"] == FIXTURE_RUN_SEED

    @pytest.mark.parametrize("arm", ("rs", "rls"))
    def test_budget_10_is_the_prefix_of_budget_100(self, arm):
        small, _ = fixture_run(arm, budget=10)
        large, _ = fixture_run(arm, budget=100)
        assert _trace(small) == _trace(large)[:10]
        assert select_within_budget(large, 10)["iteration"] == small["selected_iteration"]

    @pytest.mark.parametrize("arm", ARMS)
    def test_independent_of_the_global_random_module(self, arm):
        plain, _ = fixture_run(arm)
        disturbed, _ = fixture_run(arm, evaluator=FixtureEvaluator(disturb_global_random=True))
        assert _trace(plain) == _trace(disturbed)

    @pytest.mark.parametrize("arm", ARMS)
    def test_deterministic_given_seeds(self, arm):
        first, _ = fixture_run(arm)
        again, _ = fixture_run(arm)
        other, _ = fixture_run(arm, rng_seed=FIXTURE_RNG_SEED + 1)
        assert _trace(first) == _trace(again)
        assert _trace(first) != _trace(other)

    @pytest.mark.parametrize("arm", ARMS)
    def test_selection_uses_the_designer_rule_and_never_the_start(self, arm):
        record, _ = fixture_run(arm)
        expected = min(record["candidates"], key=selection_key)
        assert record["selected_iteration"] == expected["iteration"]
        assert record["selected_iteration"] == select_best(record["candidates"])["iteration"]
        assert record["selected_iteration"] >= 1

    @pytest.mark.parametrize("arm", ARMS)
    def test_stops_when_a_candidate_is_feasible_and_balanced(self, arm):
        record, _ = fixture_run(arm, evaluator=FixtureEvaluator(balanced_within=10))
        assert record["stop_reason"] == "accepted"
        assert record["n_evaluations"] < FULL_BUDGET[arm]
        assert record["candidates"][-1]["evaluation"]["balanced"]
        assert not any(c["evaluation"]["balanced"] for c in record["candidates"][:-1])

    @pytest.mark.parametrize("arm", ARMS)
    def test_draw_limit_stops_without_a_substitute(self, arm):
        never_feasible = lambda theta: {"feasible": theta is SMART_START, "total_violation": 1.0,
                                        "violated": ["fixture"], "n_satisfied": 17}
        record, evaluator = fixture_run(arm, max_draws=5, lore_check=never_feasible,
                                        evaluator=FixtureEvaluator(assert_feasible=False))
        assert record["stop_reason"] == "draw_limit_reached"
        assert record["n_evaluations"] == 0
        assert record["selected_iteration"] is None
        assert len(evaluator.calls) == 1  # only the start

    def test_unknown_arm_is_rejected(self):
        with pytest.raises(ValueError):
            run_baseline("fixture_arm", SMART_START, FixtureEvaluator(), 1, 2, 10)


class TestRandomLocalSearch:
    def test_moves_from_the_best_so_far_with_one_to_max_changes(self):
        record, _ = fixture_run("rls")
        seen = [record["start"]]
        for candidate in record["candidates"]:
            anchor = select_best(seen)
            assert candidate["anchor_iteration"] == anchor["iteration"]
            assert 1 <= candidate["n_changes"] <= MAX_CHANGES
            for key, (old, new) in candidate["changes"].items():
                assert old == anchor["theta"][key] and new != old
                assert BOUNDS[key][0] <= new <= BOUNDS[key][1]
            seen.append(candidate)

    def test_local_move_on_a_two_value_parameter_flips_it(self):
        fixture_bounds = {"fixture_a": (1, 2)}
        rng = random.Random(0)
        assert local_move(rng, {"fixture_a": 1}, fixture_bounds, 1) == {"fixture_a": 2}
        assert local_move(rng, {"fixture_a": 2}, fixture_bounds, 1) == {"fixture_a": 1}


class TestNsga2:
    def test_generation_sizes(self):
        record, _ = fixture_run("nsga2")
        by_generation = {}
        for candidate in record["candidates"]:
            by_generation[candidate["generation"]] = by_generation.get(candidate["generation"], 0) + 1
        assert by_generation == {0: 9, **{g: 10 for g in range(1, 10)}}

    def test_all_offspring_stay_within_bounds(self):
        record, _ = fixture_run("nsga2")
        for candidate in record["candidates"]:
            for key, (low, high) in BOUNDS.items():
                assert low <= candidate["theta"][key] <= high
