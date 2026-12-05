"""IDEAHCI-3 Langkah 3: check the locked rule-based reader against the annotations
of the 13 test rationales (docs/FASE_IDEAHCI_3_SPEC.md 2, decisions 5 and 8).

Reads only the pilot-2 artifact (the rationale texts), the annotation CSV and the
locked reader; writes results/ideahci/phase3_reader_validation.json.

Matching (spec 2): a change claim matches when parameter and direction are equal
("-" = direction not stated); a lore claim matches when the code is equal. Claims
are compared as sets per rationale. Precision = reader claims that match /
reader claims; recall = annotated claims the reader found / annotated claims;
pooled over the 13 rationales, separately for change and lore claims, with
Wilson 95% intervals. Threshold 0.80 for precision and recall (decision 5).

Label (decision 8): the annotations were pre-filled by the agent that wrote the
reader and verified by the researcher, so this is a CONSISTENCY CHECK, not an
independent accuracy estimate.

Run (repository root, repo venv):
    venv/bin/python experiments/ideahci/validate_phase3_reader.py
"""
import csv
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

from src.agents_llm.rationale_claims import extract_claims  # noqa: E402
from src.infrastructure import ideahci_phase3 as phase3  # noqa: E402
from src.infrastructure.provenance import last_commit_touching, run_provenance  # noqa: E402
from src.metrics.winrate import wilson_ci  # noqa: E402

ANNOTATIONS = Path("annotations/ideahci/phase3_annotations.csv")
READER = Path("src/agents_llm/rationale_claims.py")
OUTPUT = ROOT / "results" / "ideahci" / "phase3_reader_validation.json"
LABEL = ("consistency check, NOT an independent accuracy estimate: annotations pre-filled by the agent "
         "that wrote the reader and verified by the researcher (spec decision 8)")


def load_annotations(path: Path) -> dict:
    """{rationale_id: {"change": {(parameter, direction)}, "change_values": {...}, "lore": {code}}}"""
    out = {rid: {"change": set(), "change_values": {}, "lore": set()} for rid in phase3.TEST_IDS}
    with path.open(newline="") as handle:
        for row in csv.DictReader(handle):
            rid, kind = row["rationale_id"].strip(), row["jenis"].strip()
            if rid not in out:
                raise SystemExit(f"Unknown rationale_id in annotations: {rid!r}")
            if kind == "perubahan":
                claim = (row["parameter"].strip(), row["arah"].strip() or "-")
                out[rid]["change"].add(claim)
                value = row["nilai"].strip()
                out[rid]["change_values"][claim] = int(value) if value else None
            elif kind == "lore":
                out[rid]["lore"].add(row["lore"].strip().upper())
            elif kind != "tidak_ada":
                raise SystemExit(f"Unknown jenis {kind!r} for {rid}")
    return out


def proportion(hits: int, n: int) -> dict:
    if n == 0:
        return {"value": None, "hits": 0, "n": 0, "wilson_95": None}
    interval = wilson_ci(hits, n)
    return {"value": hits / n, "hits": hits, "n": n, "wilson_95": [interval.lower, interval.upper]}


def main():
    pilot2 = json.loads((ROOT / phase3.PILOT2_ARTIFACT).read_text())
    annotated = load_annotations(ROOT / ANNOTATIONS)
    per_rationale, totals = {}, {"change": [0, 0, 0], "lore": [0, 0, 0]}  # matched, reader, annotated
    value_pairs = []
    for rid in phase3.TEST_IDS:
        _, mode, iteration = phase3.parse_id(rid)
        record = phase3.find_iteration(pilot2, mode, iteration)
        read = extract_claims(record["rationale"])
        reader_change = {(c["parameter"], c["direction"]) for c in read["change"]}
        reader_values = {(c["parameter"], c["direction"]): c["value"] for c in read["change"]}
        reader_lore = set(read["lore"])
        entry = {}
        for kind, reader_set, human_set in (("change", reader_change, annotated[rid]["change"]),
                                            ("lore", reader_lore, annotated[rid]["lore"])):
            matched = reader_set & human_set
            totals[kind][0] += len(matched)
            totals[kind][1] += len(reader_set)
            totals[kind][2] += len(human_set)
            entry[kind] = {"matched": sorted(map(list, matched)) if kind == "change" else sorted(matched),
                           "reader_only": sorted(map(list, reader_set - human_set)) if kind == "change" else sorted(reader_set - human_set),
                           "annotation_only": sorted(map(list, human_set - reader_set)) if kind == "change" else sorted(human_set - reader_set)}
        for claim in reader_change & annotated[rid]["change"]:
            human_value = annotated[rid]["change_values"].get(claim)
            if human_value is not None or reader_values.get(claim) is not None:
                value_pairs.append(human_value == reader_values.get(claim))
        entry["reader_n_unspecific"] = read["n_unspecific"]
        per_rationale[rid] = entry

    results = {}
    for kind, (matched, n_reader, n_human) in totals.items():
        precision, recall = proportion(matched, n_reader), proportion(matched, n_human)
        passed = (precision["value"] is not None and recall["value"] is not None
                  and precision["value"] >= phase3.PRECISION_THRESHOLD and recall["value"] >= phase3.RECALL_THRESHOLD)
        results[kind] = {"precision": precision, "recall": recall, "passes_threshold": passed}
    results["change_values_agree"] = proportion(sum(value_pairs), len(value_pairs))

    validation = {
        "experiment": "ideahci_phase3_reader_validation",
        "spec": "docs/FASE_IDEAHCI_3_SPEC.md (Langkah 3)",
        "label": LABEL,
        "provenance": run_provenance(ROOT),
        "inputs": {str(p): {"sha256": hashlib.sha256((ROOT / p).read_bytes()).hexdigest(),
                            "last_commit": last_commit_touching(ROOT, str(p))}
                   for p in (Path(phase3.PILOT2_ARTIFACT), ANNOTATIONS, READER)},
        "test_ids": list(phase3.TEST_IDS),
        "thresholds": {"precision": phase3.PRECISION_THRESHOLD, "recall": phase3.RECALL_THRESHOLD},
        "results": results,
        "per_rationale": per_rationale,
    }
    OUTPUT.write_text(json.dumps(validation, indent=2))
    print(f"Label: {LABEL}\n")
    for kind in ("change", "lore"):
        r = results[kind]
        for name in ("precision", "recall"):
            p = r[name]
            print(f"{kind:<6} {name:<9} {p['value']:.3f}  ({p['hits']}/{p['n']}, Wilson 95% "
                  f"[{p['wilson_95'][0]:.3f}, {p['wilson_95'][1]:.3f}])")
        print(f"{kind:<6} passes threshold {phase3.PRECISION_THRESHOLD:.2f}: {r['passes_threshold']}\n")
    v = results["change_values_agree"]
    print(f"values agree on matched change claims: {v['hits']}/{v['n']}")
    print(f"\nArtifact: {OUTPUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
