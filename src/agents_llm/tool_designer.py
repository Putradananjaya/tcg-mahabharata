"""LLM balance designer with an optional prediction tool: the six arms (docs/FASE_LLMTOOLS_3_SPEC.md).

The old paper's designer v2 (src/agents_llm/balance_designer.py, unchanged) in
feedback mode sim_lore, with the same K, change limit, anchor (Deb's rule),
common random numbers, stop rules, selection and validation, and its helpers.
What this runner adds (spec 1-2, human decisions 2026-12-09):

- arms 3-6 get one tool (src/tools/interface.py): the approved tool section
  after the Task, at most MAX_TOOL_CALLS_PER_ITERATION calls per proposal; after
  the last call the tool is no longer offered and the next reply is final;
- one iteration = one or more turns of a transport (src/agents_llm/tool_transports.py);
  every turn of iteration i uses LLM seed run_seed + i, like the old paper;
- the tool calls stay inside their iteration: the next iteration starts from the
  old paper's revision prompt (final proposals with simulation and lore feedback);
- thinking on/off comes with the transport settings; the arm says which.

A turn ends in a tool call, a proposal, or an unreadable reply (spec 2.3). Format
failures are counted per turn (spec 4): an unreadable reply, or a final proposal
that fails the schema or BOUNDS. More than MAX_CHANGES changes, and tool calls
with wrong parameters, are recorded separately and are not format failures.

Native tool calls that cannot be run are counted and answered with a tool error
(like an invalid call, src/tools/interface.py): a function name other than the
tool, or no `changes` argument. Calls in one reply beyond the limit are not run,
get no answer, and are recorded (spec 3.3).

Sessions as in the old runner: with a checkpoint path, the state is saved after
every finished iteration; the same call resumes. An iteration whose LLM call
failed is moved to `interruptions` (with the turns it had) and run again with
the same seed. The LLM and the evaluator are injected, so tests need no Ollama.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import pickle
import time
from dataclasses import asdict, dataclass
from pathlib import Path

from src.agents_llm import tool_prompts
from src.agents_llm.balance_designer import (
    K_MAX, LLM_SEED_OFFSET, MAX_CHANGES, N_FEEDBACK, N_VALIDATE, SELECTION_RULE, VALIDATION_SEED_OFFSET,
    changed_parameters, context_limit_reached, is_accepted, select_best, selection_key,
)
from src.agents_llm.ollama_client import OllamaError
from src.agents_llm.prompts import (
    SYSTEM_PROMPT, balance_view_from_evaluation, build_designer_initial_prompt, build_revision_prompt,
)
from src.agents_llm.theta_schema import validate_theta_response
from src.agents_llm.tool_transports import TOOL_CALLS, UNREADABLE
from src.constraints.lore import feasibility_report
from src.simulator.fitness import BOUNDS
from src.tools.interface import MAX_TOOL_CALLS_PER_ITERATION, ToolCallRecord, ToolSession, error_text
from src.tools.mechanics_calculator import TOOL_NAME as CALCULATOR_NAME, MechanicsCalculator
from src.tools.surrogate_tool import TOOL_NAME as SURROGATE_NAME, SurrogateTool

DESIGN = "llmtools-3"
MODE = "sim_lore"                  # every arm (spec 1)
MISSING_CHANGES_ERROR = 'the value "changes" is missing'
NOT_RUN_REASON = "beyond the limit of tool calls for this proposal"
REPLACE_ATTEMPTS = 10                # checkpoint rename on Windows, see _write_atomic
REPLACE_RETRY_S = 1.0


@dataclass(frozen=True)
class Arm:
    number: int
    tool: str | None
    think: bool

    @property
    def label(self) -> str:
        return f"arm{self.number}_{self.tool or 'no_tool'}_think_{'on' if self.think else 'off'}"


ARMS = {                           # spec 1 (Fase 0 1.3)
    1: Arm(1, None, False), 2: Arm(2, None, True),
    3: Arm(3, CALCULATOR_NAME, False), 4: Arm(4, CALCULATOR_NAME, True),
    5: Arm(5, SURROGATE_NAME, False), 6: Arm(6, SURROGATE_NAME, True),
}


def load_tool(name, surrogate_model_path: Path, surrogate_gate_path: Path):
    """The tool of an arm. The surrogate only if its gate passed and the model file is the one it tested.

    Label: the gate's label_mean_error_pp, unchanged (decision 3, 2026-12-09).
    """
    if name is None:
        return None
    if name == CALCULATOR_NAME:
        return MechanicsCalculator()
    if name != SURROGATE_NAME:
        raise ValueError(f"unknown tool {name!r}")
    gate = json.loads(Path(surrogate_gate_path).read_text())
    if not gate["gate"]["passed"]:
        raise ValueError("The surrogate gate did not pass: arms 5 and 6 are not run (Fase 0 1.4).")
    data = Path(surrogate_model_path).read_bytes()
    if hashlib.sha256(data).hexdigest() != gate["model_sha256"]:
        raise ValueError(f"{surrogate_model_path} is not the model the gate tested (sha256 differs).")
    return SurrogateTool(pickle.loads(data), gate["label_mean_error_pp"])


def _now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _write_atomic(path: Path, data: dict) -> None:
    """Write to a temporary file, then rename. On Windows the rename fails while another
    process (e.g. the daily status check) has the file open; it is retried a few times."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2))
    for attempt in range(REPLACE_ATTEMPTS):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            if attempt == REPLACE_ATTEMPTS - 1:
                raise
            time.sleep(REPLACE_RETRY_S)


