"""IDEAHCI-0 Langkah 3: dampak perbaikan heal terhadap balance.

Spec: docs/FASE_IDEAHCI_0_SPEC.md, Langkah 3. Engine revision: Sabda Rahayu
now heals the attacker's active card (`heal_active_card`, rules_spec.md 4.3
"Revisi 2026-12-04").

What this does:
  1. Re-runs the unchanged Fase 3 pipeline from experiments/exp03_balance_matrix.py
     (3x3 payoff matrix at N_MATCH/cell with Wilson CIs, Nash averaging,
     Elo/Bradley-Terry, Faction Identity Index, restricted play, composite
     balance objective) on the revised engine, for the same two parameter
     sets and the same seeds as the IJ-AI run: SMART_START and
     data/ga_balanced_params.json.
  2. Places the new payoff matrix and restricted-play depth side by side with
     the IJ-AI-era artifact results/exp03_balance_matrix.json (engine up to
     tag ijai-engine-v1).

Interpretation limits (stated here so they travel with the artifact):
  - Removing the heal effect's random target draw changed RNG consumption in
    matchups involving Satwika (the only faction whose attack triggers it), so
    those cells are effectively independent runs on different engines; their
    per-cell difference is descriptive only and no significance claim is made
    here. Matchups without Satwika never trigger the effect and are expected
    to reproduce the old artifact exactly for the same seeds (a sanity check,
    recorded per cell as identical_to_ijai_engine).
  - The restricted-play depth IS a paired (common random numbers) comparison
    within the revised engine, and is the direct evidence of whether the heal
    mechanic now affects outcomes.
  - No target values exist. Whatever the numbers are, they are reported as is
    (CLAUDE.md Aturan 1).

Outputs go to results/ideahci/ and figures/ideahci/ so no IJ-AI artifact is
overwritten.

Run (from the repository root, with the repo venv active):
    python experiments/ideahci/exp03_balance_matrix_v2.py
Config (documentation of this run): configs/ideahci/exp03_balance_matrix_v2.yaml
Artifact: results/ideahci/exp03_balance_matrix_v2.json
Figures:  figures/ideahci/payoff_matrix_3x3_{smart_start,ga_balanced}.png
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

from experiments.exp03_balance_matrix import BASE_SEED, FACTIONS, N_MATCH, run_pipeline  # noqa: E402
from src.infrastructure.provenance import last_commit_touching, run_provenance  # noqa: E402
from src.simulator.fitness import SMART_START  # noqa: E402

EXPERIMENT_ID = "ideahci_exp03_balance_matrix_v2"
SPEC = "docs/FASE_IDEAHCI_0_SPEC.md (Langkah 3)"
CONFIG = "configs/ideahci/exp03_balance_matrix_v2.yaml"
ENGINE_REVISION = "heal_active_card (src/simulator/rules_spec.md 4.3, Revisi 2026-12-04)"
OLD_ARTIFACT = "results/exp03_balance_matrix.json"
OLD_ENGINE_TAG = "ijai-engine-v1"
GA_BALANCED_PARAMS = "data/ga_balanced_params.json"
RESULTS_DIR = ROOT / "results" / "ideahci"
FIGURES_DIR = ROOT / "figures" / "ideahci"
ARTIFACT = RESULTS_DIR / "exp03_balance_matrix_v2.json"

# Same labels and seed offsets as experiments/exp03_balance_matrix.py main().
PARAMETER_SETS = (
    ("smart_start", 0),
    ("ga_balanced", 10**8),
)


def load_parameter_set(label: str) -> dict:
    """Return the 25-parameter theta for a parameter-set label."""
    if label == "smart_start":
        return SMART_START
    if label == "ga_balanced":
        return json.loads((ROOT / GA_BALANCED_PARAMS).read_text())
    raise ValueError(f"Unknown parameter set label: {label}")


def cell_summary(cell: dict) -> dict:
    """Win rate and Wilson 95% CI of one payoff-matrix cell, as stored in an artifact."""
    return {
        "wins": cell["wins"],
        "n": cell["n"],
        "win_rate": cell["win_rate"],
        "wilson_ci_95": cell["wilson_ci_95"],
    }


def compare_with_old(new_results: dict, old_results: dict) -> dict:
    """Side-by-side old (IJ-AI engine) vs new (revised engine) for every cell and the heal depth."""
    comparison = {}
    for label, new in new_results.items():
        old = old_results[label]
        cells = {}
        for row in FACTIONS:
            for col in FACTIONS:
                key = f"{row}_vs_{col}"
                old_cell = cell_summary(old["payoff_matrix"][key])
                new_cell = cell_summary(new["payoff_matrix"][key])
                cells[key] = {
                    "ijai_engine": old_cell,
                    "revised_engine": new_cell,
                    "difference_pp": (new_cell["win_rate"] - old_cell["win_rate"]) * 100,
                    "identical_to_ijai_engine": (new_cell["wins"], new_cell["n"]) == (old_cell["wins"], old_cell["n"]),
                }
        old_depth = old["restricted_play_satwika_heal_vs_tamasika"]
        new_depth = new["restricted_play_satwika_heal_vs_tamasika"]
        comparison[label] = {
            "payoff_matrix": cells,
            "marginal_win_rates": {
                "ijai_engine": old["marginal_win_rates"],
                "revised_engine": new["marginal_win_rates"],
            },
            "restricted_play_heal_depth": {
                "ijai_engine": {
                    "depth": old_depth["depth"],
                    "depth_ci_95": old_depth["depth_ci_95"],
                },
                "revised_engine": {
                    "depth": new_depth["depth"],
                    "depth_ci_95": new_depth["depth_ci_95"],
                },
            },
        }
    return comparison


def print_comparison(comparison: dict) -> None:
    """Console table: old vs new win rate per cell, then the heal restricted-play depth."""
    for label, comp in comparison.items():
        print(f"\n{'=' * 70}\nOld (IJ-AI engine) vs new (revised engine): {label}\n{'=' * 70}")
        print(f"{'Cell (row beats col)':24} {'IJ-AI engine':>26} {'Revised engine':>26} {'Diff':>8}")
        for key, cell in comp["payoff_matrix"].items():
            old, new = cell["ijai_engine"], cell["revised_engine"]
            old_txt = f"{old['win_rate']*100:5.2f}% [{old['wilson_ci_95']['lower']*100:5.2f}, {old['wilson_ci_95']['upper']*100:5.2f}]"
            new_txt = f"{new['win_rate']*100:5.2f}% [{new['wilson_ci_95']['lower']*100:5.2f}, {new['wilson_ci_95']['upper']*100:5.2f}]"
            same = "  (identical)" if cell["identical_to_ijai_engine"] else ""
            print(f"{key:24} {old_txt:>26} {new_txt:>26} {cell['difference_pp']:+7.2f}pp{same}")
        depth = comp["restricted_play_heal_depth"]
        for engine in ("ijai_engine", "revised_engine"):
            d = depth[engine]
            print(f"Heal restricted-play depth, {engine:15}: {d['depth']*100:+.2f}pp, "
                  f"95% CI [{d['depth_ci_95'][0]*100:+.2f}, {d['depth_ci_95'][1]*100:+.2f}]pp")


def main():
    provenance = run_provenance(ROOT)
    if provenance["git_dirty"]:
        print("WARNING: tracked files have uncommitted changes; git_commit does not fully "
              "describe the code that produced this artifact (recorded as git_dirty=true).")

    new_results = {
        label: run_pipeline(load_parameter_set(label), label, seed_offset=offset, figures_dir=FIGURES_DIR)
        for label, offset in PARAMETER_SETS
    }

    old_results = json.loads((ROOT / OLD_ARTIFACT).read_text())
    comparison = compare_with_old(new_results, old_results)
    print_comparison(comparison)

    artifact = {
        "experiment": EXPERIMENT_ID,
        "spec": SPEC,
        "config": CONFIG,
        "engine_revision": ENGINE_REVISION,
        "N_MATCH": N_MATCH,
        "BASE_SEED": BASE_SEED,
        "parameter_sets": {label: {"seed_offset": offset} for label, offset in PARAMETER_SETS},
        "provenance": provenance,
        "results": new_results,
        "comparison_vs_ijai_engine": {
            "old_artifact": OLD_ARTIFACT,
            "old_artifact_last_commit": last_commit_touching(ROOT, OLD_ARTIFACT),
            "old_engine_tag": OLD_ENGINE_TAG,
            "note": ("Cells involving Satwika come from different RNG streams on different "
                     "engines; their difference_pp is descriptive only. Cells without Satwika "
                     "are expected to be identical (identical_to_ijai_engine). "
                     "restricted_play_heal_depth is the paired (CRN) evidence within each engine."),
            "by_parameter_set": comparison,
        },
    }

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    ARTIFACT.write_text(json.dumps(artifact, indent=2))
    print(f"\nArtifact: {ARTIFACT.relative_to(ROOT)}")
    print(f"Figures:  {FIGURES_DIR.relative_to(ROOT)}/payoff_matrix_3x3_{{smart_start,ga_balanced}}.png")


if __name__ == "__main__":
    main()
