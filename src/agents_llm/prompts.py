"""Prompts and per-iteration feedback for the LLM balance designer.

Fase IDEAHCI-1, Langkah 2 (docs/FASE_IDEAHCI_1_SPEC.md), revised to design v2
after the first pilot (human decisions 2026-12-05): each proposal changes at
most `max_changes` parameters of its starting point, the starting point is
the best proposal so far, and the task carries a note that outcomes change
in steps.

build_initial_prompt is the Fase 0 smoke-test prompt and is kept unchanged
(tests/test_prompts.py checks its sha256 against the committed artifact). The
designer uses build_designer_initial_prompt / build_revision_prompt, which
share the same context section.

Modes (the ablation of the IDEA HCI paper):
  none      one proposal, no feedback
  sim       after each proposal: why a reply could not be used, the
            parameters it changed, measured matchups, averages, largest
            deviation, balanced status, parity score
  sim_lore  everything in `sim` plus the violated lore constraints with their
            narrative rationale and source
`sim` never reports lore status after the opening prompt: the effect of lore
feedback is measured as the difference between `sim_lore` and `sim`.
"""
from __future__ import annotations

import json

from src.constraints.lore import (
    _RAJASIKA_DMG_KEYS, _RAJASIKA_HP_KEYS, _SATWIKA_DMG_KEYS, _SATWIKA_HP_KEYS,
    LORE_CONSTRAINTS,
)

MODES = ("none", "sim", "sim_lore")
FACTIONS = ("SATWIKA", "RAJASIKA", "TAMASIKA")
RATIONALE_MAX_WORDS = 120
_PERCENT = 100.0

SYSTEM_PROMPT = (
    "You are a game-balance designer for a three-faction trading card game based on the "
    "Mahabharata. You propose integer values for card parameters. Reply with the requested "
    "JSON object only."
)

PARAMETER_GLOSSARY = (
    "Parameter names have the form <faction>_<character>_<quantity>. Factions: stw = SATWIKA, "
    "rjs = RAJASIKA, tms = TAMASIKA. Each faction deck holds two characters.\n"
    "- hp: maximum hit points of the character\n"
    "- dmg: base damage of the character's attack (pasupati_dmg = Arjuna's Panah Pasupati attack; "
    "angkara_dmg = Duryodana's Angkara attack)\n"
    "- dr: flat reduction applied to every attack the character receives\n"
    "- heal: HP that Yudhistira's Sabda Rahayu attack restores to the attacker's own active "
    "character, never above its maximum HP\n"
    "- cost / cost_<type>: prana (energy) the attack costs; cost_univ can be paid with any prana\n"
    "- recoil: damage Karna's attack deals to Karna himself\n"
    "- mill: cards Sengkuni's attack moves from the opponent's deck to their discard pile\n"
    "- scale_value: bonus damage of Angkara per card in the opponent's discard pile"
)

_TASK_CRITERIA = [
    "1. every value is an integer inside its allowed range;",
    "2. every lore constraint holds;",
    "3. the three factions move toward equal win rates against each other.",
]


def balance_view(payoff_win_rates: dict, marginal: dict, n_per_cell: int) -> dict:
    """The balance numbers a prompt shows: win rate per "ROW_vs_COL", average per faction, games per pair."""
    return {"payoff": payoff_win_rates, "marginal": marginal, "n_per_cell": n_per_cell}


def balance_view_from_evaluation(evaluation: dict) -> dict:
    """balance_view built from a src.simulator.theta_evaluator.evaluate_theta result."""
    return balance_view(
        {key: cell["win_rate"] for key, cell in evaluation["payoff_matrix"].items()},
        evaluation["marginal_win_rates"],
        evaluation["n_per_cell"],
    )


def _matchup_lines(balance: dict) -> list:
    """One line per off-diagonal matchup, then the average win rate per faction."""
    lines = []
    for row in FACTIONS:
        for col in FACTIONS:
            if row != col:
                lines.append(f"- {row} vs {col}: {balance['payoff'][f'{row}_vs_{col}'] * _PERCENT:.1f}%")
    lines.append("Average win rate against the other two factions: " + ", ".join(
        f"{name} {rate * _PERCENT:.1f}%" for name, rate in balance["marginal"].items()))
    return lines


