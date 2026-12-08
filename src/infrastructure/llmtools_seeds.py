"""Seeds of the follow-up study's runs (docs/FASE_LLMTOOLS_0_SPEC.md 2).

Human decisions: 2026-12-07 (scheme, pilot seeds) and 2026-12-08 (50 seeds
instead of 45, after the power analysis). Fixed before any run; never extended
after results are seen. Derived seeds follow the old paper's code unchanged:
validation = run_seed + VALIDATION_SEED_OFFSET (src.infrastructure.ideahci_phase2),
LLM seed = run_seed + iteration, baselines = run_seed + rng_offset.
"""
from __future__ import annotations

MAIN_SEED_BASE = 50_000_000
MAIN_SEED_STRIDE = 200_000
N_MAIN_SEEDS = 50
PILOT_SEEDS = (70_000_000, 70_200_000)


def main_seeds() -> list:
    """The 50 main run seeds, 50,000,000 + i * 200,000 for i = 0..49."""
    return [MAIN_SEED_BASE + i * MAIN_SEED_STRIDE for i in range(N_MAIN_SEEDS)]
