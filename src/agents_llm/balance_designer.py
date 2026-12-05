"""LLM balance designer loop (Fase IDEAHCI-1, Langkah 3).

docs/FASE_IDEAHCI_1_SPEC.md. One run:

  1. Measure the starting parameters with the simulator (N_FEEDBACK games per
     cell) and build the opening prompt (identical for every mode).
  2. Each iteration: ask the LLM for all 25 parameters, validate the reply
     strictly (src.agents_llm.theta_schema; nothing is repaired or clamped),
     and, when it is complete and inside BOUNDS, check the 18 lore
     constraints and measure it with the simulator using the SAME evaluation
     seed for every iteration of the run (common random numbers). A reply
     that cannot be used is not simulated, still counts as an iteration, and
     its errors become feedback.
  3. Stop early when a proposal is inside BOUNDS, satisfies every lore
     constraint and is balanced (every off-diagonal matchup within
     50% +/- PARITY_BAND_PP). The stop rule is the same for every mode.
  4. Pick the best proposal with Deb's rule (as NSGA-II lore-constrained in
     Fase E9): lore-feasible beats infeasible; among feasible, lowest
     parity_score; among infeasible, lowest total violation; ties -> earliest
     iteration. Unusable replies are never picked.
  5. Validate the picked proposal at N_VALIDATE = N_MATCH games per cell with
     an independent seed. Claims always come from this validation, never from
     the in-loop numbers (CLAIMS_LEDGER.md, Fase 6 standard).

Modes: "none" (one proposal, no feedback), "sim", "sim_lore"
(src.agents_llm.prompts). The LLM and the evaluator are injected, so unit
tests run without Ollama or long simulations.
"""
from __future__ import annotations

import hashlib

from src.agents_llm.ollama_client import (
    DEFAULT_HOST, OllamaError, build_generate_payload, generate,
)
from src.agents_llm.prompts import (
    MODES, SYSTEM_PROMPT, balance_view_from_evaluation, build_initial_prompt,
    build_revision_prompt,
)
from src.agents_llm.theta_schema import theta_json_schema, validate_theta_response
from src.constraints.lore import feasibility_report
from src.simulator.fitness import BOUNDS

K_MAX = 10                     # human decision 2026-12-05
N_FEEDBACK = 2000              # games per cell for in-loop feedback (spec section 0)
N_VALIDATE = 20000             # N_MATCH; final validation of the picked proposal
VALIDATION_SEED_OFFSET = 10**7  # validation seed = run_seed + this, independent of in-loop games
LLM_SEED_OFFSET = 0            # LLM sampling seed for iteration i = run_seed + LLM_SEED_OFFSET + i

# Ollama settings for the designer. NUM_CTX raised from the smoke test's 8192
# by human decision (2026-12-05): a 10-iteration history was estimated at up
# to ~8.1k prompt tokens, plus NUM_PREDICT output tokens.
TEMPERATURE = 0.7
NUM_CTX = 12288
NUM_PREDICT = 1024
CALL_TIMEOUT_S = 900
KEEP_ALIVE = "10m"

SELECTION_RULE = ("Deb: lore-feasible beats infeasible; among feasible lowest parity_score; "
                  "among infeasible lowest total_violation; ties -> earliest iteration; "
                  "unusable replies never picked")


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


def is_accepted(record: dict) -> bool:
    """Stop rule: inside BOUNDS, every lore constraint satisfied, and balanced."""
    return (record["validation"]["within_bounds"]
            and record["lore"]["feasible"]
            and record["evaluation"]["balanced"])


def select_best(history: list):
    """The record Deb's rule picks from a run's iterations, or None if no reply was usable."""
    usable = [r for r in history if r["validation"]["within_bounds"]]
    if not usable:
        return None

    def key(record):
        if record["lore"]["feasible"]:
            return (0, record["evaluation"]["parity_score"], record["iteration"])
        return (1, record["lore"]["total_violation"], record["iteration"])

    return min(usable, key=key)


