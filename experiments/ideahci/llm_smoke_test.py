"""IDEAHCI-0 Langkah 4: smoke test LLM lokal (Ollama) sebagai pengusul parameter kartu.

Spec: docs/FASE_IDEAHCI_0_SPEC.md, Langkah 4. Human decisions (2026-12-04):
local open model via Ollama on an Apple Silicon Mac with 16 GB of memory;
candidates qwen3.5:9b (primary) and llama3.1:8b (fallback). The final model
is chosen by a human after this test (CLAUDE.md Aturan 5).

What this measures, per candidate model, with ONE fixed prompt:
  - 1 warm-up call (loads the model; excluded from every statistic)
  - N_CALLS sampled calls (temperature SAMPLING_TEMPERATURE, seed BASE_SEED+i):
      JSON validity, completeness, values outside BOUNDS, lore-constraint
      violations (src.constraints.lore.feasibility_report), latency, output tokens
  - N_DETERMINISM_CALLS identical calls (temperature 0, seed BASE_SEED):
      are the raw outputs byte-identical?

What this does NOT measure: whether a proposal improves balance. No
simulation and no win-rate evaluation happen here (that is Fase 1-2).

The prompt shows the model the measured SMART_START payoff matrix, read at
run time from the Langkah 3 artifact (results/ideahci/exp03_balance_matrix_v2.json),
so the prompt length and content resemble the real designer prompt.

Every raw response is stored in the artifact unchanged. A failed call is
recorded as failed (counted against every rate), never retried silently and
never replaced by an example value (CLAUDE.md Aturan 1).

Run (repository root, repo venv active, Ollama running, both models pulled):
    python experiments/ideahci/llm_smoke_test.py
Config (documentation of this run): configs/ideahci/llm_smoke_test.yaml
Artifact: results/ideahci/llm_smoke_test.json
"""
import hashlib
import json
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

from src.agents_llm.ollama_client import (  # noqa: E402
    DEFAULT_HOST, OllamaError, build_generate_payload, find_model, generate,
    list_models, server_version, show_model, unload,
)
from src.agents_llm.theta_schema import theta_json_schema, validate_theta_response  # noqa: E402
from src.constraints.lore import (  # noqa: E402
    _RAJASIKA_DMG_KEYS, _RAJASIKA_HP_KEYS, _SATWIKA_DMG_KEYS, _SATWIKA_HP_KEYS,
    LORE_CONSTRAINTS, feasibility_report,
)
from src.infrastructure.provenance import run_provenance  # noqa: E402
from src.metrics.winrate import wilson_ci  # noqa: E402
from src.simulator.fitness import BOUNDS, SMART_START  # noqa: E402

EXPERIMENT_ID = "ideahci_llm_smoke_test"
SPEC = "docs/FASE_IDEAHCI_0_SPEC.md (Langkah 4)"
CONFIG = "configs/ideahci/llm_smoke_test.yaml"
ARTIFACT = ROOT / "results" / "ideahci" / "llm_smoke_test.json"
BALANCE_ARTIFACT = "results/ideahci/exp03_balance_matrix_v2.json"
BALANCE_LABEL = "smart_start"
FACTIONS = ("SATWIKA", "RAJASIKA", "TAMASIKA")

# think=False disables qwen3.5's thinking mode; None omits the field for
# llama3.1, which has no thinking mode.
CANDIDATE_MODELS = (
    {"tag": "qwen3.5:9b", "role": "primary", "think": False},
    {"tag": "llama3.1:8b", "role": "fallback", "think": None},
)
BASE_SEED = 20260801
N_CALLS = 20
SAMPLING_TEMPERATURE = 0.7      # provisional; fixed before any result was seen
N_DETERMINISM_CALLS = 5
DETERMINISM_TEMPERATURE = 0.0
NUM_CTX = 8192                  # context window (tokens)
NUM_PREDICT = 1024              # cap on output tokens per call
CALL_TIMEOUT_S = 900
KEEP_ALIVE = "10m"
RATIONALE_MAX_WORDS = 120

SYSTEM_PROMPT = (
    "You are a game-balance designer for a three-faction trading card game based on the "
    "Mahabharata. You propose integer values for card parameters. Reply with the requested "
    "JSON object only."
)

PARAMETER_GLOSSARY = (
    "Parameter names have the form <faction>_<character>_<quantity>. Factions: stw = SATWIKA, "
    "rjs = RAJASIKA, tms = TAMASIKA. Each faction deck holds two characters.\n"
    "- hp: maximum hit points of the character\n"
    "- dmg: base damage of the character's attack (pasupati_dmg = Arjuna's Panah Pasupati attack; "
    "angkara_dmg = Duryodana's Angkara attack)\n"
    "- dr: flat reduction applied to every attack the character receives\n"
    "- heal: HP that Yudhistira's Sabda Rahayu attack restores to the attacker's own active "
    "character, never above its maximum HP\n"
    "- cost / cost_<type>: prana (energy) the attack costs; cost_univ can be paid with any prana\n"
    "- recoil: damage Karna's attack deals to Karna himself\n"
    "- mill: cards Sengkuni's attack moves from the opponent's deck to their discard pile\n"
    "- scale_value: bonus damage of Angkara per card in the opponent's discard pile"
)


