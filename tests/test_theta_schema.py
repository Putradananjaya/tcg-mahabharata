"""Unit tests for src.agents_llm.theta_schema: strict, non-repairing validation."""
import json

from src.agents_llm.theta_schema import RATIONALE_KEY, theta_json_schema, validate_theta_response
from src.simulator.fitness import BOUNDS, SMART_START


def fixture_response(**overrides) -> str:
    """A complete, in-bounds proposal (SMART_START) with optional overrides, as raw JSON text."""
    data = {RATIONALE_KEY: "fixture rationale", **SMART_START}
    data.update(overrides)
    return json.dumps(data)


class TestThetaJsonSchema:
    def test_rationale_first_then_every_bounds_key(self):
        schema = theta_json_schema()
        assert list(schema["properties"])[0] == RATIONALE_KEY
        assert list(schema["properties"])[1:] == list(BOUNDS)
        assert schema["required"] == list(schema["properties"])

    def test_bounds_are_integer_min_max(self):
        properties = theta_json_schema()["properties"]
        for name, (low, high) in BOUNDS.items():
            assert properties[name] == {"type": "integer", "minimum": low, "maximum": high}


class TestValidateThetaResponse:
    def test_valid_proposal(self):
        result = validate_theta_response(fixture_response())
        assert result["json_valid"] and result["complete"] and result["within_bounds"]
        assert result["theta"] == SMART_START
        assert result["rationale"] == "fixture rationale"
        assert result["extra_keys"] == []

    def test_not_json(self):
        result = validate_theta_response("fixture: not json {")
        assert result["json_valid"] is False
        assert result["theta"] is None

    def test_json_but_not_an_object(self):
        assert validate_theta_response("[1, 2, 3]")["json_valid"] is False

    def test_none_input(self):
        assert validate_theta_response(None)["json_valid"] is False

    def test_missing_key(self):
        data = json.loads(fixture_response())
        del data["rjs_karna_hp"]
        result = validate_theta_response(json.dumps(data))
        assert result["missing_keys"] == ["rjs_karna_hp"]
        assert result["complete"] is False
        assert result["theta"] is None

    def test_float_and_bool_are_not_integers(self):
        result = validate_theta_response(fixture_response(rjs_karna_hp=95.0, tms_sengkuni_mill=True))
        assert set(result["non_integer_keys"]) == {"rjs_karna_hp", "tms_sengkuni_mill"}
        assert result["complete"] is False

    def test_out_of_bounds_value_is_reported_not_clamped(self):
        result = validate_theta_response(fixture_response(rjs_karna_hp=999))
        assert result["out_of_bounds_keys"] == ["rjs_karna_hp"]
        assert result["complete"] is True
        assert result["within_bounds"] is False
        assert result["theta"]["rjs_karna_hp"] == 999

    def test_extra_key_is_reported(self):
        result = validate_theta_response(fixture_response(fixture_extra=1))
        assert result["extra_keys"] == ["fixture_extra"]
        assert result["within_bounds"] is True
