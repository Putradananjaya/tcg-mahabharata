"""IDEAHCI-2 Langkah 3: the non-LLM baselines for 10 seeds (docs/FASE_IDEAHCI_2_SPEC.md).

For every seed index i (run seed 21,000,000 + i x 1,000,000, shared with the
LLM arms):
  1. reference: SMART_START validated at n=20,000/cell with the run's
     validation seed (needed for the "no improvement" rule, spec decision 5);
  2. rs, rls (100 evaluations each) and nsga2 (99 evaluations) from
     src.optim.ideahci_baselines;
  3. final validation at n=20,000/cell of each reported pick: rs@10, rs@100,
     rls@10, rls@100, nsga2@100. The @10 pick is the best of the first 10
     evaluations of the 100-evaluation run, which is the run a budget of 10
     would have made (tested in tests/test_ideahci_baselines.py).
No statistics across seeds here: that is Langkah 5 (analyze_phase2.py).

SESSIONS: each (seed, arm) unit is saved under
results/ideahci/checkpoints/phase2_baselines/ (not committed) when it
finishes. Ctrl+C stops safely; the unit in progress (at most ~9 minutes of
work) is redone from the start next time -- it is deterministic, so the
result is the same. Run the same command again to continue. A checkpoint
written with other settings or other code is never mixed in: the runner
stops and says which one.

Run (repository root, repo venv; Ollama is NOT needed):
    caffeinate -i venv/bin/python experiments/ideahci/exp_phase2_baselines.py
Config (documentation of this run): configs/ideahci/exp_phase2_baselines.yaml
Artifact (written when every unit is complete): results/ideahci/phase2_baselines.json
"""
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

import json  # noqa: E402

from src.agents_llm.balance_designer import (  # noqa: E402
    MAX_CHANGES, N_FEEDBACK, N_VALIDATE, SELECTION_RULE,
)
from src.constraints.lore import feasibility_report  # noqa: E402
from src.infrastructure import ideahci_phase2 as phase2  # noqa: E402
from src.infrastructure.provenance import run_provenance  # noqa: E402
from src.optim.ideahci_baselines import (  # noqa: E402
    DEFAULT_MAX_DRAWS, NSGA2_POP_SIZE, run_baseline, select_within_budget,
)
from src.simulator.fitness import SMART_START  # noqa: E402
from src.simulator.theta_evaluator import evaluate_theta  # noqa: E402

EXPERIMENT_ID = "ideahci_phase2_baselines"
SPEC = "docs/FASE_IDEAHCI_2_SPEC.md (Langkah 3)"
CONFIG = "configs/ideahci/exp_phase2_baselines.yaml"
ARTIFACT = ROOT / "results" / "ideahci" / "phase2_baselines.json"
CHECKPOINT_DIR = ROOT / "results" / "ideahci" / "checkpoints" / "phase2_baselines"
CODE_PATHS = ("src", "data", "experiments/ideahci/exp_phase2_baselines.py")
EXIT_INTERRUPTED = 130


def default_settings() -> dict:
    return {
        "theta_start": "src.simulator.fitness.SMART_START",
        "theta_start_sha256": phase2.sha256_json(SMART_START),
        "n_feedback": N_FEEDBACK,
        "n_validate": N_VALIDATE,
        "max_changes": MAX_CHANGES,
        "pop_size": NSGA2_POP_SIZE,
        "max_draws": DEFAULT_MAX_DRAWS,
        "baselines": phase2.BASELINES,
        "selection_rule": SELECTION_RULE,
    }


class CheckpointMismatch(SystemExit):
    pass


def _load_or_none(path: Path, fingerprint: dict):
    if not path.exists():
        return None
    saved = json.loads(path.read_text())
    if saved.get("fingerprint") != fingerprint:
        raise CheckpointMismatch(
            f"{path} was written with other settings or other code than this run.\n"
            "It is not mixed in. Find out why before deleting or moving it (CLAUDE.md Aturan 5.6).")
    return saved


def _validated_pick(pick, evaluate, run_seed: int, n_validate: int, lore_check) -> dict:
    if pick is None:
        return {"selected_iteration": None, "theta": None, "lore": None, "validation": None}
    return {
        "selected_iteration": pick["iteration"],
        "theta": pick["theta"],
        "lore": lore_check(pick["theta"]),
        "validation": evaluate(pick["theta"], n_validate, phase2.validation_seed(run_seed)),
    }


def run_reference(run_seed: int, settings: dict, evaluate, checkpoint_dir: Path, code: dict,
                  theta_start: dict, lore_check) -> dict:
    fingerprint = {"unit": "reference", "run_seed": run_seed, "settings": settings, "code": code}
    path = checkpoint_dir / f"reference_seed{run_seed}.json"
    saved = _load_or_none(path, fingerprint)
    if saved is not None:
        return saved
    start = time.perf_counter()
    unit = {
        "fingerprint": fingerprint,
        "provenance": run_provenance(ROOT),
        "theta": dict(theta_start),
        "lore": lore_check(theta_start),
        "validation": evaluate(theta_start, settings["n_validate"], phase2.validation_seed(run_seed)),
        "elapsed_s": None,
    }
    unit["elapsed_s"] = time.perf_counter() - start
    phase2.write_atomic(path, unit)
    return unit