def load_balance_context() -> dict:
    """Measured payoff matrix and marginal win rates for SMART_START, from the Langkah 3 artifact."""
    path = ROOT / BALANCE_ARTIFACT
    if not path.exists():
        raise SystemExit(f"Missing {BALANCE_ARTIFACT}. Run experiments/ideahci/exp03_balance_matrix_v2.py first.")
    artifact = json.loads(path.read_text())
    results = artifact["results"][BALANCE_LABEL]
    return {
        "N_MATCH": artifact["N_MATCH"],
        "payoff": {key: cell["win_rate"] for key, cell in results["payoff_matrix"].items()},
        "marginal": results["marginal_win_rates"],
    }


def build_prompt(theta: dict, bounds: dict, balance: dict) -> str:
    """The single fixed user prompt used for every call in this smoke test."""
    lines = ["## Game", PARAMETER_GLOSSARY, "", "## Current parameters", json.dumps(theta, indent=1), ""]
    lines.append("## Allowed range for each parameter (inclusive integers)")
    lines += [f"- {name}: {low}..{high}" for name, (low, high) in bounds.items()]
    lines += ["", "## Lore constraints (every one must hold)"]
    lines += [f"- {c.id}: {c.expr} -- {c.rationale} ({c.source})" for c in LORE_CONSTRAINTS]
    # L16/L17 refer to faction means; spell out which keys they average (from lore.py itself).
    lines.append(
        "In L16 and L17: Satwika HP = " + " and ".join(_SATWIKA_HP_KEYS)
        + "; Rajasika HP = " + " and ".join(_RAJASIKA_HP_KEYS)
        + "; Satwika damage = " + " and ".join(_SATWIKA_DMG_KEYS)
        + "; Rajasika damage = " + " and ".join(_RAJASIKA_DMG_KEYS) + "."
    )
    lines += ["", f"## Current measured balance (row faction's win rate against the column faction, "
                  f"{balance['N_MATCH']} games per pair)"]
    for row in FACTIONS:
        for col in FACTIONS:
            if row != col:
                lines.append(f"- {row} vs {col}: {balance['payoff'][f'{row}_vs_{col}'] * 100:.1f}%")
    lines.append("Average win rate against the other two factions: " + ", ".join(
        f"{name} {rate * 100:.1f}%" for name, rate in balance["marginal"].items()))
    lines += [
        "",
        "## Task",
        "Propose a revised value for all 25 parameters such that:",
        "1. every value is an integer inside its allowed range;",
        "2. every lore constraint holds;",
        "3. the three factions move toward equal win rates against each other.",
        f"First write `rationale` (at most {RATIONALE_MAX_WORDS} words) explaining the main changes, "
        "then give all 25 parameter values.",
    ]
    return "\n".join(lines)


def one_call(candidate: dict, prompt: str, schema: dict, temperature: float, seed: int, host: str) -> dict:
    """Run one generate call and check its output. A failure is recorded, never retried."""
    options = {"temperature": temperature, "seed": seed, "num_ctx": NUM_CTX, "num_predict": NUM_PREDICT}
    payload = build_generate_payload(
        model=candidate["tag"], prompt=prompt, system=SYSTEM_PROMPT, schema=schema,
        options=options, think=candidate["think"], keep_alive=KEEP_ALIVE,
    )
    record = {"temperature": temperature, "seed": seed}
    try:
        out = generate(payload, host=host, timeout=CALL_TIMEOUT_S)
    except OllamaError as exc:
        record.update({"ok": False, "error": str(exc)})
        return record

    check = validate_theta_response(out["response"])
    record.update({
        "ok": True,
        "wall_latency_s": out["wall_latency_s"],
        "total_duration_s": out["total_duration_s"],
        "load_duration_s": out["load_duration_s"],
        "prompt_eval_count": out["prompt_eval_count"],
        "eval_count": out["eval_count"],
        "eval_duration_s": out["eval_duration_s"],
        "done_reason": out["done_reason"],
        "thinking_present": bool(out["thinking"]),
        "response_raw": out["response"],
        "validation": {key: check[key] for key in (
            "json_valid", "complete", "within_bounds", "missing_keys",
            "non_integer_keys", "out_of_bounds_keys", "extra_keys")},
        "rationale_word_count": len(check["rationale"].split()) if check["rationale"] else None,
        "lore": feasibility_report(check["theta"]) if check["theta"] is not None else None,
    })
    return record


