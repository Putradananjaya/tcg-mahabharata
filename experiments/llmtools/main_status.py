"""Daily technical check of the main experiment (docs/FASE_LLMTOOLS_4_SPEC.md 3). Read-only.

Shows, for every block that has started, each run's technical summary and flags,
then the overall progress and the time still to run. It never shows D, cell
deviations, balance, lore or acceptance (human decision 2, 2026-12-17). Safe to
run while a block is running: it only reads.

Run (repository root, a second PowerShell window is fine):
    .\\venv\\Scripts\\python.exe experiments\\llmtools\\main_status.py
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))

import main  # noqa: E402
from src.agents_llm.tool_designer import ARMS  # noqa: E402
from src.infrastructure import llmtools_health as health  # noqa: E402
from src.infrastructure.llmtools_blocks import arms_of_block, n_blocks, seed_of_block, seeds_by_arm  # noqa: E402

HOURS_PER_DAY = 24


def collect(plan: dict, block_dir: Path, checkpoint_dir: Path) -> list:
    """[(block, seed, arm, source, record or None)] for every planned run, in run order."""
    rows = []
    for block in range(1, n_blocks() + 1):
        seed = seed_of_block(block)
        path = main.block_path(block, block_dir)
        artifact = json.loads(path.read_text()) if path.exists() else None
        for arm in arms_of_block(block, plan):
            stem = main.run_stem(block, arm, seed)
            if artifact is not None:
                rows.append((block, seed, arm, "block artifact", artifact["runs"][stem]))
                continue
            checkpoint = checkpoint_dir / f"{stem}.json"
            record = json.loads(checkpoint.read_text()) if checkpoint.exists() else None
            rows.append((block, seed, arm, "checkpoint" if record else "not started", record))
    return rows


def report(rows: list, pilot_settings: dict, block_dir: Path, log=print) -> dict:
    longest = health.longest_pilot_hours(pilot_settings)
    done, remaining = [], {False: 0, True: 0}
    current = None
    for block, seed, arm, source, record in rows:
        if record is None:
            remaining[ARMS[arm].think] += 1
            continue
        if block != current:
            current = block
            state = "complete" if main.block_path(block, block_dir).exists() else "running"
            log(f"\nBlock {block:02d} (seed {seed}): {state}")
        summary = health.technical_summary(record)
        log(f"  {health.format_line(summary)}  [{source}]")
        for flag in health.flags(summary, longest):
            log(f"    FLAG: {flag}")
        if record["status"] == "complete":
            done.append(summary)
        else:
            remaining[ARMS[arm].think] += 1
    n_complete_blocks = sum(main.block_path(b, block_dir).exists() for b in range(1, n_blocks() + 1))
    hours_left = health.remaining_hours(done, remaining, pilot_settings)
    log(f"\nBlocks complete: {n_complete_blocks}/{n_blocks()}; runs complete: {len(done)}/{len(rows)}; "
        f"hours of finished runs: {sum(s['hours'] or 0 for s in done):.1f}; "
        f"estimated time left: {hours_left / HOURS_PER_DAY:.1f} days")
    return {"blocks_complete": n_complete_blocks, "runs_complete": len(done), "runs": len(rows),
            "hours_left": hours_left}


def main_cli() -> int:
    pilot_settings = json.loads(main.PILOT_SETTINGS.read_text())
    rows = collect(seeds_by_arm(pilot_settings), main.BLOCK_DIR, main.CHECKPOINT_DIR)
    report(rows, pilot_settings, main.BLOCK_DIR)
    return 0


if __name__ == "__main__":
    sys.exit(main_cli())
