# FASE LLMTOOLS-4 — Eksperimen Utama per Blok Seed

> **Artikel:** studi lanjutan "LLM + alat prediksi" (`docs/FASE_LLMTOOLS_0_SPEC.md`).
> **Branch:** `llm-tools`. Fase sebelumnya: LLMTOOLS-3 (selesai): cara angkut JSON,
> `num_predict` 24.576, `num_ctx` 32.541, lengan 4 dan 6 dengan 10 seed
> (`results/llmtools/pilot_settings.json`; `docs/FASE_LLMTOOLS_3_SPEC.md` keputusan 7–9).
> Baseline 50 seed sudah selesai (`results/llmtools/baselines.json`).
>
> **Aturan di `CLAUDE.md` berlaku penuh**, terutama Aturan 1, 2, 5, dan 7.
>
> **Keputusan manusia (2026-12-17):**
> 1. **Eksperimen dibagi per blok seed.** Satu blok = satu seed dengan semua lengannya. Setiap
>    blok punya artifact sendiri yang di-commit setelah blok selesai; di akhir semua blok
>    digabung menjadi satu artifact. Kegagalan teknis hanya mengulang blok yang terkena.
> 2. **Selama eksperimen hanya kesehatan teknis yang ditampilkan.** D, deviasi per sel,
>    keseimbangan, lore, dan diterima tidaknya usulan tidak ditampilkan sampai LLMTOOLS-5.
> 3. **Yang boleh diperbaiki di tengah jalan hanya masalah teknis.** Jika kode atau setelan harus
>    berubah, runner menolak mencampur blok; manusia memutuskan apakah blok lama diulang.

## Status

| Langkah | Status | Bukti |
|---|---|---|
| 1. Spec ini | selesai (disetujui manusia 2026-12-17) | commit spec |
| 2. Kode + unit test: runner blok, status harian, penggabung (§2–5) | selesai, menunggu tinjauan manusia | `experiments/llmtools/main{,_status,_merge}.py`, `src/infrastructure/llmtools_{blocks,health}.py`, `configs/llmtools/main.yaml`, `tests/test_llmtools_main.py` |
| 3. Blok 1 (seed i = 0, keenam lengan); tinjauan teknis manusia | belum | — |
| 4. Blok 2–50 | belum | — |
| 5. Penggabungan → `results/llmtools/main_runs.json` (§5) | belum | — |

---

## 0. Konteks dan batas fase

- Fase ini hanya menjalankan lengan LLM. Analisis (H1–H4, Holm) adalah LLMTOOLS-5.
- **Tidak diubah:** simulator, kendala lore, prompt dan teks alat, kalkulator, model surrogate
  dan labelnya (X = 4,8 pp), runner lengan (`src/agents_llm/tool_designer.py`), cara angkut,
  dan setelan dari pilot. Runner membaca setelan dari `results/llmtools/pilot_settings.json`,
  tidak mengetik ulang angkanya.
- Mesin, model, dan Ollama sama dengan pilot: PC Windows, Ollama 0.40.21, `qwen3.5:9b` build
  56671c2ab938 (Fase 0 §3). Runner berhenti jika berbeda.

## 1. Lengan, seed, dan setelan

| Lengan | Alat | Thinking | Seed (`run_seed = 50.000.000 + i × 200.000`) | Run |
|---|---|---|---|---|
| 1 | — | mati | i = 0–49 | 50 |
| 2 | — | nyala | i = 0–49 | 50 |
| 3 | kalkulator | mati | i = 0–49 | 50 |
| 4 | kalkulator | nyala | i = 0–9 | 10 |
| 5 | surrogate | mati | i = 0–49 | 50 |
| 6 | surrogate | nyala | i = 0–9 | 10 |

- Seed turunan seperti Fase 0 §2: evaluasi di loop `run_seed`, validasi `run_seed + 10.000.000`,
  seed LLM `run_seed + iterasi` (semua giliran satu iterasi). Sama dengan baseline, sehingga
  berpasangan per seed.
- Selebihnya seperti LLMTOOLS-3 §1–4: JSON, temperature 0,7, K = 10, maks 5 perubahan, maks 5
  panggilan alat per usulan, umpan balik `sim_lore`, pembacaan balasan ketat.
- **`num_predict` 24.576, `num_ctx` 32.541** (`pilot_settings.json`).
- **Timeout per panggilan: 14.524 detik (±4,0 jam)** (disetujui manusia 2026-12-17).
  Aturan: ceil(1,5 × (`num_predict` / kecepatan generasi paling lambat di pilot, 2,55 token/s
  + bagian non-generasi terlama di pilot, 45 s)). Timeout pilot (7.200 s) akan memotong balasan
  sepanjang `num_predict` pada kecepatan itu (±161 menit).
- Alat: kalkulator; surrogate hanya jika gerbangnya lolos dan file modelnya sama dengan yang
  diuji gerbang (sha256), seperti pilot.

