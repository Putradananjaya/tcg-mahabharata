"""IDEAHCI-2 Langkah 5: pre-registered analysis (docs/FASE_IDEAHCI_2_SPEC.md 4).

Reads ONLY results/ideahci/phase2_baselines.json and results/ideahci/phase2_llm.json
(no simulation, no LLM, no number typed in by hand) and writes
results/ideahci/phase2_analysis.json and two figures in figures/ideahci/.

1. Consistency checks between the two artifacts (same seeds, both complete,
   identical start evaluation per seed in every arm = common random numbers).
2. Per run: primary metric with the "no improvement" rule (spec decision 5),
   via src.metrics.phase2_scoring.score_run.
3. Per arm (8 arms): mean +/- 95% t-interval, balanced and lore-feasible
   proportions with Wilson 95% intervals, fallback counts, evaluations used;
   for the LLM arms also reply counts and latency.
4. Comparisons, paired by seed: exact Wilcoxon, rank-biserial r, mean paired
   difference with a t-interval; Holm within the primary family (H1, H2) and
   separately within the secondary family (spec decision 6).
5. Figures: primary metric per arm (points per seed + mean and 95% CI), and
   the in-loop best-so-far curve against the number of evaluations.

Run (repository root, repo venv):
    venv/bin/python experiments/ideahci/analyze_phase2.py
Config (documentation of this run): configs/ideahci/analyze_phase2.yaml
"""
import hashlib
import json
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

import matplotlib  # noqa: E402

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from src.infrastructure import ideahci_phase2 as phase2  # noqa: E402
from src.infrastructure.provenance import last_commit_touching, run_provenance  # noqa: E402
from src.metrics.inference import mean_ci_t  # noqa: E402
from src.metrics.phase2_scoring import (  # noqa: E402
    best_so_far_curve, compare_family, score_run, summarize_arm,
)
from src.simulator.theta_evaluator import PARITY_BAND_PP  # noqa: E402

EXPERIMENT_ID = "ideahci_phase2_analysis"
SPEC = "docs/FASE_IDEAHCI_2_SPEC.md (Langkah 5)"
CONFIG = "configs/ideahci/analyze_phase2.yaml"
BASELINES_ARTIFACT = Path("results/ideahci/phase2_baselines.json")
LLM_ARTIFACT = Path("results/ideahci/phase2_llm.json")
OUTPUT = ROOT / "results" / "ideahci" / "phase2_analysis.json"
FIGURES = ROOT / "figures" / "ideahci"

# Display order: by budget (LLM arms and the @10 baselines use at most 10 evaluations).
ARM_ORDER = ("none", "sim", "sim_lore", "rs@10", "rls@10", "rs@100", "rls@100", "nsga2@100")
CURVE_GENERATORS = ("sim_lore", "sim", "none", "rs", "rls", "nsga2")   # categorical slot order
LLM_CURVE_POINTS = 10

