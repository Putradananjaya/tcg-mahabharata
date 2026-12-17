"""Seed blocks and settings of the main experiment (docs/FASE_LLMTOOLS_4_SPEC.md 1-2).

Human decisions of 2026-12-17: one block = one main seed with all of its arms;
block b <-> seed index i = b - 1; arms inside a block in ARM_ORDER (the fast arms
without thinking first); the seeds of each arm come from the pilot settings
artifact (arms 4 and 6: the first 10 main seeds). The per-call timeout follows a
rule over the pilot's own timings (approved 2026-12-17).

Everything here decides what runs, so experiments/llmtools/main.py records this
file's version in the guard of every block.
"""
from __future__ import annotations

import math

from src.infrastructure.llmtools_seeds import main_seeds

ARM_ORDER = (1, 3, 5, 2, 4, 6)          # approved 2026-12-17
TIMEOUT_RULE_FACTOR = 1.5               # same factor as Fase 0 1.6


def n_blocks() -> int:
    return len(main_seeds())


def seed_of_block(block: int) -> int:
    """Block b (1-based) runs the main seed i = b - 1."""
    if not 1 <= block <= n_blocks():
        raise ValueError(f"block must be 1..{n_blocks()}, got {block}")
    return main_seeds()[block - 1]


def seeds_by_arm(pilot_settings: dict) -> dict:
    """{arm: [run seeds]} from pilot_settings.json, checked against the main seeds."""
    plan = {int(arm): list(seeds) for arm, seeds in pilot_settings["main_experiment_seeds"].items()}
    seeds = main_seeds()
    if sorted(plan) != sorted(ARM_ORDER):
        raise ValueError(f"the seed plan must cover arms {sorted(ARM_ORDER)}, got {sorted(plan)}")
    for arm, arm_seeds in plan.items():
        if arm_seeds != seeds[:len(arm_seeds)]:
            raise ValueError(f"arm {arm}: seeds must be the first {len(arm_seeds)} main seeds")
    return plan


def arms_of_block(block: int, plan: dict) -> list:
    """The arms that run the seed of this block, in ARM_ORDER."""
    seed = seed_of_block(block)
    return [arm for arm in ARM_ORDER if seed in plan[arm]]


def call_timeout_s(turns: list, num_predict: int) -> int:
    """ceil(1.5 x (num_predict / slowest generation speed + longest non-generation part)).

    turns: replies of the pilot with the chosen transport, each with eval_count,
    eval_duration_s and wall_latency_s (src/agents_llm/tool_transports.py).
    """
    speeds = [t["eval_count"] / t["eval_duration_s"] for t in turns if t.get("eval_duration_s")]
    other = [t["wall_latency_s"] - (t.get("eval_duration_s") or 0) for t in turns]
    return math.ceil(TIMEOUT_RULE_FACTOR * (num_predict / min(speeds) + max(other)))


def pilot_replies(artifact: dict, transport: str) -> list:
    """Reply records of every turn of a pilot artifact with the given transport."""
    return [turn["reply"] for run in artifact["runs"].values() if run["transport"] == transport
            for iteration in run["iterations"] for turn in iteration["turns"]]
