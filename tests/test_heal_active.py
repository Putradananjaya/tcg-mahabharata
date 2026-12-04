"""Unit tests for the revised Sabda Rahayu heal effect (`heal_active_card`).

Rule revised 2026-12-04 (human decision, CLAUDE.md Aturan 5.4; see
src/simulator/rules_spec.md 4.3 "Revisi 2026-12-04"): the effect heals the
ATTACKER'S OWN active character by min(value, hp - current_hp), never above
max HP, and never touches the bench. All card data below is fixture data.
"""
from src.domain.models import Card, Player

FIXTURE_MAX_HP = 130
FIXTURE_HEAL_VALUE = 25


def fixture_heal_attack(value: int = FIXTURE_HEAL_VALUE) -> dict:
    """A zero-cost, zero-damage attack carrying only the heal effect."""
    return {
        "name": "fixture_Sabda_Rahayu",
        "prana_cost": {},
        "base_damage": 0,
        "effect": "heal_active_card",
        "value": value,
    }


def fixture_card(name: str, hp: int = FIXTURE_MAX_HP) -> Card:
    """A Basic Tokoh card whose only attack is the fixture heal attack."""
    return Card({
        "id": f"fixture_{name}",
        "name": f"fixture_{name}",
        "type": "Tokoh",
        "stage": "Basic",
        "hp": hp,
        "attacks": [fixture_heal_attack()],
    })


def fixture_players(active_missing_hp: int) -> tuple:
    """Attacker with a damaged active card, plus an opponent with a full-HP active card."""
    attacker = Player("fixture_attacker")
    attacker.active_character = fixture_card("attacker_active")
    attacker.active_character.current_hp = FIXTURE_MAX_HP - active_missing_hp

    opponent = Player("fixture_opponent")
    opponent.active_character = fixture_card("opponent_active")
    return attacker, opponent


class TestHealActiveCard:
    def test_a_heals_full_value_when_missing_hp_exceeds_value(self):
        attacker, opponent = fixture_players(active_missing_hp=50)
        attacker.trigger_attack_effect(fixture_heal_attack(), opponent)
        assert attacker.active_character.current_hp == FIXTURE_MAX_HP - 50 + FIXTURE_HEAL_VALUE

    def test_b_heal_is_capped_at_max_hp(self):
        attacker, opponent = fixture_players(active_missing_hp=10)
        attacker.trigger_attack_effect(fixture_heal_attack(), opponent)
        assert attacker.active_character.current_hp == FIXTURE_MAX_HP

    def test_c_full_hp_active_is_unchanged(self):
        attacker, opponent = fixture_players(active_missing_hp=0)
        attacker.trigger_attack_effect(fixture_heal_attack(), opponent)
        assert attacker.active_character.current_hp == FIXTURE_MAX_HP

    def test_d_bench_is_never_healed(self):
        attacker, opponent = fixture_players(active_missing_hp=50)
        bench_card = fixture_card("attacker_bench")
        bench_card.current_hp = FIXTURE_MAX_HP - 40  # artificially damaged
        attacker.bench.append(bench_card)

        attacker.trigger_attack_effect(fixture_heal_attack(), opponent)

        assert bench_card.current_hp == FIXTURE_MAX_HP - 40
        assert attacker.active_character.current_hp == FIXTURE_MAX_HP - 50 + FIXTURE_HEAL_VALUE

    def test_e_effect_is_wired_into_attack(self):
        # End-to-end through Player.attack(): the heal must resolve as part of
        # a real attack, not only when trigger_attack_effect is called directly.
        attacker, opponent = fixture_players(active_missing_hp=50)
        attacker.attack(opponent, forced_attack=fixture_heal_attack())
        assert attacker.active_character.current_hp == FIXTURE_MAX_HP - 50 + FIXTURE_HEAL_VALUE
        assert opponent.active_character.current_hp == FIXTURE_MAX_HP

    def test_old_effect_name_is_no_longer_recognized(self):
        # Guards against a deck file silently keeping the old key: under the
        # engine's existing unknown-effect rule it must now be a no-op.
        attacker, opponent = fixture_players(active_missing_hp=50)
        old_attack = dict(fixture_heal_attack(), effect="heal_bench_card")
        attacker.trigger_attack_effect(old_attack, opponent)
        assert attacker.active_character.current_hp == FIXTURE_MAX_HP - 50
