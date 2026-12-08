"""Reference-value tests of src.tools.mechanics_calculator (docs/FASE_LLMTOOLS_1_SPEC.md 4.1)."""
import pytest

from src.simulator.fitness import SMART_START
from src.tools.mechanics_calculator import (
    CANNOT_KO,
    HEADER,
    NOTE,
    PASUPATI_BONUS,
    MechanicsCalculator,
    calculate,
    hits_to_ko,
)


def _pair(result, attacker, defender):
    [row] = [p for p in result["pairs"] if p.attacker == attacker and p.defender == defender]
    return row


def _character(result, name):
    [row] = [c for c in result["characters"] if c.character == name]
    return row


@pytest.mark.parametrize("attacker, defender, damage, hits", [
    # spec 1.4, computed by hand at SMART_START
    ("Yudhistira", "Balarama", 30, 3),      # ceil(70/30)
    ("Arjuna", "Balarama", 65, 2),          # 50 + 15, ceil(70/65)
    ("Karna", "Yudhistira", 40, 4),         # 60 - 20, ceil(130/40)
    ("Sengkuni", "Yudhistira", 15, 9),      # 35 - 20, ceil(130/15)
    ("Duryodana", "Yudhistira", 20, 7),     # 40 - 20 (discard 0), ceil(130/20)
])
def test_reference_rows_at_smart_start(attacker, defender, damage, hits):
    row = _pair(calculate(SMART_START), attacker, defender)
    assert row.damage_per_hit == damage
    assert row.hits_to_ko == hits


@pytest.mark.parametrize("name, turn", [
    ("Yudhistira", 2), ("Arjuna", 3), ("Balarama", 1), ("Karna", 2), ("Sengkuni", 2), ("Duryodana", 2),
])
def test_affordable_turn_at_smart_start(name, turn):
    assert _character(calculate(SMART_START), name).affordable_on_turn == turn


def test_24_cross_faction_rows_and_no_mirror():
    pairs = calculate(SMART_START)["pairs"]
    assert len(pairs) == 24
    assert len({(p.attacker, p.defender) for p in pairs}) == 24
    faction_of = {c.character: c.faction for c in calculate(SMART_START)["characters"]}
    assert all(faction_of[p.attacker] != faction_of[p.defender] for p in pairs)


def test_ceil_boundary_exact_division():
    theta = {**SMART_START, "stw_yudhistira_dmg": 35}          # Balarama HP 70 = 2 x 35
    assert _pair(calculate(theta), "Yudhistira", "Balarama").hits_to_ko == 2


def test_zero_damage_cannot_ko():
    fixture_theta = {**SMART_START, "tms_sengkuni_dmg": 20, "stw_yudhistira_dr": 30}
    row = _pair(calculate(fixture_theta), "Sengkuni", "Yudhistira")
    assert row.damage_per_hit == 0
    assert row.hits_to_ko is None
    assert hits_to_ko(130, 0) is None
    text = MechanicsCalculator().describe(SMART_START, fixture_theta)
    assert "Sengkuni -> Yudhistira" in text and f"9 -> {CANNOT_KO}" in text


def test_bonuses_pasupati_fixed_and_angkara_at_empty_discard():
    assert PASUPATI_BONUS == 15
    theta = {**SMART_START, "stw_arjuna_pasupati_dmg": 40, "tms_duryodana_scale_value": 8}
    result = calculate(theta)
    assert _pair(result, "Arjuna", "Karna").damage_per_hit == 55
    assert _pair(result, "Duryodana", "Karna").damage_per_hit == 40   # scale value does not add at discard 0


def test_render_shows_anchor_and_candidate_values():
    candidate = {**SMART_START, "rjs_karna_recoil": 15, "stw_yudhistira_dr": 25, "tms_sengkuni_mill": 3}
    text = MechanicsCalculator().describe(SMART_START, candidate)
    assert text.startswith(HEADER)
    assert text.endswith(NOTE)
    assert "self-recoil -10 -> -15" in text
    assert "mills 2 -> 3 cards of the opponent's deck" in text
    assert "Balarama -> Yudhistira    15 -> 10         9 -> 13" in text
    assert text.count(" -> ") >= 24 * 3 + 6


def test_unchanged_rows_are_still_shown():
    text = MechanicsCalculator().describe(SMART_START, dict(SMART_START))
    rows = [line for line in text.splitlines() if line.count(" -> ") == 3]
    assert len(rows) == 24
