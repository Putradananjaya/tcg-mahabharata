"""Unit tests for src.simulator.theta_evaluator (Fase IDEAHCI-1, Langkah 1)."""
import pytest

from src.metrics.balance_objective import balance_objective
from src.metrics.payoff_matrix import build_payoff_matrix
from src.simulator.fitness import SMART_START
from src.simulator.theta_evaluator import (
    FACTIONS, PARITY_BAND_PP, PARITY_WEIGHTS, build_rank_map, evaluate_theta,
    is_balanced, max_cell_deviation_pp, parity_score,
)

FIXTURE_N = 100


def fixture_matrix(win_pct: dict):
    """A deterministic payoff matrix: row beats col in win_pct[(row, col)] of FIXTURE_N games.

    Unlisted ordered pairs default to 50; win_pct values must be integers 0..100.
    """
    def play(row, col, seed):
        cell_index = seed % (FIXTURE_N + 1)  # game index within the cell's seed range
        return 1 if cell_index < win_pct.get((row, col), 50) else 0
    return build_payoff_matrix(FACTIONS, play, FIXTURE_N, base_seed=0)


FIXTURE_LOPSIDED = {
    ("SATWIKA", "RAJASIKA"): 80, ("RAJASIKA", "SATWIKA"): 20,
    ("SATWIKA", "TAMASIKA"): 65, ("TAMASIKA", "SATWIKA"): 35,
    ("RAJASIKA", "TAMASIKA"): 45, ("TAMASIKA", "RAJASIKA"): 55,
}


class TestParityScore:
    def test_equals_balance_objective_with_parity_weights(self):
        matrix = fixture_matrix(FIXTURE_LOPSIDED)
        fixture_identity = {"mean_pairwise_jsd": 0.01}
        expected = balance_objective(matrix, fixture_identity, weights=PARITY_WEIGHTS).total
        assert parity_score(matrix) == pytest.approx(expected, abs=1e-15)

    def test_zero_for_a_perfectly_even_matrix(self):
        assert parity_score(fixture_matrix({})) == pytest.approx(0.0, abs=1e-15)

    def test_weights_are_the_human_decision(self):
        assert PARITY_WEIGHTS == (1.0, 1.0, 0.0)


class TestBalancedBand:
    def test_band_is_the_human_decision(self):
        assert PARITY_BAND_PP == 10.0

    def test_max_cell_deviation_ignores_mirror_cells(self):
        pct = dict(FIXTURE_LOPSIDED)
        pct[("SATWIKA", "SATWIKA")] = 100  # a broken mirror must not count
        assert max_cell_deviation_pp(fixture_matrix(pct)) == pytest.approx(30.0)

    def test_inside_band_is_balanced(self):
        pct = {("SATWIKA", "RAJASIKA"): 60, ("RAJASIKA", "SATWIKA"): 40}
        assert is_balanced(fixture_matrix(pct)) is True  # 10pp is inside the band

    def test_outside_band_is_not_balanced(self):
        pct = {("SATWIKA", "RAJASIKA"): 61, ("RAJASIKA", "SATWIKA"): 39}
        assert is_balanced(fixture_matrix(pct)) is False


class TestBuildRankMap:
    def test_rank_zero_is_highest_base_damage(self):
        fixture_deck = {"cards": [{"attacks": [
            {"name": "fixture_weak", "base_damage": 10},
            {"name": "fixture_strong", "base_damage": 40},
        ]}]}
        assert build_rank_map(fixture_deck) == {"fixture_strong": 0, "fixture_weak": 1}


class TestEvaluateTheta:
    def test_small_real_run_has_every_field_and_is_reproducible(self):
        first = evaluate_theta(SMART_START, n_per_cell=5, base_seed=123)
        second = evaluate_theta(SMART_START, n_per_cell=5, base_seed=123)
        assert first == second
        assert len(first["payoff_matrix"]) == 9
        assert all(cell["n"] == 5 for cell in first["payoff_matrix"].values())
        for key in ("marginal_win_rates", "parity_score", "max_cell_deviation_pp",
                    "max_mirror_deviation_pp", "balanced", "parity_band_pp", "parity_weights"):
            assert key in first