# Figure styling: reference categorical palette (light), validated with the dataviz
# skill's validate_palette.js (all checks pass; contrast < 3:1 for four slots, so
# every series also has its own marker and line style and the legend names it).
SERIES = {
    "sim_lore": {"color": "#257de0", "marker": "o", "linestyle": "-", "label": "LLM sim_lore"},
    "sim": {"color": "#f47230", "marker": "s", "linestyle": "-", "label": "LLM sim"},
    "none": {"color": "#00b894", "marker": "^", "linestyle": "-", "label": "LLM none"},
    "rs": {"color": "#f2a600", "marker": "v", "linestyle": "--", "label": "random search"},
    "rls": {"color": "#ee7fac", "marker": "D", "linestyle": "--", "label": "random local search"},
    "nsga2": {"color": "#008a17", "marker": "X", "linestyle": "--", "label": "NSGA-II"},
}
GROUP_COLORS = {"llm": "#257de0", "baseline": "#f47230"}
TEXT_PRIMARY, TEXT_SECONDARY, GRID = "#191919", "#666666", "#e6e6e6"
FIGURE_DPI = 300
FONT_SIZE = 8
JITTER_SPAN = 0.30


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check_inputs(baselines: dict, llm: dict) -> dict:
    """Stop if the two artifacts cannot be paired; return what was checked."""
    problems = []
    if baselines["status"] != "complete" or llm["status"] != "complete":
        problems.append("an input artifact is not complete")
    if baselines["seeds"] != llm["seeds"] or baselines["seeds"] != phase2.run_seeds():
        problems.append("the two artifacts do not use the spec's seeds")
    crn_identical = 0
    for seed in map(str, llm["seeds"]):
        starts = [llm["runs"][m][seed]["start_evaluation"] for m in phase2.LLM_MODES]
        starts += [baselines["runs"][a][seed]["search"]["start"]["evaluation"] for a in phase2.BASELINES]
        wins = {json.dumps({k: v["wins"] for k, v in s["payoff_matrix"].items()}, sort_keys=True) for s in starts}
        crn_identical += len(wins) == 1
    if crn_identical != len(llm["seeds"]):
        problems.append("start evaluations differ between arms (common random numbers broken)")
    if problems:
        raise SystemExit("Input check failed: " + "; ".join(problems))
    return {"seeds_match_spec": True, "both_complete": True,
            "start_evaluation_identical_across_arms": f"{crn_identical}/{len(llm['seeds'])} seeds"}


def per_run_scores(baselines: dict, llm: dict, seeds: list) -> tuple:
    """scores[arm][seed] and extra per-run facts (evaluations used, reply counts)."""
    scores, facts = {}, {}
    for mode in phase2.LLM_MODES:
        scores[mode], facts[mode] = {}, {}
        for seed in map(str, seeds):
            run = llm["runs"][mode][seed]
            lore = None if run["selected_lore"] is None else run["selected_lore"]["feasible"]
            scores[mode][seed] = score_run(run["final_validation"], lore,
                                           baselines["reference"][seed]["validation"])
            summary = llm["per_seed"][mode][seed]
            facts[mode][seed] = {"evaluations_used": summary["n_usable_replies"],
                                 "selected_iteration": run["selected_iteration"],
                                 "llm_run_summary": summary}  # raw values, before the scoring rule
    for arm, spec in phase2.BASELINES.items():
        for label, budget in spec["reported"].items():
            scores[label], facts[label] = {}, {}
            for seed in map(str, seeds):
                unit = baselines["runs"][arm][seed]
                pick = unit["picks"][label]
                lore = None if pick["lore"] is None else pick["lore"]["feasible"]
                scores[label][seed] = score_run(pick["validation"], lore, baselines["reference"][seed]["validation"])
                facts[label][seed] = {"evaluations_used": min(unit["search"]["n_evaluations"], budget),
                                      "selected_iteration": pick["selected_iteration"]}
    return scores, facts


def llm_reply_summary(llm: dict) -> dict:
    out = {}
    for mode in phase2.LLM_MODES:
        runs = list(llm["per_seed"][mode].values())
        latencies = [x for r in runs for x in r["llm_latency_s"]]
        out[mode] = {
            "replies": sum(r["n_iterations"] for r in runs),
            "usable": sum(r["n_usable_replies"] for r in runs),
            "truncated": sum(r["n_truncated_replies"] for r in runs),
            "rejected_too_many_changes": sum(r["n_rejected_too_many_changes"] for r in runs),
            "interruptions": sum(r["n_interruptions"] for r in runs),
            "latency_s_mean": statistics.mean(latencies),
            "latency_s_max": max(latencies),
            "max_prompt_eval_count": max(r["max_prompt_eval_count"] for r in runs),
        }
    return out


