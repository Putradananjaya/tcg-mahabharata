"""LLMTOOLS-0 step 5: power of the confirmatory tests for 10-50 seeds (docs/FASE_LLMTOOLS_0_SPEC.md 5).

The follow-up study tests H1-H4 with the exact two-sided Wilcoxon signed-rank
test, paired by seed, Holm over 4 tests at family alpha 0.05, with a smallest
effect size of interest (SESOI) of 10 pp in D. Its spread is unknown, so it is
taken from the paired per-seed differences of the old paper
(results/ideahci/phase2_analysis.json, per_run.*.max_cell_deviation_pp,
10 seeds):

- sim_lore - sim for H1-H3 (two LLM arms), sim_lore - rs@10 for H4 (LLM arm vs
  random search), sim - rs@10 as a comparison spread.
- Each set of differences is centred, then resampled with a variance-preserving
  smoothed bootstrap (Silverman bandwidth), or drawn from a normal model with
  the same SD; the SESOI is added in both directions (-10 and +10 pp).
- Each replicate is tested with the exact Wilcoxon test at alpha / 4 = 0.0125,
  the first Holm step, so the reported power is a lower bound for Holm.
- Power = share of rejecting replicates, with a Wilson 95% interval.

Limitations written into the artifact: the SD comes from 10 seeds only, and the
tool arms may spread differently from the old arms.

Run (repository root):
    Windows: .\\venv\\Scripts\\python.exe experiments\\llmtools\\power_analysis.py
    macOS:   venv/bin/python experiments/llmtools/power_analysis.py
Config (documentation of this run): configs/llmtools/power_analysis.yaml
Artifact: results/llmtools/power_analysis.json
"""
import hashlib
import json
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

from src.infrastructure.provenance import run_provenance  # noqa: E402
from src.metrics.power import silverman_bandwidth, simulated_power, smoothed_bootstrap  # noqa: E402

EXPERIMENT_ID = "llmtools_power_analysis"
SPEC = "docs/FASE_LLMTOOLS_0_SPEC.md#5"
CONFIG = "configs/llmtools/power_analysis.yaml"
INPUT = ROOT / "results" / "ideahci" / "phase2_analysis.json"
ARTIFACT = ROOT / "results" / "llmtools" / "power_analysis.json"
METRIC = "max_cell_deviation_pp"

MASTER_SEED = 20_261_208               # numpy SeedSequence entropy; fixed before the first run
N_REPS = 20_000                        # replicates per cell
SESOI_PP = 10.0                        # spec 1.5, human decision 2026-12-07
SHIFTS_PP = (-SESOI_PP, SESOI_PP)      # both directions; the smaller power is the conservative one
FAMILY_ALPHA = 0.05
N_CONFIRMATORY = 4                     # H1-H4
ALPHA_PER_TEST = FAMILY_ALPHA / N_CONFIRMATORY
SEED_COUNTS = (10, 20, 30, 40, 45, 50)
PLANNED_SEEDS = 45                     # spec 2
TARGET_POWER = 0.80                    # spec 1.5, human decision 2026-12-07
SOURCES = (                            # (label, arm x, arm y): differences d = x - y per seed
    ("H1-H3", "sim_lore", "sim"),
    ("H4", "sim_lore", "rs@10"),
    ("comparison", "sim", "rs@10"),
)
METHODS = ("smoothed_bootstrap", "normal")


def _differences(analysis: dict, arm_x: str, arm_y: str, seeds: list) -> np.ndarray:
    x, y = analysis["per_run"][arm_x], analysis["per_run"][arm_y]
    return np.array([x[str(s)][METRIC] - y[str(s)][METRIC] for s in seeds], dtype=float)


