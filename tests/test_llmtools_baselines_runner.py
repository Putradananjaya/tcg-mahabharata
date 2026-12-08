"""Plumbing test of experiments/llmtools/baselines.py with stand-in unit functions (no simulation)."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "experiments" / "llmtools"))
import baselines  # noqa: E402


class FixtureBase:
    """Stands in for exp_phase2_baselines: same settings, units saved and read back like the real ones."""

    def __init__(self):
        self.real = baselines.baseline_runner()
        self.calls = []

    def default_settings(self):
        return self.real.default_settings()

    def _unit(self, path, payload):
        if path.exists():
            return json.loads(path.read_text())
        path.parent.mkdir(parents=True, exist_ok=True)
        unit = {"provenance": {"git_dirty": False, "platform": "fixture"}, "elapsed_s": 1.0, **payload}
        path.write_text(json.dumps(unit))
        return unit

    def run_reference(self, seed, settings, evaluate, checkpoint_dir, code, theta_start, lore_check):
        self.calls.append(("reference", seed))
        return self._unit(Path(checkpoint_dir) / f"reference_seed{seed}.json", {"validation": {"max_cell_deviation_pp": 49.7}})

    def run_arm(self, arm, seed, settings, evaluate, checkpoint_dir, code, theta_start, lore_check, log):
        self.calls.append((arm, seed))
        picks = {label: {"validation": {"max_cell_deviation_pp": 20.0, "balanced": False},
                         "lore": {"feasible": True}} for label in settings["baselines"][arm]["reported"]}
        return self._unit(Path(checkpoint_dir) / f"{arm}_seed{seed}.json",
                          {"search": {"stop_reason": "budget"}, "picks": picks})


def test_run_all_saves_every_unit_and_builds_the_artifact(tmp_path, monkeypatch):
    fixture = FixtureBase()
    monkeypatch.setattr(baselines, "_BASE", fixture)
    seeds = [50_000_000, 50_200_000]
    artifact = baselines.run_all(seeds, workers=1, checkpoint_dir=tmp_path / "ckpt", artifact_path=tmp_path / "b.json")
    assert sorted(set(fixture.calls)) == sorted({(u, s) for u in baselines.UNIT_ORDER for s in seeds})
    assert artifact["seeds"] == seeds and artifact["validation_seeds"] == [60_000_000, 60_200_000]
    assert set(artifact["per_seed"]) == {"rs@10", "rs@100", "rls@10", "rls@100", "nsga2@100"}
    assert artifact["per_seed"]["rs@10"]["50000000"]["max_cell_deviation_pp"] == 20.0
    assert artifact["unit_time_s_total"] == 8.0 and artifact["platforms"] == ["fixture"]
    assert json.loads((tmp_path / "b.json").read_text())["experiment"] == "llmtools_baselines"