def run_arm(arm: str, run_seed: int, settings: dict, evaluate, checkpoint_dir: Path, code: dict,
            theta_start: dict, lore_check, log) -> dict:
    spec = settings["baselines"][arm]
    rng_seed = run_seed + spec["rng_offset"]
    fingerprint = {"unit": arm, "run_seed": run_seed, "rng_seed": rng_seed, "settings": settings, "code": code}
    path = checkpoint_dir / f"{arm}_seed{run_seed}.json"
    saved = _load_or_none(path, fingerprint)
    if saved is not None:
        return saved
    start = time.perf_counter()
    search = run_baseline(arm, theta_start, evaluate, run_seed, rng_seed, spec["run_budget"],
                          n_feedback=settings["n_feedback"], max_changes=settings["max_changes"],
                          pop_size=settings["pop_size"], max_draws=settings["max_draws"],
                          lore_check=lore_check, log=log)
    picks = {}
    for label, budget in spec["reported"].items():
        pick = select_within_budget(search, budget)
        log(f"    validating {label} (n={settings['n_validate']}/cell)...")
        picks[label] = dict(budget=budget, **_validated_pick(pick, evaluate, run_seed, settings["n_validate"],
                                                             lore_check))
    unit = {"fingerprint": fingerprint, "provenance": run_provenance(ROOT), "search": search,
            "picks": picks, "elapsed_s": time.perf_counter() - start}
    phase2.write_atomic(path, unit)
    return unit


def per_seed_line(label: str, pick: dict, search: dict) -> str:
    validation = pick["validation"]
    final = ("no pick" if validation is None else
             f"max dev {validation['max_cell_deviation_pp']:6.2f}pp, balanced={validation['balanced']}")
    return (f"  {label:<10} evaluations {min(search['n_evaluations'], pick['budget']):>3}, "
            f"stop {search['stop_reason']:<17} -> {final}")


def run_all(settings: dict, seeds: list, evaluate, checkpoint_dir: Path, artifact_path: Path,
            theta_start: dict = SMART_START, lore_check=feasibility_report, log=print) -> dict:
    """Every (seed, unit) in seed-major order, then the artifact. Returns the artifact."""
    code = phase2.code_versions(ROOT, CODE_PATHS)
    references, runs = {}, {arm: {} for arm in settings["baselines"]}
    for index, run_seed in enumerate(seeds):
        log(f"\n{'=' * 70}\nseed {index + 1}/{len(seeds)}: run seed {run_seed}\n{'=' * 70}")
        references[str(run_seed)] = run_reference(run_seed, settings, evaluate, checkpoint_dir, code,
                                                  theta_start, lore_check)
        ref = references[str(run_seed)]["validation"]
        log(f"  reference SMART_START: max dev {ref['max_cell_deviation_pp']:.2f}pp")
        for arm in settings["baselines"]:
            started = time.perf_counter()
            log(f"  {arm} ...")
            unit = run_arm(arm, run_seed, settings, evaluate, checkpoint_dir, code, theta_start, lore_check, log)
            runs[arm][str(run_seed)] = unit
            for label, pick in unit["picks"].items():
                log(per_seed_line(label, pick, unit["search"]))
            log(f"  ({(time.perf_counter() - started) / 60:.1f} min in this session)")

    units = list(references.values()) + [u for by_seed in runs.values() for u in by_seed.values()]
    dirty_units = sum(bool(u["provenance"]["git_dirty"]) for u in units)
    if dirty_units:
        log(f"\nWARNING: {dirty_units} unit(s) ran with uncommitted changes to tracked files "
            "(provenance.git_dirty). Recorded in the artifact; check before committing it.")
    artifact = {
        "experiment": EXPERIMENT_ID,
        "spec": SPEC,
        "config": CONFIG,
        "status": "complete",
        "provenance": run_provenance(ROOT),
        "code_versions": code,
        "n_units_with_uncommitted_changes": dirty_units,
        "settings": settings,
        "seeds": seeds,
        "validation_seeds": [phase2.validation_seed(s) for s in seeds],
        "reference": references,
        "runs": runs,
        "per_seed": {
            label: {
                str(s): {
                    "max_cell_deviation_pp": None if runs[arm][str(s)]["picks"][label]["validation"] is None
                    else runs[arm][str(s)]["picks"][label]["validation"]["max_cell_deviation_pp"],
                    "balanced": None if runs[arm][str(s)]["picks"][label]["validation"] is None
                    else runs[arm][str(s)]["picks"][label]["validation"]["balanced"],
                    "lore_feasible": None if runs[arm][str(s)]["picks"][label]["lore"] is None
                    else runs[arm][str(s)]["picks"][label]["lore"]["feasible"],
                    "stop_reason": runs[arm][str(s)]["search"]["stop_reason"],
                }
                for s in seeds
            }
            for arm, spec in settings["baselines"].items() for label in spec["reported"]
        },
        "note": "Raw per-seed values only; statistics across seeds are produced by "
                "experiments/ideahci/analyze_phase2.py (spec 4).",
    }
    artifact_path.parent.mkdir(parents=True, exist_ok=True)
    # Compact JSON: ~3,000 full evaluations (every candidate's payoff matrix is kept).
    artifact_path.write_text(json.dumps(artifact, separators=(",", ":")))
    return artifact


def main():
    seeds = phase2.run_seeds()
    print(f"IDEAHCI-2 baselines: {', '.join(phase2.BASELINES)} for {len(seeds)} seeds "
          f"({seeds[0]} ... {seeds[-1]}). About 28 minutes per seed on the M4.")
    print(f"Each finished unit is saved in {CHECKPOINT_DIR.relative_to(ROOT)}/. "
          "Ctrl+C stops safely; run the same command to continue.")
    try:
        run_all(default_settings(), seeds, evaluate_theta, CHECKPOINT_DIR, ARTIFACT)
    except KeyboardInterrupt:
        print("\n\nStopped by Ctrl+C. Finished units are saved; the unit in progress will be redone "
              "(same result, it is deterministic). The laptop can sleep or move now; run the same "
              "command again to continue.")
        sys.exit(EXIT_INTERRUPTED)
    print(f"\nAll units complete. Artifact: {ARTIFACT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