def curves(baselines: dict, llm: dict, seeds: list) -> dict:
    """Mean (and 95% t-interval) over seeds of the in-loop best-so-far curve per generator."""
    out = {}
    for generator in CURVE_GENERATORS:
        per_seed = []
        for seed in map(str, seeds):
            if generator in phase2.LLM_MODES:
                run = llm["runs"][generator][seed]
                start = {"lore": run["start_lore"], "evaluation": run["start_evaluation"]}
                evaluated = [r for r in run["iterations"] if r.get("usable")]
                n_points = 1 if generator == "none" else LLM_CURVE_POINTS
            else:
                search = baselines["runs"][generator][seed]["search"]
                start, evaluated = search["start"], search["candidates"]
                n_points = phase2.BASELINES[generator]["run_budget"]
            per_seed.append(best_so_far_curve(start, evaluated, n_points))
        points = []
        for k in range(len(per_seed[0])):
            ci = mean_ci_t([c[k] for c in per_seed])
            points.append({"evaluations": k, "mean": ci["mean"], "ci_lower": ci["ci_lower"], "ci_upper": ci["ci_upper"]})
        out[generator] = {"per_seed": {str(s): c for s, c in zip(seeds, per_seed)}, "mean": points}
    return out


def _style_axes(ax):
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(TEXT_SECONDARY)
    ax.tick_params(colors=TEXT_SECONDARY, labelcolor=TEXT_PRIMARY, labelsize=FONT_SIZE)
    ax.grid(axis="y", color=GRID, linewidth=0.6)
    ax.set_axisbelow(True)


def figure_primary(scores: dict, summaries: dict, seeds: list, reference_mean: float, path: Path):
    fig, ax = plt.subplots(figsize=(7.0, 3.0))
    _style_axes(ax)
    n = len(seeds)
    for x, arm in enumerate(ARM_ORDER):
        color = GROUP_COLORS["llm" if arm in phase2.LLM_MODES else "baseline"]
        for i, seed in enumerate(map(str, seeds)):
            s = scores[arm][seed]
            offset = (i - (n - 1) / 2) / (n - 1) * JITTER_SPAN
            ax.plot(x + offset, s["max_cell_deviation_pp"], marker="o", markersize=4, linestyle="none",
                    markerfacecolor="white" if s["fallback"] else color, markeredgecolor=color,
                    markeredgewidth=1.0, alpha=0.9, zorder=3)
        primary = summaries[arm]["primary"]
        ax.errorbar(x + JITTER_SPAN / 2 + 0.12, primary["mean"],
                    yerr=[[primary["mean"] - primary["ci_lower"]], [primary["ci_upper"] - primary["mean"]]],
                    fmt="D", markersize=4, color=TEXT_PRIMARY, capsize=2.5, linewidth=1.2, zorder=4)
    ax.axhline(PARITY_BAND_PP, color=TEXT_SECONDARY, linestyle="--", linewidth=0.9, zorder=1)
    ax.text(-0.5, PARITY_BAND_PP + 0.8, "balanced (± 10 pp)",
            ha="left", va="bottom", fontsize=FONT_SIZE - 1, color=TEXT_SECONDARY)
    ax.axhline(reference_mean, color=TEXT_SECONDARY, linestyle=":", linewidth=0.9, zorder=1)
    ax.text(len(ARM_ORDER) - 0.45, reference_mean - 0.8, "start design (SMART_START)",
            ha="right", va="top", fontsize=FONT_SIZE - 1, color=TEXT_SECONDARY)
    ax.axvline(4.5, color=GRID, linewidth=1.0)
    ax.text(2.0, 53.5, "≤ 10 evaluations", ha="center", fontsize=FONT_SIZE, color=TEXT_SECONDARY)
    ax.text(6.0, 53.5, "100 evaluations", ha="center", fontsize=FONT_SIZE, color=TEXT_SECONDARY)
    ax.set_xticks(range(len(ARM_ORDER)))
    ax.set_xticklabels(ARM_ORDER, fontsize=FONT_SIZE)
    ax.set_xlim(-0.6, len(ARM_ORDER) - 0.4)
    ax.set_ylim(0, 56)
    ax.set_ylabel("largest deviation from 50% (pp)\nfinal validation, n = 20,000/cell",
                  fontsize=FONT_SIZE, color=TEXT_PRIMARY)
    handles = [
        plt.Line2D([], [], marker="o", linestyle="none", color=GROUP_COLORS["llm"], markersize=4, label="LLM designer (one run per seed)"),
        plt.Line2D([], [], marker="o", linestyle="none", color=GROUP_COLORS["baseline"], markersize=4, label="baseline (one run per seed)"),
        plt.Line2D([], [], marker="o", linestyle="none", markerfacecolor="white", markeredgecolor=TEXT_SECONDARY,
                   markersize=4, label="scored as start design (no usable or lore-feasible pick)"),
        plt.Line2D([], [], marker="D", linestyle="-", color=TEXT_PRIMARY, markersize=4, label=f"mean ± 95% CI (t, n = {n})"),
    ]
    ax.legend(handles=handles, fontsize=FONT_SIZE - 1, frameon=False, loc="upper center",
              bbox_to_anchor=(0.5, -0.12), ncol=2)
    fig.tight_layout()
    fig.savefig(path.with_suffix(".png"), dpi=FIGURE_DPI, bbox_inches="tight")
    fig.savefig(path.with_suffix(".pdf"), bbox_inches="tight")
    plt.close(fig)


