"""Technical health of main-experiment runs (docs/FASE_LLMTOOLS_4_SPEC.md 3).

Human decision 2026-12-17 (decision 2): while the experiment runs only technical
health is shown. Nothing here returns D, cell deviations, balance, lore, the
selected iteration or whether a proposal was accepted; stop reasons are reduced
to "finished" unless they are technical. The full records stay in the block
artifacts for LLMTOOLS-5.

Reporting only: this module does not decide what runs, so it is not in the
guard of the blocks and can be fixed without touching them.
"""
from __future__ import annotations

import datetime
import statistics

LONG_RUN_FACTOR = 2                     # spec 3: a run longer than 2 x the longest pilot run
REPEATED_INTERRUPTIONS = 2              # spec 3: interruptions in one run that make a flag
TECHNICAL_STOP_REASONS = ("context_limit_reached", "llm_error")
SECONDS_PER_HOUR = 3600


def _hours(record: dict):
    if not record["iterations"] or not record.get("completed_at"):
        return None
    start = datetime.datetime.fromisoformat(record["iterations"][0]["started_at"])
    end = datetime.datetime.fromisoformat(record["completed_at"])
    return (end - start).total_seconds() / SECONDS_PER_HOUR


def technical_summary(record: dict) -> dict:
    """Technical facts of one run (complete or in progress), without any outcome."""
    iterations = [r for r in record["iterations"] if "validation" in r]
    turns = [t for r in iterations for t in r["turns"]]
    calls = [c for r in iterations for c in r["tool_calls"]]
    cut = [t for t in turns if t["reply"].get("done_reason") == "length"]
    stop = record.get("stop_reason")
    return {
        "arm": record["arm"]["number"], "think": record["arm"]["think"], "run_seed": record["run_seed"],
        "status": record["status"],
        "stop": stop if stop in TECHNICAL_STOP_REASONS else ("finished" if record["status"] == "complete" else None),
        "n_iterations": len(iterations), "n_turns": len(turns),
        "n_format_failures": sum(bool(t["format_failure"]) for t in turns),
        "n_format_failures_cut_at_limit": sum(bool(t["format_failure"]) for t in cut),
        "n_format_failures_other": sum(bool(t["format_failure"]) for t in turns if t not in cut),
        "n_turns_cut_at_limit": len(cut),
        "n_tool_calls": len(calls), "n_invalid_tool_calls": sum(not c["valid"] for c in calls),
        "n_tool_calls_not_run": sum(len(r["tool_calls_not_run"]) for r in iterations),
        "n_sessions": len(record["sessions"]), "n_interruptions": len(record["interruptions"]),
        "context_limit_reached": any(r.get("context_limit_reached") for r in iterations),
        "llm_hours": sum(t["reply"].get("wall_latency_s") or 0 for t in turns) / SECONDS_PER_HOUR,
        "hours": _hours(record),
        "max_prompt_tokens": max((t["reply"].get("prompt_eval_count") or 0 for t in turns), default=None),
        "max_output_tokens": max((t["reply"].get("eval_count") or 0 for t in turns), default=None),
    }


def longest_pilot_hours(pilot_settings: dict) -> dict:
    """{think: longest pilot run in hours} from pilot_settings.json."""
    runs = pilot_settings["timing"]["run_hours"].values()
    return {think: max(r["hours"] for r in runs if r["think"] == think) for think in (False, True)}


def flags(summary: dict, longest_pilot: dict) -> list:
    """Spec 3: what is reported to the human; nothing is acted on automatically."""
    out = []
    if summary["n_interruptions"] >= REPEATED_INTERRUPTIONS:
        out.append(f"{summary['n_interruptions']} interruptions")
    if summary["context_limit_reached"]:
        out.append("context limit reached")
    if summary["n_format_failures_other"]:
        out.append(f"{summary['n_format_failures_other']} format failure(s) not cut at the limit")
    limit = LONG_RUN_FACTOR * longest_pilot[summary["think"]]
    if summary["hours"] is not None and summary["hours"] > limit:
        out.append(f"run took {summary['hours']:.1f} h (> {limit:.1f} h)")
    return out


def remaining_hours(done: list, remaining_runs: dict, pilot_settings: dict) -> float:
    """Hours still to run: mean hours of finished runs per thinking mode (pilot mean until one exists).

    done: technical summaries of complete runs; remaining_runs: {think: number of runs left}.
    """
    pilot = pilot_settings["timing"]["run_hours"].values()
    total = 0.0
    for think, n in remaining_runs.items():
        observed = [s["hours"] for s in done if s["think"] == think and s["hours"] is not None]
        mean = statistics.mean(observed) if observed else statistics.mean(r["hours"] for r in pilot
                                                                          if r["think"] == think)
        total += n * mean
    return total


def format_line(summary: dict) -> str:
    """One console line per run, technical only."""
    hours = "-" if summary["hours"] is None else f"{summary['hours']:.2f} h"
    return (f"arm {summary['arm']} seed {summary['run_seed']}: {summary['status']}"
            f"{'' if summary['stop'] in (None, 'finished') else ' (' + summary['stop'] + ')'}, "
            f"{summary['n_iterations']} it, {summary['n_turns']} turns, "
            f"{summary['n_format_failures']} format failure(s) ({summary['n_turns_cut_at_limit']} cut), "
            f"{summary['n_tool_calls']} tool call(s) ({summary['n_invalid_tool_calls']} invalid), "
            f"{summary['n_interruptions']} interruption(s), {hours}")
