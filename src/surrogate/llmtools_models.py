"""Candidate surrogates, cross-validation and gate statistics (Fase LLMTOOLS-2, spec 1, 4, 5).

Human decisions 2026-12-08 (docs/FASE_LLMTOOLS_2_SPEC.md):
- targets = the 6 cross-faction win rates (percent, CELL_KEYS order);
  D-hat = max |w-hat - 50| over them;
- 6 candidates, locked: gradient boosting {60, 300 trees} x {depth 3, 5}
  (learning rate 0.1) and MLP ensembles {16, 64 hidden units} (5 members,
  2,500 epochs, learning rate 0.03); inputs standardised with the mean and SD
  of the data the model is fitted on;
- choice by 5-fold CV on training data only, criterion MAE of D; ties:
  gradient boosting before MLP, then fewer trees, then smaller depth;
- gate (once): Wilcoxon signed-rank exact, two-sided, paired per design, on
  |D-hat - D| - |median D_train - D|: p < 0.05 and median difference < 0;
  MAE D <= 5 pp; Spearman(D-hat, D) >= 0.7.
"""
from __future__ import annotations

import statistics
from dataclasses import dataclass

import numpy as np

from src.metrics.inference import wilcoxon_signed_rank_exact
from src.metrics.rank_correlation import spearman
from src.surrogate.baselines import GradientBoostingBaseline
from src.surrogate.ensemble import MLPEnsemble

PARITY_CENTER_PCT = 50.0
N_FOLDS = 5
FOLD_SEED = 90_000_001
MLP_SEED = 90_000_002              # weight init and batch order of the ensemble members
GB_LEARNING_RATE = 0.1
MLP_MEMBERS, MLP_EPOCHS, MLP_LEARNING_RATE = 5, 2_500, 0.03
GATE_P_VALUE = 0.05
GATE_MAX_MAE_D = 5.0
GATE_MIN_SPEARMAN = 0.7
MIN_SD = 1e-12                     # a constant input column is left centred, not divided by 0


@dataclass(frozen=True)
class Candidate:
    name: str
    family: str                    # "gb" or "mlp"
    n_estimators: int | None = None
    max_depth: int | None = None
    hidden_dim: int | None = None

    def tie_key(self) -> tuple:
        """Order among equal CV scores: gradient boosting first, fewer trees, smaller depth."""
        return (0 if self.family == "gb" else 1, self.n_estimators or 0, self.max_depth or 0,
                self.hidden_dim or 0)


CANDIDATES = (
    Candidate("gb_60_d3", "gb", n_estimators=60, max_depth=3),
    Candidate("gb_60_d5", "gb", n_estimators=60, max_depth=5),
    Candidate("gb_300_d3", "gb", n_estimators=300, max_depth=3),
    Candidate("gb_300_d5", "gb", n_estimators=300, max_depth=5),
    Candidate("mlp_h16", "mlp", hidden_dim=16),
    Candidate("mlp_h64", "mlp", hidden_dim=64),
)


def d_hat(cell_predictions: np.ndarray) -> np.ndarray:
    """Largest |w - 50| (pp) per row of an (n, 6) array of win rates in percent."""
    return np.max(np.abs(np.asarray(cell_predictions, dtype=float) - PARITY_CENTER_PCT), axis=1)


