"""Tests of src.tools.interface (docs/FASE_LLMTOOLS_1_SPEC.md 3 and 4.1)."""
import hashlib
import json

import pytest

from src.simulator.fitness import SMART_START
from src.tools.interface import (
    ERROR_PREFIX,
    MAX_TOOL_CALLS_PER_ITERATION,
    ToolBudgetExhausted,
    ToolSession,
    parse_changes,
)
from src.tools.mechanics_calculator import MechanicsCalculator


class FixtureEchoTool:
    """Minimal tool for the interface tests: echoes the candidate's changed values."""

    name = "fixture_echo"

    def describe(self, anchor_theta, candidate_theta):
        return json.dumps({k: v for k, v in candidate_theta.items() if anchor_theta[k] != v}, sort_keys=True)


def test_valid_dict_and_json_string_inputs():
    assert parse_changes({"rjs_karna_recoil": 15}, SMART_START) == ({"rjs_karna_recoil": 15}, [])
    assert parse_changes('{"rjs_karna_recoil": 15}', SMART_START) == ({"rjs_karna_recoil": 15}, [])


def test_values_equal_to_the_anchor_are_not_changes():
    changes, errors = parse_changes({"rjs_karna_recoil": 15, "rjs_karna_hp": SMART_START["rjs_karna_hp"]},
                                    SMART_START)
    assert changes == {"rjs_karna_recoil": 15} and errors == []


@pytest.mark.parametrize("raw, fragment", [
    ("not json", "not valid JSON"),
    ("[1, 2]", "must be a JSON object"),
    ({"no_such_parameter": 3}, "unknown parameter(s): no_such_parameter"),
    ({"rjs_karna_recoil": 15.0}, "must be an integer"),
    ({"rjs_karna_recoil": "15"}, "must be an integer"),
    ({"rjs_karna_recoil": True}, "must be an integer"),
    ({"rjs_karna_recoil": 21}, "outside its range [5, 20]"),
    ({"rjs_karna_recoil": SMART_START["rjs_karna_recoil"]}, "no parameter differs"),
    ({"stw_yudhistira_hp": 100, "stw_arjuna_hp": 100, "rjs_balarama_hp": 80, "rjs_karna_hp": 80,
      "tms_sengkuni_hp": 80, "tms_duryodana_hp": 120}, "6 parameters differ"),
])
def test_invalid_calls_are_rejected(raw, fragment):
    changes, errors = parse_changes(raw, SMART_START)
    assert changes is None
    assert any(fragment in e for e in errors), errors


def test_session_valid_call_returns_the_tool_text_and_its_hash():
    session = ToolSession(MechanicsCalculator(), dict(SMART_START))
    record = session.call({"rjs_karna_recoil": 15})
    assert record.valid and record.call_index == 1
    assert record.output == MechanicsCalculator().describe(SMART_START, {**SMART_START, "rjs_karna_recoil": 15})
    assert record.output_sha256 == hashlib.sha256(record.output.encode("utf-8")).hexdigest()
    assert "lore" not in record.output.lower()


def test_invalid_calls_count_and_the_sixth_call_is_refused():
    session = ToolSession(FixtureEchoTool(), dict(SMART_START))
    first = session.call({"rjs_karna_recoil": 99})
    assert not first.valid and first.output.startswith(ERROR_PREFIX)
    for value in (6, 7, 8, 9):
        assert session.call({"rjs_karna_recoil": value}).valid
    assert session.calls_used == MAX_TOOL_CALLS_PER_ITERATION and session.calls_left == 0
    with pytest.raises(ToolBudgetExhausted):
        session.call({"rjs_karna_recoil": 12})
    assert [r.call_index for r in session.records] == [1, 2, 3, 4, 5]


def test_record_is_json_serialisable():
    record = ToolSession(FixtureEchoTool(), dict(SMART_START)).call('{"rjs_karna_recoil": 12}')
    assert json.loads(json.dumps(record.as_dict()))["changes"] == {"rjs_karna_recoil": 12}