def context_limit_reached(prompt_eval_count, num_ctx: int = NUM_CTX, num_predict: int = NUM_PREDICT) -> bool:
    """True when prompt + maximum output may not fit the context window (prompt may have been cut)."""
    return prompt_eval_count is not None and prompt_eval_count + num_predict > num_ctx


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def run_balance_designer(theta_start: dict, mode: str, llm_call, evaluate, run_seed: int,
                         k_max: int = K_MAX, n_feedback: int = N_FEEDBACK, n_validate: int = N_VALIDATE,
                         bounds: dict = BOUNDS, num_ctx: int = NUM_CTX, num_predict: int = NUM_PREDICT,
                         log=print) -> dict:
    """Run one designer run and return its complete, JSON-serializable record.

    llm_call(system, prompt, seed) -> dict with at least "response" (may raise OllamaError).
    evaluate(theta, n_per_cell, base_seed) -> src.simulator.theta_evaluator.evaluate_theta result.
    """
    if mode not in MODES:
        raise ValueError(f"mode must be one of {MODES}, got {mode!r}")
    n_iterations_allowed = 1 if mode == "none" else k_max
    eval_seed = run_seed  # same for every iteration of this run (common random numbers)

    start_evaluation = evaluate(theta_start, n_feedback, eval_seed)
    start_balance = balance_view_from_evaluation(start_evaluation)
    initial_prompt = build_initial_prompt(theta_start, bounds, start_balance)

    history = []
    stop_reason = "k_max_reached" if mode != "none" else "single_proposal"
    for iteration in range(1, n_iterations_allowed + 1):
        prompt = initial_prompt if iteration == 1 else build_revision_prompt(
            theta_start, bounds, start_balance, history, mode, iteration, k_max)
        llm_seed = run_seed + LLM_SEED_OFFSET + iteration
        record = {"iteration": iteration, "llm_seed": llm_seed, "prompt_sha256": _sha256(prompt),
                  "prompt_chars": len(prompt)}
        try:
            out = llm_call(SYSTEM_PROMPT, prompt, llm_seed)
        except OllamaError as exc:
            record["llm_error"] = str(exc)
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
            "lore": None,
            "evaluation": None,
            "context_limit_reached": context_limit_reached(out.get("prompt_eval_count"), num_ctx, num_predict),
        })
        if check["within_bounds"]:
            record["lore"] = feasibility_report(check["theta"])
            record["evaluation"] = evaluate(check["theta"], n_feedback, eval_seed)
        history.append(record)

        status = "unusable" if not check["within_bounds"] else (
            f"parity={record['evaluation']['parity_score']:.4f}, "
            f"max_dev={record['evaluation']['max_cell_deviation_pp']:.1f}pp, "
            f"balanced={record['evaluation']['balanced']}, lore={record['lore']['n_satisfied']}/18")
        log(f"  iteration {iteration}: {status}")

        if record["context_limit_reached"]:
            stop_reason = "context_limit_reached"
            break
        if check["within_bounds"] and is_accepted(record):
            stop_reason = "accepted"
            break

    selected = select_best([r for r in history if "validation" in r])
    final_validation = None
    if selected is not None:
        final_validation = evaluate(selected["theta"], n_validate, run_seed + VALIDATION_SEED_OFFSET)

    return {
        "mode": mode,
        "run_seed": run_seed,
        "eval_seed": eval_seed,
        "validation_seed": run_seed + VALIDATION_SEED_OFFSET,
        "k_max": k_max,
        "n_iterations_allowed": n_iterations_allowed,
        "n_feedback": n_feedback,
        "n_validate": n_validate,
        "num_ctx": num_ctx,
        "num_predict": num_predict,
        "selection_rule": SELECTION_RULE,
        "theta_start": theta_start,
        "start_evaluation": start_evaluation,
        "initial_prompt": initial_prompt,
        "iterations": history,
        "n_iterations": len(history),
        "stop_reason": stop_reason,
        "selected_iteration": None if selected is None else selected["iteration"],
        "selected_theta": None if selected is None else selected["theta"],
        "selected_lore": None if selected is None else selected["lore"],
        "final_validation": final_validation,
    }
