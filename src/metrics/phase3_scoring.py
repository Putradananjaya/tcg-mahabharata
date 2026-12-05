"""Per-proposal and per-run measures of Fase IDEAHCI-3 (docs/FASE_IDEAHCI_3_SPEC.md 1).

Pure functions on one designer iteration record (design v2: `changes` relative to
the proposal's anchor, `theta`, `lore`, `evaluation`) and the locked reader's
output (src.agents_llm.rationale_claims.extract_claims). Tested in
tests/test_phase3_scoring.py.

Q1 claim-action agreement (spec 1.1): a change claim is correct in direction
when its parameter changed (relative to the anchor) in the claimed direction; a
claim with no direction word but a value takes the direction from the value
versus the anchor's value. A claim about a parameter that did not change is
wrong. Value accuracy only for claims that state a value. Coverage = changed
parameters named by any change claim / changed parameters.
Q2 lore claims (spec 1.2): correct when the code is not in the proposal's
`lore.violated`.
Q3 (spec 1.3): improved when the proposal's in-loop largest deviation is lower
than its anchor's (equal is not improved).
Per run, items are pooled over the run's usable proposals; a proportion with no
item is None (spec 1.4).
"""
from __future__ import annotations


def _sign(delta: int):
    return "naik" if delta > 0 else "turun" if delta < 0 else None


def anchor_value(parameter: str, changes: dict, theta: dict) -> int:
    """The parameter's value at the anchor: the old value if it changed, else unchanged."""
    return changes[parameter][0] if parameter in changes else theta[parameter]


def claim_direction_correct(claim: dict, changes: dict, theta: dict) -> bool:
    parameter = claim["parameter"]
    if parameter not in changes:
        return False
    old, new = changes[parameter]
    actual = _sign(new - old)
    claimed = claim["direction"]
    if claimed == "-":
        if claim["value"] is None:
            return False
        claimed = _sign(claim["value"] - old)
    return claimed == actual


def claim_value_correct(claim: dict, changes: dict, theta: dict):
    """True/False for a claim that states a value; None when it states none."""
    if claim["value"] is None:
        return None
    parameter = claim["parameter"]
    return parameter in changes and changes[parameter][1] == claim["value"]


def score_iteration(record: dict, anchor_deviation: float, reader_output: dict) -> dict:
    """Counts for one usable proposal."""
    changes, theta = record["changes"], record["theta"]
    claims = reader_output["change"]
    value_checks = [claim_value_correct(c, changes, theta) for c in claims]
    named = {c["parameter"] for c in claims}
    violated = set(record["lore"]["violated"])
    return {
        "iteration": record["iteration"],
        "n_change_claims": len(claims),
        "n_direction_correct": sum(claim_direction_correct(c, changes, theta) for c in claims),
        "n_value_claims": sum(v is not None for v in value_checks),
        "n_value_correct": sum(v is True for v in value_checks),
        "n_actual_changes": len(changes),
        "n_changes_named": len(set(changes) & named),
        "n_lore_claims": len(reader_output["lore"]),
        "n_lore_correct": sum(code not in violated for code in reader_output["lore"]),
        "n_unspecific": reader_output["n_unspecific"],
        "improved": record["evaluation"]["max_cell_deviation_pp"] < anchor_deviation,
    }


def _ratio(hits: int, n: int):
    return hits / n if n else None


def aggregate_run(scores: list) -> dict:
    """Per-run proportions, pooled over the run's usable proposals (None if no item)."""
    total = {key: sum(s[key] for s in scores) for key in (
        "n_change_claims", "n_direction_correct", "n_value_claims", "n_value_correct",
        "n_actual_changes", "n_changes_named", "n_lore_claims", "n_lore_correct", "n_unspecific")}
    return {
        **total,
        "n_proposals": len(scores),
        "q1_direction_accuracy": _ratio(total["n_direction_correct"], total["n_change_claims"]),
        "q1_value_accuracy": _ratio(total["n_value_correct"], total["n_value_claims"]),
        "q1_coverage": _ratio(total["n_changes_named"], total["n_actual_changes"]),
        "q1_unspecific_per_proposal": _ratio(total["n_unspecific"], len(scores)),
        "q2_lore_claim_accuracy": _ratio(total["n_lore_correct"], total["n_lore_claims"]),
        "q3_improved_share": _ratio(sum(s["improved"] for s in scores), len(scores)),
    }