class Surrogate:
    """One candidate with its input scaling: fit on (X, Y) in natural units, predict 6 win rates."""

    def __init__(self, candidate: Candidate):
        self.candidate = candidate
        self.mean = None
        self.sd = None
        self.model = None

    def _scale(self, X: np.ndarray) -> np.ndarray:
        return (np.asarray(X, dtype=float) - self.mean) / self.sd

    def fit(self, X: np.ndarray, Y: np.ndarray) -> "Surrogate":
        X = np.asarray(X, dtype=float)
        self.mean = X.mean(axis=0)
        sd = X.std(axis=0)
        self.sd = np.where(sd < MIN_SD, 1.0, sd)
        c = self.candidate
        if c.family == "gb":
            self.model = GradientBoostingBaseline(n_estimators=c.n_estimators, learning_rate=GB_LEARNING_RATE,
                                                  max_depth=c.max_depth).fit(self._scale(X), np.asarray(Y))
        else:
            self.model = MLPEnsemble(num_models=MLP_MEMBERS, seed=MLP_SEED, input_dim=X.shape[1],
                                     hidden_dim=c.hidden_dim, output_dim=np.asarray(Y).shape[1])
            self.model.fit(self._scale(X), np.asarray(Y, dtype=float), epochs=MLP_EPOCHS,
                           learning_rate=MLP_LEARNING_RATE, seed=MLP_SEED)
        return self

    def predict_cells(self, X: np.ndarray) -> np.ndarray:
        Xs = self._scale(X)
        if self.candidate.family == "gb":
            return np.asarray(self.model.predict(Xs))
        mean, _sd = self.model.predict_with_uncertainty(Xs)
        return mean

    def predict_d(self, X: np.ndarray) -> np.ndarray:
        return d_hat(self.predict_cells(X))


def fold_ids(n: int, n_folds: int = N_FOLDS, seed: int = FOLD_SEED) -> np.ndarray:
    """Fold index 0..n_folds-1 per row: a seeded permutation dealt round-robin (sizes differ by <= 1)."""
    order = np.random.default_rng(seed).permutation(n)
    ids = np.empty(n, dtype=int)
    ids[order] = np.arange(n) % n_folds
    return ids


def cross_validate(candidate: Candidate, X: np.ndarray, Y: np.ndarray, D: np.ndarray,
                   folds: np.ndarray) -> dict:
    """Out-of-fold predictions of one candidate; MAE of D (criterion) and per cell."""
    X, Y, D = np.asarray(X, dtype=float), np.asarray(Y, dtype=float), np.asarray(D, dtype=float)
    oof = np.empty_like(Y)
    for f in sorted(set(folds.tolist())):
        train, held = folds != f, folds == f
        oof[held] = Surrogate(candidate).fit(X[train], Y[train]).predict_cells(X[held])
    d_pred = d_hat(oof)
    return {"mae_d": float(np.mean(np.abs(d_pred - D))),
            "mae_per_cell": np.mean(np.abs(oof - Y), axis=0).tolist(),
            "spearman_d": spearman(d_pred.tolist(), D.tolist())}


def choose(cv_results: dict) -> str:
    """Name of the winning candidate: lowest MAE of D, ties by Candidate.tie_key."""
    by_name = {c.name: c for c in CANDIDATES}
    return min(cv_results, key=lambda name: (cv_results[name]["mae_d"], by_name[name].tie_key()))


def gate(d_pred, d_true, d_train) -> dict:
    """The three locked criteria on the test designs, with every number they rest on."""
    d_pred, d_true = np.asarray(d_pred, dtype=float), np.asarray(d_true, dtype=float)
    constant = float(statistics.median(list(map(float, d_train))))
    err_model = np.abs(d_pred - d_true)
    err_const = np.abs(constant - d_true)
    test = wilcoxon_signed_rank_exact(err_model.tolist(), err_const.tolist())
    median_diff = float(np.median(err_model - err_const))
    mae = float(err_model.mean())
    rho = spearman(d_pred.tolist(), d_true.tolist())
    criteria = {
        "beats_constant": {"p_value": test.p_value, "median_error_difference_pp": median_diff,
                           "passed": test.p_value < GATE_P_VALUE and median_diff < 0},
        "mae_d": {"value_pp": mae, "threshold_pp": GATE_MAX_MAE_D, "passed": mae <= GATE_MAX_MAE_D},
        "spearman": {"value": rho, "threshold": GATE_MIN_SPEARMAN, "passed": rho >= GATE_MIN_SPEARMAN},
    }
    return {"n_designs": int(d_true.size), "constant_predictor_median_d_train": constant,
            "mae_constant_pp": float(err_const.mean()),
            "wilcoxon": {"n_pairs": test.n_pairs, "n_zero_dropped": test.n_zero_dropped,
                         "w_plus": test.w_plus, "w_minus": test.w_minus, "p_value": test.p_value,
                         "rank_biserial_r": test.rank_biserial_r},
            "criteria": criteria, "passed": all(c["passed"] for c in criteria.values())}
