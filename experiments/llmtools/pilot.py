"""LLMTOOLS-3 pilot, stages A and B (docs/FASE_LLMTOOLS_3_SPEC.md 5).

Stage A: arm 3 (calculator, thinking off) x 2 pilot seeds x 2 transports (json,
native). Order: seed 1 json then native, seed 2 native then json, so machine
conditions spread over both. When all 4 runs are complete, the artifact holds the
format-failure rate per transport (spec 4, Wilson 95%) and the chosen transport
(lower rate; exactly equal -> json).
Stage B: arms 2 and 4 with the transport chosen in stage A (read from its
artifact), one pilot seed per command. Run --seed 70000000 first, then stop and
report the time to the human before --seed 70200000 (spec 5.2).
Pilot data never enter the analysis. Settings for the main experiment are fixed
afterwards (spec 5.3), not here.

Guards: Ollama must be version EXPECTED_OLLAMA_VERSION and the model the build
with ID EXPECTED_MODEL_ID (Fase 0 3.2); a run resumed with another model digest,
Ollama version, settings or code stops instead of being mixed.
SESSIONS: progress is saved after every iteration under CHECKPOINT_DIR (not
committed); Ctrl+C stops, the same command continues. Stop for practical reasons
only, never because of what a reply or a result looks like (CLAUDE.md Aturan 1).

Run on the PC (repository root, Ollama running):
    .\\venv\\Scripts\\python.exe experiments\\llmtools\\pilot.py --stage A
    .\\venv\\Scripts\\python.exe experiments\\llmtools\\pilot.py --stage B --seed 70000000
Config (documentation): configs/llmtools/pilot.yaml
Artifacts: results/llmtools/pilot_stage_a.json, results/llmtools/pilot_stage_b.json
"""
import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

from src.agents_llm.ollama_client import (  # noqa: E402
    DEFAULT_HOST, OllamaError, find_model, list_models, server_version, show_model, unload,
)
from src.agents_llm.tool_designer import ARMS, load_tool, run_tool_designer  # noqa: E402
from src.agents_llm.tool_transports import TRANSPORTS, UNREADABLE, ConversationFactory, LlmSettings  # noqa: E402
from src.infrastructure import ideahci_phase2 as phase2  # noqa: E402
from src.infrastructure.llmtools_seeds import PILOT_SEEDS  # noqa: E402
from src.infrastructure.provenance import run_provenance  # noqa: E402
from src.metrics.winrate import wilson_ci  # noqa: E402
from src.simulator.fitness import SMART_START  # noqa: E402
from src.simulator.theta_evaluator import evaluate_theta  # noqa: E402

EXPERIMENT_ID = "llmtools_pilot"
SPEC = "docs/FASE_LLMTOOLS_3_SPEC.md#5"
CONFIG = "configs/llmtools/pilot.yaml"
RESULTS = ROOT / "results" / "llmtools"
ARTIFACTS = {"A": RESULTS / "pilot_stage_a.json", "B": RESULTS / "pilot_stage_b.json"}
CHECKPOINT_DIR = RESULTS / "checkpoints" / "pilot"
SURROGATE_MODEL = RESULTS / "surrogate_model.pkl"
SURROGATE_GATE = RESULTS / "surrogate_gate.json"
CODE_PATHS = ("src/agents_llm", "src/tools", "src/surrogate", "src/simulator", "src/domain", "src/constraints",
              "data", "experiments/llmtools/pilot.py")

MODEL = "qwen3.5:9b"                  # Fase 0 1.1
EXPECTED_OLLAMA_VERSION = "0.40.21"   # Fase 0 3.2; Ollama is not updated during the pilot
EXPECTED_MODEL_ID = "56671c2ab938"    # GGUF Q4_K_M build on the PC (`ollama list` ID = digest prefix)
NUM_CTX = 32768                       # spec 5: loose on purpose
NUM_CTX_IF_MEMORY_SHORT = 24576       # spec 5: only if 32768 does not fit; recorded
NUM_PREDICT = 16384
CALL_TIMEOUT_S = 7200
STAGE_A_ARM = 3
STAGE_B_ARMS = (2, 4)
TIE_TRANSPORT = "json"                # spec 4: the old paper's path
WILSON_ALPHA = 0.05
EXIT_INTERRUPTED = 130


class RunStopped(Exception):
    """A run could not finish in this session (failed LLM call); progress is saved."""


