"""IDEAHCI-3 Langkah 2: interactive helper for the researcher's blind annotation.

Walks through the 13 test rationales (annotations/ideahci/phase3_test_rationales.md)
sentence by sentence and asks two questions per sentence, following
docs/ideahci/PHASE3_CODEBOOK.md:
  1. Does this sentence say THIS proposal changes one stat of one named card?
     -> pick card and stat from a menu, then direction and new value.
  2. Does this sentence say a lore constraint is SATISFIED by this proposal?
     -> type the codes.
The researcher makes every judgment; the tool only turns the answers into rows
of annotations/ideahci/phase3_annotations.csv (parameter keys are filled in
from the menu). It shows nothing from the rule-based reader, so the annotation
stays blind (spec decision 5).

Progress is saved after each rationale; Ctrl+C is safe, and running the tool
again continues with the first rationale that has no rows yet.

Run (repository root, repo venv):
    venv/bin/python experiments/ideahci/annotate_phase3.py
"""
import csv
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
TEXTS = ROOT / "annotations" / "ideahci" / "phase3_test_rationales.md"
SHEET = ROOT / "annotations" / "ideahci" / "phase3_annotations.csv"
COLUMNS = ["rationale_id", "jenis", "parameter", "arah", "nilai", "lore", "catatan"]
N_LORE = 18

# Card -> [(menu label, parameter key)], the 25 parameters of the codebook table.
CARDS = [
    ("Yudhistira (Satwika)", [("HP", "stw_yudhistira_hp"), ("damage", "stw_yudhistira_dmg"),
                              ("DR / damage reduction", "stw_yudhistira_dr"), ("heal", "stw_yudhistira_heal"),
                              ("biaya energi Satwika", "stw_yudhistira_cost_satwika"),
                              ("biaya energi universal", "stw_yudhistira_cost_univ")]),
    ("Arjuna (Satwika)", [("HP", "stw_arjuna_hp"), ("damage Pasupati", "stw_arjuna_pasupati_dmg"),
                          ("biaya Pasupati", "stw_arjuna_pasupati_cost")]),
    ("Balarama (Rajasika)", [("HP", "rjs_balarama_hp"), ("damage", "rjs_balarama_dmg"),
                             ("biaya", "rjs_balarama_cost")]),
    ("Karna (Rajasika)", [("HP", "rjs_karna_hp"), ("damage", "rjs_karna_dmg"), ("recoil", "rjs_karna_recoil"),
                          ("biaya", "rjs_karna_cost")]),
    ("Sengkuni (Tamasika)", [("HP", "tms_sengkuni_hp"), ("damage", "tms_sengkuni_dmg"), ("mill", "tms_sengkuni_mill"),
                             ("biaya energi Tamasika", "tms_sengkuni_cost_tamasika"),
                             ("biaya energi universal", "tms_sengkuni_cost_univ")]),
    ("Duryodana (Tamasika)", [("HP", "tms_duryodana_hp"), ("damage Angkara", "tms_duryodana_angkara_dmg"),
                              ("scale value", "tms_duryodana_scale_value"),
                              ("biaya Angkara", "tms_duryodana_angkara_cost")]),
]


def read_rationales(path: Path) -> list:
    """[(id, text)] from the markdown written by make_phase3_annotation_sheet.py."""
    pattern = re.compile(r"^## \d+\. `([^`]+)`\s*\n+```text\n(.*?)\n```", re.M | re.S)
    return [(m.group(1), m.group(2).strip()) for m in pattern.finditer(path.read_text())]


def split_sentences(text: str) -> list:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]


def annotated_ids(path: Path) -> set:
    if not path.exists():
        return set()
    with path.open(newline="") as handle:
        return {row["rationale_id"] for row in csv.DictReader(handle)}


def ask(prompt: str, valid=None, allow_empty=False) -> str:
    while True:
        answer = input(prompt).strip()
        if not answer and allow_empty:
            return ""
        if valid is None or answer.lower() in valid:
            return answer.lower() if valid else answer
        print("    (jawaban tidak dikenali, coba lagi)")


def yes(prompt: str) -> bool:
    return ask(prompt + " [y/n] ", valid={"y", "n"}) == "y"


