"""LLMTOOLS-2 step 7: final surrogate and its one-shot gate (docs/FASE_LLMTOOLS_2_SPEC.md 5).

Fits the CV winner (results/llmtools/surrogate_cv.json) on all 10,000
training designs, predicts the 193 test designs and applies the three locked
criteria. Runs ONCE: it refuses to run if the gate artifact already exists.
If the gate fails, arms 5 and 6 are not run and H2 lapses (Fase 0 spec 1.4);
the gate is never repeated with another model, data or setting.

Run (repository root): .\\venv\\Scripts\\python.exe experiments\\llmtools\\surrogate_gate.py
Outputs: results/llmtools/surrogate_gate.json and results/llmtools/surrogate_model.pkl
Config (documentation): configs/llmtools/surrogate_gate.yaml
"""
import hashlib
import json
import pickle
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

sys.path.insert(0, str(Path(__file__).resolve().parent))
from surrogate_cv import training_arrays  # noqa: E402

CONFIG = "configs/llmtools/surrogate_gate.yaml"
SPEC = "docs/FASE_LLMTOOLS_2_SPEC.md#5"
RESULTS = ROOT / "results" / "llmtools"
TRAIN_DATA = RESULTS / "surrogate_train_data.json"
TEST_DATA = RESULTS / "surrogate_test_data.json"
CV_ARTIFACT = RESULTS / "surrogate_cv.json"
ARTIFACT = RESULTS / "surrogate_gate.json"
MODEL_FILE = RESULTS / "surrogate_model.pkl"
CODE_PATHS = ("src/surrogate", "src/metrics", "src/tools", "experiments/llmtools/surrogate_gate.py")
LABEL_DECIMALS = 1                     # X in "mean error +/- X pp" (spec 6)
EXIT_ALREADY_RUN = 3
EXIT_INPUT_MISMATCH = 2


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run_gate(train_path: Path, test_path: Path, cv_path: Path, artifact_path: Path, model_path: Path) -> dict:
    train_sha = _sha256(train_path)
    cv = json.loads(cv_path.read_text())
    if cv["fingerprint"]["train_sha256"] != train_sha:
        raise SystemExit(f"{cv_path.name} was made from other training data; stopping.")
    by_name = {c.name: c for c in lm.CANDIDATES}
    candidate = by_name[cv["winner"]]
    X, Y, D_train = training_arrays(json.loads(train_path.read_text()))

    started = time.perf_counter()
    model = lm.Surrogate(candidate).fit(X, Y)
    fit_time = time.perf_counter() - started

    test = json.loads(test_path.read_text())
    X_test = np.array([[r["theta"][k] for k in PARAMETER_ORDER] for r in test["designs"]], dtype=float)
    Y_test = np.array([cell_win_rates_pct(r["evaluation"]) for r in test["designs"]])
    D_test = np.array([r["evaluation"]["max_cell_deviation_pp"] for r in test["designs"]])
    cells_pred = model.predict_cells(X_test)
    d_pred = lm.d_hat(cells_pred)
    result = lm.gate(d_pred, D_test, D_train)

    model_path.write_bytes(pickle.dumps(model))
    artifact = {
        "experiment": "llmtools_surrogate_gate", "spec": SPEC, "config": CONFIG,
        "provenance": run_provenance(ROOT), "code_versions": phase2.code_versions(ROOT, CODE_PATHS),
        "inputs": {"train_sha256": train_sha, "test_sha256": _sha256(test_path), "cv_sha256": _sha256(cv_path)},
        "winner": cv["winner"], "candidate": candidate.__dict__, "fit_time_s": fit_time,
        "model_file": model_path.name, "model_sha256": _sha256(model_path),
        "gate": result,
        "mae_per_cell_test_pp": dict(zip(CELL_KEYS, np.mean(np.abs(cells_pred - Y_test), axis=0).tolist())),
        "label_mean_error_pp": round(result["criteria"]["mae_d"]["value_pp"], LABEL_DECIMALS),
        "per_design": [{"index": r["index"], "d_true": float(dt), "d_pred": float(dp),
                        "cells_pred": cp.tolist()} for r, dt, dp, cp in zip(test["designs"], D_test, d_pred, cells_pred)],
    }
    artifact_path.write_text(json.dumps(artifact, indent=1))
    return artifact


def main() -> int:
    if ARTIFACT.exists():
        print(f"{ARTIFACT.relative_to(ROOT)} already exists: the gate runs once only (spec 5).")
        return EXIT_ALREADY_RUN
    artifact = run_gate(TRAIN_DATA, TEST_DATA, CV_ARTIFACT, ARTIFACT, MODEL_FILE)
    g = artifact["gate"]
    c = g["criteria"]
    print(f"Winner {artifact['winner']}, n = {g['n_designs']} test designs.")
    print(f"  (1) beats constant (median D_train {g['constant_predictor_median_d_train']:.2f} pp): "
          f"p = {c['beats_constant']['p_value']:.4g}, median error difference "
          f"{c['beats_constant']['median_error_difference_pp']:+.2f} pp -> {c['beats_constant']['passed']}")
    print(f"  (2) MAE D = {c['mae_d']['value_pp']:.2f} pp (<= 5) -> {c['mae_d']['passed']}")
    print(f"  (3) Spearman = {c['spearman']['value']:.3f} (>= 0.7) -> {c['spearman']['passed']}")
    print(f"\n{'PASS' if g['passed'] else 'FAIL'}: {ARTIFACT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
