"""Tests of src.infrastructure.llmtools_seeds (docs/FASE_LLMTOOLS_0_SPEC.md 2)."""
from src.infrastructure import ideahci_phase2 as phase2
from src.infrastructure.llmtools_seeds import N_MAIN_SEEDS, PILOT_SEEDS, main_seeds

GAMES_LOOP, GAMES_VALIDATION, CELLS = 2000, 20000, 9


def test_fifty_main_seeds_as_decided():
    seeds = main_seeds()
    assert len(seeds) == N_MAIN_SEEDS == 50
    assert seeds[0] == 50_000_000 and seeds[-1] == 59_800_000
    assert PILOT_SEEDS == (70_000_000, 70_200_000)


def test_no_game_seed_range_overlaps():
    ranges = []
    for s in main_seeds() + list(PILOT_SEEDS):
        ranges.append((s, s + CELLS * (GAMES_LOOP + 1)))
        v = phase2.validation_seed(s)
        ranges.append((v, v + CELLS * (GAMES_VALIDATION + 1)))
    for s in range(21_000_000, 31_000_000, 1_000_000):          # the old paper
        ranges += [(s, s + CELLS * (GAMES_LOOP + 1)),
                   (s + 10_000_000, s + 10_000_000 + CELLS * (GAMES_VALIDATION + 1))]
    ranges.sort()
    assert all(a[1] <= b[0] for a, b in zip(ranges, ranges[1:]))