def stage_a_plan(seeds=PILOT_SEEDS) -> list:
    """(arm, transport, seed) in run order: transport order alternates between seeds."""
    plan = []
    for index, seed in enumerate(seeds):
        order = TRANSPORTS if index % 2 == 0 else tuple(reversed(TRANSPORTS))
        plan += [(STAGE_A_ARM, transport, seed) for transport in order]
    return plan


def stage_b_plan(seed: int, transport: str) -> list:
    return [(arm, transport, seed) for arm in STAGE_B_ARMS]


def run_stem(stage: str, arm: int, transport: str, seed: int) -> str:
    return f"stage{stage}_{ARMS[arm].label}_{transport}_seed{seed}"


def check_server(version, entry) -> None:
    """Stop unless Ollama and the model build are the ones of Fase 0 3.2."""
    if version != EXPECTED_OLLAMA_VERSION:
        raise SystemExit(f"Ollama {version} is running; this study uses {EXPECTED_OLLAMA_VERSION} only "
                         "(Fase 0 3.2). Do not update Ollama during the pilot.")
    if entry is None:
        raise SystemExit(f"Model {MODEL} is not pulled. Run:\n  ollama pull {MODEL}")
    if not str(entry.get("digest", "")).startswith(EXPECTED_MODEL_ID):
        raise SystemExit(f"{MODEL} has digest {entry.get('digest')}; this study uses the build with ID "
                         f"{EXPECTED_MODEL_ID} (Fase 0 3.2).")


def preflight(host: str) -> tuple:
    try:
        version, models = server_version(host), list_models(host)
    except OllamaError as exc:
        raise SystemExit(f"Ollama is not reachable at {host}. Start Ollama first.\n{exc}")
    entry = find_model(models, MODEL)
    check_server(version, entry)
    return version, entry


def meta_guard(meta_path: Path, guard: dict, run_complete: bool) -> dict:
    """Side file per run: model digest, Ollama version, settings and code must not change between sessions."""
    if meta_path.exists():
        meta = json.loads(meta_path.read_text())
        if meta["guard"] != guard:
            raise SystemExit(
                f"{meta_path.name}: this run was started with another model, Ollama version, settings or code.\n"
                f"  then: {meta['guard']}\n  now:  {guard}\n"
                "It is not mixed in. Find out why before moving it (CLAUDE.md Aturan 5.6).")
    else:
        meta = {"guard": guard, "sessions": []}
    if not run_complete:
        meta["sessions"].append(run_provenance(ROOT))
        phase2.write_atomic(meta_path, meta)
    return meta


def run_summary(record: dict) -> dict:
    """Raw per-run values (spec 4, 5.1): format failures per turn, tool calls, timing, token counts."""
    iterations = [r for r in record["iterations"] if "validation" in r]
    turns = [t for r in iterations for t in r["turns"]]
    final = record.get("final_validation")

    def counts(key):
        values = [t["reply"].get(key) for t in turns if t["reply"].get(key) is not None]
        return max(values, default=None)

    latencies = [t["reply"]["wall_latency_s"] for t in turns if t["reply"].get("wall_latency_s") is not None]
    return {
        "arm": record["arm"]["number"], "transport": record["transport"], "run_seed": record["run_seed"],
        "status": record["status"], "stop_reason": record["stop_reason"], "n_iterations": len(iterations),
        "n_sessions": len(record["sessions"]), "n_interruptions": len(record["interruptions"]),
        "n_turns": len(turns),
        "n_format_failures": sum(bool(t["format_failure"]) for t in turns),
        "n_unreadable": sum(t["kind"] == UNREADABLE for t in turns),
        "n_truncated_turns": sum(t["reply"].get("done_reason") == "length" for t in turns),
        "n_tool_calls_per_iteration": [r["n_tool_calls"] for r in iterations],
        "n_invalid_tool_calls": sum(not c["valid"] for r in iterations for c in r["tool_calls"]),
        "n_tool_calls_not_run": sum(len(r["tool_calls_not_run"]) for r in iterations),
        "n_usable": sum(bool(r["usable"]) for r in iterations),
        "n_too_many_changes": sum(bool(r["validation"]["within_bounds"] and not r["usable"]) for r in iterations),
        "turn_wall_latency_s": latencies,
        "llm_time_s": sum(latencies),
        "max_prompt_eval_count": counts("prompt_eval_count"),
        "max_eval_count": counts("eval_count"),
        "max_thinking_chars": max((t["reply"]["thinking_chars"] for t in turns), default=None),
        "selected_iteration": record.get("selected_iteration"),
        "max_cell_deviation_pp": None if final is None else final["max_cell_deviation_pp"],
        "balanced": None if final is None else final["balanced"],
    }


