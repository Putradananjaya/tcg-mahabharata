"""LLMTOOLS-2 steps 3-4: simulate the surrogate's training and test designs (docs/FASE_LLMTOOLS_2_SPEC.md 2-3).

Commands (repository root; Windows: .\\venv\\Scripts\\python.exe, macOS: venv/bin/python):
    python experiments/llmtools/surrogate_data.py train [--start K0] [--stop K1] [--workers N]
    python experiments/llmtools/surrogate_data.py merge-train
    python experiments/llmtools/surrogate_data.py test [--workers N]

- train: evaluates training designs k in [K0, K1) (default all 10,000) at
  2,000 games per cell, seed 300,000,000 + k * 20,000, and writes the part
  artifact results/llmtools/surrogate_train_data.part{K0}-{K1}.json once the
  range is complete. Ranges let the work be split between machines (each
  passed the cross-platform check); every design has its own seed, so the
  numbers do not depend on the machine or on N.
- merge-train: joins the part artifacts into results/llmtools/surrogate_train_data.json,
  checking that every k appears exactly once with the expected design and seed.
- test: evaluates the 193 distinct test designs at 20,000 games per cell,
  seed 600,000,000 + j * 200,000 -> results/llmtools/surrogate_test_data.json.

Sessions: every finished design is saved under CHECKPOINT_DIR (not committed);
Ctrl+C stops, the same command continues. A checkpoint made with other
settings or other code stops the run (CLAUDE.md Aturan 5.6).
Config (documentation): configs/llmtools/surrogate_data.yaml
"""
import argparse
import json
import multiprocessing
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

from src.constraints.lore import feasibility_report  # noqa: E402
from src.infrastructure import ideahci_phase2 as phase2  # noqa: E402
from src.infrastructure.provenance import run_provenance  # noqa: E402
from src.simulator.theta_evaluator import evaluate_theta  # noqa: E402
from src.surrogate import llmtools_data as sd  # noqa: E402

CONFIG = "configs/llmtools/surrogate_data.yaml"
SPEC = "docs/FASE_LLMTOOLS_2_SPEC.md"
PHASE2_LLM = ROOT / "results" / "ideahci" / "phase2_llm.json"
OUT_DIR = ROOT / "results" / "llmtools"
TRAIN_ARTIFACT = OUT_DIR / "surrogate_train_data.json"
TEST_ARTIFACT = OUT_DIR / "surrogate_test_data.json"
CHECKPOINT_DIR = OUT_DIR / "checkpoints" / "surrogate_data"
CODE_PATHS = ("src/simulator", "src/domain", "src/constraints", "src/metrics", "data",
              "src/optim/ideahci_baselines.py", "src/surrogate/llmtools_data.py",
              "experiments/llmtools/surrogate_data.py")
PROGRESS_EVERY = 25
EXIT_MISMATCH = 2


def _designs() -> tuple:
    """(test designs, training designs, discarded counts), rebuilt identically on every call."""
    tests = sd.test_designs(json.loads(PHASE2_LLM.read_text()))
    train, discarded = sd.training_designs({sd.theta_key(t["theta"]) for t in tests})
    return tests, train, discarded


def _fingerprint(kind: str, designs: list, code: dict) -> dict:
    n_games = sd.N_TRAIN_GAMES if kind == "train" else sd.N_TEST_GAMES
    return {"kind": kind, "n_games_per_cell": n_games, "n_designs": len(designs),
            "designs_sha256": sd.sha256_designs(designs), "sampler_seed": sd.SAMPLER_SEED,
            "seed_base": sd.TRAIN_SEED_BASE if kind == "train" else sd.TEST_SEED_BASE,
            "seed_stride": sd.TRAIN_SEED_STRIDE if kind == "train" else sd.TEST_SEED_STRIDE,
            "code": code}


def _checkpoint_path(kind: str, index: int) -> Path:
    return CHECKPOINT_DIR / kind / f"{kind}_{index:05d}.json"


