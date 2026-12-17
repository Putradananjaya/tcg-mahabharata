"""LLMTOOLS-4 step 5: merge the 50 block artifacts into one (docs/FASE_LLMTOOLS_4_SPEC.md 5).

Run once, after block 50. Refuses if a block is missing, if the guards of the
blocks differ, if a block's arms or seed are not those of the plan (spec 1), or
if a run is not complete. Writes results/llmtools/main_runs.json: one compact
record per run for LLMTOOLS-5 (arm, seed, selected design, its validation and
lore, per-iteration summary, technical summary) and the sha256 of every block
artifact, whose full records (turns, thinking, tool calls) stay where they are.

Run (repository root):
    .\\venv\\Scripts\\python.exe experiments\\llmtools\\main_merge.py
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))

import main  # noqa: E402
from src.infrastructure import ideahci_phase2 as phase2  # noqa: E402
from src.infrastructure import llmtools_health as health  # noqa: E402
from src.infrastructure.llmtools_blocks import arms_of_block, n_blocks, seed_of_block, seeds_by_arm  # noqa: E402
from src.infrastructure.provenance import run_provenance  # noqa: E402

EXPERIMENT_ID = "llmtools_main_merge"
OUTPUT = main.RESULTS / "main_runs.json"


def iteration_summary(record: dict) -> dict:
    evaluation, lore = record.get("evaluation"), record.get("lore")
    return {"iteration": record["iteration"], "anchor_iteration": record["anchor_iteration"],
            "usable": record.get("usable"), "n_changes": record.get("n_changes"),
            "final_kind": record.get("final_kind"), "n_turns": record.get("n_turns"),
            "n_tool_calls": record.get("n_tool_calls"),
            "max_cell_deviation_pp": None if evaluation is None else evaluation["max_cell_deviation_pp"],
            "balanced": None if evaluation is None else evaluation["balanced"],
            "lore_n_satisfied": None if lore is None else lore["n_satisfied"]}


def run_summary(block: int, record: dict) -> dict:
    """What LLMTOOLS-5 needs of one run; the full record stays in the block artifact."""
    return {"block": block, "arm": record["arm"]["number"], "arm_label": record["arm_label"],
            "tool": record["tool"], "think": record["arm"]["think"], "run_seed": record["run_seed"],
            "validation_seed": record["validation_seed"], "stop_reason": record["stop_reason"],
            "n_iterations": record["n_iterations"], "selected_iteration": record["selected_iteration"],
            "selected_theta": record["selected_theta"], "selected_lore": record["selected_lore"],
            "final_validation": record["final_validation"], "n_feedback": record["n_feedback"],
            "n_validate": record["n_validate"],
            "iterations": [iteration_summary(r) for r in record["iterations"]],
            "technical": health.technical_summary(record)}


def merge(blocks: dict, plan: dict, expected_blocks: list) -> dict:
    """Check every block against the plan and each other; return the merged content."""
    missing = [b for b in expected_blocks if b not in blocks]
    if missing:
        raise SystemExit(f"Blocks missing: {missing}")
    first = blocks[expected_blocks[0]]["guard"]
    for block in expected_blocks:
        artifact = blocks[block]
        if artifact["guard"] != first:
            raise SystemExit(f"Block {block} has another guard than block {expected_blocks[0]}.")
        if artifact["run_seed"] != seed_of_block(block) or artifact["arms"] != arms_of_block(block, plan):
            raise SystemExit(f"Block {block}: seed or arms differ from the plan (spec 1).")
        stems = [main.run_stem(block, arm, artifact["run_seed"]) for arm in artifact["arms"]]
        if sorted(artifact["runs"]) != sorted(stems):
            raise SystemExit(f"Block {block}: runs differ from its arms.")
        for stem in stems:
            run = artifact["runs"][stem]
            if run["status"] != "complete" or run["run_seed"] != artifact["run_seed"]:
                raise SystemExit(f"{stem}: not complete or wrong seed.")
    return {"guard": first,
            "blocks": {str(b): {"path": f"results/llmtools/main/block_{b:02d}.json",
                                "sha256_json": phase2.sha256_json(blocks[b])} for b in expected_blocks},
            "runs": [run_summary(b, blocks[b]["runs"][main.run_stem(b, arm, blocks[b]["run_seed"])])
                     for b in expected_blocks for arm in blocks[b]["arms"]]}


def main_cli() -> int:
    pilot_settings = json.loads(main.PILOT_SETTINGS.read_text())
    plan = seeds_by_arm(pilot_settings)
    blocks = main.existing_blocks()
    content = merge(blocks, plan, list(range(1, n_blocks() + 1)))
    artifact = {"experiment": EXPERIMENT_ID, "spec": main.SPEC + "#5", "provenance": run_provenance(ROOT),
                "n_runs": len(content["runs"]), **content}
    OUTPUT.write_text(json.dumps(artifact, separators=(",", ":")))
    print(f"{len(content['runs'])} runs from {len(blocks)} blocks -> {OUTPUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main_cli())
