"""Unit tests for src.agents_llm.prompts (Fase IDEAHCI-1, Langkah 2)."""
import hashlib
import json
from pathlib import Path

import pytest

from src.agents_llm.prompts import (
    SYSTEM_PROMPT, balance_view, build_initial_prompt, build_revision_prompt,
    describe_validation_errors, feedback_lines,
)
from src.constraints.lore import feasibility_report
from src.simulator.fitness import BOUNDS, SMART_START

ROOT = Path(__file__).resolve().parent.parent
SMOKE_ARTIFACT = ROOT / "results" / "ideahci" / "llm_smoke_test.json"
BALANCE_ARTIFACT = ROOT / "results" / "ideahci" / "exp03_balance_matrix_v2.json"
NAMES = ("SATWIKA", "RAJASIKA", "TAMASIKA")

FIXTURE_VALID = {"json_valid": True, "complete": True, "within_bounds": True,
                 "missing_keys": [], "non_integer_keys": [], "out_of_bounds_keys": []}
FIXTURE_EVALUATION = {
    "n_per_cell": 2000,
    "payoff_matrix": {f"{r}_vs_{c}": {"win_rate": 0.5} for r in NAMES for c in NAMES},
    "marginal_win_rates": {name: 0.5 for name in NAMES},
    "parity_band_pp": 10.0,
    "balanced": True,
    "max_cell_deviation_pp": 0.0,
    "parity_score": 0.0,
}
FIXTURE_START_BALANCE = balance_view({f"{r}_vs_{c}": 0.5 for r in NAMES for c in NAMES},
                                     {name: 0.5 for name in NAMES}, 2000)


def fixture_record(iteration: int, theta=SMART_START, validation=FIXTURE_VALID, lore=None) -> dict:
    """One past iteration as the designer loop records it."""
    usable = validation["within_bounds"]
    return {
        "iteration": iteration,
        "validation": validation,
        "theta": theta if usable else None,
        "rationale": "fixture rationale that must not be echoed",
        "lore": (lore if lore is not None else feasibility_report(theta)) if usable else None,
        "evaluation": FIXTURE_EVALUATION if usable else None,
    }


class TestInitialPrompt:
    def test_byte_identical_to_the_fase0_smoke_test_prompt(self):
        artifact = json.loads(SMOKE_ARTIFACT.read_text())
        results = json.loads(BALANCE_ARTIFACT.read_text())
        smart = results["results"]["smart_start"]
        balance = balance_view({k: c["win_rate"] for k, c in smart["payoff_matrix"].items()},
                               smart["marginal_win_rates"], results["N_MATCH"])
        prompt = build_initial_prompt(SMART_START, BOUNDS, balance)
        assert prompt == artifact["prompt"]["user"]
        digest = hashlib.sha256((SYSTEM_PROMPT + "\n" + prompt).encode("utf-8")).hexdigest()
        assert digest == artifact["prompt"]["sha256"]

    def test_revision_prompt_keeps_the_same_context(self):
        initial = build_initial_prompt(SMART_START, BOUNDS, FIXTURE_START_BALANCE)
        revision = build_revision_prompt(SMART_START, BOUNDS, FIXTURE_START_BALANCE,
                                         [fixture_record(1)], "sim", iteration=2, k_max=10)
        context = initial.split("\n## Task\n")[0]
        assert revision.startswith(context)
        assert "This is proposal 2 of at most 10." in revision


class TestFeedbackByMode:
    def test_sim_never_mentions_lore_status(self):
        violating = dict(SMART_START, rjs_karna_dmg=10)  # breaks L6/L10/L17
        lines = feedback_lines(fixture_record(1, theta=violating), "sim")
        assert not any("Lore constraints" in line for line in lines)

    def test_sim_lore_lists_violations_with_rationale_and_source(self):
        violating = dict(SMART_START, rjs_karna_dmg=10)
        report = feasibility_report(violating)
        lines = "\n".join(feedback_lines(fixture_record(1, theta=violating), "sim_lore"))
        assert "Lore constraints violated:" in lines
        for constraint_id in report["violated"]:
            assert f"- {constraint_id}:" in lines

    def test_sim_lore_says_none_when_feasible(self):
        feasible = {"feasible": True, "violated": []}
        lines = feedback_lines(fixture_record(1, lore=feasible), "sim_lore")
        assert "Lore constraints violated: none." in lines

    def test_measured_balance_and_status_are_shown(self):
        text = "\n".join(feedback_lines(fixture_record(1), "sim"))
        assert "Measured balance (2000 games per pair):" in text
        assert "Balanced (every pair within 50% +/- 10 points): yes" in text
        assert "Parity score" in text

    def test_own_rationale_is_not_echoed(self):
        text = "\n".join(feedback_lines(fixture_record(1), "sim_lore"))
        assert "fixture rationale" not in text

    def test_none_mode_has_no_feedback(self):
        with pytest.raises(ValueError):
            feedback_lines(fixture_record(1), "none")


class TestUnusableProposal:
    def test_reason_shown_and_no_values_or_lore(self):
        invalid = dict(FIXTURE_VALID, within_bounds=False, out_of_bounds_keys=["rjs_karna_hp"])
        text = "\n".join(feedback_lines(fixture_record(3, validation=invalid), "sim_lore"))
        assert "could not be used: values outside their allowed range: rjs_karna_hp" in text
        assert "Values:" not in text
        assert "Lore constraints" not in text

    def test_describe_not_json(self):
        assert describe_validation_errors(dict(FIXTURE_VALID, json_valid=False)) == \
            "the reply was not a valid JSON object"

    def test_describe_missing_and_non_integer(self):
        validation = dict(FIXTURE_VALID, missing_keys=["tms_sengkuni_mill"], non_integer_keys=["rjs_karna_hp"])
        text = describe_validation_errors(validation)
        assert "missing parameters: tms_sengkuni_mill" in text
        assert "values that are not integers: rjs_karna_hp" in text
