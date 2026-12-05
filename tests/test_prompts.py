"""Unit tests for src.agents_llm.prompts (Fase IDEAHCI-1, Langkah 2; design v2)."""
import hashlib
import json
from pathlib import Path

import pytest

from src.agents_llm.prompts import (
    STEP_NOTE, SYSTEM_PROMPT, balance_view, build_designer_initial_prompt, build_initial_prompt,
    build_revision_prompt, describe_validation_errors, feedback_lines,
)
from src.constraints.lore import feasibility_report
from src.simulator.fitness import BOUNDS, SMART_START

ROOT = Path(__file__).resolve().parent.parent
SMOKE_ARTIFACT = ROOT / "results" / "ideahci" / "llm_smoke_test.json"
BALANCE_ARTIFACT = ROOT / "results" / "ideahci" / "exp03_balance_matrix_v2.json"
NAMES = ("SATWIKA", "RAJASIKA", "TAMASIKA")
FIXTURE_MAX_CHANGES = 5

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
FIXTURE_START_ANCHOR = {"iteration": 0, "theta": SMART_START, "evaluation": FIXTURE_EVALUATION}


def fixture_record(iteration: int, changes=None, validation=FIXTURE_VALID, lore=None,
                   usable=True, anchor_iteration=0) -> dict:
    """One past iteration as the designer loop records it (design v2)."""
    changes = {"rjs_karna_hp": [90, 95]} if changes is None else changes
    theta = dict(SMART_START, **{k: new for k, (_old, new) in changes.items()})
    return {
        "iteration": iteration,
        "anchor_iteration": anchor_iteration,
        "validation": validation,
        "usable": usable,
        "theta": theta if validation["within_bounds"] else None,
        "changes": changes if validation["within_bounds"] else None,
        "n_changes": len(changes) if validation["within_bounds"] else None,
        "max_changes": FIXTURE_MAX_CHANGES,
        "rationale": "fixture rationale that must not be echoed",
        "lore": (lore if lore is not None else feasibility_report(theta)) if usable else None,
        "evaluation": FIXTURE_EVALUATION if usable else None,
    }


class TestSmokeTestPrompt:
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


class TestDesignerPrompts:
    def test_initial_prompt_shares_the_smoke_test_context(self):
        smoke = build_initial_prompt(SMART_START, BOUNDS, FIXTURE_START_BALANCE)
        designer = build_designer_initial_prompt(SMART_START, BOUNDS, FIXTURE_START_BALANCE, FIXTURE_MAX_CHANGES, 10)
        context = smoke.split("\n## Task\n")[0]
        assert designer.startswith(context)

    def test_initial_prompt_states_the_change_limit_and_step_note(self):
        prompt = build_designer_initial_prompt(SMART_START, BOUNDS, FIXTURE_START_BALANCE, FIXTURE_MAX_CHANGES, 10)
        assert "Start from the current parameters and change at most 5 parameters" in prompt
        assert STEP_NOTE in prompt
        assert "This is proposal 1 of at most 10." in prompt

    def test_single_proposal_mode_has_no_iteration_counter(self):
        prompt = build_designer_initial_prompt(SMART_START, BOUNDS, FIXTURE_START_BALANCE, FIXTURE_MAX_CHANGES, 1)
        assert "of at most" not in prompt

    def test_revision_prompt_starts_from_the_anchor(self):
        anchor = {"iteration": 2, "theta": dict(SMART_START, rjs_karna_hp=95), "evaluation": FIXTURE_EVALUATION}
        prompt = build_revision_prompt(SMART_START, BOUNDS, FIXTURE_START_BALANCE,
                                       [fixture_record(1), fixture_record(2, anchor_iteration=1)],
                                       "sim", iteration=3, k_max=10, anchor=anchor,
                                       max_changes=FIXTURE_MAX_CHANGES)
        assert "## Your best proposal so far\nProposal 2 (largest deviation from 50%: 0.0 points)." in prompt
        assert "Start from your best proposal so far (Proposal 2) and change at most 5 parameters" in prompt
        assert "### Proposal 2 (started from Proposal 1)" in prompt
        assert "This is proposal 3 of at most 10." in prompt

    def test_revision_prompt_can_fall_back_to_the_current_parameters(self):
        prompt = build_revision_prompt(SMART_START, BOUNDS, FIXTURE_START_BALANCE, [fixture_record(1)],
                                       "sim", iteration=2, k_max=10, anchor=FIXTURE_START_ANCHOR,
                                       max_changes=FIXTURE_MAX_CHANGES)
        assert "None of your proposals is better than the current parameters yet." in prompt
        assert "Start from the current parameters and change at most 5 parameters" in prompt


class TestFeedbackByMode:
    def test_changes_and_results_are_shown(self):
        text = "\n".join(feedback_lines(fixture_record(1), "sim"))
        assert "### Proposal 1 (started from the current parameters)" in text
        assert "Changes: rjs_karna_hp 90->95" in text
        assert "Measured balance (2000 games per pair):" in text
        assert "Largest deviation from 50%: 0.0 points; balanced (every pair within 50% +/- 10 points): yes." in text
        assert "Parity score" in text

    def test_sim_never_mentions_lore_status(self):
        lines = feedback_lines(fixture_record(1, changes={"stw_arjuna_pasupati_cost": [3, 2]}), "sim")
        assert not any("Lore constraints" in line for line in lines)

    def test_sim_lore_lists_violations_with_rationale_and_source(self):
        record = fixture_record(1, changes={"stw_arjuna_pasupati_cost": [3, 2]})  # breaks L5
        text = "\n".join(feedback_lines(record, "sim_lore"))
        assert "Lore constraints violated:" in text
        for constraint_id in record["lore"]["violated"]:
            assert f"- {constraint_id}:" in text

    def test_sim_lore_says_none_when_feasible(self):
        lines = feedback_lines(fixture_record(1, lore={"feasible": True, "violated": []}), "sim_lore")
        assert "Lore constraints violated: none." in lines

    def test_own_rationale_is_not_echoed(self):
        assert "fixture rationale" not in "\n".join(feedback_lines(fixture_record(1), "sim_lore"))

    def test_none_mode_has_no_feedback(self):
        with pytest.raises(ValueError):
            feedback_lines(fixture_record(1), "none")


class TestUnusableProposal:
    def test_out_of_range_reason_and_no_results_or_lore(self):
        invalid = dict(FIXTURE_VALID, within_bounds=False, out_of_bounds_keys=["rjs_karna_hp"])
        text = "\n".join(feedback_lines(fixture_record(3, validation=invalid, usable=False), "sim_lore"))
        assert "could not be used: values outside their allowed range: rjs_karna_hp" in text
        assert "Measured balance" not in text
        assert "Lore constraints" not in text

    def test_too_many_changes_reason(self):
        changes = {k: [SMART_START[k], SMART_START[k] + 1] for k in list(SMART_START)[:7]}
        text = "\n".join(feedback_lines(fixture_record(2, changes=changes, usable=False), "sim"))
        assert "could not be used: it changed 7 parameters" in text
        assert "at most 5 may change from its starting point" in text

    def test_describe_not_json(self):
        assert describe_validation_errors(dict(FIXTURE_VALID, json_valid=False)) == \
            "the reply was not a valid JSON object"

    def test_describe_missing_and_non_integer(self):
        validation = dict(FIXTURE_VALID, missing_keys=["tms_sengkuni_mill"], non_integer_keys=["rjs_karna_hp"])
        text = describe_validation_errors(validation)
        assert "missing parameters: tms_sengkuni_mill" in text
        assert "values that are not integers: rjs_karna_hp" in text
