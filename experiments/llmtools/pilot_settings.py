"""LLMTOOLS-3 spec 5.3: settings for the main experiment from the pilot, and the time projection.

Reads the two pilot artifacts (results/llmtools/pilot_stage_a.json, pilot_stage_b.json)
and writes results/llmtools/pilot_settings.json. No LLM, no simulation; runs in a second.

Rules (Fase 0 1.6, with the human decisions of 2026-12-17, LLMTOOLS-3 spec):
- transport: the one chosen in stage A (lower format-failure rate);
- num_predict = ceil(RULE_FACTOR x longest output) over every turn of the chosen
  transport (decision 8: the rule as written, although the longest output was cut
  at the pilot limit, so the true longest output is unknown);
- num_ctx = ceil(RULE_FACTOR x longest prompt) + num_predict (decision 7: the
  window of Ollama holds prompt AND output; the rule as written left no room for
  the output and would stop every run after iteration 1);
- seeds (decision 9): arms 1, 2, 3, 5 get the 50 main seeds; the exploratory arms
  4 and 6 get the first N_EXPLORATORY_SEEDS of them, so they pair with the others.
The projection uses the wall time of every pilot run with the chosen transport.

Run (repository root):
    .\\venv\\Scripts\\python.exe experiments\\llmtools\\pilot_settings.py
Config (documentation): configs/llmtools/pilot_settings.yaml
Artifact: results/llmtools/pilot_settings.json
"""
import datetime
import hashlib
import json
import math
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

from src.infrastructure.llmtools_seeds import main_seeds  # noqa: E402
from src.infrastructure.provenance import run_provenance  # noqa: E402
from src.metrics.winrate import wilson_ci  # noqa: E402

EXPERIMENT_ID = "llmtools_pilot_settings"
SPEC = "docs/FASE_LLMTOOLS_3_SPEC.md#5.3"
CONFIG = "configs/llmtools/pilot_settings.yaml"
RESULTS = ROOT / "results" / "llmtools"
INPUTS = {"stage_a": RESULTS / "pilot_stage_a.json", "stage_b": RESULTS / "pilot_stage_b.json"}
OUTPUT = RESULTS / "pilot_settings.json"

RULE_FACTOR = 1.5                  # Fase 0 1.6
WILSON_ALPHA = 0.05
SECONDS_PER_HOUR = 3600
HOURS_PER_DAY = 24
N_EXPLORATORY_SEEDS = 10           # decision 9 (CLAUDE.md minimum)
EXPLORATORY_ARMS = (4, 6)          # Fase 0 1.5: not in a confirmatory test
NO_THINK_ARMS, THINK_ARMS = (1, 3, 5), (2, 4, 6)
OPTIONS = {                         # seeds per thinking arm in each option put to the human (2026-12-17)
    "a_plan_6x50": {2: 50, 4: 50, 6: 50},
    "b_arms_4_6_with_10_seeds": {2: 50, 4: N_EXPLORATORY_SEEDS, 6: N_EXPLORATORY_SEEDS},
    "c_arms_4_6_dropped": {2: 50, 4: 0, 6: 0},
    "d_thinking_dropped": {2: 0, 4: 0, 6: 0},
}
CHOSEN_OPTION = "b_arms_4_6_with_10_seeds"   # decision 9


def turn_rows(artifact: dict, stage: str) -> list:
    """One row per LLM turn of the finished iterations of every run."""
    rows = []
    for stem, run in artifact["runs"].items():
        for iteration in run["iterations"]:
            for turn in iteration["turns"]:
                reply = turn["reply"]
                rows.append({
                    "stage": stage, "run": stem, "arm": run["arm"]["number"], "think": run["arm"]["think"],
                    "transport": run["transport"], "seed": run["run_seed"], "iteration": iteration["iteration"],
                    "kind": turn["kind"], "format_failure": bool(turn["format_failure"]),
                    "done_reason": reply.get("done_reason"), "eval_count": reply.get("eval_count"),
                    "prompt_eval_count": reply.get("prompt_eval_count"),
                    "wall_latency_s": reply.get("wall_latency_s"), "eval_duration_s": reply.get("eval_duration_s"),
                })
    return rows


