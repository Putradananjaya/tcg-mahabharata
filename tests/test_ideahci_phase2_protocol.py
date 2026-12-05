"""Unit tests for src.infrastructure.ideahci_phase2: the seed plan of
docs/FASE_IDEAHCI_2_SPEC.md decision 4 (no game seed shared between runs or
with the Fase 1 pilots) and the arm labels."""
from src.agents_llm.balance_designer import N_FEEDBACK, N_VALIDATE, VALIDATION_SEED_OFFSET
from src.infrastructure import ideahci_phase2 as phase2


def _overlap(a, b):
    return a[0] < b[1] and b[0] < a[1]


def test_run_seeds_follow_the_decision():
    assert phase2.run_seeds() == [21_000_000 + i * 1_000_000 for i in range(10)]


def test_no_game_seed_is_shared_between_runs_or_with_the_pilot():
    ranges = [r for seed in phase2.run_seeds() for r in phase2.game_seed_ranges(seed)]
    pilot = phase2.game_seed_ranges(phase2.PILOT_RUN_SEED)
    for i, a in enumerate(ranges):
        for b in ranges[i + 1:] + pilot:
            assert not _overlap(a, b), (a, b)


def test_ranges_cover_the_payoff_matrix_seed_stride():
    (eval_lo, eval_hi), (val_lo, val_hi) = phase2.game_seed_ranges(21_000_000)
    assert eval_hi - eval_lo == 9 * (N_FEEDBACK + 1)
    assert val_lo == 21_000_000 + VALIDATION_SEED_OFFSET
    assert val_hi - val_lo == 9 * (N_VALIDATE + 1)


def test_arm_labels():
    assert phase2.ARM_LABELS == ("none", "sim", "sim_lore", "rs@10", "rs@100",
                                 "rls@10", "rls@100", "nsga2@100")
    assert phase2.BASELINES["nsga2"]["run_budget"] == 99
    assert phase2.LLM_NUM_PREDICT == 2048