def ask_change() -> dict:
    print("    Kartu:")
    for number, (name, _) in enumerate(CARDS, start=1):
        print(f"      {number}. {name}")
    card = int(ask("    Nomor kartu: ", valid={str(i) for i in range(1, len(CARDS) + 1)}))
    name, stats = CARDS[card - 1]
    print(f"    Statistik {name}:")
    for number, (label, key) in enumerate(stats, start=1):
        print(f"      {number}. {label}  ({key})")
    stat = int(ask("    Nomor statistik: ", valid={str(i) for i in range(1, len(stats) + 1)}))
    direction = ask("    Arah? n = naik, t = turun, Enter = tidak disebut: ", valid={"n", "t"}, allow_empty=True)
    value = ask("    Nilai baru yang disebut (angka), atau Enter kalau tidak ada: ",
                valid={str(i) for i in range(0, 1000)}, allow_empty=True)
    note = ask("    Catatan (opsional, Enter untuk lewati): ", allow_empty=True)
    return {"jenis": "perubahan", "parameter": stats[stat - 1][1],
            "arah": {"n": "naik", "t": "turun", "": "-"}[direction], "nilai": value, "lore": "", "catatan": note}


def ask_lore() -> list:
    valid_codes = {f"l{i}" for i in range(1, N_LORE + 1)}
    while True:
        answer = input("    Kode yang dinyatakan terpenuhi, pisahkan dengan spasi (mis. L1 L8): ").strip()
        codes = [c.upper() for c in answer.replace(",", " ").split()]
        if codes and all(c.lower() in valid_codes for c in codes):
            return [{"jenis": "lore", "parameter": "", "arah": "", "nilai": "", "lore": c, "catatan": ""}
                    for c in dict.fromkeys(codes)]
        print("    (tulis kode L1 sampai L18, misalnya: L1 L8)")


def annotate(rationale_id: str, text: str, number: int, total: int) -> list:
    print("\n" + "=" * 78 + f"\nAlasan {number}/{total}: {rationale_id}\n" + "=" * 78)
    print(text)
    rows, marked = [], set()
    sentences = split_sentences(text)
    for index, sentence in enumerate(sentences, start=1):
        print(f"\n  Kalimat {index}/{len(sentences)}:\n  “{sentence}”")
        if yes("  1) Apakah kalimat ini menyebut USULAN INI menaikkan/menurunkan/mengatur statistik "
               "satu kartu tertentu?"):
            while True:
                row = ask_change()
                if row["parameter"] in marked:
                    print("    (parameter ini sudah ditandai di kalimat sebelumnya; tetap dicatat, "
                          "yang terakhir dipakai)")
                marked.add(row["parameter"])
                rows.append(row)
                if not yes("    Ada perubahan kartu lain di kalimat ini?"):
                    break
        if yes("  2) Apakah kalimat ini menyatakan kendala lore tertentu TERPENUHI oleh usulan ini?"):
            rows.extend(ask_lore())
    if not rows:
        rows = [{"jenis": "tidak_ada", "parameter": "", "arah": "", "nilai": "", "lore": "", "catatan": ""}]
    return [dict(rationale_id=rationale_id, **row) for row in rows]


def main():
    rationales = read_rationales(TEXTS)
    if not rationales:
        raise SystemExit(f"No rationales found in {TEXTS}. Run make_phase3_annotation_sheet.py first.")
    done = annotated_ids(SHEET)
    if not SHEET.exists() or not SHEET.read_text().strip():
        SHEET.write_text(",".join(COLUMNS) + "\n")
    print("Panduan: docs/ideahci/PHASE3_CODEBOOK.md. Tandai apa yang DIKATAKAN teks, bukan apakah benar.\n"
          "Bukan klaim: pernyataan tingkat faksi ('weaken Satwika'), pengandaian ('if I...'), "
          "usulan sebelumnya, dan 'keep/maintain'.\n"
          "Ctrl+C aman: alasan yang sudah selesai tersimpan.")
    remaining = [(i, r) for i, r in enumerate(rationales, start=1) if r[0] not in done]
    if not remaining:
        print("Semua alasan sudah ditandai.")
        return
    try:
        for number, (rationale_id, text) in remaining:
            rows = annotate(rationale_id, text, number, len(rationales))
            with SHEET.open("a", newline="") as handle:
                csv.DictWriter(handle, fieldnames=COLUMNS).writerows(rows)
            print(f"\n  Tersimpan: {len(rows)} baris untuk {rationale_id}.")
    except (KeyboardInterrupt, EOFError):
        print("\n\nBerhenti. Alasan yang sudah selesai tersimpan; jalankan lagi untuk melanjutkan.")
        sys.exit(130)
    print(f"\nSelesai: {len(rationales)} alasan ditandai di {SHEET.relative_to(ROOT)}.")


if __name__ == "__main__":
    main()