def settings_rule(rows: list, pilot_num_predict: int) -> dict:
    """num_predict and num_ctx by the rule (decisions 7 and 8)."""
    longest_output = max(r["eval_count"] for r in rows)
    longest_prompt = max(r["prompt_eval_count"] for r in rows)
    num_predict = math.ceil(RULE_FACTOR * longest_output)
    return {"longest_output_tokens": longest_output,
            "longest_output_cut_at_pilot_limit": longest_output >= pilot_num_predict,
            "longest_prompt_tokens": longest_prompt,
            "num_predict": num_predict,
            "num_ctx": math.ceil(RULE_FACTOR * longest_prompt) + num_predict,
            "num_ctx_by_rule_as_written": math.ceil(RULE_FACTOR * longest_prompt),
            "turns_stopped_by_rule_as_written": sum(
                r["prompt_eval_count"] + num_predict > math.ceil(RULE_FACTOR * longest_prompt) for r in rows),
            "n_turns": len(rows)}


def rate(k: int, n: int) -> dict:
    interval = wilson_ci(k, n, WILSON_ALPHA)
    return {"k": k, "n": n, "rate": interval.p_hat, "wilson95": [interval.lower, interval.upper]}


def run_hours(artifact: dict, transport: str) -> dict:
    """Wall hours of each complete run: first iteration start to completion (incl. validation)."""
    hours = {}
    for stem, run in artifact["runs"].items():
        if run["transport"] != transport or run["status"] != "complete":
            continue
        start = datetime.datetime.fromisoformat(run["iterations"][0]["started_at"])
        end = datetime.datetime.fromisoformat(run["completed_at"])
        hours[stem] = {"arm": run["arm"]["number"], "think": run["arm"]["think"], "seed": run["run_seed"],
                       "hours": (end - start).total_seconds() / SECONDS_PER_HOUR}
    return hours


def tool_use(artifact: dict) -> dict:
    """Tool calls per run (counted calls, invalid ones, calls not run) and iterations."""
    out = {}
    for stem, run in artifact["runs"].items():
        iterations = run["iterations"]
        calls = [c for it in iterations for c in it.get("tool_calls", [])]
        out[stem] = {"arm": run["arm"]["number"], "transport": run["transport"], "seed": run["run_seed"],
                     "n_iterations": len(iterations), "n_tool_calls": len(calls),
                     "n_invalid_tool_calls": sum(not c["valid"] for c in calls),
                     "n_iterations_with_a_call": sum(bool(it.get("tool_calls")) for it in iterations),
                     "n_tool_calls_not_run": sum(len(it.get("tool_calls_not_run", [])) for it in iterations)}
    return out


