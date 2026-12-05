"""IDEAHCI-2 Langkah 4: the LLM designer arms for 10 seeds (docs/FASE_IDEAHCI_2_SPEC.md).

Modes "none", "sim", "sim_lore" (design v2, src.agents_llm.balance_designer,
unchanged) for the 10 run seeds of src.infrastructure.ideahci_phase2, which the
baselines used as well (paired by seed). The only setting that differs from
Fase 1 is num_predict = 2048 (spec decision 3). Order is seed-major: the three
modes of seed i finish before seed i+1 starts (spec 2.1), so machine
conditions spread evenly over the modes.
No statistics across seeds here: that is Langkah 5 (analyze_phase2.py).

SESSIONS: progress is saved after EVERY iteration under
results/ideahci/checkpoints/phase2_llm/ (not committed). Stop any time with
Ctrl+C or let the laptop sleep; run the same command again later and it
continues from the next iteration. Only the LLM call in progress is lost; it
is asked again on resume. Stop for practical reasons only -- never because of
what a reply or a result looks like (that would be choosing data, CLAUDE.md
Aturan 1). A failed LLM call is logged as an interruption and retried.

Guards: a run resumed with another model digest, other settings or other code
(last commit touching src, data or this runner) stops instead of being mixed.

Run (repository root, repo venv, Ollama app running, qwen3.5:9b pulled):
    caffeinate -i venv/bin/python experiments/ideahci/exp_phase2_llm.py
Config (documentation of this run): configs/ideahci/exp_phase2_llm.yaml
Artifact (written when all 30 runs are complete): results/ideahci/phase2_llm.json
"""
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

from src.agents_llm import balance_designer as designer  # noqa: E402
from src.agents_llm.ollama_client import (  # noqa: E402
    DEFAULT_HOST, OllamaError, find_model, list_models, server_version, show_model, unload,
)
from src.infrastructure import ideahci_phase2 as phase2  # noqa: E402
from src.infrastructure.provenance import run_provenance  # noqa: E402
from src.simulator.fitness import SMART_START  # noqa: E402
from src.simulator.theta_evaluator import evaluate_theta  # noqa: E402

EXPERIMENT_ID = "ideahci_phase2_llm"
SPEC = "docs/FASE_IDEAHCI_2_SPEC.md (Langkah 4)"
CONFIG = "configs/ideahci/exp_phase2_llm.yaml"
ARTIFACT = ROOT / "results" / "ideahci" / "phase2_llm.json"
CHECKPOINT_DIR = ROOT / "results" / "ideahci" / "checkpoints" / "phase2_llm"
CODE_PATHS = ("src", "data", "experiments/ideahci/exp_phase2_llm.py")

MODEL = "qwen3.5:9b"            # human decision 2026-12-05 (Fase 0)
THINK = False
EXIT_INTERRUPTED = 130


class RunStopped(Exception):
    """A run could not finish in this session (failed LLM call); progress is saved."""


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


def _meta_guard(meta_path: Path, guard: dict, run_complete: bool) -> dict:
    """Side file per run: what must not change while a run is resumed across sessions.

    Every session that works on the run appends its provenance; a run that is
    already complete is only checked.
    """
    if meta_path.exists():
        meta = json.loads(meta_path.read_text())
        if meta["guard"] != guard:
            raise SystemExit(
                f"{meta_path.name}: this run was started with another model digest or other code.\n"
                f"  then: {meta['guard']}\n  now:  {guard}\n"
                "It is not mixed in. Find out why before deleting or moving it (CLAUDE.md Aturan 5.6).")
    else:
        meta = {"guard": guard, "sessions": []}
    if not run_complete:
        meta["sessions"].append(run_provenance(ROOT))
        phase2.write_atomic(meta_path, meta)
    return meta


def run_summary(record: dict) -> dict:
    """Raw per-run values for the artifact (no statistics across runs)."""
    iterations = [r for r in record["iterations"] if "validation" in r]
    final = record["final_validation"]
    return {
        "n_iterations": record["n_iterations"],
        "stop_reason": record["stop_reason"],
        "n_sessions": len(record["sessions"]),
        "n_interruptions": len(record["interruptions"]),
        "n_usable_replies": sum(bool(r["usable"]) for r in iterations),
        "n_truncated_replies": sum(r["llm"].get("done_reason") == "length" for r in iterations),
        "n_rejected_too_many_changes": sum(bool(r["validation"]["within_bounds"] and not r["usable"])
                                           for r in iterations),
        "n_lore_feasible": sum(bool(r["lore"] and r["lore"]["feasible"]) for r in iterations),
        "selected_iteration": record["selected_iteration"],
        "selected_lore_feasible": None if record["selected_lore"] is None else record["selected_lore"]["feasible"],
        "max_cell_deviation_pp": None if final is None else final["max_cell_deviation_pp"],
        "balanced": None if final is None else final["balanced"],
        "parity_score": None if final is None else final["parity_score"],
        "llm_latency_s": [r["llm"]["wall_latency_s"] for r in iterations
                          if r["llm"].get("wall_latency_s") is not None],
        "max_prompt_eval_count": max((r["llm"]["prompt_eval_count"] for r in iterations
                                      if r["llm"].get("prompt_eval_count") is not None), default=None),
    }


