"""Reusable evaluation of a card-parameter vector theta on the 3x3 payoff matrix.

Fase IDEAHCI-1, Langkah 1 (docs/FASE_IDEAHCI_1_SPEC.md). The LLM balance
designer needs to measure every proposal the same way the paper measures
balance, so the match wiring that used to live inside
experiments/exp03_balance_matrix.py is moved here and exp03 imports it back.
exp03's behavior is unchanged: same calls, same seeds, same order.

Human decisions (2026-12-05) encoded as constants here:
  - PARITY_BAND_PP = 10.0: a proposal is "balanced" when every off-diagonal
    matchup cell lies within 50% +/- 10 percentage points (same band as
    experiments/exp09_equilibrium_robustness.py).
  - PARITY_WEIGHTS = (1, 1, 0): the selection score is marginal parity plus
    pairwise parity, without the identity penalty of
    src.metrics.balance_objective (whose default weights are documented there
    as uncalibrated).
"""
from __future__ import annotations

import io
from contextlib import redirect_stdout

from src.metrics.balance_objective import marginal_win_rates
from src.metrics.payoff_matrix import PayoffMatrix, build_payoff_matrix
from src.simulator.determinism import seed_everything
from src.simulator.fitness import build_faction_decks, run_simulation_multi

FACTIONS = ["SATWIKA", "RAJASIKA", "TAMASIKA"]
PARITY_BAND_PP = 10.0
PARITY_WEIGHTS = (1.0, 1.0, 0.0)
_PARITY_CENTER = 0.5
_PERCENT = 100.0


def build_rank_map(faction_deck: dict) -> dict:
    """attack name -> rank (0 = that card's own highest base_damage attack),
    matching Player.attack()'s own sort key exactly."""
    rank_map = {}
    for card in faction_deck["cards"]:
        sorted_attacks = sorted(card["attacks"], key=lambda a: a.get("base_damage", 0), reverse=True)
        for rank, atk in enumerate(sorted_attacks):
            rank_map[atk["name"]] = rank
    return rank_map


def make_play_match_fn(deck_by_name: dict, rank_map=None, rank_counts=None, match_results=None):
    """Return play_match_fn(row, col, seed) -> 1 if `row` won, else 0, for build_payoff_matrix.

    Optional collectors (as used by exp03) are filled in place:
      rank_counts   {faction: {attack_rank: count}}, needs rank_map
      match_results [(winner, loser)], mirror matches excluded
    Collectors never consume randomness, so passing them or not gives the
    same game outcomes for the same seeds.
    """

    def play_match_fn(row: str, col: str, seed: int) -> int:
        seed_everything(seed)
        # run_simulation_multi identifies the winner by comparing name
        # strings (see rules_spec.md section 4.5) -- for a mirror match
        # (row == col) that's ambiguous by construction (both sides share a
        # name), so give the two sides temporary distinct labels and map
        # back to row/col afterward. This is a workaround at the call site,
        # not a simulator change.
        label_row, label_col = (f"{row}__A", f"{col}__B") if row == col else (row, col)
        winner, _turn, log_row, log_col = run_simulation_multi(deck_by_name[row], deck_by_name[col], label_row, label_col)
        row_won = winner == label_row

        if rank_counts is not None:
            for attack_name in log_row:
                r = rank_map.get(attack_name)
                if r is not None:
                    rank_counts[row][r] = rank_counts[row].get(r, 0) + 1
            for attack_name in log_col:
                r = rank_map.get(attack_name)
                if r is not None:
                    rank_counts[col][r] = rank_counts[col].get(r, 0) + 1

        if match_results is not None and row != col:
            match_results.append((row, col) if row_won else (col, row))

        return 1 if row_won else 0

    return play_match_fn


def parity_score(matrix: PayoffMatrix) -> float:
    """Marginal parity deviation + pairwise parity deviation.

    Equal to src.metrics.balance_objective.balance_objective(matrix, identity,
    weights=PARITY_WEIGHTS).total for any identity (the identity term has
    weight 0); computed directly so no identity measurement is needed.
    """
    marginal_dev = sum((wr - _PARITY_CENTER) ** 2 for wr in marginal_win_rates(matrix).values())
    pairwise_dev = sum(
        (matrix.win_rate(a, b) - _PARITY_CENTER) ** 2
        for a in matrix.names
        for b in matrix.names
        if a != b
    )
    return marginal_dev + pairwise_dev


def max_cell_deviation_pp(matrix: PayoffMatrix) -> float:
    """Largest |win rate - 50%| over the off-diagonal cells, in percentage points."""
    return max(
        abs(matrix.win_rate(a, b) - _PARITY_CENTER) * _PERCENT
        for a in matrix.names
        for b in matrix.names
        if a != b
    )


def is_balanced(matrix: PayoffMatrix, band_pp: float = PARITY_BAND_PP) -> bool:
    """True when every off-diagonal cell lies within 50% +/- band_pp (mirror cells ignored)."""
    return max_cell_deviation_pp(matrix) <= band_pp


def matrix_to_dict(matrix: PayoffMatrix) -> dict:
    """Every cell as {wins, n, win_rate, wilson_ci_95}, keyed "ROW_vs_COL" (same shape as exp03)."""
    return {
        f"{r}_vs_{c}": {
            "wins": matrix.cell(r, c).wins,
            "n": matrix.cell(r, c).n,
            "win_rate": matrix.cell(r, c).ci.p_hat,
            "wilson_ci_95": {"lower": matrix.cell(r, c).ci.lower, "upper": matrix.cell(r, c).ci.upper},
        }
        for r in matrix.names
        for c in matrix.names
    }


def evaluate_theta(theta: dict, n_per_cell: int, base_seed: int) -> dict:
    """Play the full 3x3 payoff matrix (mirrors included) for theta and summarize its balance.

    theta must hold every BOUNDS key with a numeric value; validation is the
    caller's job (src.agents_llm.theta_schema). With the same theta,
    n_per_cell and base_seed, the cells are identical to exp03's matrix.
    """
    satwika, rajasika, tamasika = build_faction_decks(theta)
    deck_by_name = {"SATWIKA": satwika, "RAJASIKA": rajasika, "TAMASIKA": tamasika}
    play_match_fn = make_play_match_fn(deck_by_name)
    with redirect_stdout(io.StringIO()):  # the simulator prints every game
        matrix = build_payoff_matrix(FACTIONS, play_match_fn, n_per_cell, base_seed=base_seed)

    return {
        "n_per_cell": n_per_cell,
        "base_seed": base_seed,
        "payoff_matrix": matrix_to_dict(matrix),
        "marginal_win_rates": marginal_win_rates(matrix),
        "parity_score": parity_score(matrix),
        "parity_weights": PARITY_WEIGHTS,
        "max_cell_deviation_pp": max_cell_deviation_pp(matrix),
        "max_mirror_deviation_pp": matrix.max_mirror_deviation() * _PERCENT,
        "parity_band_pp": PARITY_BAND_PP,
        "balanced": is_balanced(matrix),
    }