def projection(no_think_hours: list, think_hours: list, extra_hours_per_think_run: float,
               n_no_think_runs: int, options: dict) -> dict:
    """Days of PC time per option: mean, and low/high from the fastest/slowest pilot run (+ extra)."""
    base = n_no_think_runs * statistics.mean(no_think_hours)
    out = {}
    for name, seeds in options.items():
        n_think = sum(seeds.values())
        out[name] = {"seeds_per_thinking_arm": seeds, "n_thinking_runs": n_think,
                     "days_mean": (base + n_think * statistics.mean(think_hours)) / HOURS_PER_DAY,
                     "days_low": (base + n_think * min(think_hours)) / HOURS_PER_DAY,
                     "days_high": (base + n_think * (max(think_hours) + extra_hours_per_think_run)) / HOURS_PER_DAY}
    return out


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    artifacts = {name: json.loads(path.read_text()) for name, path in INPUTS.items()}
    stage_a, stage_b = artifacts["stage_a"], artifacts["stage_b"]
    for name, artifact in artifacts.items():
        if artifact["status"] != "complete":
            raise SystemExit(f"{INPUTS[name].name} is not complete.")
    transport = stage_a["comparison"]["chosen_transport"]
    if stage_b["settings"]["transport"] != transport:
        raise SystemExit("Stage B did not use the transport chosen in stage A.")
    pilot_num_predict = stage_b["settings"]["num_predict"]

    rows = turn_rows(stage_a, "A") + turn_rows(stage_b, "B")
    chosen = [r for r in rows if r["transport"] == transport]
    think = [r for r in chosen if r["think"]]
    no_think = [r for r in chosen if not r["think"]]
    settings = settings_rule(chosen, pilot_num_predict)

    think_speed = statistics.median(r["eval_count"] / r["eval_duration_s"] for r in think if r["eval_duration_s"])
    cut = sum(r["done_reason"] == "length" for r in think)
    hours = {**run_hours(stage_a, transport), **run_hours(stage_b, transport)}
    think_hours = [h["hours"] for h in hours.values() if h["think"]]
    no_think_hours = [h["hours"] for h in hours.values() if not h["think"]]
    turns_per_think_run = len(think) / len(think_hours)
    extra = (turns_per_think_run * cut / len(think) * (settings["num_predict"] - pilot_num_predict)
             / think_speed / SECONDS_PER_HOUR)
    seeds = main_seeds()

    artifact = {
        "experiment": EXPERIMENT_ID, "spec": SPEC, "config": CONFIG,
        "provenance": run_provenance(ROOT),
        "inputs": {name: {"path": str(path.relative_to(ROOT)).replace("\\", "/"), "sha256": sha256_file(path)}
                   for name, path in INPUTS.items()},
        "decisions": {
            "7_num_ctx": "num_ctx = ceil(1.5 x longest prompt) + num_predict (2026-12-17)",
            "8_num_predict": "num_predict = ceil(1.5 x longest output), the rule as written (2026-12-17)",
            "9_seeds": "arms 4 and 6 (exploratory) with the first 10 main seeds; others 50 (2026-12-17)",
        },
        "transport": transport,
        "settings": settings,
        "format_failures": {
            "stage_a_by_transport": stage_a["comparison"]["per_transport"],
            "chosen_transport_no_thinking": rate(sum(r["format_failure"] for r in no_think), len(no_think)),
            "chosen_transport_thinking": rate(sum(r["format_failure"] for r in think), len(think)),
            "thinking_failures_that_were_cut_at_the_limit": sum(
                r["format_failure"] and r["done_reason"] == "length" for r in think),
        },
        "thinking": {
            "turns_cut_at_pilot_limit": rate(cut, len(think)),
            "output_tokens_median": statistics.median(r["eval_count"] for r in think),
            "output_tokens_median_no_thinking": statistics.median(r["eval_count"] for r in no_think),
            "generation_tokens_per_s_median": think_speed,
        },
        "tool_use": {**tool_use(stage_a), **tool_use(stage_b)},
        "timing": {
            "run_hours": hours,
            "minutes_per_turn_median_thinking": statistics.median(r["wall_latency_s"] for r in think) / 60,
            "minutes_per_turn_median_no_thinking": statistics.median(r["wall_latency_s"] for r in no_think) / 60,
            "extra_hours_per_thinking_run_upper": extra,
        },
        "projection_days": projection(no_think_hours, think_hours, extra, len(NO_THINK_ARMS) * len(seeds), OPTIONS),
        "chosen_option": CHOSEN_OPTION,
        "main_experiment_seeds": {str(arm): (seeds[:N_EXPLORATORY_SEEDS] if arm in EXPLORATORY_ARMS else seeds)
                                  for arm in sorted(NO_THINK_ARMS + THINK_ARMS)},
        "note": "Pilot data; never part of the analysis (spec 5).",
    }
    OUTPUT.write_text(json.dumps(artifact, indent=2))
    print(f"transport {transport}; num_predict {settings['num_predict']}, num_ctx {settings['num_ctx']} "
          f"(longest output {settings['longest_output_tokens']}, longest prompt {settings['longest_prompt_tokens']})")
    chosen_projection = artifact["projection_days"][CHOSEN_OPTION]
    print(f"projection {CHOSEN_OPTION}: {chosen_projection['days_mean']:.0f} days "
          f"({chosen_projection['days_low']:.0f}-{chosen_projection['days_high']:.0f})")
    print(f"Artifact: {OUTPUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
