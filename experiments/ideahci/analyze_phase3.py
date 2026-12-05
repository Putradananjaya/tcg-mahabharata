"""IDEAHCI-3 Langkah 4: pre-registered analysis of the LLM's explanations
(docs/FASE_IDEAHCI_3_SPEC.md 1 and 3, decisions 6 and 9).

Reads only results/ideahci/phase2_llm.json (the 198 usable proposals with their
rationales), results/ideahci/phase3_reader_validation.json and the locked reader;
writes results/ideahci/phase3_explanations.json and
figures/ideahci/phase3_explanations.{png,pdf}. No simulation, no LLM.

Decision 9 (human, 2026-12-06): the reader did not pass the 0.80 threshold for
change claims, and the spec's rule is read strictly: Q1 AND Q2 are reported
descriptively only (no test); Q3 is tested (sim_lore vs sim, exact Wilcoxon).
The family of 3 tests is kept: with Q1 and Q2 untested, Q3's Holm-adjusted p is
bounded by 3p (Bonferroni), which is used as the conservative value.

Run (repository root, repo venv):
    venv/bin/python experiments/ideahci/analyze_phase3.py
Config (documentation of this run): configs/ideahci/analyze_phase3.yaml
"""
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

import matplotlib  # noqa: E402

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from src.agents_llm.rationale_claims import extract_claims  # noqa: E402
from src.infrastructure import ideahci_phase2 as phase2  # noqa: E402
from src.infrastructure.provenance import last_commit_touching, run_provenance  # noqa: E402
from src.metrics.inference import mean_ci_t, paired_comparison  # noqa: E402
from src.metrics.phase3_scoring import aggregate_run, score_iteration  # noqa: E402

LLM_ARTIFACT = Path("results/ideahci/phase2_llm.json")
VALIDATION = Path("results/ideahci/phase3_reader_validation.json")
READER = Path("src/agents_llm/rationale_claims.py")
OUTPUT = ROOT / "results" / "ideahci" / "phase3_explanations.json"
FIGURE = ROOT / "figures" / "ideahci" / "phase3_explanations"
N_TESTS_IN_FAMILY = 3            # spec 3: Holm over 3 tests whatever the validation outcome
ALPHA = 0.05

MEASURES = {
    "q1_direction_accuracy": "Q1 change claims correct in direction",
    "q1_value_accuracy": "Q1 stated values correct",
    "q1_coverage": "Q1 actual changes named",
    "q1_unspecific_per_proposal": "Q1 unspecific statements per proposal",
    "q2_lore_claim_accuracy": "Q2 lore claims correct",
    "q3_improved_share": "Q3 proposals better than anchor",
}
MAIN = ("q1_direction_accuracy", "q2_lore_claim_accuracy", "q3_improved_share")
COLOR, TEXT_PRIMARY, TEXT_SECONDARY, GRID = "#257de0", "#191919", "#666666", "#e6e6e6"
FONT_SIZE, FIGURE_DPI, JITTER_SPAN = 8, 300, 0.30


def sha256(path: Path) -> str:
    return hashlib.sha256((ROOT / path).read_bytes()).hexdigest()


def anchor_deviation(run: dict, anchor_iteration: int) -> float:
    if anchor_iteration == 0:
        return run["start_evaluation"]["max_cell_deviation_pp"]
    anchor = next(r for r in run["iterations"] if r["iteration"] == anchor_iteration)
    return anchor["evaluation"]["max_cell_deviation_pp"]


def per_run(llm: dict) -> dict:
    out = {}
    for mode in phase2.LLM_MODES:
        out[mode] = {}
        for seed, run in llm["runs"][mode].items():
            scores = [score_iteration(r, anchor_deviation(run, r["anchor_iteration"]), extract_claims(r["rationale"]))
                      for r in run["iterations"] if r.get("usable")]
            out[mode][seed] = dict(aggregate_run(scores), proposals=scores)
    return out


