"""Shared protocol of Fase IDEAHCI-2 (docs/FASE_IDEAHCI_2_SPEC.md), used by both
runners (experiments/ideahci/exp_phase2_baselines.py, exp_phase2_llm.py) and the
analysis, so seeds, arm labels and offsets cannot drift between them.

Human decisions 2026-12-05 (spec decisions 1-4): 10 seeds, run seed i =
21,000,000 + i x 1,000,000, the same for every arm; baselines at 10 and 100
evaluations (NSGA-II: 99); num_predict 2048 for the LLM arms.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

from src.agents_llm.balance_designer import N_FEEDBACK, N_VALIDATE, VALIDATION_SEED_OFFSET
from src.infrastructure.provenance import last_commit_touching

BASE_SEED = 21_000_000
SEED_STRIDE = 1_000_000
N_SEEDS = 10
PILOT_RUN_SEED = 20261205      # Fase 1 pilots; must never be reused in Fase 2 (spec 0)

LLM_MODES = ("none", "sim", "sim_lore")
LLM_NUM_PREDICT = 2048         # spec decision 3

# arm -> RNG offset (rng_seed = run_seed + offset), budget of the run, budgets reported.
BASELINES = {
    "rs": {"rng_offset": 1, "run_budget": 100, "reported": {"rs@10": 10, "rs@100": 100}},
    "rls": {"rng_offset": 2, "run_budget": 100, "reported": {"rls@10": 10, "rls@100": 100}},
    "nsga2": {"rng_offset": 3, "run_budget": 99, "reported": {"nsga2@100": 99}},
}
ARM_LABELS = LLM_MODES + tuple(label for arm in BASELINES.values() for label in arm["reported"])

N_CELLS = 9                    # 3 x 3 payoff matrix, mirrors included

# Pre-registered comparisons (spec 4.3, decision 6): (id, arm_a, arm_b), d = a - b per seed.
# Holm is applied within each family separately.
PRIMARY_COMPARISONS = [
    ("H1", "sim_lore", "sim"),
    ("H2", "sim_lore", "rls@10"),
]
SECONDARY_COMPARISONS = [
    ("C2", "sim", "none"),
    ("C4", "sim_lore", "rs@10"),
    ("C5", "sim_lore", "rls@100"),
    ("C6", "sim_lore", "rs@100"),
    ("C7", "sim_lore", "nsga2@100"),
]


def run_seeds(n_seeds: int = N_SEEDS) -> list:
    """Run seed of seed index i, shared by every arm (paired comparisons)."""
    return [BASE_SEED + i * SEED_STRIDE for i in range(n_seeds)]


def validation_seed(run_seed: int) -> int:
    return run_seed + VALIDATION_SEED_OFFSET


def game_seed_ranges(run_seed: int, n_feedback: int = N_FEEDBACK, n_validate: int = N_VALIDATE) -> list:
    """Half-open game-seed ranges a run uses (src.metrics.payoff_matrix: stride n + 1 per cell)."""
    return [
        (run_seed, run_seed + N_CELLS * (n_feedback + 1)),
        (validation_seed(run_seed), validation_seed(run_seed) + N_CELLS * (n_validate + 1)),
    ]


def code_versions(repo_root: Path, paths: tuple) -> dict:
    """Last commit touching each code path: every run of one artifact must share them."""
    return {path: last_commit_touching(repo_root, path) for path in paths}


def sha256_json(value) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def write_atomic(path: Path, data: dict) -> None:
    """Write JSON to a temporary file, then rename, so an interruption never leaves half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2))
    os.replace(tmp, path)
