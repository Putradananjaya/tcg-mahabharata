"""IDEAHCI-1 Langkah 5: FIRST pilot of the LLM balance designer (design v1, superseded).

Kept for the record of results/ideahci/llm_designer_pilot.json, whose findings led
to design v2 (docs/FASE_IDEAHCI_1_SPEC.md). Running it now stops with a message:
reproduce it at commit 6b564a1; the current pilot is llm_designer_pilot2.py.

Spec: docs/FASE_IDEAHCI_1_SPEC.md, Langkah 5. One run per mode ("none",
"sim", "sim_lore"), all starting from SMART_START with the same run seed,
K_MAX = 10, model qwen3.5:9b through Ollama.

THIS IS A DIAGNOSTIC, NOT A PAPER RESULT: one seed per mode cannot support
any comparison between modes (CLAUDE.md Aturan 3 needs >= 10 seeds). Its
purpose is to show that the loop runs end to end with the real model and the
real simulator, and to measure time per iteration for planning Fase 2. It is
recorded under "Diagnostics" in CLAIMS_LEDGER.md, never in the claims table.

Every iteration's raw reply, validation, lore report and in-loop evaluation is
stored, plus the final N_MATCH validation of each run's picked proposal
(src.agents_llm.balance_designer). The artifact is rewritten after each mode,
so an interrupted pilot keeps the finished modes (status "incomplete").

Run (repository root, repo venv active, Ollama running, qwen3.5:9b pulled):
    caffeinate -i python experiments/ideahci/llm_designer_pilot.py
Config (documentation of this run): configs/ideahci/llm_designer_pilot.yaml
Artifact: results/ideahci/llm_designer_pilot.json
"""
import json
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

from src.agents_llm import balance_designer as designer  # noqa: E402
from src.agents_llm.ollama_client import (  # noqa: E402
    DEFAULT_HOST, OllamaError, find_model, list_models, server_version, show_model, unload,
)
from src.infrastructure.provenance import run_provenance  # noqa: E402
from src.simulator.fitness import SMART_START  # noqa: E402
from src.simulator.theta_evaluator import evaluate_theta  # noqa: E402

EXPERIMENT_ID = "ideahci_llm_designer_pilot"
SPEC = "docs/FASE_IDEAHCI_1_SPEC.md (Langkah 5)"
CONFIG = "configs/ideahci/llm_designer_pilot.yaml"
ARTIFACT = ROOT / "results" / "ideahci" / "llm_designer_pilot.json"

MODEL = "qwen3.5:9b"            # human decision 2026-12-05
THINK = False                   # qwen3.5 thinking mode off, as in the smoke test
MODES = ("none", "sim", "sim_lore")
PILOT_RUN_SEED = 20261205       # one seed shared by all three modes; fixed before running


def preflight(host: str) -> tuple:
    """Server reachable and the model pulled; stop with a clear message otherwise."""
    try:
        version = server_version(host)
        models = list_models(host)
    except OllamaError as exc:
        raise SystemExit(f"Ollama is not reachable at {host}. Start the Ollama app first.\n{exc}")
    entry = find_model(models, MODEL)
    if entry is None:
        raise SystemExit(f"Model {MODEL} is not pulled yet. Run:\n  ollama pull {MODEL}")
    return version, entry


def describe(values: list):
    """mean / median / max of a list, or None when empty."""
    if not values:
        return None
    return {"n": len(values), "mean": statistics.mean(values), "median": statistics.median(values),
            "max": max(values)}


def run_summary(record: dict, wall_time_s: float) -> dict:
    """The numbers needed to judge the pilot and plan Fase 2."""
    iterations = [r for r in record["iterations"] if "validation" in r]
    final = record["final_validation"]
    return {
        "wall_time_s": wall_time_s,
        "n_iterations": record["n_iterations"],
        "stop_reason": record["stop_reason"],
        "n_usable_replies": sum(r["validation"]["within_bounds"] for r in iterations),
        "n_lore_feasible": sum(bool(r["lore"] and r["lore"]["feasible"]) for r in iterations),
        "selected_iteration": record["selected_iteration"],
        "selected_lore_feasible": None if record["selected_lore"] is None else record["selected_lore"]["feasible"],
        "final_validation_max_cell_deviation_pp": None if final is None else final["max_cell_deviation_pp"],
        "final_validation_balanced": None if final is None else final["balanced"],
        "final_validation_parity_score": None if final is None else final["parity_score"],
        "llm_latency_s": describe([r["llm"]["wall_latency_s"] for r in iterations
                                   if r["llm"].get("wall_latency_s") is not None]),
        "max_prompt_eval_count": max((r["llm"]["prompt_eval_count"] for r in iterations
                                      if r["llm"].get("prompt_eval_count") is not None), default=None),
    }


