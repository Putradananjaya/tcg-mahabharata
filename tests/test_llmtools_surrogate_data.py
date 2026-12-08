"""Tests of src.surrogate.llmtools_data (docs/FASE_LLMTOOLS_2_SPEC.md 2-3)."""
import json
from pathlib import Path

import pytest

from src.agents_llm import prompts
from src.simulator.fitness import BOUNDS
from src.surrogate import llmtools_data as sd

ROOT = Path(__file__).resolve().parent.parent
PHASE2_LLM = ROOT / "results" / "ideahci" / "phase2_llm.json"


@pytest.fixture(scope="module")
def tests_and_train():
    tests = sd.test_designs(json.loads(PHASE2_LLM.read_text()))
    train, discarded = sd.training_designs({sd.theta_key(t["theta"]) for t in tests})
    return tests, train, discarded


def test_test_designs_are_the_193_distinct_of_198_usable(tests_and_train):
    tests, _, _ = tests_and_train
    assert len(tests) == 193
    assert sum(len(t["origins"]) for t in tests) == 198
    assert len({sd.theta_key(t["theta"]) for t in tests}) == 193


def test_training_designs_counts_sources_and_distinctness(tests_and_train):
    tests, train, discarded = tests_and_train
    assert len(train) == sd.N_TRAIN
    assert [d["k"] for d in train] == list(range(sd.N_TRAIN))
    walks = [d for d in train if d["source"] == "random_walk"]
    assert len(walks) == sd.N_RANDOM_WALK and train[:sd.N_RANDOM_WALK] == walks
    assert all(sd.MIN_WALK_STEPS <= d["walk_steps"] <= sd.MAX_WALK_STEPS for d in walks)
    assert all(d["source"] == "uniform" and d["walk_steps"] is None for d in train[sd.N_RANDOM_WALK:])
    keys = [sd.theta_key(d["theta"]) for d in train]
    assert len(set(keys)) == sd.N_TRAIN
    assert not set(keys) & {sd.theta_key(t["theta"]) for t in tests}
    assert all(BOUNDS[k][0] <= v <= BOUNDS[k][1] for d in train for k, v in d["theta"].items())
    assert set(discarded) == {"equal_to_test", "equal_to_earlier_training"}


def test_training_designs_are_deterministic(tests_and_train):
    tests, train, discarded = tests_and_train
    again, discarded_again = sd.training_designs({sd.theta_key(t["theta"]) for t in tests})
    assert sd.sha256_designs(again) == sd.sha256_designs(train) and discarded_again == discarded


def test_seed_blocks_never_overlap():
    def block(base, stride, count, n):
        return base, base + (count - 1) * stride + sd.GAME_SEEDS_PER_EVALUATION[n]
    assert sd.TRAIN_SEED_STRIDE >= sd.GAME_SEEDS_PER_EVALUATION[sd.N_TRAIN_GAMES]
    assert sd.TEST_SEED_STRIDE >= sd.GAME_SEEDS_PER_EVALUATION[sd.N_TEST_GAMES]
    assert (sd.train_seed(0), sd.train_seed(9999)) == (300_000_000, 499_980_000)
    assert (sd.test_seed(0), sd.test_seed(192)) == (600_000_000, 638_400_000)
    train = block(sd.TRAIN_SEED_BASE, sd.TRAIN_SEED_STRIDE, sd.N_TRAIN, sd.N_TRAIN_GAMES)
    test = block(sd.TEST_SEED_BASE, sd.TEST_SEED_STRIDE, 193, sd.N_TEST_GAMES)
    others = [(20_000_000, 41_000_000), (50_000_000, 70_000_000 + 10_000_000 + 400_000),
              (100_000_000, 220_260_801 + 180_009)]   # IDEAHCI, LLMTOOLS runs/pilots, old-engine offsets
    for a, b in [(train, test)] + [(train, o) for o in others] + [(test, o) for o in others]:
        assert a[1] <= b[0] or b[1] <= a[0], (a, b)


def test_cell_keys_follow_the_feedback_order():
    expected = [f"{r}_vs_{c}" for r in prompts.FACTIONS for c in prompts.FACTIONS if r != c]
    assert list(sd.CELL_KEYS) == expected


def test_compact_evaluation_and_win_rates():
    fixture_evaluation = {
        "n_per_cell": 2000, "base_seed": 300_000_000, "max_cell_deviation_pp": 49.7, "balanced": False,
        "payoff_matrix": {f"{r}_vs_{c}": {"wins": 1000 + i, "n": 2000}
                          for i, (r, c) in enumerate((r, c) for r in prompts.FACTIONS for c in prompts.FACTIONS)},
    }
    record = sd.compact_evaluation(fixture_evaluation)
    assert record["wins"]["SATWIKA_vs_SATWIKA"] == 1000 and len(record["wins"]) == 9
    rates = sd.cell_win_rates_pct(record)
    assert rates[0] == pytest.approx(1001 * 100 / 2000)       # SATWIKA_vs_RAJASIKA
    assert len(rates) == 6
