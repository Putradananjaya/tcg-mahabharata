"""Data split of Fase IDEAHCI-3 (docs/FASE_IDEAHCI_3_SPEC.md section 0).

Rationale ids are "<source>:<mode>:<iteration>". The agent wrote the rule-based
reader from the DEVELOPMENT set only (pilot 1, plus the six pilot-2 rationales it
read on 2026-12-06 while designing the phase). The TEST set is the other 13
usable pilot-2 rationales; the researcher annotates them blind (codebook:
docs/ideahci/PHASE3_CODEBOOK.md) and the agent does not read them.
"""
from __future__ import annotations

PILOT1_ARTIFACT = "results/ideahci/llm_designer_pilot.json"
PILOT2_ARTIFACT = "results/ideahci/llm_designer_pilot2.json"
PHASE2_LLM_ARTIFACT = "results/ideahci/phase2_llm.json"

SOURCES = {"pilot1": PILOT1_ARTIFACT, "pilot2": PILOT2_ARTIFACT}

# Pilot-2 rationales already read by the agent (spec 0): development, never test.
PILOT2_SEEN_BY_AGENT = tuple(f"pilot2:{mode}:{i}" for mode in ("sim", "sim_lore") for i in (1, 2, 3))

TEST_IDS = (
    "pilot2:none:1",
    *(f"pilot2:sim:{i}" for i in (4, 5, 7, 8, 9, 10)),
    *(f"pilot2:sim_lore:{i}" for i in (4, 5, 6, 7, 8, 10)),
)

PRECISION_THRESHOLD = 0.80   # human decision 2026-12-06 (spec decision 5)
RECALL_THRESHOLD = 0.80


def parse_id(rationale_id: str) -> tuple:
    source, mode, iteration = rationale_id.split(":")
    return source, mode, int(iteration)


def iterations_of(artifact: dict, mode: str) -> list:
    """Iteration records of one mode in a Fase 1 pilot artifact."""
    run = artifact["runs"][mode]
    return run["record"]["iterations"] if "record" in run else run["iterations"]


def find_iteration(artifact: dict, mode: str, iteration: int) -> dict:
    for record in iterations_of(artifact, mode):
        if record["iteration"] == iteration:
            return record
    raise KeyError(f"{mode} iteration {iteration} not in artifact")
