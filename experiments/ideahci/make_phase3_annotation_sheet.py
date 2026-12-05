"""IDEAHCI-3 Langkah 2: annotation sheet for the 13 test rationales (docs/FASE_IDEAHCI_3_SPEC.md).

Writes, on the researcher's machine:
  annotations/ideahci/phase3_test_rationales.md  -- the 13 rationale texts, id + text only
                                                   (no changes, no results: the codebook asks
                                                   to mark what the text says, not whether it
                                                   is true)
  annotations/ideahci/phase3_annotations.csv     -- empty sheet (header only) to fill in,
                                                   following docs/ideahci/PHASE3_CODEBOOK.md
The agent that wrote the rule-based reader does not read these texts (spec 0).
An existing annotations file is never overwritten.

Run (repository root, repo venv):
    venv/bin/python experiments/ideahci/make_phase3_annotation_sheet.py
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

from src.infrastructure import ideahci_phase3 as phase3  # noqa: E402

OUT_DIR = ROOT / "annotations" / "ideahci"
TEXTS = OUT_DIR / "phase3_test_rationales.md"
SHEET = OUT_DIR / "phase3_annotations.csv"
HEADER = "rationale_id,jenis,parameter,arah,nilai,lore,catatan\n"


def main():
    artifacts = {}
    lines = ["# Alasan uji Fase IDEAHCI-3 (13 alasan)", "",
             "Tandai klaim di setiap alasan sesuai `docs/ideahci/PHASE3_CODEBOOK.md`, lalu isi "
             "`annotations/ideahci/phase3_annotations.csv`. Teks di bawah disalin apa adanya dari "
             "artifact pilot 2.", ""]
    for number, rationale_id in enumerate(phase3.TEST_IDS, start=1):
        source, mode, iteration = phase3.parse_id(rationale_id)
        if source not in artifacts:
            artifacts[source] = json.loads((ROOT / phase3.SOURCES[source]).read_text())
        record = phase3.find_iteration(artifacts[source], mode, iteration)
        lines += [f"## {number}. `{rationale_id}`", "", "```text", record["rationale"].strip(), "```", ""]
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    TEXTS.write_text("\n".join(lines))
    print(f"Written: {TEXTS.relative_to(ROOT)}")
    if SHEET.exists():
        print(f"Kept (not overwritten): {SHEET.relative_to(ROOT)}")
    else:
        SHEET.write_text(HEADER)
        print(f"Written: {SHEET.relative_to(ROOT)} (header only; fill it in)")


if __name__ == "__main__":
    main()