def figure_curves(curve_data: dict, n_seeds: int, path: Path):
    fig, ax = plt.subplots(figsize=(7.0, 3.0))
    _style_axes(ax)
    for generator in CURVE_GENERATORS:
        style = SERIES[generator]
        points = [p for p in curve_data[generator]["mean"] if p["evaluations"] >= 1]
        xs = [p["evaluations"] for p in points]
        ys = [p["mean"] for p in points]
        mark_every = 1 if len(xs) <= LLM_CURVE_POINTS else [0, 4, 9, 19, 49, len(xs) - 1]
        single = len(xs) == 1  # mode "none": one proposal, drawn on top and larger
        ax.plot(xs, ys, color=style["color"], linestyle=style["linestyle"], linewidth=2.0,
                marker=style["marker"], markersize=8 if single else 5, markevery=mark_every,
                label=style["label"] + (" (1 proposal)" if single else ""),
                markeredgecolor="white", markeredgewidth=0.6, zorder=5 if single else 3)
    ax.axhline(PARITY_BAND_PP, color=TEXT_SECONDARY, linestyle="--", linewidth=0.9, zorder=1)
    ax.text(0.95, PARITY_BAND_PP - 0.8, "balanced band (± 10 pp)", ha="left", va="top",
            fontsize=FONT_SIZE - 1, color=TEXT_SECONDARY)
    ax.set_xscale("log")
    ax.set_xlim(0.9, 110)
    ax.set_xticks([1, 2, 5, 10, 20, 50, 100])
    ax.set_xticklabels(["1", "2", "5", "10", "20", "50", "100"])
    ax.set_ylim(0, 52)
    ax.set_xlabel("simulator evaluations (log scale)", fontsize=FONT_SIZE, color=TEXT_PRIMARY)
    ax.set_ylabel(f"best-so-far largest deviation (pp)\nin-loop, n = 2,000/cell, mean of {n_seeds} seeds",
                  fontsize=FONT_SIZE, color=TEXT_PRIMARY)
    ax.legend(fontsize=FONT_SIZE - 1, frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.2), ncol=3)
    fig.tight_layout()
    fig.savefig(path.with_suffix(".png"), dpi=FIGURE_DPI, bbox_inches="tight")
    fig.savefig(path.with_suffix(".pdf"), bbox_inches="tight")
    plt.close(fig)


