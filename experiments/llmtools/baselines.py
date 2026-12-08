"""Baselines of the follow-up study for its 50 seeds (part of LLMTOOLS-4, moved earlier; human decision 2026-12-08).

For every main seed (src/infrastructure/llmtools_seeds.py, docs/FASE_LLMTOOLS_0_SPEC.md 2)
this runs the SMART_START reference and the rs, rls and nsga2 baselines with the
UNCHANGED unit functions of experiments/ideahci/exp_phase2_baselines.py (settings of the
old paper: rs@10/100, rls@10/100, nsga2@100, 2,000 games per cell in the loop,
20,000 at validation, common random numbers per seed). Units run in parallel; each
is deterministic, so the numbers do not depend on the number of workers or on
the machine (cross-platform check, LLMTOOLS-0 step 4). Statistics across seeds
belong to the analysis phase (LLMTOOLS-5), not to this runner.

Run (repository root):
    Windows: .\\venv\\Scripts\\python.exe experiments\\llmtools\\baselines.py --workers 4
Sessions: every finished unit is saved under CHECKPOINT_DIR (not committed);
Ctrl+C stops, the same command continues (the unit in progress is redone).
Config (documentation): configs/llmtools/baselines.yaml
Artifact: results/llmtools/baselines.json
"""
import argparse
import importlib.util
import json
import multiprocessing
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

from src.constraints.lore import feasibility_report  # noqa: E402
from src.infrastructure import ideahci_phase2 as phase2  # noqa: E402
from src.infrastructure.llmtools_seeds import main_seeds  # noqa: E402
from src.infrastructure.provenance import run_provenance  # noqa: E402
from src.simulator.fitness import SMART_START  # noqa: E402
from src.simulator.theta_evaluator import evaluate_theta  # noqa: E402

EXPERIMENT_ID = "llmtools_baselines"
SPEC = "docs/FASE_LLMTOOLS_0_SPEC.md#6"
CONFIG = "configs/llmtools/baselines.yaml"
BASELINE_RUNNER = ROOT / "experiments" / "ideahci" / "exp_phase2_baselines.py"
ARTIFACT = ROOT / "results" / "llmtools" / "baselines.json"
CHECKPOINT_DIR = ROOT / "results" / "llmtools" / "checkpoints" / "baselines"
CODE_PATHS = ("src/simulator", "src/domain", "src/constraints", "src/optim", "data",
              "experiments/ideahci/exp_phase2_baselines.py", "experiments/llmtools/baselines.py")
UNIT_ORDER = ("rs", "nsga2", "rls", "reference")       # longest first, for an even spread over workers
EXIT_INTERRUPTED = 130

_BASE = None


def baseline_runner():
    """The old runner as a module (loaded once per process), so its unit functions run unchanged."""
    global _BASE
    if _BASE is None:
        spec = importlib.util.spec_from_file_location("exp_phase2_baselines", BASELINE_RUNNER)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _BASE = module
    return _BASE


def _quiet(*_args, **_kwargs) -> None:
    return None


def run_unit(job: tuple) -> tuple:
    """One unit (reference or one baseline for one seed). Top-level for Windows (spawn)."""
    unit, seed, checkpoint_dir, code = job
    base = baseline_runner()
    settings = base.default_settings()
    if unit == "reference":
        out = base.run_reference(seed, settings, evaluate_theta, Path(checkpoint_dir), code, SMART_START,
                                 feasibility_report)
    else:
        out = base.run_arm(unit, seed, settings, evaluate_theta, Path(checkpoint_dir), code, SMART_START,
                           feasibility_report, _quiet)
    return unit, seed, out["elapsed_s"]