def invalid_call(session: ToolSession, raw_input, errors: list) -> ToolCallRecord:
    """Count a call the session cannot parse (wrong function name, no `changes`) with a tool error."""
    output = error_text(errors)
    record = ToolCallRecord(session.tool.name, session.calls_used + 1, raw_input, None, False, list(errors),
                            output, hashlib.sha256(output.encode("utf-8")).hexdigest())
    session.records.append(record)
    return record


def run_tool_calls(session: ToolSession, turn, turn_index: int) -> list:
    """Run the calls of one tool-call turn in order. Returns [(call, record dict or None if not run)]."""
    results = []
    for call in turn.calls:
        if session.calls_left == 0:
            results.append((call, None))
            continue
        if call.name is not None and call.name != session.tool.name:
            record = invalid_call(session, call.arguments,
                                  [f"unknown tool {call.name!r}; the only tool is {session.tool.name!r}"])
        elif not call.has_changes:
            record = invalid_call(session, call.arguments, [MISSING_CHANGES_ERROR])
        else:
            record = session.call(call.changes)
        results.append((call, dict(record.as_dict(), turn=turn_index)))
    return results


def run_fingerprint(theta_start: dict, arm: Arm, factory, tool, run_seed: int, k_max: int, n_feedback: int,
                    n_validate: int, max_changes: int, max_tool_calls: int, bounds: dict) -> dict:
    """Everything that must match for a checkpoint to be resumed."""
    return {"design": DESIGN, "mode": MODE, "arm": asdict(arm), "llm": factory.description,
            "tool": None if tool is None else tool.name,
            "tool_label_mean_error_pp": getattr(tool, "mean_error_pp", None),
            "max_tool_calls": max_tool_calls, "run_seed": run_seed, "k_max": k_max, "n_feedback": n_feedback,
            "n_validate": n_validate, "max_changes": max_changes, "theta_start": theta_start,
            "bounds": {k: list(v) for k, v in bounds.items()}}


def _check_arm(arm: Arm, factory, tool) -> None:
    if factory.settings.think != arm.think:
        raise ValueError(f"{arm.label}: thinking must be {arm.think}, the transport has {factory.settings.think}")
    if (tool is None) != (arm.tool is None) or (tool is not None and tool.name != arm.tool):
        raise ValueError(f"{arm.label}: tool must be {arm.tool}, got {None if tool is None else tool.name}")


def _run_iteration(record: dict, conversation, session, llm_seed: int, num_ctx: int, num_predict: int) -> None:
    """All turns of one iteration into record['turns'] / record['tool_calls']; may raise OllamaError."""
    while True:
        offered = session is not None and session.calls_left > 0
        turn = conversation.ask(llm_seed, offered, session.calls_left if session is not None else 0)
        turn_index = len(record["turns"]) + 1
        turn_record = dict(turn.as_dict(), index=turn_index, format_failure=False, context_limit_reached=(
            context_limit_reached(turn.reply.get("prompt_eval_count"), num_ctx, num_predict)))
        record["turns"].append(turn_record)
        if turn.kind != TOOL_CALLS:
            return
        results = run_tool_calls(session, turn, turn_index)
        record["tool_calls"] += [r for _c, r in results if r is not None]
        record["tool_calls_not_run"] += [{"turn": turn_index, "reason": NOT_RUN_REASON, "name": c.name,
                                          "arguments": c.arguments} for c, r in results if r is None]
        conversation.add_results(turn, results)


