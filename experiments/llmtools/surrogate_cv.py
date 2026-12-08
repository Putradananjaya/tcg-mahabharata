"""LLMTOOLS-2 step 5: choose the surrogate by 5-fold CV on training data only (docs/FASE_LLMTOOLS_2_SPEC.md 4).

Reads results/llmtools/surrogate_train_data.json (never the test data), runs
the 6 locked candidates of src/surrogate/llmtools_models.py on the same folds
and writes results/llmtools/surrogate_cv.json with the winner (lowest MAE of
D; ties: gradient boosting, fewer trees, smaller depth).

Run (repository root): .\\venv\\Scripts\\python.exe experiments\\llmtools\\surrogate_cv.py
Each finished candidate is saved under CHECKPOINT_DIR; Ctrl+C stops, the same command continues.
Config (documentation): configs/llmtools/surrogate_cv.yaml
"""
import hashlib
import json
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

from src.infrastructure import ideahci_phase2 as phase2  # noqa: E402
from src.infrastructure.provenance import run_provenance  # noqa: E402
from src.surrogate import llmtools_models as lm  # noqa: E402
from src.surrogate.llmtools_data import CELL_KEYS, cell_win_rates_pct  # noqa: E402
from src.tools.surrogate_tool import PARAMETER_ORDER  # noqa: E402

CONFIG = "configs/llmtools/surrogate_cv.yaml"
SPEC = "docs/FASE_LLMTOOLS_2_SPEC.md#4"
TRAIN_DATA = ROOT / "results" / "llmtools" / "surrogate_train_data.json"
ARTIFACT = ROOT / "results" / "llmtools" / "surrogate_cv.json"
CHECKPOINT_DIR = ROOT / "results" / "llmtools" / "checkpoints" / "surrogate_cv"
CODE_PATHS = ("src/surrogate", "src/metrics", "experiments/llmtools/surrogate_cv.py")
D_CONSISTENCY_TOL = 1e-9


def training_arrays(train: dict) -> tuple:
    """X (n, 25) in PARAMETER_ORDER, Y (n, 6) win rates in percent, D (n,) from the simulator."""
    records = train["designs"]
    X = np.array([[r["theta"][k] for k in PARAMETER_ORDER] for r in records], dtype=float)
    Y = np.array([cell_win_rates_pct(r["evaluation"]) for r in records])
    D = np.array([r["evaluation"]["max_cell_deviation_pp"] for r in records])
    if not np.allclose(lm.d_hat(Y), D, atol=D_CONSISTENCY_TOL, rtol=0):
        raise SystemExit("D in the data differs from the largest |win rate - 50| of the 6 cells; stopping.")
    return X, Y, D


def run_cv(train_path: Path, artifact_path: Path, checkpoint_dir: Path, candidates=lm.CANDIDATES) -> dict:
    raw = train_path.read_bytes()
    train = json.loads(raw)
    X, Y, D = training_arrays(train)
    folds = lm.fold_ids(len(X))
    code = phase2.code_versions(ROOT, CODE_PATHS)
    fingerprint = {"train_sha256": hashlib.sha256(raw).hexdigest(), "fold_seed": lm.FOLD_SEED,
                   "n_folds": lm.N_FOLDS, "code": code}
    results = {}
    for candidate in candidates:
        path = checkpoint_dir / f"{candidate.name}.json"
        if path.exists():
            saved = json.loads(path.read_text())
            if saved["fingerprint"] != fingerprint:
                raise SystemExit(f"{path} was made from other data or code; not mixed in (CLAUDE.md Aturan 5.6).")
            results[candidate.name] = saved["result"]
            continue
        print(f"  {candidate.name} ...", flush=True)
        started = time.perf_counter()
        result = lm.cross_validate(candidate, X, Y, D, folds)
        result["time_s"] = time.perf_counter() - started
        result["candidate"] = candidate.__dict__
        phase2.write_atomic(path, {"fingerprint": fingerprint, "result": result})
        results[candidate.name] = result
        print(f"    MAE D {result['mae_d']:.3f} pp, Spearman {result['spearman_d']:.3f}, "
              f"{result['time_s'] / 60:.1f} min", flush=True)
    winner = lm.choose(results)
    artifact = {"experiment": "llmtools_surrogate_cv", "spec": SPEC, "config": CONFIG,
                "provenance": run_provenance(ROOT), "fingerprint": fingerprint,
                "input": str(train_path.relative_to(ROOT)) if train_path.is_relative_to(ROOT) else str(train_path),
                "n_designs": len(X), "cell_keys": list(CELL_KEYS), "parameter_order": list(PARAMETER_ORDER),
                "fold_sizes": np.bincount(folds).tolist(), "candidates": results, "winner": winner,
                "note": "Test data were not read (spec 3-4)."}
    artifact_path.parent.mkdir(parents=True, exist_ok=True)
    artifact_path.write_text(json.dumps(artifact, indent=1))
    return artifact


def main() -> int:
    print(f"LLMTOOLS-2 CV: {len(lm.CANDIDATES)} candidates, {lm.N_FOLDS} folds, training data only.")
    artifact = run_cv(TRAIN_DATA, ARTIFACT, CHECKPOINT_DIR)
    print("\n  candidate    MAE D (pp)   Spearman D")
    for name, r in artifact["candidates"].items():
        print(f"  {name:<12} {r['mae_d']:10.3f}   {r['spearman_d']:10.3f}")
    print(f"\nWinner: {artifact['winner']}. Artifact: {ARTIFACT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