def compare_transports(summaries: list) -> dict:
    """Format-failure rate per transport over all turns, Wilson 95%, and the transport chosen (spec 4)."""
    per = {}
    for transport in TRANSPORTS:
        runs = [s for s in summaries if s["transport"] == transport]
        n = sum(s["n_turns"] for s in runs)
        failures = sum(s["n_format_failures"] for s in runs)
        interval = wilson_ci(failures, n, WILSON_ALPHA)
        per[transport] = {"n_runs": len(runs), "n_turns": n, "n_format_failures": failures,
                          "rate": interval.p_hat, "wilson95": [interval.lower, interval.upper]}
    left, right = per[TRANSPORTS[0]], per[TRANSPORTS[1]]
    # Compare failures/turns exactly (cross-multiplied integers), so a tie is a tie.
    a = left["n_format_failures"] * right["n_turns"]
    b = right["n_format_failures"] * left["n_turns"]
    chosen = TIE_TRANSPORT if a == b else (TRANSPORTS[0] if a < b else TRANSPORTS[1])
    return {"per_transport": per, "chosen_transport": chosen, "tie": a == b,
            "rule": "lower format-failure rate over all turns; exactly equal -> json (spec 4)"}


def model_info(host: str, entry: dict) -> dict:
    return {"tag": MODEL, "digest": entry.get("digest"), **show_model(MODEL, host)}


def run_plan(stage: str, plan: list, settings_for, host: str, guard_base: dict, log=print) -> dict:
    """Every (arm, transport, seed) of the plan in order. Returns {stem: record} of the complete runs."""
    records = {}
    for arm_number, transport, seed in plan:
        arm = ARMS[arm_number]
        stem = run_stem(stage, arm_number, transport, seed)
        log(f"\n{'=' * 70}\n{stem}\n{'=' * 70}")
        factory = ConversationFactory(transport, settings_for(arm))
        tool = load_tool(arm.tool, SURROGATE_MODEL, SURROGATE_GATE)
        checkpoint = CHECKPOINT_DIR / f"{stem}.json"
        complete = checkpoint.exists() and json.loads(checkpoint.read_text())["status"] == "complete"
        meta_guard(CHECKPOINT_DIR / f"{stem}.meta.json", dict(guard_base, llm=factory.description), complete)
        started = time.perf_counter()
        record = run_tool_designer(SMART_START, arm, factory, tool, evaluate_theta, seed,
                                   checkpoint_path=checkpoint, log=log)
        if record["status"] != "complete":
            raise RunStopped(f"{stem}: {record['stop_reason']}")
        records[stem] = record
        summary = run_summary(record)
        log(f"  -> {summary['n_iterations']} iterations, {summary['n_turns']} turns, "
            f"{summary['n_format_failures']} format failure(s), LLM time {summary['llm_time_s'] / 3600:.2f} h; "
            f"{(time.perf_counter() - started) / 3600:.2f} h in this session")
    return records