def summarize(runs: dict) -> dict:
    out = {}
    for mode, by_seed in runs.items():
        out[mode] = {}
        for measure in MEASURES:
            values = [r[measure] for r in by_seed.values() if r[measure] is not None]
            summary = mean_ci_t(values) if len(values) >= 2 else {"n": len(values), "values": values}
            out[mode][measure] = dict(summary, n_runs_undefined=len(by_seed) - len(values))
        out[mode]["items"] = {key: sum(r[key] for r in by_seed.values()) for key in (
            "n_proposals", "n_change_claims", "n_direction_correct", "n_value_claims", "n_value_correct",
            "n_actual_changes", "n_changes_named", "n_lore_claims", "n_lore_correct", "n_unspecific")}
    return out


def q3_test(runs: dict, seeds: list) -> dict:
    a = [runs["sim_lore"][str(s)]["q3_improved_share"] for s in seeds]
    b = [runs["sim"][str(s)]["q3_improved_share"] for s in seeds]
    result = paired_comparison(a, b)
    p = result["wilcoxon_exact"]["p_value"]
    p_family = min(1.0, N_TESTS_IN_FAMILY * p)
    return {"comparison": "sim_lore - sim, q3_improved_share, paired by seed", **result,
            "p_family_bound": p_family, "family_rule": "Holm over 3 tests, Q1 and Q2 untested (decision 9): "
            "Holm-adjusted p <= 3p, the bound is used", "significant_0_05": p_family <= ALPHA}


def figure(runs: dict, summaries: dict, seeds: list, path: Path):
    fig, axes = plt.subplots(1, 3, figsize=(7.0, 2.6), sharey=True)
    titles = {"q1_direction_accuracy": "Q1: change claims\ncorrect in direction (descriptive)",
              "q2_lore_claim_accuracy": "Q2: lore claims\ncorrect (descriptive)",
              "q3_improved_share": "Q3: proposals better\nthan their anchor (tested)"}
    n = len(seeds)
    for ax, measure in zip(axes, MAIN):
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)
        ax.grid(axis="y", color=GRID, linewidth=0.6)
        ax.set_axisbelow(True)
        for x, mode in enumerate(phase2.LLM_MODES):
            for i, seed in enumerate(map(str, seeds)):
                value = runs[mode][seed][measure]
                if value is None:
                    continue
                offset = (i - (n - 1) / 2) / (n - 1) * JITTER_SPAN
                ax.plot(x + offset, value, "o", markersize=3.5, color=COLOR, alpha=0.85, zorder=3)
            s = summaries[mode][measure]
            if "ci_lower" in s:
                ax.errorbar(x + JITTER_SPAN / 2 + 0.12, s["mean"],
                            yerr=[[s["mean"] - s["ci_lower"]], [s["ci_upper"] - s["mean"]]],
                            fmt="D", markersize=4, color=TEXT_PRIMARY, capsize=2.5, linewidth=1.2, zorder=4)
        ax.set_title(titles[measure], fontsize=FONT_SIZE, color=TEXT_PRIMARY)
        ax.set_xticks(range(len(phase2.LLM_MODES)))
        ax.set_xticklabels(phase2.LLM_MODES, fontsize=FONT_SIZE)
        ax.tick_params(colors=TEXT_SECONDARY, labelcolor=TEXT_PRIMARY, labelsize=FONT_SIZE)
        ax.set_ylim(-0.05, 1.05)
        ax.set_xlim(-0.6, len(phase2.LLM_MODES) - 0.4)
    axes[0].set_ylabel("share per run (dots = runs,\nmean ± 95% CI t)", fontsize=FONT_SIZE, color=TEXT_PRIMARY)
    fig.tight_layout()
    fig.savefig(path.with_suffix(".png"), dpi=FIGURE_DPI, bbox_inches="tight")
    fig.savefig(path.with_suffix(".pdf"), bbox_inches="tight")
    plt.close(fig)