def _evaluate_one(job: tuple) -> int:
    """Worker: evaluate one design and save its checkpoint. Top-level for Windows (spawn)."""
    kind, index, theta, seed, n_games, fingerprint, session = job
    started = time.perf_counter()
    evaluation = sd.compact_evaluation(evaluate_theta(theta, n_games, seed))
    record = {"fingerprint": fingerprint, "index": index, "theta": theta, "seed": seed,
              "evaluation": evaluation, "lore_feasible": feasibility_report(theta)["feasible"],
              "elapsed_s": time.perf_counter() - started, "session": session}
    phase2.write_atomic(_checkpoint_path(kind, index), record)
    return index


def _load_checkpoint(kind: str, index: int, fingerprint: dict):
    path = _checkpoint_path(kind, index)
    if not path.exists():
        return None
    saved = json.loads(path.read_text())
    if saved["fingerprint"] != fingerprint:
        raise SystemExit(f"{path} was written with other settings or other code than this run. It is not "
                         "mixed in. Find out why before deleting or moving it (CLAUDE.md Aturan 5.6).")
    return saved


def _start_session(kind: str) -> str:
    provenance = run_provenance(ROOT)
    session = f"{kind}-{provenance['timestamp_utc'].replace(':', '').replace('-', '')}-{os.getpid()}"
    phase2.write_atomic(CHECKPOINT_DIR / "sessions" / f"{session}.json", provenance)
    return session


def _run(kind: str, designs: list, indices: list, seeds: list, n_games: int, fingerprint: dict,
         workers: int) -> list:
    """Evaluate every index without a checkpoint; return the records of all indices."""
    pending = [i for i in indices if _load_checkpoint(kind, i, fingerprint) is None]
    print(f"{kind}: {len(indices) - len(pending)} of {len(indices)} designs already done, "
          f"{len(pending)} to go, {workers} worker(s).")
    if pending:
        session = _start_session(kind)
        jobs = [(kind, i, designs[i]["theta"], seeds[i], n_games, fingerprint, session) for i in pending]
        started, done = time.perf_counter(), 0
        with multiprocessing.Pool(workers) as pool:
            try:
                for _ in pool.imap_unordered(_evaluate_one, jobs):
                    done += 1
                    if done % PROGRESS_EVERY == 0 or done == len(jobs):
                        rate = (time.perf_counter() - started) / done
                        print(f"  {done}/{len(jobs)} designs, {rate:.1f} s per design, "
                              f"about {rate * (len(jobs) - done) / 3600:.1f} h left", flush=True)
            except KeyboardInterrupt:
                pool.terminate()
                print("\nStopped by Ctrl+C. Finished designs are saved; run the same command to continue.")
                sys.exit(130)
    return [_load_checkpoint(kind, i, fingerprint) for i in indices]


def _sessions(records: list) -> dict:
    names = sorted({r["session"] for r in records})
    return {name: json.loads((CHECKPOINT_DIR / "sessions" / f"{name}.json").read_text()) for name in names}


def _strip(record: dict) -> dict:
    return {k: v for k, v in record.items() if k != "fingerprint"}


def cmd_train(start: int, stop: int, workers: int) -> int:
    _, train, discarded = _designs()
    code = phase2.code_versions(ROOT, CODE_PATHS)
    fingerprint = _fingerprint("train", train, code)
    indices = list(range(start, stop))
    seeds = [sd.train_seed(k) for k in range(len(train))]
    records = _run("train", train, indices, seeds, sd.N_TRAIN_GAMES, fingerprint, workers)
    for record in records:
        k = record["index"]
        record.update(source=train[k]["source"], walk_steps=train[k]["walk_steps"])
    part = OUT_DIR / f"surrogate_train_data.part{start}-{stop}.json"
    artifact = {"experiment": "llmtools_surrogate_train_data_part", "spec": SPEC, "config": CONFIG,
                "provenance": run_provenance(ROOT), "fingerprint": fingerprint, "range": [start, stop],
                "discarded_draws": discarded, "sessions": _sessions(records),
                "designs": [_strip(r) for r in records]}
    part.write_text(json.dumps(artifact, separators=(",", ":")))
    print(f"Part artifact: {part.relative_to(ROOT)}")
    return 0


