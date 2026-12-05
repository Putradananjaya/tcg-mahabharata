# FASE IDEAHCI-0 — Persiapan: Perbaikan Engine & Setup LLM Lokal

> **Paper:** IDEA HCI 2027 — LLM sebagai desainer balance untuk TCG Mahabharata, dengan
> umpan balik kendala lore (`src/constraints/lore.py`) dan surrogate.
> **Tenggat submission:** 31 Desember 2026. **Target fase ini selesai:** 7 Desember 2026.
>
> **Aturan di `CLAUDE.md` berlaku penuh**, terutama Aturan 1 (jangan fabrikasi hasil)
> dan Aturan 5 (keputusan domain bukan wewenang agent).
>
> **Keputusan manusia yang sudah diambil (2026-12-04):**
> 1. Bug heal diperbaiki: efek Sabda Rahayu **memulihkan HP kartu aktif** milik penyerang.
> 2. LLM yang dipakai: **model lokal terbuka via Ollama**, dijalankan di **Mac Apple Silicon 16 GB**.
> 3. (2026-12-05) Model final: **`qwen3.5:9b`**, berdasarkan hasil smoke test Langkah 4.

## Status: SELESAI (2026-12-05)

| Langkah | Status | Bukti |
|---|---|---|
| 1. Amankan versi IJ-AI | selesai | tag `ijai-engine-v1`, branch `ideahci-2027` |
| 2. Perbaikan heal | selesai | commit `bbbf2bb`; 6 test di `tests/test_heal_active.py` |
| 3. Ukur dampak perbaikan | selesai | `results/ideahci/exp03_balance_matrix_v2.json` |
| 4. Setup & smoke test LLM lokal | selesai | `results/ideahci/llm_smoke_test.json`; model final `qwen3.5:9b` |
| 5. CLAIMS_LEDGER | selesai | bagian "Paper IDEA HCI 2027" di `CLAIMS_LEDGER.md` |

Koreksi atas spec ini (2026-12-05, disetujui manusia) ditandai **"Koreksi 2026-12-05"**
di bagian yang bersangkutan (2.3 dan 4.1).

---

## 0. Konteks dan batas fase

- Paper IJ-AI tetap memakai engine lama. **Tidak boleh ada artifact IJ-AI yang hilang
  atau tertimpa.**
- Fase ini **tidak** membangun LLM Designer (itu Fase 1) dan **tidak** menjalankan ulang
  NSGA-II atau surrogate (itu Fase 2).
- Kerjakan langkah 1–5 berurutan. Berhenti dan laporkan jika ada langkah yang gagal.

---

## 1. Langkah 1 — Amankan versi IJ-AI

1. Buat tag pada commit saat ini **sebelum perubahan apa pun**: `git tag ijai-engine-v1`,
   lalu push tag tersebut.
2. Buat branch baru `ideahci-2027`. Semua perubahan fase ini dan fase berikutnya
   dilakukan di branch ini.
3. Semua output baru diletakkan terpisah:
   - script: `experiments/ideahci/`
   - config: `configs/ideahci/`
   - hasil: `results/ideahci/`
   - figure: `figures/ideahci/`

**Acceptance:** tunjukkan output `git tag` dan `git branch --show-current`.

---

## 2. Langkah 2 — Perbaikan efek heal (keputusan manusia, Aturan 5.4)

### 2.1 Aturan baru

Efek Sabda Rahayu (Yudhistira) memulihkan HP **kartu aktif milik penyerang**:

```
heal_amount = min(value, active_character.hp - active_character.current_hp)
active_character.current_hp += heal_amount
```

- HP tidak boleh melebihi HP maksimum kartu.
- Urutan pemanggilan efek di dalam `attack()` **tidak diubah**.
- Pemilihan target acak (`random.choice`) dihapus.

### 2.2 Ganti nama efek

Ganti `heal_bench_card` menjadi `heal_active_card` di semua tempat berikut:

| File | Lokasi |
|---|---|
| `src/domain/models.py` | `trigger_attack_effect` (sekitar baris 128) |
| `src/simulator/fitness.py` | konstruksi kartu Yudhistira (sekitar baris 122) |
| `src/domain/card_repository.py` | sekitar baris 87 |
| `data/satwika.json` | serangan Sabda Rahayu |
| `experiments/exp03_balance_matrix.py` | filter restricted play (sekitar baris 155) |

Setelah selesai, `grep -rn "heal_bench_card" src/ data/ experiments/` harus kosong.

### 2.3 Konsekuensi yang sudah diterima

- Menghapus `random.choice` mengubah urutan konsumsi RNG **pada pertandingan yang
  melibatkan Satwika**, sehingga hasil pertandingan tersebut berubah walaupun seed sama.
  Ini konsekuensi yang sudah diterima, bukan bug.
  **Koreksi 2026-12-05:** versi awal spec ini menulis "semua hasil simulasi berubah".
  Itu terlalu luas: pertandingan tanpa Satwika tidak memicu efek heal sehingga identik
  dengan engine lama untuk seed yang sama (terverifikasi di Langkah 3, lihat
  `CLAIMS_LEDGER.md` bagian "Paper IDEA HCI 2027").
- Dashboard TypeScript **di luar cakupan**. Divergensinya sudah terdokumentasi di
  `rules_spec.md` 4.4. Tambahkan satu kalimat bahwa dashboard masih memakai aturan heal lama.

### 2.4 Dokumentasi

Tambahkan subbagian **"Revisi 2026-12-04"** di `src/simulator/rules_spec.md` bagian 4.3:
aturan lama, aturan baru, alasan, dan tanggal keputusan.