def rate(count: int, n: int) -> dict:
    """Count, rate and Wilson 95% CI over all attempted calls (failed calls included in n)."""
    ci = wilson_ci(count, n)
    return {"count": count, "n": n, "rate": ci.p_hat, "wilson_ci_95": [ci.lower, ci.upper]}


def describe(values: list) -> dict:
    """mean / median / min / max of a list of numbers, or None when empty."""
    if not values:
        return None
    return {"n": len(values), "mean": statistics.mean(values), "median": statistics.median(values),
            "min": min(values), "max": max(values)}


def summarize(calls: list, determinism: list) -> dict:
    """Per-model summary of the sampled calls and the determinism check."""
    n = len(calls)
    ok = [c for c in calls if c["ok"]]
    lore_checked = [c for c in ok if c["lore"] is not None]
    deterministic_ok = [d for d in determinism if d["ok"]]
    return {
        "calls_ok": rate(len(ok), n),
        "json_valid": rate(sum(c["validation"]["json_valid"] for c in ok), n),
        "complete": rate(sum(c["validation"]["complete"] for c in ok), n),
        "within_bounds": rate(sum(c["validation"]["within_bounds"] for c in ok), n),
        "lore_feasible": rate(sum(c["lore"]["feasible"] for c in lore_checked), n),
        "within_bounds_and_lore_feasible": rate(
            sum(c["validation"]["within_bounds"] and c["lore"]["feasible"] for c in lore_checked), n),
        "lore_violations_per_complete_proposal": describe([len(c["lore"]["violated"]) for c in lore_checked]),
        "wall_latency_s": describe([c["wall_latency_s"] for c in ok]),
        "output_tokens": describe([c["eval_count"] for c in ok if c["eval_count"] is not None]),
        "output_tokens_per_s": describe([c["eval_count"] / c["eval_duration_s"] for c in ok
                                         if c["eval_count"] and c["eval_duration_s"]]),
        "determinism": {
            "calls_ok": len(deterministic_ok),
            "n": len(determinism),
            "distinct_outputs": len({d["response_raw"] for d in deterministic_ok}),
            "all_identical": len(deterministic_ok) == len(determinism)
                             and len({d["response_raw"] for d in deterministic_ok}) == 1,
        },
    }


def preflight(host: str) -> tuple:
    """Check the server and that every candidate model is pulled; stop with a clear message otherwise."""
    try:
        version = server_version(host)
        models = list_models(host)
    except OllamaError as exc:
        raise SystemExit(f"Ollama is not reachable at {host}. Start the Ollama app first.\n{exc}")
    missing = [c["tag"] for c in CANDIDATE_MODELS if find_model(models, c["tag"]) is None]
    if missing:
        commands = "\n".join(f"  ollama pull {tag}" for tag in missing)
        raise SystemExit(f"Model(s) not pulled yet: {', '.join(missing)}. Run:\n{commands}")
    return version, models


def write_artifact(artifact: dict) -> None:
    """Write (or overwrite) the artifact; called after each model so an interrupted run keeps its data."""
    ARTIFACT.parent.mkdir(parents=True, exist_ok=True)
    ARTIFACT.write_text(json.dumps(artifact, indent=2))


def print_summary(models: dict) -> None:
    """Console table, one row per model."""
    print(f"\n{'=' * 100}\nSmoke test summary (rates over {N_CALLS} sampled calls; Wilson 95% CI)\n{'=' * 100}")
    for tag, entry in models.items():
        s = entry["summary"]

        def fmt(key):
            r = s[key]
            return f"{r['count']}/{r['n']} [{r['wilson_ci_95'][0] * 100:.0f}-{r['wilson_ci_95'][1] * 100:.0f}%]"

        lat, tok, tps = s["wall_latency_s"], s["output_tokens"], s["output_tokens_per_s"]
        viol = s["lore_violations_per_complete_proposal"]
        print(f"\n{tag}")
        print(f"  calls OK            : {fmt('calls_ok')}")
        print(f"  JSON valid          : {fmt('json_valid')}")
        print(f"  complete (25 ints)  : {fmt('complete')}")
        print(f"  within BOUNDS       : {fmt('within_bounds')}")
        print(f"  lore feasible       : {fmt('lore_feasible')}")
        print(f"  bounds + lore       : {fmt('within_bounds_and_lore_feasible')}")
        if viol:
            print(f"  lore violations     : mean {viol['mean']:.2f}, max {viol['max']} (n={viol['n']})")
        if lat:
            print(f"  latency (s)         : mean {lat['mean']:.1f}, median {lat['median']:.1f}, max {lat['max']:.1f}")
        if tok:
            print(f"  output tokens       : mean {tok['mean']:.0f}, max {tok['max']}")
        if tps:
            print(f"  output tokens/s     : mean {tps['mean']:.1f}")
        det = s["determinism"]
        print(f"  deterministic (T=0) : {'yes' if det['all_identical'] else 'NO'} "
              f"({det['distinct_outputs']} distinct output(s) from {det['calls_ok']}/{det['n']} OK calls)")


