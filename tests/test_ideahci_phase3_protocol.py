"""The Fase IDEAHCI-3 data split (docs/FASE_IDEAHCI_3_SPEC.md section 0)."""
import json
from pathlib import Path

from src.infrastructure import ideahci_phase3 as phase3

ROOT = Path(__file__).resolve().parent.parent


def test_test_set_is_the_13_unseen_usable_pilot2_rationales():
    pilot2 = json.loads((ROOT / phase3.PILOT2_ARTIFACT).read_text())
    usable = {f"pilot2:{mode}:{r['iteration']}"
              for mode in ("none", "sim", "sim_lore")
              for r in phase3.iterations_of(pilot2, mode)
              if r.get("usable") and r.get("rationale")}
    assert len(phase3.TEST_IDS) == 13
    assert set(phase3.TEST_IDS) == usable - set(phase3.PILOT2_SEEN_BY_AGENT)
    assert not set(phase3.TEST_IDS) & set(phase3.PILOT2_SEEN_BY_AGENT)


def test_parse_id():
    assert phase3.parse_id("pilot2:sim_lore:10") == ("pilot2", "sim_lore", 10)