### 2.5 Unit test

Buat `tests/test_heal_active.py` (data uji memakai awalan `fixture_`):

| Kasus | Kondisi awal | `value` | Hasil yang diharapkan |
|---|---|---|---|
| a | HP aktif kurang 50 dari maksimum | 25 | HP naik 25 |
| b | HP aktif kurang 10 dari maksimum | 25 | HP naik 10 (tidak melebihi maksimum) |
| c | HP aktif penuh | 25 | HP tidak berubah |
| d | Ada kartu di bench | 25 | HP kartu bench tidak berubah |

**Acceptance:** `python -m pytest tests/` lulus semua. Tunjukkan output-nya.

---

## 3. Langkah 3 — Ukur dampak perbaikan

Tujuan: membuktikan mekanik heal sekarang benar-benar berpengaruh, dan mencatat
pergeseran balance akibat perbaikan.

1. Salin config `exp03_balance_matrix` ke `configs/ideahci/exp03_balance_matrix_v2.yaml`.
   Parameter tetap: `N_MATCH = 20000`, `base_seed = 20260801`.
2. Jalankan ulang untuk dua konfigurasi: `SMART_START` dan `data/ga_balanced_params.json`.
3. Laporkan:
   - restricted-play depth efek heal (dulu tepat 0.00pp) beserta CI 95%
   - payoff matrix baru vs lama, berdampingan, setiap sel dengan Wilson CI
4. Mirror match tetap memakai workaround label yang sudah ada di exp03.

**Tidak ada target angka.** Apa pun hasilnya dilaporkan apa adanya.

**Acceptance:** `results/ideahci/exp03_balance_matrix_v2.json` ada dan mencatat seed,
git commit hash, versi library, dan timestamp.

---

## 4. Langkah 4 — Setup LLM lokal (dijalankan di Mac)

### 4.1 Lingkungan

- Runtime: **Ollama** di macOS Apple Silicon, RAM 16 GB.
- Sisa memori untuk model sekitar 10–11 GB, jadi pakai kelas **7–9B dengan kuantisasi Q4_K_M**.
- Kandidat utama: **Qwen 3.5 9B**. Cadangan: **Llama 3.1 8B**. Tag Ollama yang tepat dicek
  di ollama.com/library saat instalasi.
- **Pilihan model final ditentukan manusia** setelah smoke test (Aturan 5).
- **Koreksi 2026-12-05:** kuantisasi Q4_K_M di atas adalah asumsi. Kuantisasi yang
  benar-benar disajikan Ollama 0.40.21 untuk `qwen3.5:9b` adalah **nvfp4** (9,7B parameter);
  `llama3.1:8b` memang Q4_K_M (8,0B). Paper memakai nilai yang tercatat di
  `results/ideahci/llm_smoke_test.json`, bukan asumsi ini.

### 4.2 Cara memanggil model

- Lewat HTTP API Ollama (`http://localhost:11434/api/chat`) memakai `urllib.request`
  bawaan Python. **Jangan menambah dependency baru.**
- Gunakan parameter `format` berisi **JSON schema**: 25 parameter `BOUNDS` bertipe integer,
  ditambah field `rationale` bertipe string.
- Batas min/max **tetap divalidasi di kode Python**. Jangan mengandalkan model.
- Matikan mode thinking untuk panggilan yang meminta output JSON, jika model mendukungnya.
- Kunci dan catat di setiap artifact: tag model, digest model, `temperature`, `seed`, `num_ctx`.

### 4.3 Smoke test

File: `experiments/ideahci/llm_smoke_test.py` dan `configs/ideahci/llm_smoke_test.yaml`.

- **Prompt tetap:** berikan `SMART_START`, `BOUNDS`, dan 18 kendala lore (beserta
  `rationale` dan `source` dari `lore.py`), lalu minta usulan nilai 25 parameter
  beserta alasannya.
- **20 panggilan per model.** Catat untuk setiap panggilan:
  - apakah JSON valid
  - jumlah parameter di luar `BOUNDS`
  - jumlah kendala lore yang dilanggar (`lore.feasibility_report`)
  - latensi (detik) dan jumlah token output
- **Uji determinisme:** 5 panggilan identik dengan `temperature = 0` dan `seed` tetap.
  Laporkan apakah outputnya identik.
- Jalankan untuk **kedua kandidat model**.
- **Tidak ada evaluasi win-rate di fase ini.**

**Acceptance:** `results/ideahci/llm_smoke_test.json` ada, dan tabel ringkasan per model
dicetak ke layar. Latensi rata-rata dipakai untuk menghitung budget waktu Fase 2.

---

## 5. Langkah 5 — CLAIMS_LEDGER

Tambahkan bagian baru **"Paper IDEA HCI 2027"** di `CLAIMS_LEDGER.md`, terpisah dari
klaim IJ-AI. Isi awalnya: klaim dampak perbaikan heal dari Langkah 3, lengkap dengan
script, config, dan artifact-nya.

---

## 6. Di luar cakupan fase ini

- Pembangunan LLM Designer (Fase 1)
- Menjalankan ulang NSGA-II dan surrogate di engine baru (Fase 2)
- Perbaikan bug name-collision di level engine, first-mover advantage, dan paritas dashboard

---

## 7. Berhenti dan tanya manusia

- Setelah Langkah 3: tunjukkan dampak perbaikan heal sebelum lanjut.
- Setelah Langkah 4: manusia memilih model final berdasarkan hasil smoke test.
