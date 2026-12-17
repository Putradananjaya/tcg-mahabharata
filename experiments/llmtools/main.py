"""LLMTOOLS-4 main experiment: one seed block per command (docs/FASE_LLMTOOLS_4_SPEC.md).

Block b runs the main seed i = b - 1 for every arm that has that seed, in the
order 1, 3, 5, 2, 4, 6 (src/infrastructure/llmtools_blocks.py). Blocks run in
order: block b starts only when the artifact of block b - 1 exists. When all runs
of the block are complete, results/llmtools/main/block_bb.json is written
(compact JSON): the full record of every run, a technical summary, the provenance
of every session and the guard. Commit and push it before the next block.

Settings come from the pilot (results/llmtools/pilot_settings.json): transport,
num_predict, num_ctx; the per-call timeout follows the approved rule over the
pilot's timings. Ollama must be EXPECTED_OLLAMA_VERSION with the model build
EXPECTED_MODEL_ID (Fase 0 3.2). The guard (Ollama, model, settings, pilot
settings, surrogate files, code) must equal that of every existing block;
otherwise the block does not start (human decision 3, 2026-12-17).

Only technical health is printed (human decision 2): no balance, lore or
acceptance. SESSIONS: progress is saved after every iteration under
CHECKPOINT_DIR (not committed); Ctrl+C stops, the same command continues. Stop
for practical reasons only, never because of what a result looks like
(CLAUDE.md Aturan 1).

Run on the PC (repository root, Ollama running):
    .\\venv\\Scripts\\python.exe -u experiments\\llmtools\\main.py --block 1
Config (documentation): configs/llmtools/main.yaml
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

from src.agents_llm.ollama_client import (  # noqa: E402
    DEFAULT_HOST, OllamaError, find_model, list_models, server_version, show_model, unload,
)
from src.agents_llm.tool_designer import ARMS, load_tool, run_tool_designer  # noqa: E402
from src.agents_llm.tool_transports import ConversationFactory, LlmSettings  # noqa: E402
from src.infrastructure import ideahci_phase2 as phase2  # noqa: E402
from src.infrastructure import llmtools_health as health  # noqa: E402
from src.infrastructure.llmtools_blocks import (  # noqa: E402
    arms_of_block, call_timeout_s, n_blocks, pilot_replies, seed_of_block, seeds_by_arm,
)
from src.infrastructure.provenance import run_provenance  # noqa: E402
from src.simulator.fitness import SMART_START  # noqa: E402
from src.simulator.theta_evaluator import evaluate_theta  # noqa: E402

EXPERIMENT_ID = "llmtools_main"
SPEC = "docs/FASE_LLMTOOLS_4_SPEC.md"
CONFIG = "configs/llmtools/main.yaml"
RESULTS = ROOT / "results" / "llmtools"
BLOCK_DIR = RESULTS / "main"
CHECKPOINT_DIR = RESULTS / "checkpoints" / "main"
PILOT_SETTINGS = RESULTS / "pilot_settings.json"
PILOT_STAGES = (RESULTS / "pilot_stage_a.json", RESULTS / "pilot_stage_b.json")
SURROGATE_MODEL = RESULTS / "surrogate_model.pkl"
SURROGATE_GATE = RESULTS / "surrogate_gate.json"
CODE_PATHS = ("src/agents_llm", "src/tools", "src/surrogate", "src/simulator", "src/domain", "src/constraints",
              "data", "src/infrastructure/llmtools_blocks.py", "src/infrastructure/llmtools_seeds.py",
              "experiments/llmtools/main.py")

MODEL = "qwen3.5:9b"                  # Fase 0 1.1
EXPECTED_OLLAMA_VERSION = "0.40.21"   # Fase 0 3.2; Ollama is not updated during the experiment
EXPECTED_MODEL_ID = "56671c2ab938"    # GGUF Q4_K_M build on the PC (`ollama list` ID = digest prefix)
EXIT_INTERRUPTED = 130


class RunStopped(Exception):
    """A run could not finish in this session (failed LLM call); progress is saved."""


def block_path(block: int, block_dir: Path = BLOCK_DIR) -> Path:
    return block_dir / f"block_{block:02d}.json"


def run_stem(block: int, arm: int, seed: int) -> str:
    return f"block{block:02d}_{ARMS[arm].label}_seed{seed}"


def check_server(version, entry) -> None:
    """Stop unless Ollama and the model build are the ones of Fase 0 3.2."""
    if version != EXPECTED_OLLAMA_VERSION:
        raise SystemExit(f"Ollama {version} is running; this study uses {EXPECTED_OLLAMA_VERSION} only "
                         "(Fase 0 3.2). Do not update Ollama during the experiment.")
    if entry is None:
        raise SystemExit(f"Model {MODEL} is not pulled.")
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


def main_settings(pilot_settings: dict, pilot_stages: list) -> dict:
    """Settings of every block: from the pilot, never typed again (spec 1)."""
    transport = pilot_settings["transport"]
    num_predict = pilot_settings["settings"]["num_predict"]
    replies = [reply for stage in pilot_stages for reply in pilot_replies(stage, transport)]
    defaults = LlmSettings(model=MODEL, think=False, num_ctx=0, num_predict=0, timeout_s=0)
    return {"transport": transport, "num_predict": num_predict, "num_ctx": pilot_settings["settings"]["num_ctx"],
            "timeout_s": call_timeout_s(replies, num_predict), "temperature": defaults.temperature,
            "keep_alive": defaults.keep_alive}


def make_guard(settings: dict, pilot_settings: dict, version, digest, code_versions: dict,
               surrogate_model_sha256: str, surrogate_gate: dict) -> dict:
    """What must be identical in every block (spec 2)."""
    return {"model": MODEL, "model_digest": digest, "ollama_version": version, "settings": settings,
            "pilot_settings_sha256": phase2.sha256_json(pilot_settings),
            "surrogate_model_sha256": surrogate_model_sha256,
            "surrogate_gate_sha256": phase2.sha256_json(surrogate_gate),
            "code_versions": code_versions}


def existing_blocks(block_dir: Path = BLOCK_DIR) -> dict:
    return {b: json.loads(block_path(b, block_dir).read_text())
            for b in range(1, n_blocks() + 1) if block_path(b, block_dir).exists()}


def check_order(block: int, existing: dict) -> None:
    """Blocks run in order, so the finished blocks are always 1..k (spec 2)."""
    if block > 1 and block - 1 not in existing:
        raise SystemExit(f"Block {block - 1} is not complete yet (results/llmtools/main/block_{block - 1:02d}"
                         ".json is missing). Blocks run in order.")


def check_guards(existing: dict, guard: dict) -> None:
    """Every existing block must have been run with the same guard (human decision 3)."""
    for block, artifact in sorted(existing.items()):
        if artifact["guard"] != guard:
            keys = sorted(k for k in set(guard) | set(artifact["guard"])
                          if guard.get(k) != artifact["guard"].get(k))
            raise SystemExit(f"Block {block} was run with another setup ({', '.join(keys)} differ). Blocks are "
                             "not mixed; the human decides whether earlier blocks are run again "
                             "(docs/FASE_LLMTOOLS_4_SPEC.md 4).")


def meta_guard(meta_path: Path, guard: dict, run_complete: bool) -> dict:
    """Side file per run: the setup must not change between sessions of one run."""
    if meta_path.exists():
        meta = json.loads(meta_path.read_text())
        if meta["guard"] != guard:
            raise SystemExit(f"{meta_path.name}: this run was started with another setup; it is not mixed in. "
                             "Find out why before moving it (CLAUDE.md Aturan 5.6).")
    else:
        meta = {"guard": guard, "sessions": []}
    if not run_complete:
        meta["sessions"].append(run_provenance(ROOT))
        phase2.write_atomic(meta_path, meta)
    return meta


def run_block(block: int, arms: list, seed: int, settings: dict, host: str, guard: dict, longest_pilot: dict,
              log=print) -> dict:
    """Every run of the block in order. Returns {stem: record}; raises RunStopped if one cannot finish."""
    records = {}
    for arm_number in arms:
        arm = ARMS[arm_number]
        stem = run_stem(block, arm_number, seed)
        log(f"\n{'=' * 70}\n{stem}\n{'=' * 70}")
        llm = LlmSettings(model=MODEL, think=arm.think, num_ctx=settings["num_ctx"],
                          num_predict=settings["num_predict"], timeout_s=settings["timeout_s"],
                          temperature=settings["temperature"], keep_alive=settings["keep_alive"], host=host)
        factory = ConversationFactory(settings["transport"], llm)
        tool = load_tool(arm.tool, SURROGATE_MODEL, SURROGATE_GATE)
        checkpoint = CHECKPOINT_DIR / f"{stem}.json"
        complete = checkpoint.exists() and json.loads(checkpoint.read_text())["status"] == "complete"
        meta_guard(CHECKPOINT_DIR / f"{stem}.meta.json", dict(guard, llm=factory.description), complete)
        record = run_tool_designer(SMART_START, arm, factory, tool, evaluate_theta, seed,
                                   checkpoint_path=checkpoint, log=log, log_outcomes=False)
        summary = health.technical_summary(record)
        log("  -> " + health.format_line(summary))
        for flag in health.flags(summary, longest_pilot):
            log(f"  FLAG: {flag} (report to the human, spec 3)")
        if record["status"] != "complete":
            raise RunStopped(f"{stem}: {record['stop_reason']}")
        records[stem] = record
    return records


def build_block_artifact(block: int, seed: int, arms: list, records: dict, guard: dict, settings: dict,
                         model: dict, version, host: str, longest_pilot: dict) -> dict:
    metas = {stem: json.loads((CHECKPOINT_DIR / f"{stem}.meta.json").read_text()) for stem in records}
    technical = {stem: health.technical_summary(r) for stem, r in records.items()}
    return {
        "experiment": EXPERIMENT_ID, "spec": SPEC, "config": CONFIG, "block": block, "seed_index": block - 1,
        "run_seed": seed, "arms": arms, "status": "complete",
        "provenance": dict(run_provenance(ROOT), ollama_version=version, ollama_host=host),
        "guard": guard, "settings": settings, "model": model,
        "n_sessions_with_uncommitted_changes": sum(bool(p["git_dirty"]) for m in metas.values()
                                                   for p in m["sessions"]),
        "technical": technical,
        "flags": {stem: health.flags(s, longest_pilot) for stem, s in technical.items()},
        "session_provenance": metas, "runs": records,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--block", type=int, required=True, help=f"1..{n_blocks()}, in order")
    args = parser.parse_args(argv)
    host = DEFAULT_HOST

    pilot_settings = json.loads(PILOT_SETTINGS.read_text())
    plan = seeds_by_arm(pilot_settings)
    settings = main_settings(pilot_settings, [json.loads(p.read_text()) for p in PILOT_STAGES])
    seed, arms = seed_of_block(args.block), arms_of_block(args.block, plan)
    existing = existing_blocks()
    if args.block in existing:
        print(f"Block {args.block} is already complete ({block_path(args.block).relative_to(ROOT)}).")
        return 0
    check_order(args.block, existing)
    version, entry = preflight(host)
    guard = make_guard(settings, pilot_settings, version, entry.get("digest"),
                       phase2.code_versions(ROOT, CODE_PATHS),
                       hashlib.sha256(SURROGATE_MODEL.read_bytes()).hexdigest(),
                       json.loads(SURROGATE_GATE.read_text()))
    check_guards(existing, guard)
    longest_pilot = health.longest_pilot_hours(pilot_settings)

    print(f"Ollama {version}, {MODEL} ({str(entry.get('digest'))[:12]}). Block {args.block}/{n_blocks()}: "
          f"seed {seed}, arms {arms}. {settings['transport']}, num_ctx {settings['num_ctx']}, num_predict "
          f"{settings['num_predict']}, timeout {settings['timeout_s']} s per call.")
    print(f"Progress is saved after every iteration in {CHECKPOINT_DIR.relative_to(ROOT)}/. "
          "Ctrl+C stops safely; run the same command to continue.")
    try:
        records = run_block(args.block, arms, seed, settings, host, guard, longest_pilot)
    except KeyboardInterrupt:
        print("\n\nStopped by Ctrl+C. Every finished iteration is saved; run the same command to continue.")
        return EXIT_INTERRUPTED
    except RunStopped as exc:
        print(f"\nStopped: {exc}. Progress is saved; run the same command again to continue "
              "(the failed call is logged as an interruption and retried).")
        return EXIT_INTERRUPTED

    artifact = build_block_artifact(args.block, seed, arms, records, guard, settings,
                                    {"tag": MODEL, "digest": entry.get("digest"), **show_model(MODEL, host)},
                                    version, host, longest_pilot)
    path = block_path(args.block)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(artifact, separators=(",", ":")))
    try:
        unload(MODEL, host)
    except OllamaError as exc:
        print(f"(could not unload {MODEL}: {exc})")
    n_flags = sum(len(f) for f in artifact["flags"].values())
    print(f"\nBlock {args.block} complete: {path.relative_to(ROOT)}; {n_flags} flag(s).")
    if artifact["n_sessions_with_uncommitted_changes"]:
        print(f"WARNING: {artifact['n_sessions_with_uncommitted_changes']} session(s) ran with uncommitted "
              "changes (git_dirty).")
    print("Commit and push it before the next block (docs/FASE_LLMTOOLS_4_SPEC.md 2).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