def run_tool_designer(theta_start: dict, arm: Arm, factory, tool, evaluate, run_seed: int,
                      k_max: int = K_MAX, max_changes: int = MAX_CHANGES,
                      max_tool_calls: int = MAX_TOOL_CALLS_PER_ITERATION, n_feedback: int = N_FEEDBACK,
                      n_validate: int = N_VALIDATE, bounds: dict = BOUNDS, checkpoint_path=None,
                      log=print, log_outcomes: bool = True) -> dict:
    """Run (or resume) one run of one arm and return its complete, JSON-serializable record.

    factory: src.agents_llm.tool_transports.ConversationFactory (transport + LLM settings).
    tool: an object of src/tools/interface.py (None for arms 1-2).
    evaluate(theta, n_per_cell, base_seed) -> evaluate_theta result.
    log_outcomes=False keeps balance and lore out of the log (main experiment, LLMTOOLS-4 decision 2);
    the record is the same either way.
    """
    _check_arm(arm, factory, tool)
    num_ctx, num_predict = factory.settings.num_ctx, factory.settings.num_predict
    eval_seed = run_seed
    fingerprint = run_fingerprint(theta_start, arm, factory, tool, run_seed, k_max, n_feedback, n_validate,
                                  max_changes, max_tool_calls, bounds)
    checkpoint = Path(checkpoint_path) if checkpoint_path is not None else None

    state = None
    if checkpoint is not None and checkpoint.exists():
        state = json.loads(checkpoint.read_text())
        if state["fingerprint"] != fingerprint:
            raise ValueError(f"Checkpoint {checkpoint} was written with different settings; refusing to mix "
                             "runs. Move it away to start this run fresh.")
        if state["status"] == "complete":
            log(f"  already complete (checkpoint {checkpoint.name})")
            return state
        while state["iterations"] and "llm_error" in state["iterations"][-1]:
            failed = state["iterations"].pop()
            state["interruptions"].append({"iteration": failed["iteration"], "llm_error": failed["llm_error"],
                                           "recorded_at": failed.get("finished_at"), "turns": failed["turns"],
                                           "tool_calls": failed["tool_calls"]})
        state["sessions"].append({"started_at": _now(), "resumed_from_iteration": len(state["iterations"]) + 1})
        log(f"  resuming at iteration {len(state['iterations']) + 1} (checkpoint {checkpoint.name})")

    if state is None:
        start_evaluation = evaluate(theta_start, n_feedback, eval_seed)
        state = {
            "fingerprint": fingerprint, "status": "in_progress", "design": DESIGN, "mode": MODE,
            "arm": asdict(arm), "arm_label": arm.label, "transport": factory.transport,
            "llm_settings": factory.description, "tool": None if tool is None else tool.name,
            "tool_label_mean_error_pp": getattr(tool, "mean_error_pp", None), "max_tool_calls": max_tool_calls,
            "run_seed": run_seed, "eval_seed": eval_seed, "validation_seed": run_seed + VALIDATION_SEED_OFFSET,
            "k_max": k_max, "max_changes": max_changes, "n_feedback": n_feedback, "n_validate": n_validate,
            "num_ctx": num_ctx, "num_predict": num_predict, "selection_rule": SELECTION_RULE,
            "theta_start": theta_start, "start_evaluation": start_evaluation,
            "start_lore": feasibility_report(theta_start),
            "initial_prompt": build_designer_initial_prompt(theta_start, bounds,
                                                            balance_view_from_evaluation(start_evaluation),
                                                            max_changes, k_max),
            "sessions": [{"started_at": _now(), "resumed_from_iteration": 1}], "interruptions": [],
            "iterations": [], "stop_reason": None,
        }
        if checkpoint is not None:
            _write_atomic(checkpoint, state)

    start_balance = balance_view_from_evaluation(state["start_evaluation"])
    start_as_anchor = {"iteration": 0, "usable": True, "theta": theta_start,
                       "lore": state["start_lore"], "evaluation": state["start_evaluation"]}
    history = state["iterations"]

    stop_reason = None
    for record in history:
        if record.get("context_limit_reached"):
            stop_reason = "context_limit_reached"
        elif is_accepted(record):
            stop_reason = "accepted"

    while stop_reason is None and len(history) < k_max:
        iteration = len(history) + 1
        anchor = min([start_as_anchor] + [r for r in history if r.get("usable")], key=selection_key)
        old_prompt = state["initial_prompt"] if iteration == 1 else build_revision_prompt(
            theta_start, bounds, start_balance, history, MODE, iteration, k_max, anchor, max_changes)
        prompt = tool_prompts.base_prompt(old_prompt, arm.tool, factory.json_transport)
        llm_seed = run_seed + LLM_SEED_OFFSET + iteration
        record = {"iteration": iteration, "anchor_iteration": anchor["iteration"], "llm_seed": llm_seed,
                  "prompt_sha256": _sha256(prompt), "prompt_chars": len(prompt), "started_at": _now(),
                  "turns": [], "tool_calls": [], "tool_calls_not_run": []}
        session = None if tool is None else ToolSession(tool, anchor["theta"], bounds=dict(bounds),
                                                        max_calls=max_tool_calls, max_changes=max_changes)
        try:
            _run_iteration(record, factory(SYSTEM_PROMPT, prompt, arm.tool), session, llm_seed, num_ctx,
                           num_predict)
        except OllamaError as exc:
            record.update({"llm_error": str(exc), "finished_at": _now()})
            history.append(record)
            stop_reason = "llm_error"
            log(f"  iteration {iteration}: LLM call FAILED after {len(record['turns'])} turn(s): {exc}")
            break

        final = record["turns"][-1]
        check = validate_theta_response(final["text"])
        final["format_failure"] = final["kind"] == UNREADABLE or not check["within_bounds"]
        record.update({
            "n_turns": len(record["turns"]),
            "n_tool_calls": len(record["tool_calls"]),
            "final_kind": final["kind"],
            "response_raw": final["text"],
            "validation": {key: check[key] for key in (
                "json_valid", "complete", "within_bounds", "missing_keys",
                "non_integer_keys", "out_of_bounds_keys", "extra_keys")},
            "rationale": check["rationale"],
            "theta": check["theta"],
            "max_changes": max_changes,
            "changes": None,
            "n_changes": None,
            "usable": False,
            "lore": None,
            "evaluation": None,
            "context_limit_reached": any(t["context_limit_reached"] for t in record["turns"]),
        })
        if check["within_bounds"]:
            changes = changed_parameters(check["theta"], anchor["theta"])
            record.update({"changes": changes, "n_changes": len(changes), "usable": len(changes) <= max_changes})
        if record["usable"]:
            record["lore"] = feasibility_report(check["theta"])
            record["evaluation"] = evaluate(check["theta"], n_feedback, eval_seed)
        record["finished_at"] = _now()
        history.append(record)
        if checkpoint is not None:
            _write_atomic(checkpoint, state)

        if record["usable"] and not log_outcomes:
            status = f"usable, {record['n_changes']} change(s)"
        elif record["usable"]:
            status = (f"from {anchor['iteration']}, {record['n_changes']} change(s), "
                      f"max_dev={record['evaluation']['max_cell_deviation_pp']:.1f}pp, "
                      f"balanced={record['evaluation']['balanced']}, lore={record['lore']['n_satisfied']}/18")
        elif check["within_bounds"]:
            status = f"unusable: {record['n_changes']} changes (max {max_changes})"
        else:
            status = f"unusable: {'unreadable reply' if final['kind'] == UNREADABLE else 'invalid proposal'}"
        log(f"  iteration {iteration}: {record['n_turns']} turn(s), {record['n_tool_calls']} tool call(s); {status}")

        if record["context_limit_reached"]:
            stop_reason = "context_limit_reached"
        elif is_accepted(record):
            stop_reason = "accepted"

    if stop_reason is None:
        stop_reason = "k_max_reached"
    state["stop_reason"] = stop_reason

    if stop_reason == "llm_error":
        if checkpoint is not None:
            _write_atomic(checkpoint, state)
        return state

    selected = select_best(history)
    state.update({
        "n_iterations": len(history),
        "selected_iteration": None if selected is None else selected["iteration"],
        "selected_theta": None if selected is None else selected["theta"],
        "selected_lore": None if selected is None else selected["lore"],
        "final_validation": None if selected is None else evaluate(
            selected["theta"], n_validate, run_seed + VALIDATION_SEED_OFFSET),
        "status": "complete",
        "completed_at": _now(),
    })
    if checkpoint is not None:
        _write_atomic(checkpoint, state)
    return state