def _context_lines(theta: dict, bounds: dict, balance: dict) -> list:
    """Everything before the task: game glossary, starting parameters, ranges, lore, starting balance."""
    lines = ["## Game", PARAMETER_GLOSSARY, "", "## Current parameters", json.dumps(theta, indent=1), ""]
    lines.append("## Allowed range for each parameter (inclusive integers)")
    lines += [f"- {name}: {low}..{high}" for name, (low, high) in bounds.items()]
    lines += ["", "## Lore constraints (every one must hold)"]
    lines += [f"- {c.id}: {c.expr} -- {c.rationale} ({c.source})" for c in LORE_CONSTRAINTS]
    # L16/L17 refer to faction means; spell out which keys they average (from lore.py itself).
    lines.append(
        "In L16 and L17: Satwika HP = " + " and ".join(_SATWIKA_HP_KEYS)
        + "; Rajasika HP = " + " and ".join(_RAJASIKA_HP_KEYS)
        + "; Satwika damage = " + " and ".join(_SATWIKA_DMG_KEYS)
        + "; Rajasika damage = " + " and ".join(_RAJASIKA_DMG_KEYS) + "."
    )
    lines += ["", f"## Current measured balance (row faction's win rate against the column faction, "
                  f"{balance['n_per_cell']} games per pair)"]
    lines += _matchup_lines(balance)
    return lines


def build_initial_prompt(theta: dict, bounds: dict, balance: dict) -> str:
    """The Fase 0 smoke-test prompt, kept byte-identical (the designer uses build_designer_initial_prompt)."""
    lines = _context_lines(theta, bounds, balance)
    lines += ["", "## Task", "Propose a revised value for all 25 parameters such that:"]
    lines += _TASK_CRITERIA
    lines.append(
        f"First write `rationale` (at most {RATIONALE_MAX_WORDS} words) explaining the main changes, "
        "then give all 25 parameter values."
    )
    return "\n".join(lines)


def describe_validation_errors(validation: dict) -> str:
    """Plain-language reason a proposal could not be used, from theta_schema.validate_theta_response."""
    if not validation["json_valid"]:
        return "the reply was not a valid JSON object"
    reasons = []
    if validation["missing_keys"]:
        reasons.append("missing parameters: " + ", ".join(validation["missing_keys"]))
    if validation["non_integer_keys"]:
        reasons.append("values that are not integers: " + ", ".join(validation["non_integer_keys"]))
    if validation["out_of_bounds_keys"]:
        reasons.append("values outside their allowed range: " + ", ".join(validation["out_of_bounds_keys"]))
    return "; ".join(reasons)


def _lore_lines(lore_report: dict) -> list:
    """Violated lore constraints with rationale and source, or a line saying none were violated."""
    if lore_report["feasible"]:
        return ["Lore constraints violated: none."]
    by_id = {c.id: c for c in LORE_CONSTRAINTS}
    lines = ["Lore constraints violated:"]
    for constraint_id in lore_report["violated"]:
        c = by_id[constraint_id]
        lines.append(f"- {c.id}: {c.expr} -- {c.rationale} ({c.source})")
    return lines


STEP_NOTE = (
    "Note: outcomes in this game change in steps. A small change often has no effect at all "
    "(for example, a character still needs the same number of hits to be knocked out), while "
    "crossing such a threshold can change a matchup sharply."
)


def _origin_label(anchor_iteration: int) -> str:
    """Where a proposal started from: the current parameters (0) or an earlier proposal."""
    return "the current parameters" if anchor_iteration == 0 else f"Proposal {anchor_iteration}"


def describe_rejection(record: dict) -> str:
    """Why a reply could not be used: schema problems, or more changes than allowed."""
    if not record["validation"]["within_bounds"]:
        return describe_validation_errors(record["validation"])
    return (f"it changed {record['n_changes']} parameters ({', '.join(record['changes'])}); "
            f"at most {record['max_changes']} may change from its starting point")


def _changes_text(changes: dict) -> str:
    """'key old->new; ...' for the parameters a proposal changed, or 'none'."""
    if not changes:
        return "none"
    return "; ".join(f"{key} {old}->{new}" for key, (old, new) in changes.items())


