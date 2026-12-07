"""LLMTOOLS-0: does this machine reproduce the stored Fase IDEAHCI-2 simulator results?

Re-runs, for one seed, the SMART_START reference and the rs, rls and nsga2
units of experiments/ideahci/exp_phase2_baselines.py, with the same code
paths and settings, and compares every stored value with the re-run
(src/infrastructure/artifact_compare.py): integers, booleans and strings
exactly, floats within FLOAT_ABS_TOL. The stored units were made on the
Apple Silicon Mac (provenance in results/ideahci/phase2_baselines.json).

Purpose (human decision 2026-12-07): all LLM arms run on one machine (the
Windows PC); simulator-only work (baselines, surrogate training data) may be
split between machines only if this check passes on each of them.
Not compared: fingerprint (it holds commit hashes), provenance, elapsed_s.
Ollama is NOT needed.

Run (repository root):
    Windows: .\\venv\\Scripts\\python.exe experiments\\llmtools\\check_cross_platform.py
    macOS:   caffeinate -i venv/bin/python experiments/llmtools/check_cross_platform.py
Sessions: every finished unit is saved under CHECKPOINT_DIR (not committed);
Ctrl+C stops, the same command continues (the unit in progress is redone).
Config (documentation of this run): configs/llmtools/check_cross_platform.yaml
Artifact: results/llmtools/check_cross_platform.json
Exit code: 0 pass, 1 mismatch found, 2 settings differ from the stored run.
"""
import importlib.util
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

from src.constraints.lore import feasibility_report  # noqa: E402
from src.infrastructure import ideahci_phase2 as phase2  # noqa: E402
from src.infrastructure.artifact_compare import compare_values  # noqa: E402
from src.infrastructure.provenance import run_provenance  # noqa: E402
from src.simulator.fitness import SMART_START  # noqa: E402
from src.simulator.theta_evaluator import evaluate_theta  # noqa: E402

EXPERIMENT_ID = "llmtools_check_cross_platform"
CONFIG = "configs/llmtools/check_cross_platform.yaml"
STORED_ARTIFACT = ROOT / "results" / "ideahci" / "phase2_baselines.json"
BASELINE_RUNNER = ROOT / "experiments" / "ideahci" / "exp_phase2_baselines.py"
ARTIFACT = ROOT / "results" / "llmtools" / "check_cross_platform.json"
CHECKPOINT_DIR = ROOT / "results" / "llmtools" / "checkpoints" / "check_cross_platform"

SEED = 21_000_000              # seed index 0 of Fase IDEAHCI-2 (phase2.run_seeds()[0])
FLOAT_ABS_TOL = 1e-9           # same tolerance as the reference-value tests (tests/test_winrate.py)
ARMS = ("rs", "rls", "nsga2")
COMPARED_KEYS = {"reference": ("theta", "lore", "validation"),
                 **{arm: ("search", "picks") for arm in ARMS}}
EXIT_MISMATCH = 1
EXIT_SETTINGS = 2


def _load_baseline_runner():
    """The Fase IDEAHCI-2 runner as a module, so its unit functions are reused unchanged."""
    spec = importlib.util.spec_from_file_location("exp_phase2_baselines", BASELINE_RUNNER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _roundtrip(value):
    """Value as it would be read back from a JSON artifact (same types as the stored run)."""
    return json.loads(json.dumps(value))


def main() -> int:
    base = _load_baseline_runner()
    stored = json.loads(STORED_ARTIFACT.read_text())
    settings = base.default_settings()
    if _roundtrip(settings) != stored["settings"] or tuple(settings["baselines"]) != ARMS:
        print("The settings of this code differ from the stored run; nothing was run.")
        return EXIT_SETTINGS

    code = phase2.code_versions(ROOT, base.CODE_PATHS)
    print(f"LLMTOOLS-0 cross-platform check: seed {SEED}, units {', '.join(COMPARED_KEYS)}. "
          f"About 21 minutes on the M4 (stored elapsed times); finished units are saved in "
          f"{CHECKPOINT_DIR.relative_to(ROOT)}.")
    reruns = {"reference": base.run_reference(SEED, settings, evaluate_theta, CHECKPOINT_DIR, code,
                                              SMART_START, feasibility_report)}
    for arm in ARMS:
        print(f"  {arm} ...")
        reruns[arm] = base.run_arm(arm, SEED, settings, evaluate_theta, CHECKPOINT_DIR, code,
                                   SMART_START, feasibility_report, print)

    seed_key = str(SEED)
    stored_units = {"reference": stored["reference"][seed_key],
                    **{arm: stored["runs"][arm][seed_key] for arm in ARMS}}
    units = {}
    for unit, keys in COMPARED_KEYS.items():
        comparison = compare_values({key: stored_units[unit][key] for key in keys},
                                    _roundtrip({key: reruns[unit][key] for key in keys}),
                                    FLOAT_ABS_TOL, path=unit)
        units[unit] = {**comparison.as_dict(),
                       "elapsed_s_stored": stored_units[unit]["elapsed_s"],
                       "elapsed_s_rerun": reruns[unit]["elapsed_s"],
                       "stored_platform": stored_units[unit]["provenance"]["platform"],
                       "stored_python": stored_units[unit]["provenance"]["python_version"]}
    passed = all(u["n_mismatches"] == 0 for u in units.values())

    artifact = {
        "experiment": EXPERIMENT_ID,
        "config": CONFIG,
        "provenance": run_provenance(ROOT),
        "code_versions": code,
        "stored_artifact": str(STORED_ARTIFACT.relative_to(ROOT)),
        "stored_code_versions": stored["code_versions"],
        "seed": SEED,
        "validation_seed": phase2.validation_seed(SEED),
        "float_abs_tol": FLOAT_ABS_TOL,
        "compared_keys": {unit: list(keys) for unit, keys in COMPARED_KEYS.items()},
        "not_compared": ["fingerprint (holds commit hashes)", "provenance", "elapsed_s"],
        "units": units,
        "passed": passed,
    }
    ARTIFACT.parent.mkdir(parents=True, exist_ok=True)
    ARTIFACT.write_text(json.dumps(artifact, indent=1))

    print()
    for unit, u in units.items():
        print(f"  {unit:<10} values {u['n_values']:>7}, floats {u['n_floats']:>6} "
              f"({u['n_floats_exact']} bit-identical, max |diff| {u['max_float_abs_diff']:.3g}), "
              f"mismatches {u['n_mismatches']}, time {u['elapsed_s_rerun']:.0f} s "
              f"(stored {u['elapsed_s_stored']:.0f} s)")
    print(f"\n{'PASS' if passed else 'FAIL'}: artifact {ARTIFACT.relative_to(ROOT)}")
    return 0 if passed else EXIT_MISMATCH


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\n\nStopped by Ctrl+C. Finished units are saved; run the same command to continue.")
        sys.exit(130)