def cmd_merge_train() -> int:
    _, train, discarded = _designs()
    by_index, parts = {}, []
    for path in sorted(OUT_DIR.glob("surrogate_train_data.part*-*.json")):
        part = json.loads(path.read_text())
        parts.append({"file": path.name, "range": part["range"], "fingerprint": part["fingerprint"],
                      "provenance": part["provenance"], "sessions": part["sessions"]})
        for record in part["designs"]:
            if record["index"] in by_index:
                print(f"Design {record['index']} appears in more than one part; nothing was merged.")
                return EXIT_MISMATCH
            by_index[record["index"]] = record
    fingerprints = {json.dumps(p["fingerprint"], sort_keys=True) for p in parts}
    problems = []
    if len(fingerprints) != 1:
        problems.append("the parts were made with different settings or code")
    if sorted(by_index) != list(range(len(train))):
        problems.append(f"{len(by_index)} of {len(train)} designs present")
    for k, record in by_index.items():
        if k < len(train) and (record["theta"] != train[k]["theta"] or record["seed"] != sd.train_seed(k)):
            problems.append(f"design {k} differs from the sampler's design or seed")
    if problems:
        print("Not merged: " + "; ".join(problems[:5]))
        return EXIT_MISMATCH
    records = [by_index[k] for k in range(len(train))]
    artifact = {"experiment": "llmtools_surrogate_train_data", "spec": SPEC, "config": CONFIG,
                "provenance": run_provenance(ROOT), "fingerprint": parts[0]["fingerprint"],
                "n_designs": len(records), "discarded_draws": discarded,
                "n_lore_feasible": sum(r["lore_feasible"] for r in records),
                "simulation_time_s_total": sum(r["elapsed_s"] for r in records),
                "cell_keys": list(sd.CELL_KEYS), "parts": parts, "designs": records}
    TRAIN_ARTIFACT.write_text(json.dumps(artifact, separators=(",", ":")))
    print(f"Merged {len(records)} designs from {len(parts)} part(s): {TRAIN_ARTIFACT.relative_to(ROOT)}; "
          f"simulation time {artifact['simulation_time_s_total'] / 3600:.2f} h in total.")
    return 0


def cmd_test(workers: int) -> int:
    tests, _, _ = _designs()
    code = phase2.code_versions(ROOT, CODE_PATHS)
    fingerprint = _fingerprint("test", tests, code)
    indices = list(range(len(tests)))
    seeds = [sd.test_seed(j) for j in indices]
    records = _run("test", tests, indices, seeds, sd.N_TEST_GAMES, fingerprint, workers)
    for record in records:
        record["origins"] = tests[record["index"]]["origins"]
    artifact = {"experiment": "llmtools_surrogate_test_data", "spec": SPEC, "config": CONFIG,
                "provenance": run_provenance(ROOT), "fingerprint": fingerprint,
                "source": str(PHASE2_LLM.relative_to(ROOT)), "n_designs": len(records),
                "n_proposals": sum(len(r["origins"]) for r in records),
                "simulation_time_s_total": sum(r["elapsed_s"] for r in records),
                "cell_keys": list(sd.CELL_KEYS), "sessions": _sessions(records),
                "designs": [_strip(r) for r in records]}
    TEST_ARTIFACT.write_text(json.dumps(artifact, separators=(",", ":")))
    print(f"Test artifact: {TEST_ARTIFACT.relative_to(ROOT)} ({len(records)} designs, "
          f"{artifact['n_proposals']} proposals).")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    train = sub.add_parser("train")
    train.add_argument("--start", type=int, default=0)
    train.add_argument("--stop", type=int, default=sd.N_TRAIN)
    train.add_argument("--workers", type=int, default=1)
    sub.add_parser("merge-train")
    test = sub.add_parser("test")
    test.add_argument("--workers", type=int, default=1)
    args = parser.parse_args(argv)
    if args.command == "train":
        if not 0 <= args.start < args.stop <= sd.N_TRAIN:
            parser.error(f"need 0 <= start < stop <= {sd.N_TRAIN}")
        return cmd_train(args.start, args.stop, args.workers)
    if args.command == "merge-train":
        return cmd_merge_train()
    return cmd_test(args.workers)


if __name__ == "__main__":
    sys.exit(main())