def build_artifact(seeds: list, settings: dict, code: dict, references: dict, runs: dict) -> dict:
    units = list(references.values()) + [u for by_seed in runs.values() for u in by_seed.values()]
    per_seed = {}
    for arm, spec in settings["baselines"].items():
        for label in spec["reported"]:
            per_seed[label] = {}
            for s in seeds:
                pick = runs[arm][str(s)]["picks"][label]
                per_seed[label][str(s)] = {
                    "max_cell_deviation_pp": None if pick["validation"] is None
                    else pick["validation"]["max_cell_deviation_pp"],
                    "balanced": None if pick["validation"] is None else pick["validation"]["balanced"],
                    "lore_feasible": None if pick["lore"] is None else pick["lore"]["feasible"],
                    "stop_reason": runs[arm][str(s)]["search"]["stop_reason"],
                }
    return {
        "experiment": EXPERIMENT_ID, "spec": SPEC, "config": CONFIG, "status": "complete",
        "provenance": run_provenance(ROOT), "code_versions": code,
        "n_units_with_uncommitted_changes": sum(bool(u["provenance"]["git_dirty"]) for u in units),
        "platforms": sorted({u["provenance"]["platform"] for u in units}),
        "unit_time_s_total": sum(u["elapsed_s"] for u in units),
        "settings": settings, "seeds": seeds,
        "validation_seeds": [phase2.validation_seed(s) for s in seeds],
        "reference": references, "runs": runs, "per_seed": per_seed,
        "note": "Raw per-seed values only; statistics across seeds belong to LLMTOOLS-5.",
    }


def run_all(seeds: list, workers: int, checkpoint_dir: Path = CHECKPOINT_DIR, artifact_path: Path = ARTIFACT) -> dict:
    base = baseline_runner()
    settings = base.default_settings()
    code = phase2.code_versions(ROOT, CODE_PATHS)
    jobs = [(unit, s, str(checkpoint_dir), code) for unit in UNIT_ORDER for s in seeds]
    started = time.perf_counter()

    def report(done: int, unit: str, seed: int) -> None:
        print(f"  {done}/{len(jobs)} units ({unit}, seed {seed}); "
              f"{(time.perf_counter() - started) / 3600:.2f} h in this session", flush=True)

    try:
        if workers == 1:
            for done, (unit, seed, _elapsed) in enumerate(map(run_unit, jobs), start=1):
                report(done, unit, seed)
        else:
            with multiprocessing.Pool(workers) as pool:
                for done, (unit, seed, _elapsed) in enumerate(pool.imap_unordered(run_unit, jobs), start=1):
                    report(done, unit, seed)
    except KeyboardInterrupt:
        print("\nStopped by Ctrl+C. Finished units are saved; run the same command to continue.")
        sys.exit(EXIT_INTERRUPTED)

    # Every unit is now saved: read them back in seed order (the unit functions return a saved unit as is).
    references = {str(s): base.run_reference(s, settings, evaluate_theta, checkpoint_dir, code, SMART_START,
                                             feasibility_report) for s in seeds}
    runs = {arm: {str(s): base.run_arm(arm, s, settings, evaluate_theta, checkpoint_dir, code, SMART_START,
                                       feasibility_report, _quiet) for s in seeds}
            for arm in settings["baselines"]}
    artifact = build_artifact(seeds, settings, code, references, runs)
    artifact_path.parent.mkdir(parents=True, exist_ok=True)
    artifact_path.write_text(json.dumps(artifact, separators=(",", ":")))
    return artifact


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--workers", type=int, default=1)
    args = parser.parse_args(argv)
    seeds = main_seeds()
    print(f"LLMTOOLS baselines: reference + rs, rls, nsga2 for {len(seeds)} seeds ({seeds[0]} ... {seeds[-1]}), "
          f"{4 * len(seeds)} units, {args.workers} worker(s). About 25 min of CPU per seed on the PC.")
    artifact = run_all(seeds, args.workers)
    print(f"\nAll units complete ({artifact['unit_time_s_total'] / 3600:.1f} h of unit time). "
          f"Artifact: {ARTIFACT.relative_to(ROOT)}")
    if artifact["n_units_with_uncommitted_changes"]:
        print(f"WARNING: {artifact['n_units_with_uncommitted_changes']} unit(s) ran with uncommitted changes.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
