"""Per-run scoring and per-arm summaries for Fase IDEAHCI-2 (docs/FASE_IDEAHCI_2_SPEC.md 4).

Pure functions on artifact records; experiments/ideahci/analyze_phase2.py does
the file I/O and the figures. Tested in tests/test_phase2_scoring.py.

Spec decision 5 (human, 2026-12-05): the primary metric of a run is the
largest deviation from 50% over the 6 cross-faction cells of the selected
design at final validation. A run with no usable proposal, or whose selected
design violates lore, is scored with SMART_START's value at the same
validation seed ("no improvement"). No run is dropped.
"""
from __future__ import annotations

from src.agents_llm.balance_designer import select_best
from src.metrics.inference import holm_adjust, mean_ci_t, paired_comparison
from src.metrics.winrate import wilson_ci

FALLBACK_NO_PROPOSAL = "no_usable_proposal"
FALLBACK_LORE = "selected_design_violates_lore"


def score_run(validation, selected_lore_feasible, reference_validation: dict) -> dict:
    """Primary metric of one run with the "no improvement" rule.

    validation: final validation of the selected design, or None if there is none.
    selected_lore_feasible: lore feasibility of the selected design (None if none).
    reference_validation: SMART_START's validation at the run's validation seed.
    """
    if validation is None:
        fallback = FALLBACK_NO_PROPOSAL
    elif not selected_lore_feasible:
        fallback = FALLBACK_LORE
    else:
        fallback = None
    scored = reference_validation if fallback else validation
    return {
        "raw_max_cell_deviation_pp": None if validation is None else validation["max_cell_deviation_pp"],
        "fallback": fallback,
        "max_cell_deviation_pp": scored["max_cell_deviation_pp"],
        "balanced": bool(scored["balanced"]),
        "selected_lore_feasible": selected_lore_feasible,
    }


def best_so_far_curve(start: dict, evaluated: list, n_points: int) -> list:
    """In-loop deviation of the design the selection rule would pick after k evaluations.

    start: the start record (lore + in-loop evaluation); evaluated: the run's simulated
    candidates in order (records with lore, evaluation, iteration, usable=True).
    Point 0 is the start. At k >= 1 the value is the in-loop max_cell_deviation_pp of
    select_best(first k), or the start's value while that pick is lore-infeasible (the
    same rule as the primary metric). After the run ends the last value carries on.
    Returns n_points + 1 values (k = 0..n_points).
    """
    start_value = start["evaluation"]["max_cell_deviation_pp"]
    values = [start_value]
    for k in range(1, n_points + 1):
        pick = select_best(evaluated[:k])
        if pick is None or not pick["lore"]["feasible"]:
            values.append(start_value)
        else:
            values.append(pick["evaluation"]["max_cell_deviation_pp"])
    return values


def summarize_arm(scores: list) -> dict:
    """Per-arm summary (spec 4.2): t-interval of the primary metric, Wilson intervals
    of the balanced and lore-feasible proportions, and the fallback counts."""
    n = len(scores)
    balanced = sum(s["balanced"] for s in scores)
    lore_ok = sum(bool(s["selected_lore_feasible"]) for s in scores)
    wilson_balanced = wilson_ci(balanced, n)
    wilson_lore = wilson_ci(lore_ok, n)
    return {
        "n": n,
        "primary": mean_ci_t([s["max_cell_deviation_pp"] for s in scores]),
        "balanced": {"count": balanced, "proportion": balanced / n,
                     "wilson_95": [wilson_balanced.lower, wilson_balanced.upper]},
        "selected_lore_feasible": {"count": lore_ok, "proportion": lore_ok / n,
                                   "wilson_95": [wilson_lore.lower, wilson_lore.upper]},
        "fallbacks": {cause: sum(s["fallback"] == cause for s in scores)
                      for cause in (FALLBACK_NO_PROPOSAL, FALLBACK_LORE)},
    }


def compare_family(scores_by_arm: dict, seeds: list, family: list) -> list:
    """Paired comparisons of one family (spec 4.3) with Holm across the family.

    family: [(comparison_id, arm_a, arm_b), ...]; d = arm_a - arm_b per seed, so a
    negative mean difference means arm_a ended closer to 50% (better).
    """
    results = []
    for comparison_id, arm_a, arm_b in family:
        a = [scores_by_arm[arm_a][str(s)]["max_cell_deviation_pp"] for s in seeds]
        b = [scores_by_arm[arm_b][str(s)]["max_cell_deviation_pp"] for s in seeds]
        result = paired_comparison(a, b)
        mean_diff = result["difference"]["mean"]
        results.append({"id": comparison_id, "arm_a": arm_a, "arm_b": arm_b, **result,
                        "lower_mean_deviation": arm_a if mean_diff < 0 else arm_b if mean_diff > 0 else None,
                        "n_seeds_a_lower": sum(x < y for x, y in zip(a, b)),
                        "n_seeds_b_lower": sum(x > y for x, y in zip(a, b))})
    holm = holm_adjust([r["wilcoxon_exact"]["p_value"] for r in results])
    for result, adjusted, reject in zip(results, holm["adjusted"], holm["reject"]):
        result["p_holm"] = adjusted
        result["significant_holm_0_05"] = reject
    return results