def main() -> int:
    raw = INPUT.read_bytes()
    analysis = json.loads(raw)
    seeds = analysis["seeds"]
    started = time.perf_counter()
    print(f"LLMTOOLS-0 power analysis: {N_REPS} replicates per cell, alpha per test {ALPHA_PER_TEST}, "
          f"SESOI {SESOI_PP} pp, seeds {SEED_COUNTS}.")

    sources = {}
    for s_index, (label, arm_x, arm_y) in enumerate(SOURCES):
        d = _differences(analysis, arm_x, arm_y, seeds)
        sd = float(np.std(d, ddof=1))
        h = silverman_bandwidth(d)
        cells = []
        for m_index, method in enumerate(METHODS):
            for k_index, shift in enumerate(SHIFTS_PP):
                for n in SEED_COUNTS:
                    rng = np.random.default_rng([MASTER_SEED, s_index, m_index, k_index, n])
                    if method == "smoothed_bootstrap":
                        noise = smoothed_bootstrap(d, (N_REPS, n), rng, bandwidth=h)
                    else:
                        noise = rng.normal(0.0, sd, size=(N_REPS, n))
                    est = simulated_power(noise, shift, ALPHA_PER_TEST)
                    cells.append({"method": method, "shift_pp": shift, "n_seeds": n,
                                  "n_reps": est.n_reps, "n_reject": est.n_reject, "power": est.power,
                                  "wilson_95": [est.wilson_lower, est.wilson_upper],
                                  "n_fallback_ties_or_zeros": est.n_fallback})
        conservative = {}
        for method in METHODS:
            by_n = {n: min(c["power"] for c in cells if c["method"] == method and c["n_seeds"] == n)
                    for n in SEED_COUNTS}
            reaching = [n for n in SEED_COUNTS if by_n[n] >= TARGET_POWER]
            conservative[method] = {"power_by_n_seeds": {str(n): p for n, p in by_n.items()},
                                    "power_at_planned_seeds": by_n[PLANNED_SEEDS],
                                    "smallest_listed_n_reaching_target": reaching[0] if reaching else None}
        sources[label] = {"arm_x": arm_x, "arm_y": arm_y,
                          "observed": {"n_seeds": len(d), "differences": d.tolist(),
                                       "mean": float(d.mean()), "sd_ddof1": sd, "silverman_bandwidth": h},
                          "cells": cells, "conservative_min_over_shifts": conservative}

    artifact = {
        "experiment": EXPERIMENT_ID, "spec": SPEC, "config": CONFIG,
        "provenance": run_provenance(ROOT),
        "input": {"path": str(INPUT.relative_to(ROOT)), "sha256": hashlib.sha256(raw).hexdigest(),
                  "metric": METRIC, "seeds": seeds},
        "settings": {"master_seed": MASTER_SEED, "rng": "numpy default_rng(SeedSequence([master_seed, "
                     "source_index, method_index, shift_index, n_seeds]))", "n_reps": N_REPS,
                     "sesoi_pp": SESOI_PP, "shifts_pp": list(SHIFTS_PP), "family_alpha": FAMILY_ALPHA,
                     "n_confirmatory": N_CONFIRMATORY, "alpha_per_test": ALPHA_PER_TEST,
                     "seed_counts": list(SEED_COUNTS), "planned_seeds": PLANNED_SEEDS,
                     "target_power": TARGET_POWER, "methods": list(METHODS),
                     "test": "exact two-sided Wilcoxon signed-rank (src.metrics.inference)"},
        "sources": sources,
        "limitations": ["SD estimated from 10 seeds only",
                        "the tool arms of the follow-up study may spread differently from the old arms",
                        "alpha/4 gives a lower bound for the power of Holm's procedure"],
        "elapsed_s": time.perf_counter() - started,
    }
    ARTIFACT.parent.mkdir(parents=True, exist_ok=True)
    ARTIFACT.write_text(json.dumps(artifact, indent=1))

    print(f"\nConservative power (smaller of the two shift directions), alpha {ALPHA_PER_TEST}:")
    header = "  source      method               SD    " + "  ".join(f"n={n:<4}" for n in SEED_COUNTS)
    print(header)
    for label, src in sources.items():
        for method in METHODS:
            row = src["conservative_min_over_shifts"][method]["power_by_n_seeds"]
            print(f"  {label:<11} {method:<19} {src['observed']['sd_ddof1']:5.2f}  "
                  + "  ".join(f"{row[str(n)]:.3f}" for n in SEED_COUNTS))
    print(f"\nArtifact: {ARTIFACT.relative_to(ROOT)} ({artifact['elapsed_s']:.0f} s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