## 2. Blok

- **Blok b = 1, …, 50 ↔ seed i = b − 1.** Blok 1–10 berisi keenam lengan (±25,6 jam per blok);
  blok 11–50 berisi lengan 1, 2, 3, 5 (±10,1 jam per blok). Total ±28 hari (LLMTOOLS-3 §9.4).
- **Urutan lengan dalam blok: 1, 3, 5, 2, 4, 6** (disetujui manusia 2026-12-17).
  Lengan tanpa thinking (cepat) lebih dulu, agar masalah teknis terlihat dalam beberapa jam.
- **Blok dijalankan berurutan**: blok b baru boleh mulai jika artifact blok b − 1 ada. Jadi
  himpunan blok yang selesai selalu 1, …, k, dan semua lengan punya seed yang sama.
- Perintah: `experiments/llmtools/main.py --block b`. Progres disimpan per iterasi di
  `results/llmtools/checkpoints/main/` (tidak di-commit); Ctrl+C aman, perintah yang sama
  melanjutkan (panggilan yang gagal dicatat sebagai interupsi dan diulang dengan seed yang sama).
- Setelah semua run blok selesai: **`results/llmtools/main/block_bb.json`** (JSON ringkas, satu
  baris) berisi record lengkap setiap run, ringkasan teknis, provenance tiap sesi, dan guard.
  Manusia meng-commit dan push setiap artifact blok.
- **Guard** (sama untuk semua blok): versi Ollama, digest model, setelan, isi
  `pilot_settings.json`, sha256 model dan artifact gerbang surrogate, dan versi kode
  (`src/agents_llm`, `src/tools`, `src/surrogate`, `src/simulator`, `src/domain`,
  `src/constraints`, `data`, `experiments/llmtools/main.py`). Runner menolak memulai blok jika
  guard-nya berbeda dari artifact blok yang sudah ada.

## 3. Pemeriksaan harian (hanya teknis)

- `experiments/llmtools/main_status.py` membaca artifact blok dan checkpoint, lalu menampilkan
  per run: status, iterasi, giliran, gagal format (terpotong di batas / sebab lain), panggilan
  alat (sah / tidak sah / tidak dijalankan), interupsi, batas konteks, dan jam; per blok: total
  jam; serta perkiraan sisa waktu.
- **Tidak ditampilkan** (keputusan 2): D, deviasi per sel, `balanced`, lore, alasan berhenti
  "diterima", iterasi terpilih. Log konsol runner juga tanpa angka-angka itu. Artifact tetap
  menyimpannya untuk LLMTOOLS-5.
- **Tanda yang dilaporkan ke manusia** (tanpa tindakan otomatis):
  - interupsi berulang di run yang sama;
  - batas konteks tercapai;
  - gagal format yang **bukan** karena terpotong di `num_predict`;
  - run lebih dari 2 × run pilot terlama dengan mode thinking yang sama
    (thinking 2 × 11,21 jam; tanpa thinking 2 × 0,85 jam).

## 4. Masalah teknis dan pengulangan

- Run yang terputus dilanjutkan dengan perintah yang sama (§2).
- Satu blok boleh diulang dari awal **hanya** karena kesalahan teknis yang disebut manusia
  (misalnya file rusak karena PC mati saat menulis), dicatat di spec ini beserta alasannya;
  **tidak pernah** karena isi hasilnya (CLAUDE.md Aturan 1).
- Perubahan kode atau setelan mengubah guard: runner menolak, manusia memutuskan (keputusan 3).

## 5. Penggabungan

- `experiments/llmtools/main_merge.py`, dijalankan sekali setelah blok 50, menghasilkan
  `results/llmtools/main_runs.json`. Script menolak menggabung jika: ada blok yang hilang, guard
  berbeda antar-blok, lengan atau seed tidak sesuai §1, atau ada run yang tidak lengkap.
- Isinya: record setiap run (lengan, seed, D validasi, lore, iterasi, biaya) untuk LLMTOOLS-5,
  plus sha256 setiap artifact blok.

## 6. Akibat keputusan LLMTOOLS-3 untuk analisis (catatan untuk LLMTOOLS-5)

- Lengan 4 dan 6 hanya punya seed i = 0–9: perbandingan eksploratori yang melibatkannya
  memakai 10 seed itu.
- Amortisasi biaya latih surrogate (Fase 0 §1.4): 10.000 / (50 + 10) run ≈ 167 evaluasi per run,
  bukan 100.

## 7. Di luar cakupan

- Analisis dan figure (LLMTOOLS-5); penulisan (LLMTOOLS-6); baseline (sudah selesai).

## 8. Berhenti dan tanya manusia

- Setelah langkah 2: tinjau kode sebelum blok 1.
- Setelah blok 1: tinjauan teknis menyeluruh sebelum blok 2.
- Setiap ada tanda di §3.
- Setelah blok 50, sebelum penggabungan.
