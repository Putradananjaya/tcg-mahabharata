"""Mechanics calculator (Fase LLMTOOLS-1, docs/FASE_LLMTOOLS_1_SPEC.md 1-2).

Closed-form numbers per character pair and per character, read from the same
card data the engine plays with (`build_faction_decks`). No simulation and no
random numbers. Human decisions 2026-12-08:

- matchup = character pair (attacker -> defender), cross-faction, both
  directions: 24 rows in 3 faction-pair groups; mirror matches excluded;
- static: from full HP, no heal, recoil or mill inside the formulas; those
  effects are shown per character in Table 2;
- main attack only (highest base_damage, the engine's default choice); the
  fallback attacks are described in one fixed note.

Formulas (spec 1.2):
- damage per hit = max(0, base_damage + bonus - defender damage_reduction);
  Pasupati bonus = min(BENCH_SCALING_PER_CARD * MIN_BENCH_DURING_MATCH,
  BENCH_SCALING_CAP) = 15; Angkara bonus at an empty opponent discard (0);
- hits to KO = ceil(defender HP / damage per hit); damage 0 -> cannot KO;
- attack affordable on turn = max(1, total prana cost of the main attack).

Example output: `python -m src.tools.mechanics_calculator`.
"""
from __future__ import annotations

from dataclasses import dataclass

from src.simulator.fitness import SMART_START, build_faction_decks

# Engine constants mirrored from src/domain/models.py (Player.attack); the
# cross-check in tests/test_mechanics_calculator_engine.py runs the engine itself.
BENCH_SCALING_PER_CARD = 5
BENCH_SCALING_CAP = 15
MIN_BENCH_DURING_MATCH = 3        # bench starts at 5 and loses 1 per own KO, at most 2 before the end
PASUPATI_BONUS = min(BENCH_SCALING_PER_CARD * MIN_BENCH_DURING_MATCH, BENCH_SCALING_CAP)
ANGKARA_DISCARD_CARDS = 0         # static: the opponent's discard is empty at the start of a duel
EARLIEST_TURN = 1                 # prana is attached before the attack in the same turn

FACTIONS = ("SATWIKA", "RAJASIKA", "TAMASIKA")
FACTION_PAIRS = (("SATWIKA", "RAJASIKA"), ("SATWIKA", "TAMASIKA"), ("RAJASIKA", "TAMASIKA"))
DISPLAY_NAMES = {"STW-001": "Yudhistira", "STW-002": "Arjuna", "RJS-001": "Balarama",
                 "RJS-002": "Karna", "TMS-001": "Sengkuni", "TMS-002": "Duryodana"}
CANNOT_KO = "cannot KO"

TOOL_NAME = "mechanics_calculator"
HEADER = "MECHANICS CALCULATOR (fixed formulas, not a simulation). Values: anchor -> candidate."
NOTE = ("Note: from an empty pool, 1 prana is added per turn; after an attack the same attack is "
        "affordable again after the same number of turns. Panah Kendali (Arjuna, 20 damage, cost 1) "
        "and Gada Kelana (Duryodana, 20 damage, cost 2) are used only at HP <= 40% while the main "
        "attack is not affordable.")


@dataclass(frozen=True)
class PairRow:
    faction_pair: tuple
    attacker: str
    defender: str
    damage_per_hit: int
    hits_to_ko: int | None       # None = cannot KO (damage 0)


@dataclass(frozen=True)
class CharacterRow:
    faction: str
    character: str
    attack: str
    affordable_on_turn: int
    effect_kind: str             # heal | recoil | mill | per_discard | pasupati | none
    effect_value: int | None


def main_attack(card: dict) -> dict:
    """The attack the engine chooses when it is affordable: highest base_damage (stable sort)."""
    return sorted(card["attacks"], key=lambda a: a.get("base_damage", 0), reverse=True)[0]


def attack_bonus(attack: dict) -> int:
    """Bonus damage of an attack under the static assumptions of spec 1.2."""
    bonus = 0
    if attack.get("bench_scaling"):
        bonus += PASUPATI_BONUS
    if attack.get("effect") == "scaled_damage_per_discard_tamasika":
        bonus += ANGKARA_DISCARD_CARDS * attack.get("scale_value", 0)
    return bonus


def damage_per_hit(attacker_card: dict, defender_card: dict) -> int:
    attack = main_attack(attacker_card)
    raw = attack.get("base_damage", 0) + attack_bonus(attack)
    return max(0, raw - defender_card.get("damage_reduction", 0))