def _result_lines(evaluation: dict) -> list:
    """Measured matchups, averages, largest deviation, balanced status and parity score."""
    lines = [f"Measured balance ({evaluation['n_per_cell']} games per pair):"]
    lines += _matchup_lines(balance_view_from_evaluation(evaluation))
    lines.append(
        f"Largest deviation from 50%: {evaluation['max_cell_deviation_pp']:.1f} points; "
        f"balanced (every pair within 50% +/- {evaluation['parity_band_pp']:g} points): "
        f"{'yes' if evaluation['balanced'] else 'no'}."
    )
    lines.append(f"Parity score (lower is better, 0 = perfectly even): {evaluation['parity_score']:.4f}")
    return lines


def feedback_lines(record: dict, mode: str) -> list:
    """Feedback for one past iteration, as shown to the model (design v2).

    record keys used: iteration, anchor_iteration, usable, validation,
    n_changes, changes, max_changes, lore, evaluation. The record's own
    rationale is deliberately not echoed back (token budget).
    """
    if mode not in ("sim", "sim_lore"):
        raise ValueError(f"mode {mode!r} has no feedback")
    lines = [f"### Proposal {record['iteration']} (started from {_origin_label(record['anchor_iteration'])})"]
    if not record["usable"]:
        lines.append("This proposal could not be used: " + describe_rejection(record) + ".")
        return lines
    lines.append("Changes: " + _changes_text(record["changes"]))
    lines += _result_lines(record["evaluation"])
    if mode == "sim_lore":
        lines += _lore_lines(record["lore"])
    return lines


def _best_so_far_lines(anchor: dict) -> list:
    """The proposal the next one must start from (or the current parameters)."""
    lines = ["", "## Your best proposal so far"]
    if anchor["iteration"] == 0:
        lines.append("None of your proposals is better than the current parameters yet. "
                     "Start again from the current parameters listed above.")
        return lines
    lines.append(f"Proposal {anchor['iteration']} (largest deviation from 50%: "
                 f"{anchor['evaluation']['max_cell_deviation_pp']:.1f} points).")
    lines.append("Values: " + json.dumps(anchor["theta"], separators=(", ", ": ")))
    return lines


def _task_lines(max_changes: int, start_from: str, iteration: int, k_max: int) -> list:
    """The task: change at most max_changes parameters of the starting point, meeting the 3 criteria."""
    lines = ["", "## Task"]
    if k_max > 1:
        lines.append(f"This is proposal {iteration} of at most {k_max}.")
    lines.append(f"Start from {start_from} and change at most {max_changes} parameters; every other "
                 "value must stay exactly as it is there. Choose the changes so that:")
    lines += _TASK_CRITERIA
    lines.append(STEP_NOTE)
    lines.append(
        f"First write `rationale` (at most {RATIONALE_MAX_WORDS} words) explaining which parameters you "
        "change and why, then give all 25 parameter values (changed and unchanged)."
    )
    return lines


def build_designer_initial_prompt(theta_start: dict, bounds: dict, start_balance: dict,
                                  max_changes: int, k_max: int) -> str:
    """Opening prompt of the designer (design v2), identical for every mode.

    k_max is shown only for modes that may revise (k_max > 1).
    """
    lines = _context_lines(theta_start, bounds, start_balance)
    lines += _task_lines(max_changes, "the current parameters", 1, k_max)
    return "\n".join(lines)


def build_revision_prompt(theta_start: dict, bounds: dict, start_balance: dict, history: list,
                          mode: str, iteration: int, k_max: int, anchor: dict, max_changes: int) -> str:
    """Prompt for iteration >= 2 in `sim` / `sim_lore` (design v2).

    Opening context + every past proposal's changes and measured results + the
    best proposal so far (the anchor the next proposal must start from) + task.
    anchor: {"iteration": 0 for the current parameters, "theta", "evaluation"}.
    """
    lines = _context_lines(theta_start, bounds, start_balance)
    lines += ["", "## Your previous proposals and their measured results"]
    for record in history:
        lines += [""] + feedback_lines(record, mode)
    lines += _best_so_far_lines(anchor)
    start_from = ("the current parameters" if anchor["iteration"] == 0
                  else f"your best proposal so far (Proposal {anchor['iteration']})")
    lines += _task_lines(max_changes, start_from, iteration, k_max)
    return "\n".join(lines)
