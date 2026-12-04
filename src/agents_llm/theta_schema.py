"""JSON schema and strict validation for an LLM-proposed parameter vector theta.

theta is the 25-dimensional card-parameter vector defined by
src.simulator.fitness.BOUNDS. A proposal is a JSON object holding a
`rationale` string plus one integer per BOUNDS key.

The schema is passed to Ollama's structured-output `format` field, but the
model is never trusted to respect it: validate_theta_response re-checks every
value in Python. Nothing here repairs, clamps or rounds a value -- a proposal
is reported exactly as the model produced it (CLAUDE.md Aturan 1).
"""
from __future__ import annotations

import json

from src.simulator.fitness import BOUNDS

RATIONALE_KEY = "rationale"


def theta_json_schema(bounds: dict = BOUNDS) -> dict:
    """JSON schema for a proposal: `rationale` first, then every BOUNDS key as a bounded integer.

    `rationale` is listed first so a model that follows property order writes its
    reasoning before committing to numbers.
    """
    properties = {RATIONALE_KEY: {"type": "string"}}
    for name, (low, high) in bounds.items():
        properties[name] = {"type": "integer", "minimum": low, "maximum": high}
    return {"type": "object", "properties": properties, "required": list(properties)}


def validate_theta_response(raw, bounds: dict = BOUNDS) -> dict:
    """Parse one raw model response and report every way it deviates from the schema.

    Returns a dict with:
      json_valid          the text parses as a JSON object
      missing_keys        BOUNDS keys absent from the object
      non_integer_keys    BOUNDS keys whose value is not an integer (floats and
                          booleans count as non-integer)
      out_of_bounds_keys  integer values outside their BOUNDS range
      extra_keys          keys that are neither BOUNDS keys nor `rationale`
      complete            every BOUNDS key present with an integer value
      within_bounds       complete and no value out of bounds
      rationale           the rationale string, or None
      theta               {key: value} when complete (out-of-bounds values kept
                          unchanged), otherwise None
    """
    result = {
        "json_valid": False,
        "missing_keys": [],
        "non_integer_keys": [],
        "out_of_bounds_keys": [],
        "extra_keys": [],
        "complete": False,
        "within_bounds": False,
        "rationale": None,
        "theta": None,
    }
    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        return result
    if not isinstance(data, dict):
        return result

    result["json_valid"] = True
    rationale = data.get(RATIONALE_KEY)
    result["rationale"] = rationale if isinstance(rationale, str) else None

    theta = {}
    for name, (low, high) in bounds.items():
        if name not in data:
            result["missing_keys"].append(name)
            continue
        value = data[name]
        if isinstance(value, bool) or not isinstance(value, int):
            result["non_integer_keys"].append(name)
            continue
        if not low <= value <= high:
            result["out_of_bounds_keys"].append(name)
        theta[name] = value

    result["extra_keys"] = sorted(set(data) - set(bounds) - {RATIONALE_KEY})
    result["complete"] = not result["missing_keys"] and not result["non_integer_keys"]
    result["within_bounds"] = result["complete"] and not result["out_of_bounds_keys"]
    result["theta"] = theta if result["complete"] else None
    return result
