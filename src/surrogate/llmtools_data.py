"""Designs, seeds and records of the new surrogate's data (Fase LLMTOOLS-2, spec 2-3).

Human decisions: Fase 0 (2026-12-07) and docs/FASE_LLMTOOLS_2_SPEC.md (2026-12-08).

- Training designs: 8,000 random walks from SMART_START (steps ~ U{1..10},
  each step = the rls operator `local_move`: 1-5 parameters to another
  in-bounds value) then 2,000 uniform designs (`random_theta`), drawn from
  random.Random(SAMPLER_SEED). A design equal to a test design or to an
  earlier training design is discarded and drawn again, so there are exactly
  N_TRAIN distinct designs. Lore-infeasible designs are kept.
- Test designs: the distinct thetas of the usable proposals of
  results/ideahci/phase2_llm.json, in order of first appearance; each design
  lists every proposal it came from.
- Seeds: training design k -> TRAIN_SEED_BASE + k * TRAIN_SEED_STRIDE at
  N_TRAIN_GAMES per cell; test design j -> TEST_SEED_BASE + j * TEST_SEED_STRIDE
  at N_TEST_GAMES per cell. One seed per design; the strides exceed the
  9 * (n + 1) game seeds one evaluation uses.
"""
from __future__ import annotations

import hashlib
import json
import random

from src.agents_llm.balance_designer import MAX_CHANGES
from src.optim.ideahci_baselines import local_move, random_theta
from src.simulator.fitness import BOUNDS, SMART_START
from src.simulator.theta_evaluator import FACTIONS

SAMPLER_SEED = 90_000_000
N_RANDOM_WALK = 8_000
N_UNIFORM = 2_000
N_TRAIN = N_RANDOM_WALK + N_UNIFORM
MIN_WALK_STEPS, MAX_WALK_STEPS = 1, 10
N_TRAIN_GAMES = 2_000
N_TEST_GAMES = 20_000
TRAIN_SEED_BASE, TRAIN_SEED_STRIDE = 300_000_000, 20_000
TEST_SEED_BASE, TEST_SEED_STRIDE = 600_000_000, 200_000
N_CELLS_ALL = len(FACTIONS) ** 2
GAME_SEEDS_PER_EVALUATION = {n: N_CELLS_ALL * (n + 1) for n in (N_TRAIN_GAMES, N_TEST_GAMES)}

# The 6 cross-faction cells, in the order the LLM sees measured feedback (prompts._matchup_lines).
CELL_KEYS = tuple(f"{r}_vs_{c}" for r in FACTIONS for c in FACTIONS if r != c)


def theta_key(theta: dict) -> str:
    """Canonical text of a design (sorted keys, integers) used to detect identical designs."""
    return json.dumps({k: int(theta[k]) for k in sorted(BOUNDS)}, separators=(",", ":"))


def sha256_designs(designs: list) -> str:
    return hashlib.sha256("\n".join(theta_key(d["theta"]) for d in designs).encode("utf-8")).hexdigest()


def train_seed(k: int) -> int:
    return TRAIN_SEED_BASE + k * TRAIN_SEED_STRIDE


def test_seed(j: int) -> int:
    return TEST_SEED_BASE + j * TEST_SEED_STRIDE


def test_designs(phase2_llm: dict) -> list:
    """Distinct thetas of the usable proposals, first appearance first, with their origins."""
    by_key, order = {}, []
    for mode, seeds in phase2_llm["runs"].items():
        for run_seed, run in seeds.items():
            for record in run["iterations"]:
                if not record.get("usable"):
                    continue
                key = theta_key(record["theta"])
                origin = {"mode": mode, "run_seed": int(run_seed), "iteration": record["iteration"]}
                if key not in by_key:
                    by_key[key] = {"theta": {k: int(record["theta"][k]) for k in sorted(BOUNDS)},
                                   "origins": []}
                    order.append(key)
                by_key[key]["origins"].append(origin)
    return [by_key[key] for key in order]


def training_designs(test_keys: set, seed: int = SAMPLER_SEED) -> tuple:
    """(list of N_TRAIN designs, counts of discarded draws). Deterministic for a given seed."""
    rng = random.Random(seed)
    seen, designs = set(), []
    discarded = {"equal_to_test": 0, "equal_to_earlier_training": 0}

    def accept(theta: dict, source: str, steps) -> bool:
        key = theta_key(theta)
        if key in test_keys:
            discarded["equal_to_test"] += 1
            return False
        if key in seen:
            discarded["equal_to_earlier_training"] += 1
            return False
        seen.add(key)
        designs.append({"k": len(designs), "theta": {k: int(theta[k]) for k in sorted(BOUNDS)},
                        "source": source, "walk_steps": steps})
        return True

    while len(designs) < N_RANDOM_WALK:
        steps = rng.randint(MIN_WALK_STEPS, MAX_WALK_STEPS)
        theta = dict(SMART_START)
        for _ in range(steps):
            theta = local_move(rng, theta, BOUNDS, MAX_CHANGES)
        accept(theta, "random_walk", steps)
    while len(designs) < N_TRAIN:
        accept(random_theta(rng, BOUNDS), "uniform", None)
    return designs, discarded


def compact_evaluation(evaluation: dict) -> dict:
    """What the data artifacts keep of an evaluate_theta result: wins and n per cell, D, balanced."""
    return {
        "n_per_cell": evaluation["n_per_cell"],
        "base_seed": evaluation["base_seed"],
        "wins": {key: cell["wins"] for key, cell in evaluation["payoff_matrix"].items()},
        "max_cell_deviation_pp": evaluation["max_cell_deviation_pp"],
        "balanced": evaluation["balanced"],
    }


def cell_win_rates_pct(record: dict) -> list:
    """The 6 cross-faction win rates (percent) of a compact evaluation, in CELL_KEYS order."""
    n = record["n_per_cell"]
    return [record["wins"][key] * 100.0 / n for key in CELL_KEYS]
