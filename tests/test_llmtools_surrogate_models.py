"""Tests of src.surrogate.llmtools_models and src.tools.surrogate_tool (spec LLMTOOLS-2 4-6)."""
import numpy as np
import pytest

from src.simulator.fitness import SMART_START
from src.surrogate import llmtools_models as lm
from src.tools.interface import ToolSession
from src.tools.surrogate_tool import PARAMETER_ORDER, SurrogateTool, theta_row


def _synthetic_data(n=120, seed=3):
    """Fixture: 25 inputs, 6 outputs that depend linearly on two inputs (not results)."""
    rng = np.random.default_rng(seed)
    X = rng.integers(0, 50, size=(n, 25)).astype(float)
    base = 50 + 0.4 * (X[:, [0]] - 25) - 0.3 * (X[:, [1]] - 25)
    Y = np.clip(base + rng.normal(0, 1, size=(n, 6)), 0, 100)
    return X, Y, lm.d_hat(Y)


def test_d_hat_is_the_largest_deviation_from_50():
    cells = np.array([[50, 60, 45, 50, 50, 50], [10, 90, 50, 50, 50, 50]], dtype=float)
    assert lm.d_hat(cells).tolist() == [10.0, 40.0]


def test_six_locked_candidates():
    assert [c.name for c in lm.CANDIDATES] == ["gb_60_d3", "gb_60_d5", "gb_300_d3", "gb_300_d5",
                                               "mlp_h16", "mlp_h64"]


def test_folds_are_deterministic_and_balanced():
    folds = lm.fold_ids(10_000)
    assert np.bincount(folds).tolist() == [2000] * 5
    assert (folds == lm.fold_ids(10_000)).all()
    assert not (folds == lm.fold_ids(10_000, seed=lm.FOLD_SEED + 1)).all()


def test_choose_lowest_mae_then_tie_rules():
    cv = {c.name: {"mae_d": 5.0} for c in lm.CANDIDATES}
    assert lm.choose(cv) == "gb_60_d3"                       # all tied: GB, fewer trees, smaller depth
    cv["mlp_h64"]["mae_d"] = 4.0
    assert lm.choose(cv) == "mlp_h64"
    cv["gb_300_d5"]["mae_d"] = 4.0
    assert lm.choose(cv) == "gb_300_d5"                      # tie with an MLP: GB wins


def test_gradient_boosting_learns_the_synthetic_signal_better_than_a_constant():
    X, Y, D = _synthetic_data()
    folds = lm.fold_ids(len(X), seed=7)
    result = lm.cross_validate(lm.Candidate("fixture_gb", "gb", n_estimators=20, max_depth=2), X, Y, D, folds)
    constant_mae = float(np.mean(np.abs(np.median(D) - D)))
    assert result["mae_d"] < constant_mae
    assert len(result["mae_per_cell"]) == 6


def test_mlp_candidate_runs_and_returns_win_rates():
    # Only the plumbing is tested: with the exp06 settings (learning rate 0.03, 2,500 epochs)
    # the repo's MLP moves very little from 50% on this fixture (see the LLMTOOLS-2 report).
    X, Y, D = _synthetic_data()
    model = lm.Surrogate(lm.Candidate("fixture_mlp", "mlp", hidden_dim=4)).fit(X, Y)
    cells = model.predict_cells(X)
    assert cells.shape == (len(X), 6)
    assert np.isfinite(cells).all() and ((cells >= 0) & (cells <= 100)).all()


def test_gate_criteria_on_fixture_numbers():
    d_true = np.arange(10.0, 46.0, 3.0)                      # 12 designs
    d_pred = d_true + 1.0                                    # every error 1 pp
    d_train = [20.0, 30.0, 40.0]                             # median 30
    g = lm.gate(d_pred, d_true, d_train)
    assert g["constant_predictor_median_d_train"] == 30.0
    assert g["criteria"]["mae_d"]["value_pp"] == pytest.approx(1.0)
    assert g["criteria"]["spearman"]["value"] == pytest.approx(1.0)
    assert g["criteria"]["beats_constant"]["median_error_difference_pp"] < 0
    assert g["passed"]
    bad = lm.gate(d_true + 6.0, d_true, d_train)             # MAE 6 > 5
    assert not bad["criteria"]["mae_d"]["passed"] and not bad["passed"]


class FixtureCellModel:
    """predict_cells: 50% everywhere except SATWIKA_vs_RAJASIKA = 50 + stw_yudhistira_dmg."""

    def predict_cells(self, X):
        out = np.full((X.shape[0], 6), 50.0)
        out[:, 0] = 50.0 + X[:, PARAMETER_ORDER.index("stw_yudhistira_dmg")]
        return out


def test_surrogate_tool_text_and_interface():
    tool = SurrogateTool(FixtureCellModel(), mean_error_pp=3.14)
    candidate = {**SMART_START, "stw_yudhistira_dmg": 20}
    text = tool.describe(SMART_START, candidate)
    lines = text.splitlines()
    assert lines[0].startswith("SURROGATE MODEL (prediction, mean error +/- 3.1 pp")
    assert lines[2] == "- SATWIKA vs RAJASIKA: 80.0% -> 70.0%"
    assert lines[-1] == "Predicted largest deviation from 50%: 30.0 -> 20.0 points."
    assert len(lines) == 2 + 6 + 1
    record = ToolSession(tool, dict(SMART_START)).call({"stw_yudhistira_dmg": 20})
    assert record.valid and record.output == text
    assert theta_row(SMART_START).shape == (1, 25)