def main():
    baselines = json.loads((ROOT / BASELINES_ARTIFACT).read_text())
    llm = json.loads((ROOT / LLM_ARTIFACT).read_text())
    checks = check_inputs(baselines, llm)
    seeds = llm["seeds"]

    scores, facts = per_run_scores(baselines, llm, seeds)
    summaries = {arm: dict(summarize_arm([scores[arm][str(s)] for s in seeds]),
                           evaluations_used_mean=statistics.mean(facts[arm][str(s)]["evaluations_used"] for s in seeds))
                 for arm in ARM_ORDER}
    primary = compare_family(scores, seeds, phase2.PRIMARY_COMPARISONS)
    secondary = compare_family(scores, seeds, phase2.SECONDARY_COMPARISONS)
    curve_data = curves(baselines, llm, seeds)
    reference_values = [baselines["reference"][str(s)]["validation"]["max_cell_deviation_pp"] for s in seeds]

    FIGURES.mkdir(parents=True, exist_ok=True)
    figure_paths = {"primary_metric": FIGURES / "phase2_primary_metric", "best_so_far": FIGURES / "phase2_best_so_far"}
    figure_primary(scores, summaries, seeds, statistics.mean(reference_values), figure_paths["primary_metric"])
    figure_curves(curve_data, len(seeds), figure_paths["best_so_far"])

    analysis = {
        "experiment": EXPERIMENT_ID,
        "spec": SPEC,
        "config": CONFIG,
        "provenance": run_provenance(ROOT),
        "inputs": {str(p): {"sha256": sha256_file(ROOT / p), "last_commit": last_commit_touching(ROOT, str(p))}
                   for p in (BASELINES_ARTIFACT, LLM_ARTIFACT)},
        "input_checks": checks,
        "seeds": seeds,
        "rules": {
            "primary_metric": "largest deviation from 50% over the 6 cross-faction cells, final validation n=20000/cell",
            "no_improvement_rule": "no usable proposal, or selected design lore-infeasible -> SMART_START's value at the same validation seed (spec decision 5)",
            "interval": "mean +/- 95% t-interval, df = n - 1",
            "test": "exact two-sided Wilcoxon signed-rank on d = arm_a - arm_b per seed, zero differences dropped",
            "effect_size": "rank-biserial r = (W+ - W-) / (W+ + W-); r < 0 means arm_a lower (better)",
            "multiplicity": "Holm, alpha 0.05, within the primary family and within the secondary family separately",
            "curve": "in-loop deviation of the design the selection rule picks after k evaluations; a lore-infeasible pick counts as the start; mean over seeds",
        },
        "reference_smart_start": {"per_seed": dict(zip(map(str, seeds), reference_values)),
                                  "summary": mean_ci_t(reference_values)},
        "per_arm": summaries,
        "per_run": {arm: {s: dict(scores[arm][s], **facts[arm][s]) for s in map(str, seeds)} for arm in ARM_ORDER},
        "comparisons": {"primary": primary, "secondary": secondary},
        "llm_replies": llm_reply_summary(llm),
        "curves": curve_data,
        "figures": {k: [str(v.with_suffix(ext).relative_to(ROOT)) for ext in (".png", ".pdf")]
                    for k, v in figure_paths.items()},
    }
    OUTPUT.write_text(json.dumps(analysis, indent=2))

    print(f"Input checks: {checks}\n")
    print(f"{'arm':<10} {'mean':>6}  {'95% CI (t)':<16} {'balanced':>8} {'lore ok':>7} {'scored as start':>15} {'evals':>6}")
    for arm in ARM_ORDER:
        s = summaries[arm]
        p = s["primary"]
        print(f"{arm:<10} {p['mean']:6.2f}  [{p['ci_lower']:5.2f}, {p['ci_upper']:5.2f}]  "
              f"{s['balanced']['count']:>5}/{s['n']} {s['selected_lore_feasible']['count']:>5}/{s['n']} "
              f"{sum(s['fallbacks'].values()):>12}/{s['n']} {s['evaluations_used_mean']:6.1f}")
    for name, family in (("PRIMARY", primary), ("SECONDARY", secondary)):
        print(f"\n{name} (Holm within family)")
        for c in family:
            d = c["difference"]
            print(f"  {c['id']}: {c['arm_a']} - {c['arm_b']}: mean diff {d['mean']:+6.2f}pp "
                  f"[{d['ci_lower']:+.2f}, {d['ci_upper']:+.2f}], {c['arm_a']} lower in {c['n_seeds_a_lower']}/{len(seeds)}, "
                  f"W={c['wilcoxon_exact']['w_statistic']:.1f}, p={c['wilcoxon_exact']['p_value']:.4f}, "
                  f"p_holm={c['p_holm']:.4f}, r={c['rank_biserial_r']:+.2f}, "
                  f"significant={c['significant_holm_0_05']}")
    print(f"\nArtifact: {OUTPUT.relative_to(ROOT)}")
    for paths in analysis["figures"].values():
        print("Figure:", ", ".join(paths))


if __name__ == "__main__":
    main()
