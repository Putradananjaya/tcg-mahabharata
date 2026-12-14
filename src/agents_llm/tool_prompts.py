"""Prompt text and output schemas for the tool arms (docs/FASE_LLMTOOLS_3_SPEC.md 3).

Human decisions 2026-12-09: the tool section below (decision 4, approved text)
is appended after the Task of the old paper's prompt, identical for both tools
except name and description; the JSON transport adds one fixed sentence; the
native transport passes the tool through Ollama's `tools` field. The prompts of
the old paper (src/agents_llm/prompts.py) are not changed.
"""
from __future__ import annotations

import json

from src.agents_llm.balance_designer import MAX_CHANGES
from src.agents_llm.theta_schema import theta_json_schema
from src.simulator.fitness import BOUNDS
from src.tools.interface import MAX_TOOL_CALLS_PER_ITERATION
from src.tools.mechanics_calculator import TOOL_NAME as CALCULATOR_NAME
from src.tools.surrogate_tool import TOOL_NAME as SURROGATE_NAME

ACTION_KEY = "action"
CALL_TOOL = "call_tool"
PROPOSE = "propose"
CHANGES_KEY = "changes"

TOOL_DESCRIPTIONS = {   # decision 4 (2026-12-09)
    CALCULATOR_NAME: ("fixed formulas from the game rules, not a simulation: damage per hit and hits needed "
                      "for a knockout for every pair of characters, the turn on which each attack is first "
                      "affordable, and each attack's side effects"),
    SURROGATE_NAME: ("a statistical model trained on simulated games, not a simulation of these values: the "
                     "predicted win rate of each faction pair and the predicted largest deviation from 50%"),
}
CHANGES_DESCRIPTION = "the parameters to change from your starting point, as {parameter: integer value}"


def tool_section_lines(tool_name: str, max_changes: int = MAX_CHANGES,
                       max_calls: int = MAX_TOOL_CALLS_PER_ITERATION) -> list:
    """The approved section (spec 3.1), as lines to append after the Task."""
    return ["", "## Prediction tool", (
        f"Before your final proposal you may test candidate changes with the tool `{tool_name}`: "
        f"{TOOL_DESCRIPTIONS[tool_name]}. Give it the parameters you want to change from your starting point "
        f"(at most {max_changes}, integers within their ranges); every other value stays as in your starting "
        "point. It returns its numbers for your starting point and for the candidate, side by side. You may use "
        f"it at most {max_calls} times for this proposal. Tool calls do not count as proposals, and the tool does "
        "not check lore constraints. After that, give your final proposal as described in the task.")]


def json_transport_sentence(n_parameters: int = len(BOUNDS)) -> str:
    """The one fixed sentence of the JSON transport (spec 3.2)."""
    return (f'Reply with one JSON object: {{"{ACTION_KEY}": "{CALL_TOOL}", "{CHANGES_KEY}": {{...}}}} to use the '
            f'tool, or {{"{ACTION_KEY}": "{PROPOSE}", ...}} with your rationale and all {n_parameters} values for '
            "your final proposal.")


def base_prompt(old_prompt: str, tool_name, json_transport: bool) -> str:
    """The old paper's prompt, plus the tool section (and, for JSON, the sentence) in a tool arm."""
    if tool_name is None:
        return old_prompt
    lines = tool_section_lines(tool_name)
    if json_transport:
        lines.append(json_transport_sentence())
    return old_prompt + "\n" + "\n".join(lines)


def tool_calls_section_lines(records: list, calls_left: int,
                             max_calls: int = MAX_TOOL_CALLS_PER_ITERATION) -> list:
    """JSON transport, turn 2 onward: every call of this proposal (input and output) and the calls left."""
    lines = ["", "## Tool calls for this proposal"]
    for record in records:
        lines += [f"### Call {record['call_index']}", "Input: " + json.dumps(record["raw_input"]),
                  "Output:", record["output"]]
    lines.append(f"Tool calls left for this proposal: {calls_left} of {max_calls}.")
    return lines


def changes_schema(bounds: dict = BOUNDS) -> dict:
    """{parameter: bounded integer}, any subset of the parameters; nothing else."""
    return {"type": "object",
            "properties": {name: {"type": "integer", "minimum": low, "maximum": high}
                           for name, (low, high) in bounds.items()},
            "additionalProperties": False}


def propose_schema(bounds: dict = BOUNDS) -> dict:
    """A final proposal in the JSON transport: action "propose", then the old paper's proposal schema."""
    properties = {ACTION_KEY: {"type": "string", "enum": [PROPOSE]}, **theta_json_schema(bounds)["properties"]}
    return {"type": "object", "properties": properties, "required": list(properties)}


def call_tool_schema(bounds: dict = BOUNDS) -> dict:
    properties = {ACTION_KEY: {"type": "string", "enum": [CALL_TOOL]}, CHANGES_KEY: changes_schema(bounds)}
    return {"type": "object", "properties": properties, "required": list(properties)}


def union_schema(bounds: dict = BOUNDS) -> dict:
    """JSON transport while calls are left: a tool call or a final proposal."""
    return {"anyOf": [call_tool_schema(bounds), propose_schema(bounds)]}


def native_tool(tool_name: str, bounds: dict = BOUNDS) -> dict:
    """The tool as one function in Ollama's `tools` field, with the single argument `changes`."""
    return {"type": "function", "function": {
        "name": tool_name,
        "description": TOOL_DESCRIPTIONS[tool_name],
        "parameters": {"type": "object",
                       "properties": {CHANGES_KEY: {**changes_schema(bounds), "description": CHANGES_DESCRIPTION}},
                       "required": [CHANGES_KEY]},
    }}