def main():
    llm = json.loads((ROOT / LLM_ARTIFACT).read_text())
    validation = json.loads((ROOT / VALIDATION).read_text())
    seeds = llm["seeds"]
    passes = validation["results"]["change"]["passes_threshold"] and validation["results"]["lore"]["passes_threshold"]
    runs = per_run(llm)
    summaries = summarize(runs)
    test = q3_test(runs, seeds)
    FIGURE.parent.mkdir(parents=True, exist_ok=True)
    figure(runs, summaries, seeds, FIGURE)
    analysis = {
        "experiment": "ideahci_phase3_explanations",
        "spec": "docs/FASE_IDEAHCI_3_SPEC.md (Langkah 4)",
        "config": "configs/ideahci/analyze_phase3.yaml",
        "provenance": run_provenance(ROOT),
        "inputs": {str(p): {"sha256": sha256(p), "last_commit": last_commit_touching(ROOT, str(p))}
                   for p in (LLM_ARTIFACT, VALIDATION, READER)},
        "reader_check": {"label": validation["label"], "passes_threshold_both_kinds": passes,
                         "change": validation["results"]["change"], "lore": validation["results"]["lore"]},
        "rules": {
            "q1_q2": "descriptive only (decision 9: strict reading of the threshold rule)" if not passes
                     else "the reader passed; spec 3 tests would apply",
            "q3": "tested: sim_lore vs sim, exact Wilcoxon, family bound 3p",
            "unit": "run; items pooled within run over usable proposals; undefined proportions excluded "
                    "from means and counted (spec 1.4)",
        },
        "measures": MEASURES,
        "per_mode": summaries,
        "q3_test": test,
        "per_run": {mode: {seed: {k: v for k, v in r.items() if k != "proposals"} for seed, r in by_seed.items()}
                    for mode, by_seed in runs.items()},
        "per_proposal": {mode: {seed: r["proposals"] for seed, r in by_seed.items()} for mode, by_seed in runs.items()},
        "figure": [str(FIGURE.with_suffix(ext).relative_to(ROOT)) for ext in (".png", ".pdf")],
    }
    if passes:
        raise SystemExit("The reader passed; this script implements decision 9 (reader failed). Stop and ask.")
    OUTPUT.write_text(json.dumps(analysis, indent=2))

    print(f"Reader check: change P={validation['results']['change']['precision']['value']:.3f} "
          f"R={validation['results']['change']['recall']['value']:.3f}; lore "
          f"P={validation['results']['lore']['precision']['value']:.3f} R={validation['results']['lore']['recall']['value']:.3f}"
          f" -> Q1/Q2 descriptive (decision 9)\n")
    for measure, label in MEASURES.items():
        print(label)
        for mode in phase2.LLM_MODES:
            s = summaries[mode][measure]
            ci = f"[{s['ci_lower']:.3f}, {s['ci_upper']:.3f}]" if "ci_lower" in s else "(n<2)"
            mean = f"{s['mean']:.3f}" if "mean" in s else "-"
            print(f"  {mode:<9} mean {mean} {ci}  runs defined {s['n']}, undefined {s['n_runs_undefined']}")
    print("\nItems per mode:")
    for mode in phase2.LLM_MODES:
        print(f"  {mode:<9} {summaries[mode]['items']}")
    d = test["difference"]
    print(f"\nQ3 test sim_lore - sim: mean diff {d['mean']:+.3f} [{d['ci_lower']:+.3f}, {d['ci_upper']:+.3f}], "
          f"W={test['wilcoxon_exact']['w_statistic']}, n={test['wilcoxon_exact']['n_pairs']}, "
          f"p={test['wilcoxon_exact']['p_value']:.4f}, family bound p={test['p_family_bound']:.4f}, "
          f"r={test['rank_biserial_r']:+.2f}, significant={test['significant_0_05']}")
    print(f"\nArtifact: {OUTPUT.relative_to(ROOT)}\nFigure: {', '.join(analysis['figure'])}")


if __name__ == "__main__":
    main()