def write_artifact(artifact: dict) -> None:
    ARTIFACT.parent.mkdir(parents=True, exist_ok=True)
    ARTIFACT.write_text(json.dumps(artifact, indent=2))


def print_summary(runs: dict) -> None:
    print(f"\n{'=' * 90}\nPilot summary (DIAGNOSTIC, one seed per mode: no comparison between modes)\n{'=' * 90}")
    for mode, entry in runs.items():
        s = entry["summary"]
        lat = s["llm_latency_s"]
        final = ("n/a" if s["final_validation_max_cell_deviation_pp"] is None else
                 f"max deviation {s['final_validation_max_cell_deviation_pp']:.1f}pp, "
                 f"balanced={s['final_validation_balanced']}")
        print(f"\n{mode}")
        print(f"  iterations          : {s['n_iterations']} (stop: {s['stop_reason']})")
        print(f"  usable / lore-ok    : {s['n_usable_replies']} / {s['n_lore_feasible']}")
        print(f"  picked iteration    : {s['selected_iteration']} (lore feasible: {s['selected_lore_feasible']})")
        print(f"  final check (20000) : {final}")
        if lat:
            print(f"  LLM latency (s)     : mean {lat['mean']:.1f}, max {lat['max']:.1f}")
        print(f"  max prompt tokens   : {s['max_prompt_eval_count']} (window {designer.NUM_CTX})")
        print(f"  wall time           : {s['wall_time_s'] / 60:.1f} min")


def main():
    raise SystemExit(
        "This runner produced the FIRST pilot (design v1, results/ideahci/llm_designer_pilot.json). "
        "The designer is now design v2, so running it here would not reproduce that pilot. "
        "To reproduce pilot 1, check out commit 6b564a1. For the current pilot run "
        "experiments/ideahci/llm_designer_pilot2.py."
    )


def _main_design_v1():
    host = DEFAULT_HOST
    version, entry = preflight(host)
    llm_call = designer.make_ollama_llm_call(MODEL, think=THINK, host=host)
    print(f"Ollama {version}, model {MODEL}. Modes: {', '.join(MODES)}; K_MAX={designer.K_MAX}, "
          f"N_FEEDBACK={designer.N_FEEDBACK}, N_VALIDATE={designer.N_VALIDATE}, run seed {PILOT_RUN_SEED}.")
    print("Expected duration on a 16 GB Mac: about 20-30 minutes.")

    artifact = {
        "experiment": EXPERIMENT_ID,
        "spec": SPEC,
        "config": CONFIG,
        "status": "incomplete",
        "nature": "diagnostic (not a paper claim): one seed per mode",
        "provenance": dict(run_provenance(ROOT), ollama_version=version, ollama_host=host),
        "model": {"tag": MODEL, "digest": entry.get("digest"), **show_model(MODEL, host)},
        "settings": {
            "llm": llm_call.settings,
            "k_max": designer.K_MAX,
            "n_feedback": designer.N_FEEDBACK,
            "n_validate": designer.N_VALIDATE,
            "validation_seed_offset": designer.VALIDATION_SEED_OFFSET,
            "run_seed": PILOT_RUN_SEED,
            "theta_start": "src.simulator.fitness.SMART_START",
            "selection_rule": designer.SELECTION_RULE,
        },
        "runs": {},
    }

    for mode in MODES:
        print(f"\n{'=' * 70}\nmode: {mode}\n{'=' * 70}")
        start = time.perf_counter()
        record = designer.run_balance_designer(SMART_START, mode, llm_call, evaluate_theta, PILOT_RUN_SEED)
        wall_time_s = time.perf_counter() - start
        artifact["runs"][mode] = {"summary": run_summary(record, wall_time_s), "record": record}
        write_artifact(artifact)
        print(f"  done in {wall_time_s / 60:.1f} min, stop: {record['stop_reason']}")

    try:
        unload(MODEL, host)
    except OllamaError as exc:
        print(f"(could not unload {MODEL}: {exc})")

    artifact["status"] = "complete"
    write_artifact(artifact)
    print_summary(artifact["runs"])
    print(f"\nArtifact: {ARTIFACT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
