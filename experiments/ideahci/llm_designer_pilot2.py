"""IDEAHCI-1 Langkah 5 (repeat): pilot of the LLM balance designer, design v2.

Spec: docs/FASE_IDEAHCI_1_SPEC.md. Design v2 follows the first pilot
(results/ideahci/llm_designer_pilot.json) and the human decisions of
2026-12-05: at most MAX_CHANGES = 5 parameters change per proposal, each
proposal starts from the best one so far, the task notes that outcomes change
in steps, and proposals are compared by their worst matchup first
(src.agents_llm.balance_designer).

Same setup as the first pilot so the two can be read side by side: one run per
mode ("none", "sim", "sim_lore"), all from SMART_START with run seed 20261205,
K_MAX = 10, qwen3.5:9b through Ollama.

THIS IS A DIAGNOSTIC, NOT A PAPER RESULT: one seed per mode cannot support any
comparison between modes or designs (CLAUDE.md Aturan 3 needs >= 10 seeds). Its
purpose is to check that design v2 runs end to end and how it behaves, and to
time it for Fase 2. Fase 2 uses different seeds.

SESSIONS: progress is saved after every iteration under
results/ideahci/checkpoints/pilot2/ (not committed). Stop any time with Ctrl+C;
run the same command again later -- even after the laptop slept or moved -- and
it continues from the next iteration. Finished modes are not repeated.

Run (repository root, repo venv active, Ollama running, qwen3.5:9b pulled):
    caffeinate -i python experiments/ideahci/llm_designer_pilot2.py
Config (documentation of this run): configs/ideahci/llm_designer_pilot2.yaml
Artifact (written when all modes are complete): results/ideahci/llm_designer_pilot2.json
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

EXPERIMENT_ID = "ideahci_llm_designer_pilot2"
SPEC = "docs/FASE_IDEAHCI_1_SPEC.md (Langkah 5, repeated with design v2)"
CONFIG = "configs/ideahci/llm_designer_pilot2.yaml"
ARTIFACT = ROOT / "results" / "ideahci" / "llm_designer_pilot2.json"
CHECKPOINT_DIR = ROOT / "results" / "ideahci" / "checkpoints" / "pilot2"

MODEL = "qwen3.5:9b"            # human decision 2026-12-05
THINK = False
MODES = ("none", "sim", "sim_lore")
PILOT_RUN_SEED = 20261205       # same as the first pilot, for a side-by-side reading
EXIT_INTERRUPTED = 130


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


def run_summary(record: dict) -> dict:
    """The numbers needed to judge the pilot and plan Fase 2."""
    iterations = [r for r in record["iterations"] if "validation" in r]
    final = record["final_validation"]
    return {
        "n_iterations": record["n_iterations"],
        "stop_reason": record["stop_reason"],
        "n_sessions": len(record["sessions"]),
        "n_interruptions": len(record["interruptions"]),
        "n_usable_replies": sum(bool(r["usable"]) for r in iterations),
        "n_rejected_too_many_changes": sum(bool(r["validation"]["within_bounds"] and not r["usable"])
                                           for r in iterations),
        "n_lore_feasible": sum(bool(r["lore"] and r["lore"]["feasible"]) for r in iterations),
        "changes_per_usable_reply": describe([r["n_changes"] for r in iterations if r["usable"]]),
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


def print_summary(runs: dict) -> None:
    print(f"\n{'=' * 90}\nPilot 2 summary (DIAGNOSTIC, one seed per mode: no comparison between modes)\n{'=' * 90}")
    for mode, entry in runs.items():
        s = entry["summary"]
        lat, changes = s["llm_latency_s"], s["changes_per_usable_reply"]
        final = ("n/a" if s["final_validation_max_cell_deviation_pp"] is None else
                 f"max deviation {s['final_validation_max_cell_deviation_pp']:.1f}pp, "
                 f"balanced={s['final_validation_balanced']}")
        print(f"\n{mode}")
        print(f"  iterations          : {s['n_iterations']} (stop: {s['stop_reason']}; "
              f"sessions {s['n_sessions']}, interruptions {s['n_interruptions']})")
        print(f"  usable / lore-ok    : {s['n_usable_replies']} / {s['n_lore_feasible']} "
              f"(rejected for too many changes: {s['n_rejected_too_many_changes']})")
        if changes:
            print(f"  changes per reply   : mean {changes['mean']:.1f}, max {changes['max']}")
        print(f"  picked iteration    : {s['selected_iteration']} (lore feasible: {s['selected_lore_feasible']})")
        print(f"  final check (20000) : {final}")
        if lat:
            print(f"  LLM latency (s)     : mean {lat['mean']:.1f}, max {lat['max']:.1f}")
        print(f"  max prompt tokens   : {s['max_prompt_eval_count']} (window {designer.NUM_CTX})")


def main():
    host = DEFAULT_HOST
    version, entry = preflight(host)
    llm_call = designer.make_ollama_llm_call(MODEL, think=THINK, host=host)
    print(f"Ollama {version}, model {MODEL}. Design v{designer.DESIGN_VERSION}: max {designer.MAX_CHANGES} "
          f"changes per proposal from the best so far. Modes: {', '.join(MODES)}; K_MAX={designer.K_MAX}, "
          f"run seed {PILOT_RUN_SEED}.")
    print(f"Progress is saved after every iteration in {CHECKPOINT_DIR.relative_to(ROOT)}/. "
          "Ctrl+C stops safely; run the same command to continue.")

    records = {}
    try:
        for mode in MODES:
            print(f"\n{'=' * 70}\nmode: {mode}\n{'=' * 70}")
            start = time.perf_counter()
            record = designer.run_balance_designer(
                SMART_START, mode, llm_call, evaluate_theta, PILOT_RUN_SEED,
                checkpoint_path=CHECKPOINT_DIR / f"{mode}.json")
            if record["status"] != "complete":
                print(f"\nmode {mode} stopped: {record['stop_reason']}. Progress is saved; run the same "
                      "command again to continue (the failed call is logged as an interruption).")
                sys.exit(EXIT_INTERRUPTED)
            records[mode] = record
            print(f"  mode {mode} complete ({(time.perf_counter() - start) / 60:.1f} min in this session)")
    except KeyboardInterrupt:
        print("\n\nStopped by Ctrl+C. Every finished iteration is saved. The laptop can sleep or move now; "
              "run the same command again to continue.")
        sys.exit(EXIT_INTERRUPTED)

    try:
        unload(MODEL, host)
    except OllamaError as exc:
        print(f"(could not unload {MODEL}: {exc})")

    artifact = {
        "experiment": EXPERIMENT_ID,
        "spec": SPEC,
        "config": CONFIG,
        "status": "complete",
        "nature": "diagnostic (not a paper claim): one seed per mode",
        "design_version": designer.DESIGN_VERSION,
        "previous_pilot": "results/ideahci/llm_designer_pilot.json (design v1)",
        "provenance": dict(run_provenance(ROOT), ollama_version=version, ollama_host=host),
        "model": {"tag": MODEL, "digest": entry.get("digest"), **show_model(MODEL, host)},
        "settings": {
            "llm": llm_call.settings,
            "k_max": designer.K_MAX,
            "max_changes": designer.MAX_CHANGES,
            "n_feedback": designer.N_FEEDBACK,
            "n_validate": designer.N_VALIDATE,
            "validation_seed_offset": designer.VALIDATION_SEED_OFFSET,
            "run_seed": PILOT_RUN_SEED,
            "theta_start": "src.simulator.fitness.SMART_START",
            "selection_rule": designer.SELECTION_RULE,
        },
        "runs": {mode: {"summary": run_summary(record), "record": record} for mode, record in records.items()},
    }
    ARTIFACT.parent.mkdir(parents=True, exist_ok=True)
    ARTIFACT.write_text(json.dumps(artifact, indent=2))
    print_summary(artifact["runs"])
    print(f"\nArtifact: {ARTIFACT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