def hits_to_ko(defender_hp: int, damage: int) -> int | None:
    if damage <= 0:
        return None
    return -(-defender_hp // damage)


def affordable_on_turn(attack: dict) -> int:
    return max(EARLIEST_TURN, sum(attack.get("prana_cost", {}).values()))


def _effect(attack: dict) -> tuple:
    effect = attack.get("effect")
    if effect == "heal_active_card":
        return "heal", attack.get("value", 0)
    if effect == "recoil_damage":
        return "recoil", attack.get("value", 0)
    if effect == "mill_enemy_deck":
        return "mill", attack.get("value", 0)
    if effect == "scaled_damage_per_discard_tamasika":
        return "per_discard", attack.get("scale_value", 0)
    if attack.get("bench_scaling"):
        return "pasupati", PASUPATI_BONUS
    return "none", None


def _cards_by_faction(theta: dict) -> dict:
    decks = build_faction_decks(theta)
    return {faction: deck["cards"] for faction, deck in zip(FACTIONS, decks)}


def calculate(theta: dict) -> dict:
    """All numbers of both tables for one design."""
    cards = _cards_by_faction(theta)
    pairs = []
    for a, b in FACTION_PAIRS:
        for attackers, defenders in ((cards[a], cards[b]), (cards[b], cards[a])):
            for attacker in attackers:
                for defender in defenders:
                    dmg = damage_per_hit(attacker, defender)
                    pairs.append(PairRow((a, b), DISPLAY_NAMES[attacker["id"]], DISPLAY_NAMES[defender["id"]],
                                         dmg, hits_to_ko(defender["hp"], dmg)))
    characters = []
    for faction in FACTIONS:
        for card in cards[faction]:
            attack = main_attack(card)
            kind, value = _effect(attack)
            characters.append(CharacterRow(faction, DISPLAY_NAMES[card["id"]], attack["name"],
                                           affordable_on_turn(attack), kind, value))
    return {"pairs": pairs, "characters": characters}


def _hits_text(hits: int | None) -> str:
    return CANNOT_KO if hits is None else str(hits)


def _effect_text(kind: str, before, after) -> str:
    if kind == "heal":
        return f"self-heal +{before} -> +{after}"
    if kind == "recoil":
        return f"self-recoil -{before} -> -{after}"
    if kind == "mill":
        return f"mills {before} -> {after} cards of the opponent's deck"
    if kind == "per_discard":
        return f"+{before} -> +{after} per card in the opponent's discard"
    if kind == "pasupati":
        return f"Pasupati +{before} (fixed)"
    return "-"


def render(anchor: dict, candidate: dict) -> str:
    """Text of spec 2 for an anchor and a candidate (outputs of `calculate`)."""
    lines = [HEADER, "", "Table 1 - per character pair (attacker -> defender)"]
    pair_width = max(len(f"{p.attacker} -> {p.defender}") for p in anchor["pairs"]) + 3
    group = None
    for before, after in zip(anchor["pairs"], candidate["pairs"]):
        if before.faction_pair != group:
            group = before.faction_pair
            lines.append(f"{group[0]} vs {group[1]}")
            lines.append(f"{'attacker -> defender':<{pair_width}}{'damage per hit':<17}hits to KO")
        label = f"{before.attacker} -> {before.defender}"
        damage = f"{before.damage_per_hit} -> {after.damage_per_hit}"
        hits = f"{_hits_text(before.hits_to_ko)} -> {_hits_text(after.hits_to_ko)}"
        lines.append(f"{label:<{pair_width}}{damage:<17}{hits}")
    lines += ["", "Table 2 - per character",
              f"{'character':<13}{'attack affordable on turn':<28}effect per attack"]
    for before, after in zip(anchor["characters"], candidate["characters"]):
        turn = f"{before.affordable_on_turn} -> {after.affordable_on_turn}"
        lines.append(f"{before.character:<13}{turn:<28}"
                     f"{_effect_text(before.effect_kind, before.effect_value, after.effect_value)}")
    lines += ["", NOTE]
    return "\n".join(lines)


class MechanicsCalculator:
    """The calculator as a tool of src/tools/interface.py."""

    name = TOOL_NAME

    def describe(self, anchor_theta: dict, candidate_theta: dict) -> str:
        return render(calculate(anchor_theta), calculate(candidate_theta))


if __name__ == "__main__":
    example_changes = {"rjs_karna_recoil": 15, "stw_yudhistira_dr": 25}
    print(MechanicsCalculator().describe(SMART_START, dict(SMART_START)))
    print("\n" + "=" * 70 + f"\ncandidate = SMART_START with {example_changes}\n" + "=" * 70 + "\n")
    print(MechanicsCalculator().describe(SMART_START, {**SMART_START, **example_changes}))
