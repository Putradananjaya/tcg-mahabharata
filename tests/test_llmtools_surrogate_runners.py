"""Plumbing tests of the LLMTOOLS-2 runners on small fixture artifacts (no simulation, not results)."""
import json
import pickle
import sys
from pathlib import Path

import numpy as np
import pytest

from src.simulator.fitness import SMART_START
from src.surrogate import llmtools_data as sd
from src.surrogate import llmtools_models as lm
from src.tools.surrogate_tool import SurrogateTool

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "experiments" / "llmtools"))
import surrogate_cv  # noqa: E402
import surrogate_data  # noqa: E402
import surrogate_gate  # noqa: E402

FIXTURE_CANDIDATES = (lm.Candidate("gb_60_d3", "gb", n_estimators=8, max_depth=2),
                      lm.Candidate("gb_60_d5", "gb", n_estimators=8, max_depth=3))


def _fixture_evaluation(theta: dict, n: int, seed: int) -> dict:
    """Wins that follow a simple function of two parameters (synthetic fixture)."""
    rate = min(0.95, max(0.05, 0.5 + (theta["stw_yudhistira_dmg"] - 30) / 60 - (theta["rjs_karna_dmg"] - 55) / 80))
    wins = {key: int(round(rate * n)) for key in sd.CELL_KEYS}
    wins.update({f"{f}_vs_{f}": n // 2 for f in ("SATWIKA", "RAJASIKA", "TAMASIKA")})
    d = max(abs(wins[key] / n - 0.5) * 100 for key in sd.CELL_KEYS)
    return {"n_per_cell": n, "base_seed": seed, "wins": wins, "max_cell_deviation_pp": d, "balanced": d <= 10}


def _fixture_records(designs, seed_fn, n):
    return [{"index": i, "theta": d["theta"], "seed": seed_fn(i), "evaluation": _fixture_evaluation(d["theta"], n, seed_fn(i)),
             "lore_feasible": True, "elapsed_s": 1.0, "session": "fixture"} for i, d in enumerate(designs)]


def test_merge_train_checks_coverage(tmp_path, monkeypatch):
    train, _ = sd.training_designs(set())
    small = train[:4]
    monkeypatch.setattr(surrogate_data, "_designs", lambda: ([], small, {"equal_to_test": 0, "equal_to_earlier_training": 0}))
    monkeypatch.setattr(surrogate_data, "OUT_DIR", tmp_path)
    monkeypatch.setattr(surrogate_data, "TRAIN_ARTIFACT", tmp_path / "surrogate_train_data.json")
    monkeypatch.setattr(surrogate_data, "ROOT", tmp_path)
    records = _fixture_records(small, sd.train_seed, 2000)

    def write_part(start, stop, recs):
        (tmp_path / f"surrogate_train_data.part{start}-{stop}.json").write_text(json.dumps(
            {"range": [start, stop], "fingerprint": {"fixture": 1}, "provenance": {}, "sessions": {}, "designs": recs}))

    write_part(0, 2, records[:2])
    assert surrogate_data.cmd_merge_train() == surrogate_data.EXIT_MISMATCH       # designs 2-3 missing
    write_part(2, 4, records[2:])
    assert surrogate_data.cmd_merge_train() == 0
    merged = json.loads((tmp_path / "surrogate_train_data.json").read_text())
    assert [r["index"] for r in merged["designs"]] == [0, 1, 2, 3]
    write_part(1, 3, records[1:3])                                                 # overlap
    assert surrogate_data.cmd_merge_train() == surrogate_data.EXIT_MISMATCH


def test_cv_then_gate_end_to_end(tmp_path, monkeypatch):
    monkeypatch.setattr(lm, "CANDIDATES", FIXTURE_CANDIDATES)
    monkeypatch.setattr(surrogate_cv, "ROOT", tmp_path)
    monkeypatch.setattr(surrogate_gate, "ROOT", tmp_path)
    train, _ = sd.training_designs(set())
    train_art = {"designs": _fixture_records(train[:300], sd.train_seed, 2000)}
    test_art = {"designs": _fixture_records(train[300:340], sd.test_seed, 20000)}
    paths = {name: tmp_path / f"{name}.json" for name in ("train", "test", "cv", "gate")}
    paths["train"].write_text(json.dumps(train_art))
    paths["test"].write_text(json.dumps(test_art))

    cv = surrogate_cv.run_cv(paths["train"], paths["cv"], tmp_path / "ckpt", candidates=FIXTURE_CANDIDATES)
    assert cv["winner"] in {c.name for c in FIXTURE_CANDIDATES}
    assert sum(cv["fold_sizes"]) == 300

    gate = surrogate_gate.run_gate(paths["train"], paths["test"], paths["cv"], paths["gate"], tmp_path / "model.pkl")
    assert gate["gate"]["n_designs"] == 40 and len(gate["per_design"]) == 40
    assert set(gate["gate"]["criteria"]) == {"beats_constant", "mae_d", "spearman"}
    model = pickle.loads((tmp_path / "model.pkl").read_bytes())
    text = SurrogateTool(model, gate["label_mean_error_pp"]).describe(SMART_START, {**SMART_START, "stw_yudhistira_dmg": 40})
    assert text.startswith("SURROGATE MODEL") and text.count("% -> ") == 6


def test_gate_refuses_a_second_run(tmp_path, monkeypatch):
    monkeypatch.setattr(surrogate_gate, "ARTIFACT", tmp_path / "surrogate_gate.json")
    monkeypatch.setattr(surrogate_gate, "ROOT", tmp_path)
    (tmp_path / "surrogate_gate.json").write_text("{}")
    assert surrogate_gate.main() == surrogate_gate.EXIT_ALREADY_RUN


def test_cv_stops_when_data_d_disagrees_with_cells():
    record = _fixture_records([{"theta": dict(SMART_START)}], sd.train_seed, 2000)[0]
    record["evaluation"]["max_cell_deviation_pp"] += 1.0
    with pytest.raises(SystemExit):
        surrogate_cv.training_arrays({"designs": [record]})
    assert np.isfinite(record["evaluation"]["max_cell_deviation_pp"])