def run_all(seeds: list, llm_call, evaluate, checkpoint_dir: Path, artifact_path: Path, guard: dict,
            num_predict: int, model_info: dict, ollama_version, host: str, log=print) -> dict:
    """Every (seed, mode) in seed-major order, then the artifact. Returns the artifact."""
    records = {mode: {} for mode in phase2.LLM_MODES}
    for index, run_seed in enumerate(seeds):
        log(f"\n{'=' * 70}\nseed {index + 1}/{len(seeds)}: run seed {run_seed}\n{'=' * 70}")
        for mode in phase2.LLM_MODES:
            log(f"\nmode {mode} (seed {run_seed})")
            stem = f"{mode}_seed{run_seed}"
            checkpoint = checkpoint_dir / f"{stem}.json"
            complete = checkpoint.exists() and json.loads(checkpoint.read_text())["status"] == "complete"
            _meta_guard(checkpoint_dir / f"{stem}.meta.json", guard, complete)
            started = time.perf_counter()
            record = designer.run_balance_designer(
                SMART_START, mode, llm_call, evaluate, run_seed, num_predict=num_predict,
                checkpoint_path=checkpoint, log=log)
            if record["status"] != "complete":
                raise RunStopped(f"mode {mode}, seed {run_seed}: {record['stop_reason']}")
            records[mode][str(run_seed)] = record
            final = record["final_validation"]
            outcome = ("no usable proposal" if final is None else
                       f"max dev {final['max_cell_deviation_pp']:.2f}pp, balanced={final['balanced']}")
            log(f"  -> {outcome} ({(time.perf_counter() - started) / 60:.1f} min in this session)")

    metas = {mode: {str(s): json.loads((checkpoint_dir / f"{mode}_seed{s}.meta.json").read_text())
                    for s in seeds} for mode in phase2.LLM_MODES}
    dirty = sum(bool(p["git_dirty"]) for m in metas.values() for meta in m.values() for p in meta["sessions"])
    if dirty:
        log(f"\nWARNING: {dirty} session(s) ran with uncommitted changes to tracked files "
            "(git_dirty). Recorded in the artifact; check before committing it.")
    artifact = {
        "experiment": EXPERIMENT_ID,
        "spec": SPEC,
        "config": CONFIG,
        "status": "complete",
        "provenance": dict(run_provenance(ROOT), ollama_version=ollama_version, ollama_host=host),
        "guard": guard,
        "n_sessions_with_uncommitted_changes": dirty,
        "model": model_info,
        "settings": {
            "llm": llm_call.settings,
            "design_version": designer.DESIGN_VERSION,
            "k_max": designer.K_MAX,
            "max_changes": designer.MAX_CHANGES,
            "n_feedback": designer.N_FEEDBACK,
            "n_validate": designer.N_VALIDATE,
            "validation_seed_offset": designer.VALIDATION_SEED_OFFSET,
            "theta_start": "src.simulator.fitness.SMART_START",
            "theta_start_sha256": phase2.sha256_json(SMART_START),
            "selection_rule": designer.SELECTION_RULE,
        },
        "seeds": seeds,
        "per_seed": {mode: {s: run_summary(r) for s, r in by_seed.items()} for mode, by_seed in records.items()},
        "session_provenance": metas,
        "runs": records,
        "note": "Raw per-seed values only; statistics across seeds are produced by "
                "experiments/ideahci/analyze_phase2.py (spec 4).",
    }
    artifact_path.parent.mkdir(parents=True, exist_ok=True)
    artifact_path.write_text(json.dumps(artifact, separators=(",", ":")))
    return artifact


def main():
    host = DEFAULT_HOST
    version, entry = preflight(host)
    llm_call = designer.make_ollama_llm_call(MODEL, think=THINK, num_predict=phase2.LLM_NUM_PREDICT, host=host)
    guard = {"model": MODEL, "model_digest": entry.get("digest"), "llm_settings": llm_call.settings,
             "code_versions": phase2.code_versions(ROOT, CODE_PATHS)}
    seeds = phase2.run_seeds()
    print(f"Ollama {version}, model {MODEL} ({str(entry.get('digest'))[:12]}). Modes {', '.join(phase2.LLM_MODES)} "
          f"x {len(seeds)} seeds, seed-major; num_predict {phase2.LLM_NUM_PREDICT}. About 36-40 min per seed.")
    print(f"Progress is saved after every iteration in {CHECKPOINT_DIR.relative_to(ROOT)}/. "
          "Ctrl+C stops safely; run the same command to continue.")
    try:
        run_all(seeds, llm_call, evaluate_theta, CHECKPOINT_DIR, ARTIFACT, guard, phase2.LLM_NUM_PREDICT,
                {"tag": MODEL, "digest": entry.get("digest"), **show_model(MODEL, host)}, version, host)
    except KeyboardInterrupt:
        print("\n\nStopped by Ctrl+C. Every finished iteration is saved. The laptop can sleep or move now; "
              "run the same command again to continue.")
        sys.exit(EXIT_INTERRUPTED)
    except RunStopped as exc:
        print(f"\nStopped: {exc}. Progress is saved; run the same command again to continue "
              "(the failed call is logged as an interruption and retried).")
        sys.exit(EXIT_INTERRUPTED)
    try:
        unload(MODEL, host)
    except OllamaError as exc:
        print(f"(could not unload {MODEL}: {exc})")
    print(f"\nAll 30 runs complete. Artifact: {ARTIFACT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
