"""LLM balance designer loop (Fase IDEAHCI-1, Langkah 3), design v2.

docs/FASE_IDEAHCI_1_SPEC.md. Design v2 follows the first pilot
(results/ideahci/llm_designer_pilot.json) and the human decisions of
2026-12-05: proposals changed 13-20 of 25 parameters at once, kept restarting
from SMART_START, and the parity score preferred a proposal with a 100%/0%
matchup over one whose worst matchup was 34 points off.

One run:
  1. Measure the starting parameters with the simulator (N_FEEDBACK games per
     cell) and build the opening prompt (identical for every mode).
  2. Each iteration: the model starts from its ANCHOR -- the best of the
     starting parameters and every usable proposal so far, by the selection
     rule below -- and may change at most MAX_CHANGES parameters of it. The
     reply is validated strictly (src.agents_llm.theta_schema; nothing is
     repaired or clamped). A reply is USABLE when it is complete, inside
     BOUNDS and changes at most MAX_CHANGES parameters of its anchor. A usable
     reply is checked against the 18 lore constraints and measured with the
     simulator using the SAME evaluation seed for every iteration of the run
     (common random numbers). An unusable reply is not simulated, still counts
     as an iteration, and the reason becomes feedback.
  3. Stop early when a usable proposal satisfies every lore constraint and is
     balanced (every off-diagonal matchup within 50% +/- PARITY_BAND_PP). The
     stop rule is the same for every mode.
  4. Selection (Deb's rule, as NSGA-II lore-constrained in Fase E9, with the
     2026-12-05 score): lore-feasible beats infeasible; among feasible, the
     smallest largest-deviation-from-50% (max_cell_deviation_pp), then the
     lowest parity_score; among infeasible, the lowest total violation; ties
     -> earliest iteration. Used both for the anchor and for the run's
     output. The output is chosen among the proposals only; the starting
     parameters can be an anchor but never the output.
  5. Validate the picked proposal at N_VALIDATE = N_MATCH games per cell with
     an independent seed. Claims always come from this validation, never from
     in-loop numbers (CLAIMS_LEDGER.md, Fase 6 standard).

Sessions: with a checkpoint path, the run state is saved (atomically) after
every completed iteration and after the final validation. Re-running with the
same arguments continues from the next iteration, so a run can be stopped
(Ctrl+C) and resumed later, e.g. after moving the laptop. LLM calls are
stateless (the whole history is in the prompt), so resuming gives the model
the same input it would have had. Every resume is logged in `sessions`; an
LLM call that failed at the end of a session (e.g. the laptop slept) is moved
to `interruptions` and that iteration is attempted again -- recorded, not
hidden. An iteration stopped by Ctrl+C before it finished was never saved,
so it is simply run again (with the same seed) on resume. A checkpoint
written with different settings is refused.

Modes: "none" (one proposal, no feedback), "sim", "sim_lore"
(src.agents_llm.prompts). The LLM and the evaluator are injected, so unit
tests run without Ollama or long simulations.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import os
from pathlib import Path

from src.agents_llm.ollama_client import (
    DEFAULT_HOST, OllamaError, build_generate_payload, generate,
)
from src.agents_llm.prompts import (
    MODES, SYSTEM_PROMPT, balance_view_from_evaluation, build_designer_initial_prompt,
    build_revision_prompt,
)
from src.agents_llm.theta_schema import theta_json_schema, validate_theta_response
from src.constraints.lore import feasibility_report
from src.simulator.fitness import BOUNDS

DESIGN_VERSION = 2
K_MAX = 10                     # human decision 2026-12-05
MAX_CHANGES = 5                # human decision 2026-12-05 (after the first pilot)
N_FEEDBACK = 2000              # games per cell for in-loop feedback (spec section 0)
N_VALIDATE = 20000             # N_MATCH; final validation of the picked proposal
VALIDATION_SEED_OFFSET = 10**7  # validation seed = run_seed + this, independent of in-loop games
LLM_SEED_OFFSET = 0            # LLM sampling seed for iteration i = run_seed + LLM_SEED_OFFSET + i

# Ollama settings for the designer. NUM_CTX raised from the smoke test's 8192
# by human decision (2026-12-05).
TEMPERATURE = 0.7
NUM_CTX = 12288
NUM_PREDICT = 1024
CALL_TIMEOUT_S = 900
KEEP_ALIVE = "10m"

SELECTION_RULE = ("Deb: lore-feasible beats infeasible; among feasible smallest max_cell_deviation_pp, "
                  "then lowest parity_score; among infeasible lowest total_violation; ties -> earliest "
                  "iteration; unusable replies never picked; output chosen among proposals only")


def make_ollama_llm_call(model: str, think=False, temperature: float = TEMPERATURE,
                         num_ctx: int = NUM_CTX, num_predict: int = NUM_PREDICT,
                         keep_alive: str = KEEP_ALIVE, timeout: float = CALL_TIMEOUT_S,
                         host: str = DEFAULT_HOST):
    """llm_call(system, prompt, seed) -> generate() result, bound to one model and fixed options."""
    schema = theta_json_schema(BOUNDS)

    def llm_call(system: str, prompt: str, seed: int) -> dict:
        options = {"temperature": temperature, "seed": seed, "num_ctx": num_ctx, "num_predict": num_predict}
        payload = build_generate_payload(model=model, prompt=prompt, system=system, schema=schema,
                                         options=options, think=think, keep_alive=keep_alive)
        return generate(payload, host=host, timeout=timeout)

    llm_call.settings = {"model": model, "think": think, "temperature": temperature, "num_ctx": num_ctx,
                         "num_predict": num_predict, "keep_alive": keep_alive, "timeout_s": timeout,
                         "endpoint": "/api/generate", "host": host}
    return llm_call


def changed_parameters(theta: dict, anchor_theta: dict) -> dict:
    """{key: [anchor value, new value]} for every parameter that differs from the anchor."""
    return {key: [anchor_theta[key], value] for key, value in theta.items() if value != anchor_theta[key]}


def selection_key(record: dict) -> tuple:
    """Sort key of Deb's rule (smaller is better); record must be usable."""
    if record["lore"]["feasible"]:
        evaluation = record["evaluation"]
        return (0, evaluation["max_cell_deviation_pp"], evaluation["parity_score"], record["iteration"])
    return (1, record["lore"]["total_violation"], 0.0, record["iteration"])