def build_artifact(stage: str, plan: list, records: dict, guard_base: dict, model: dict, version, host: str,
                   settings: dict, comparison=None) -> dict:
    metas = {stem: json.loads((CHECKPOINT_DIR / f"{stem}.meta.json").read_text()) for stem in records}
    dirty = sum(bool(p["git_dirty"]) for meta in metas.values() for p in meta["sessions"])
    planned = [run_stem(stage, *item) for item in plan]
    return {
        "experiment": EXPERIMENT_ID, "spec": SPEC, "config": CONFIG, "stage": stage,
        "status": "complete" if all(stem in records for stem in planned) else "partial",
        "provenance": dict(run_provenance(ROOT), ollama_version=version, ollama_host=host),
        "guard": guard_base, "n_sessions_with_uncommitted_changes": dirty, "model": model,
        "settings": settings, "plan": planned,
        "per_run": {stem: run_summary(r) for stem, r in records.items()},
        "comparison": comparison, "session_provenance": metas, "runs": records,
        "note": "Pilot data; never part of the analysis (spec 5).",
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--stage", choices=("A", "B"), required=True)
    parser.add_argument("--seed", type=int, choices=PILOT_SEEDS, help="stage B: one pilot seed per command")
    parser.add_argument("--num-ctx", type=int, choices=(NUM_CTX, NUM_CTX_IF_MEMORY_SHORT), default=NUM_CTX,
                        help="stage A only; stage B uses the value of stage A")
    args = parser.parse_args(argv)
    host = DEFAULT_HOST
    version, entry = preflight(host)

    if args.stage == "A":
        num_ctx, plan = args.num_ctx, stage_a_plan()
    else:
        if args.seed is None:
            parser.error("stage B needs --seed (70000000 first, spec 5.2)")
        if not ARTIFACTS["A"].exists():
            raise SystemExit("Stage A is not complete yet (results/llmtools/pilot_stage_a.json is missing).")
        stage_a = json.loads(ARTIFACTS["A"].read_text())
        if stage_a["status"] != "complete":
            raise SystemExit("Stage A is not complete yet.")
        num_ctx, transport = stage_a["settings"]["num_ctx"], stage_a["comparison"]["chosen_transport"]
        plan = stage_b_plan(args.seed, transport)

    def settings_for(arm):
        return LlmSettings(model=MODEL, think=arm.think, num_ctx=num_ctx, num_predict=NUM_PREDICT,
                           timeout_s=CALL_TIMEOUT_S, host=host)

    guard_base = {"model": MODEL, "model_digest": entry.get("digest"), "ollama_version": version,
                  "code_versions": phase2.code_versions(ROOT, CODE_PATHS)}
    settings = {"num_ctx": num_ctx, "num_predict": NUM_PREDICT, "call_timeout_s": CALL_TIMEOUT_S,
                "temperature": settings_for(ARMS[STAGE_A_ARM]).temperature,
                "keep_alive": settings_for(ARMS[STAGE_A_ARM]).keep_alive}
    print(f"Ollama {version}, {MODEL} ({str(entry.get('digest'))[:12]}). Stage {args.stage}: "
          f"{len(plan)} run(s); num_ctx {num_ctx}, num_predict {NUM_PREDICT}, timeout {CALL_TIMEOUT_S} s per call.")
    print(f"Progress is saved after every iteration in {CHECKPOINT_DIR.relative_to(ROOT)}/. "
          "Ctrl+C stops safely; run the same command to continue.")
    try:
        records = run_plan(args.stage, plan, settings_for, host, guard_base)
    except KeyboardInterrupt:
        print("\n\nStopped by Ctrl+C. Every finished iteration is saved; run the same command to continue.")
        return EXIT_INTERRUPTED
    except RunStopped as exc:
        print(f"\nStopped: {exc}. Progress is saved; run the same command again to continue "
              "(the failed call is logged as an interruption and retried).")
        return EXIT_INTERRUPTED

    model = model_info(host, entry)
    if args.stage == "A":
        comparison = compare_transports([run_summary(r) for r in records.values()])
        artifact = build_artifact("A", plan, records, guard_base, model, version, host, settings, comparison)
        for transport, row in comparison["per_transport"].items():
            print(f"  {transport:<7} {row['n_format_failures']}/{row['n_turns']} turns failed "
                  f"({row['rate']:.3f}, Wilson 95% {row['wilson95'][0]:.3f}-{row['wilson95'][1]:.3f})")
        print(f"  chosen transport: {comparison['chosen_transport']}{' (tie)' if comparison['tie'] else ''}")
    else:
        full_plan = [item for seed in PILOT_SEEDS for item in stage_b_plan(seed, plan[0][1])]
        done = {}
        for item in full_plan:
            stem = run_stem("B", *item)
            path = CHECKPOINT_DIR / f"{stem}.json"
            if path.exists() and json.loads(path.read_text())["status"] == "complete":
                done[stem] = json.loads(path.read_text())
        artifact = build_artifact("B", full_plan, done, guard_base, model, version, host,
                                  dict(settings, transport=plan[0][1]))
    ARTIFACTS[args.stage].parent.mkdir(parents=True, exist_ok=True)
    ARTIFACTS[args.stage].write_text(json.dumps(artifact, separators=(",", ":")))
    if artifact["n_sessions_with_uncommitted_changes"]:
        print(f"WARNING: {artifact['n_sessions_with_uncommitted_changes']} session(s) ran with uncommitted "
              "changes (git_dirty); recorded in the artifact.")
    try:
        unload(MODEL, host)
    except OllamaError as exc:
        print(f"(could not unload {MODEL}: {exc})")
    print(f"\nStage {args.stage} artifact ({artifact['status']}): {ARTIFACTS[args.stage].relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