def main():
    host = DEFAULT_HOST
    version, available = preflight(host)
    balance = load_balance_context()
    schema = theta_json_schema(BOUNDS)
    prompt = build_prompt(SMART_START, BOUNDS, balance)
    calls_per_model = 1 + N_CALLS + N_DETERMINISM_CALLS
    print(f"Ollama {version} at {host}. {len(CANDIDATE_MODELS)} model(s) x {calls_per_model} calls "
          f"(1 warm-up + {N_CALLS} sampled + {N_DETERMINISM_CALLS} determinism).")
    print("On a 16 GB Mac this can take 30-60 minutes. Progress is printed after every call.")

    artifact = {
        "experiment": EXPERIMENT_ID,
        "spec": SPEC,
        "config": CONFIG,
        "status": "incomplete",
        "provenance": dict(run_provenance(ROOT), ollama_version=version, ollama_host=host),
        "settings": {
            "endpoint": "/api/generate",
            "base_seed": BASE_SEED,
            "n_calls": N_CALLS,
            "sampling_temperature": SAMPLING_TEMPERATURE,
            "n_determinism_calls": N_DETERMINISM_CALLS,
            "determinism_temperature": DETERMINISM_TEMPERATURE,
            "num_ctx": NUM_CTX,
            "num_predict": NUM_PREDICT,
            "call_timeout_s": CALL_TIMEOUT_S,
            "keep_alive": KEEP_ALIVE,
            "rationale_max_words": RATIONALE_MAX_WORDS,
        },
        "prompt": {
            "system": SYSTEM_PROMPT,
            "user": prompt,
            "sha256": hashlib.sha256((SYSTEM_PROMPT + "\n" + prompt).encode("utf-8")).hexdigest(),
            "balance_context_source": f"{BALANCE_ARTIFACT} ({BALANCE_LABEL})",
        },
        "schema": schema,
        "models": {},
    }

    for candidate in CANDIDATE_MODELS:
        tag = candidate["tag"]
        entry = find_model(available, tag)
        print(f"\n{'=' * 70}\n{tag} ({candidate['role']})\n{'=' * 70}")
        model_record = {
            "role": candidate["role"],
            "think": candidate["think"],
            "digest": entry.get("digest"),
            "size_bytes": entry.get("size"),
            **show_model(tag, host),
        }

        warmup = one_call(candidate, prompt, schema, SAMPLING_TEMPERATURE, BASE_SEED - 1, host)
        print(f"warm-up: {'OK' if warmup['ok'] else 'FAILED'}"
              + (f", {warmup['wall_latency_s']:.1f}s (load {warmup['load_duration_s'] or 0:.1f}s)" if warmup["ok"] else f": {warmup['error']}"))

        calls = []
        for i in range(N_CALLS):
            record = one_call(candidate, prompt, schema, SAMPLING_TEMPERATURE, BASE_SEED + i, host)
            calls.append(record)
            if record["ok"]:
                v, lore = record["validation"], record["lore"]
                lore_txt = "n/a" if lore is None else f"{lore['n_satisfied']}/18"
                print(f"  call {i + 1:2d}/{N_CALLS}: {record['wall_latency_s']:6.1f}s, json={v['json_valid']}, "
                      f"complete={v['complete']}, in_bounds={v['within_bounds']}, lore={lore_txt}")
            else:
                print(f"  call {i + 1:2d}/{N_CALLS}: FAILED: {record['error']}")

        determinism = []
        for j in range(N_DETERMINISM_CALLS):
            record = one_call(candidate, prompt, schema, DETERMINISM_TEMPERATURE, BASE_SEED, host)
            determinism.append(record)
            print(f"  determinism {j + 1}/{N_DETERMINISM_CALLS}: {'OK' if record['ok'] else 'FAILED'}")

        try:
            unload(tag, host)
        except OllamaError as exc:
            print(f"  (could not unload {tag}: {exc})")

        model_record.update({"warmup": warmup, "calls": calls, "determinism_calls": determinism,
                             "summary": summarize(calls, determinism)})
        artifact["models"][tag] = model_record
        write_artifact(artifact)

    artifact["status"] = "complete"
    write_artifact(artifact)
    print_summary(artifact["models"])
    print(f"\nArtifact: {ARTIFACT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