def select_best(history: list):
    """The usable record Deb's rule picks, or None if there is none."""
    usable = [r for r in history if r.get("usable")]
    return min(usable, key=selection_key) if usable else None


def is_accepted(record: dict) -> bool:
    """Stop rule: usable, every lore constraint satisfied, and balanced."""
    return bool(record.get("usable") and record["lore"]["feasible"] and record["evaluation"]["balanced"])


def context_limit_reached(prompt_eval_count, num_ctx: int = NUM_CTX, num_predict: int = NUM_PREDICT) -> bool:
    """True when prompt + maximum output may not fit the context window (prompt may have been cut)."""
    return prompt_eval_count is not None and prompt_eval_count + num_predict > num_ctx


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def _write_atomic(path: Path, data: dict) -> None:
    """Write JSON to a temporary file, then rename: an interruption never leaves a half-written checkpoint."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2))
    os.replace(tmp, path)


def run_fingerprint(theta_start: dict, mode: str, run_seed: int, k_max: int, n_feedback: int,
                    n_validate: int, max_changes: int, num_ctx: int, num_predict: int, bounds: dict,
                    llm_settings) -> dict:
    """Everything that must match for a checkpoint to be resumed."""
    return {
        "design_version": DESIGN_VERSION, "mode": mode, "run_seed": run_seed, "k_max": k_max,
        "n_feedback": n_feedback, "n_validate": n_validate, "max_changes": max_changes,
        "num_ctx": num_ctx, "num_predict": num_predict, "theta_start": theta_start,
        "bounds": {k: list(v) for k, v in bounds.items()}, "llm_settings": llm_settings,
    }


def run_balance_designer(theta_start: dict, mode: str, llm_call, evaluate, run_seed: int,
                         k_max: int = K_MAX, max_changes: int = MAX_CHANGES,
                         n_feedback: int = N_FEEDBACK, n_validate: int = N_VALIDATE,
                         bounds: dict = BOUNDS, num_ctx: int = NUM_CTX, num_predict: int = NUM_PREDICT,
                         checkpoint_path=None, log=print) -> dict:
    """Run (or resume) one designer run and return its complete, JSON-serializable record.

    llm_call(system, prompt, seed) -> dict with at least "response" (may raise OllamaError).
    evaluate(theta, n_per_cell, base_seed) -> src.simulator.theta_evaluator.evaluate_theta result.
    checkpoint_path: optional file; when given, progress is saved after every iteration and an
    existing checkpoint with the same fingerprint is resumed.
    """
    if mode not in MODES:
        raise ValueError(f"mode must be one of {MODES}, got {mode!r}")
    n_iterations_allowed = 1 if mode == "none" else k_max
    eval_seed = run_seed  # same for every iteration of this run (common random numbers)
    fingerprint = run_fingerprint(theta_start, mode, run_seed, k_max, n_feedback, n_validate, max_changes,
                                  num_ctx, num_predict, bounds, getattr(llm_call, "settings", None))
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
                                           "recorded_at": failed.get("finished_at")})
        state["sessions"].append({"started_at": _now(), "resumed_from_iteration": len(state["iterations"]) + 1})
        log(f"  resuming at iteration {len(state['iterations']) + 1} (checkpoint {checkpoint.name})")

    if state is None:
        start_evaluation = evaluate(theta_start, n_feedback, eval_seed)
        start_balance = balance_view_from_evaluation(start_evaluation)
        state = {
            "fingerprint": fingerprint,
            "status": "in_progress",
            "design_version": DESIGN_VERSION,
            "mode": mode,
            "run_seed": run_seed,
            "eval_seed": eval_seed,
            "validation_seed": run_seed + VALIDATION_SEED_OFFSET,
            "k_max": k_max,
            "max_changes": max_changes,
            "n_iterations_allowed": n_iterations_allowed,
            "n_feedback": n_feedback,
            "n_validate": n_validate,
            "num_ctx": num_ctx,
            "num_predict": num_predict,
            "selection_rule": SELECTION_RULE,
            "theta_start": theta_start,
            "start_evaluation": start_evaluation,
            "start_lore": feasibility_report(theta_start),
            "initial_prompt": build_designer_initial_prompt(theta_start, bounds, start_balance,
                                                            max_changes, n_iterations_allowed),
            "sessions": [{"started_at": _now(), "resumed_from_iteration": 1}],
            "interruptions": [],
            "iterations": [],
            "stop_reason": None,
        }
        if checkpoint is not None:
            _write_atomic(checkpoint, state)

    start_balance = balance_view_from_evaluation(state["start_evaluation"])
    start_as_anchor = {"iteration": 0, "usable": True, "theta": theta_start,
                       "lore": state["start_lore"], "evaluation": state["start_evaluation"]}
    history = state["iterations"]

    stop_reason = None
    for record in history:  # a resumed run may already have met a stop condition
        if record.get("context_limit_reached"):
            stop_reason = "context_limit_reached"
        elif is_accepted(record):
            stop_reason = "accepted"

    while stop_reason is None and len(history) < n_iterations_allowed:
        iteration = len(history) + 1
        anchor = min([start_as_anchor] + [r for r in history if r.get("usable")], key=selection_key)
        prompt = state["initial_prompt"] if iteration == 1 else build_revision_prompt(
            theta_start, bounds, start_balance, history, mode, iteration, k_max, anchor, max_changes)
        llm_seed = run_seed + LLM_SEED_OFFSET + iteration
        record = {"iteration": iteration, "anchor_iteration": anchor["iteration"], "llm_seed": llm_seed,
                  "prompt_sha256": _sha256(prompt), "prompt_chars": len(prompt), "started_at": _now()}
        try:
            out = llm_call(SYSTEM_PROMPT, prompt, llm_seed)
        except OllamaError as exc:
            record.update({"llm_error": str(exc), "finished_at": _now()})
            history.append(record)
            stop_reason = "llm_error"
            log(f"  iteration {iteration}: LLM call FAILED: {exc}")
            break

        check = validate_theta_response(out.get("response"))
        record.update({
            "llm": {key: out.get(key) for key in (
                "wall_latency_s", "total_duration_s", "load_duration_s", "prompt_eval_count",
                "eval_count", "eval_duration_s", "done_reason")},
            "thinking_present": bool(out.get("thinking")),
            "response_raw": out.get("response"),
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
            "context_limit_reached": context_limit_reached(out.get("prompt_eval_count"), num_ctx, num_predict),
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

        if record["usable"]:
            status = (f"from {anchor['iteration']}, {record['n_changes']} change(s), "
                      f"max_dev={record['evaluation']['max_cell_deviation_pp']:.1f}pp, "
                      f"parity={record['evaluation']['parity_score']:.4f}, "
                      f"balanced={record['evaluation']['balanced']}, lore={record['lore']['n_satisfied']}/18")
        elif check["within_bounds"]:
            status = f"unusable: {record['n_changes']} changes (max {max_changes})"
        else:
            status = "unusable: invalid reply"
        log(f"  iteration {iteration}: {status}")

        if record["context_limit_reached"]:
            stop_reason = "context_limit_reached"
        elif is_accepted(record):
            stop_reason = "accepted"

    if stop_reason is None:
        stop_reason = "single_proposal" if mode == "none" else "k_max_reached"
    state["stop_reason"] = stop_reason

    if stop_reason == "llm_error":
        # Not complete: resuming will log this as an interruption and retry the iteration.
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
