"""Cross-check of the calculator against the engine's own mechanics (spec LLMTOOLS-1 4.2).

No simulator loop and no random numbers in the duel: the attacker's
Player.attack is called repeatedly with enough prana, the attacker's HP is
restored before every attack (so recoil cannot end the duel) and the attacker
has a bench of 5 cards. Damage per hit and hits to KO must equal the
calculator exactly; so must the number of attach_prana calls from an empty
pool until the main attack is affordable.
"""
import numpy as np
import pytest

from src.domain.models import Card, Player
from src.simulator.fitness import BOUNDS, SMART_START, build_faction_decks
from src.tools.mechanics_calculator import DISPLAY_NAMES, calculate, main_attack

N_RANDOM_THETAS = 200
FIXTURE_SEED = 20261208
BENCH_SIZE = 5
MAX_HITS = 1000                       # guard; any real duel ends far earlier


def _engine_duel(attacker_data: dict, defender_data: dict) -> tuple:
    attacker, defender = Player("A"), Player("D")
    attacker.active_character = Card(attacker_data)
    attacker.bench = [Card(attacker_data) for _ in range(BENCH_SIZE)]
    target = Card(defender_data)
    defender.active_character = target
    cost = main_attack(attacker_data).get("prana_cost", {})
    hits, first_damage = 0, None
    while hits < MAX_HITS:
        attacker.active_character.current_hp = attacker.active_character.hp
        while not attacker.can_afford(cost):
            attacker.attach_prana()
        hp_before = target.current_hp
        result = attacker.attack(defender)
        hits += 1
        if first_damage is None:
            first_damage = hp_before - target.current_hp
            if first_damage == 0:
                return 0, None
        if result == "GAME_OVER" or target.current_hp <= 0:
            return first_damage, hits
    raise AssertionError("duel did not end")


def _engine_affordable_turn(card_data: dict) -> int:
    player = Player("A")
    player.active_character = Card(card_data)
    cost = main_attack(card_data).get("prana_cost", {})
    turns = 0
    while True:
        player.attach_prana()
        turns += 1
        if player.can_afford(cost):
            return turns


def _fixture_thetas():
    rng = np.random.default_rng(FIXTURE_SEED)
    thetas = [dict(SMART_START)]
    for _ in range(N_RANDOM_THETAS):
        thetas.append({k: int(rng.integers(low, high + 1)) for k, (low, high) in BOUNDS.items()})
    return thetas


@pytest.mark.parametrize("index", range(N_RANDOM_THETAS + 1))
def test_calculator_matches_engine(index):
    theta = _fixture_thetas()[index]
    cards = {DISPLAY_NAMES[c["id"]]: c for deck in build_faction_decks(theta) for c in deck["cards"]}
    result = calculate(theta)
    for row in result["pairs"]:
        damage, hits = _engine_duel(cards[row.attacker], cards[row.defender])
        assert (row.damage_per_hit, row.hits_to_ko) == (damage, hits), (index, row)
    for row in result["characters"]:
        assert row.affordable_on_turn == _engine_affordable_turn(cards[row.character]), (index, row)
