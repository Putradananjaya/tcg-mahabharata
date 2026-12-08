"""Tool interface shared by the mechanics calculator and the surrogate (Fase LLMTOOLS-1, spec 3).

Human decisions 2026-12-08:
- input = at most MAX_CHANGES changes to the anchor design, as a JSON object
  {parameter: value}; the candidate is the anchor with those changes;
- the tools never check lore: the output is the tool's prediction only;
- an invalid call gets a short error and no prediction, and it still counts
  as one of the MAX_TOOL_CALLS_PER_ITERATION calls of the iteration.

The transport (Ollama's own tool calling or JSON) is fixed in LLMTOOLS-3;
this module only needs the raw arguments, as a dict or a JSON string.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Protocol

from src.agents_llm.balance_designer import MAX_CHANGES
from src.simulator.fitness import BOUNDS

MAX_TOOL_CALLS_PER_ITERATION = 5   # human decision 2026-12-07 (spec LLMTOOLS-0 1.2)
ERROR_PREFIX = "TOOL ERROR: "
ERROR_SUFFIX = ("No prediction was made. This call still counts toward the limit of "
                f"{MAX_TOOL_CALLS_PER_ITERATION} tool calls in this iteration.")


class Tool(Protocol):
    name: str

    def describe(self, anchor_theta: dict, candidate_theta: dict) -> str:
        """The tool's text for the anchor and the candidate design."""


class ToolBudgetExhausted(RuntimeError):
    """A call beyond MAX_TOOL_CALLS_PER_ITERATION: the runner must not offer the tool any more."""


@dataclass(frozen=True)
class ToolCallRecord:
    tool: str
    call_index: int                 # 1..max_calls within the iteration
    raw_input: object
    changes: dict | None            # effective changes (None when invalid)
    valid: bool
    errors: list
    output: str                     # prediction text, or the error message
    output_sha256: str

    def as_dict(self) -> dict:
        return {"tool": self.tool, "call_index": self.call_index, "raw_input": self.raw_input,
                "changes": self.changes, "valid": self.valid, "errors": list(self.errors),
                "output": self.output, "output_sha256": self.output_sha256}


def parse_changes(raw_input, anchor_theta: dict, bounds: dict = BOUNDS,
                  max_changes: int = MAX_CHANGES) -> tuple:
    """Validate a tool call. Returns (effective changes or None, list of error strings)."""
    data = raw_input
    if isinstance(raw_input, str):
        try:
            data = json.loads(raw_input)
        except json.JSONDecodeError:
            return None, ["the input is not valid JSON"]
    if not isinstance(data, dict):
        return None, ['the input must be a JSON object of {"parameter": integer value}']

    errors = []
    unknown = sorted(k for k in data if k not in bounds)
    if unknown:
        errors.append(f"unknown parameter(s): {', '.join(unknown)}")
    for key in sorted(k for k in data if k in bounds):
        value = data[key]
        if isinstance(value, bool) or not isinstance(value, int):
            errors.append(f"{key} must be an integer, got {json.dumps(value)}")
            continue
        low, high = bounds[key]
        if not low <= value <= high:
            errors.append(f"{key}={value} is outside its range [{low}, {high}]")
    if errors:
        return None, errors

    changes = {k: v for k, v in data.items() if v != anchor_theta[k]}
    if not changes:
        return None, ["no parameter differs from the anchor design"]
    if len(changes) > max_changes:
        return None, [f"{len(changes)} parameters differ from the anchor; at most {max_changes} are allowed"]
    return dict(sorted(changes.items())), []


def error_text(errors: list) -> str:
    return ERROR_PREFIX + "; ".join(errors) + ". " + ERROR_SUFFIX


@dataclass
class ToolSession:
    """One tool, one anchor, one iteration: validates calls and counts them."""

    tool: Tool
    anchor_theta: dict
    bounds: dict = field(default_factory=lambda: dict(BOUNDS))
    max_calls: int = MAX_TOOL_CALLS_PER_ITERATION
    max_changes: int = MAX_CHANGES
    records: list = field(default_factory=list)

    @property
    def calls_used(self) -> int:
        return len(self.records)

    @property
    def calls_left(self) -> int:
        return self.max_calls - self.calls_used

    def call(self, raw_input) -> ToolCallRecord:
        if self.calls_used >= self.max_calls:
            raise ToolBudgetExhausted(f"{self.tool.name}: {self.max_calls} calls already used in this iteration")
        changes, errors = parse_changes(raw_input, self.anchor_theta, self.bounds, self.max_changes)
        if errors:
            output = error_text(errors)
        else:
            output = self.tool.describe(self.anchor_theta, {**self.anchor_theta, **changes})
        record = ToolCallRecord(self.tool.name, self.calls_used + 1, raw_input, changes, not errors, errors,
                                output, hashlib.sha256(output.encode("utf-8")).hexdigest())
        self.records.append(record)
        return record
