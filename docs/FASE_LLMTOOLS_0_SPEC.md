# FASE LLMTOOLS-0 — Perencanaan Studi Lanjutan: LLM + Alat Prediksi

> **Artikel:** studi lanjutan dari paper IDEA HCI 2027 ("A Pre-Registered Evaluation of a
> Local Large Language Model as a Lore-Aware Balance Designer for a Mahabharata Card Game").
> Pertanyaannya: apakah LLM lokal yang diberi **alat prediksi** (dan/atau mode thinking)
> menyeimbangkan TCG Mahabharata lebih baik daripada tanpa alat dan daripada random search.
> **Venue dan tenggat:** belum ditentukan (ditunda oleh manusia, 2026-12-07).
> **Branch:** `llm-tools`. Fase sebelumnya: `docs/FASE_IDEAHCI_3_SPEC.md` (paper lama, selesai).
>
> **Aturan di `CLAUDE.md` berlaku penuh**, terutama Aturan 1 (jangan fabrikasi hasil),
> Aturan 3 (ketidakpastian), Aturan 4 (baseline), dan Aturan 5 (keputusan domain).
>
> **Spec ini di-commit sebelum run studi lanjutan mana pun.** Desain di §1 dan rencana uji di
> §1.5 berfungsi sebagai pra-registrasi: tidak boleh diubah setelah ada hasil, kecuali dengan
> keputusan manusia yang dicatat beserta tanggal dan alasannya.
>
> **Catatan:** `docs/IMPLEMENTATION_PLAN.md` yang dirujuk `CLAUDE.md` tidak ada di repo
> (lihat juga `docs/STATUS_REPORT.md` bagian 0). Urutan fase studi ini diusulkan di §6 dan
> berlaku setelah disetujui manusia.

## Status

| Langkah | Status | Bukti |
|---|---|---|
| 1. Kunci desain studi (§1) | selesai | keputusan manusia 2026-12-07 |
| 2. Daftar seed (§2) | selesai | keputusan manusia 2026-12-07 |
| 3. Mesin dan lingkungan (§3) | selesai | keputusan manusia 2026-12-07; pengukuran §3.3 |
| 4. Cek lintas platform simulator (§4) | selesai, PASS | `results/llmtools/check_cross_platform.json` (commit `e3f9dbf`) |
| 5. Analisis daya uji sebagai script (§5) | belum | — |
| 6. CLAIMS_LEDGER | sebagian | entri Diagnostics untuk Langkah 4 |

---

## 0. Konteks dan batas fase

- Fase 0 hanya **keputusan dan persiapan**. Kalkulator mekanik, surrogate baru, runner
  6 lengan, pilot, dan eksperimen utama **tidak** dibangun atau dijalankan di fase ini.
- Simulator, 18 kendala lore (`src/constraints/lore.py`), `SMART_START`, dan `BOUNDS`
  **tidak diubah** (Aturan 5.4). Engine sama dengan paper lama (`data` @ `bbbf2bb`).
- Semua output baru dipisah: script `experiments/llmtools/`, config `configs/llmtools/`,
  hasil `results/llmtools/`, figure `figures/llmtools/`. Checkpoint tidak di-commit.
- Paper lama dan artikel IJ-AI (belum disubmit, jangan disitasi) tidak boleh tersentuh:
  tidak ada artifact di `results/ideahci/` yang ditimpa.

---

## 1. Desain studi (keputusan manusia 2026-12-07)

### 1.1 Arah dan model

1. **Arah:** LLM diberi alat prediksi, ditambah mode thinking sebagai faktor kedua.
2. **Model tetap `qwen3.5:9b` lokal via Ollama.** Model yang lebih besar tidak muat di mesin
   16 GB (Qwen3.5 27B ±17 GB, 35B-A3B ±22 GB; tidak ada ukuran 14B). Model via API tidak dipakai.
   Build model yang dipakai: §3.2.

### 1.2 Dua alat, antarmuka sama persis

- **Kalkulator mekanik deterministik:** per matchup, jumlah pukulan sampai KO dan giliran
  tiap serangan mulai terjangkau. Tidak memakai simulator.
- **Surrogate baru**, dilatih ulang di engine sekarang (surrogate lama ditolak:
  `docs/FASE_IDEAHCI_1_SPEC.md` keputusan 1).
- **Interaktif:** di tiap iterasi LLM boleh memanggil alat **maks 5 kali** untuk menguji calon
  desain sebelum mengajukan usulan final. Hanya usulan final yang dievaluasi simulator.
  Panggilan alat tidak dihitung sebagai anggaran evaluasi simulator.
- **Output alat ke LLM:** format "sebelum vs sesudah" (desain jangkar dan desain calon
  berdampingan), tabel yang sama untuk kedua alat. Kalkulator: pukulan-sampai-KO dan giliran
  serangan terjangkau per matchup. Surrogate: prediksi win rate per sel dan prediksi D, dengan
  label "prediksi, galat rata-rata ± X pp" (X = MAE terukur di gerbang §1.4).

### 1.3 Desain faktorial 3 × 2 = 6 lengan LLM

| Alat | Thinking mati | Thinking nyala |
|---|---|---|
| Tanpa alat (kontrol, setara `sim_lore` paper lama) | 1 | 2 |
| Kalkulator mekanik | 3 | 4 |
| Surrogate baru | 5 | 6 |

- Lengan "dua alat sekaligus" ditolak.
- Lengan kontrol **dijalankan ulang dalam batch yang sama**; hasil paper lama tidak dipakai.
- **Pengaturan lain sama dengan paper lama** (`docs/FASE_IDEAHCI_2_SPEC.md`): temperature 0,7;
  K = 10 usulan; maks 5 perubahan per usulan; umpan balik simulasi + lore; 2.000 game/sel di
  loop dan 20.000 game/sel di validasi; common random numbers; jangkar dengan aturan kelayakan
  Deb; 18 kendala lore; θ0 = `SMART_START`; aturan run gagal/melanggar lore sama.
  **Kecuali** build model (§3.2), serta `num_ctx`, `num_predict`, dan format tool calling yang
  ditetapkan dari pilot (§1.6).
- **Baseline** dijalankan ulang untuk 45 seed: rs@10/100, rls@10/100, nsga2@100.

### 1.4 Surrogate baru

- **Data latih:** 10.000 desain × 2.000 game/sel. Campuran 80% jalan acak dari θ0 (1–10
  langkah; tiap langkah mengubah 1–5 parameter) + 20% acak seragam atas seluruh rentang.
  Desain yang melanggar lore tetap ikut. Desain yang sama persis dengan data uji dibuang.
- **Seleksi model:** gradient boosting vs MLP ensemble yang ada di repo, 5-fold CV hanya pada
  data latih, kriteria MAE D; seri → gradient boosting.
- **Gerbang validasi** (dikunci sebelum pelatihan; diuji **sekali saja**). Lolos jika ketiganya
  terpenuhi: (1) galat absolut D lebih kecil daripada prediktor konstan, signifikan (Wilcoxon
  berpasangan per desain, p < 0,05); (2) MAE D ≤ 5 pp; (3) Spearman(prediksi, D) ≥ 0,7.
  Data uji: 198 usulan LLM yang bisa dipakai dari paper lama, disimulasikan ulang
  20.000 game/sel; tidak boleh dipakai melatih.
- **Jika gagal:** lengan 5 dan 6 tidak dijalankan, H2 gugur dan dilaporkan sebagai hasil
  negatif, desain turun ke 2 × 2.
- **Biaya latih** dilaporkan terpisah dan diamortisasi: 10.000 / (45 seed × 2 lengan) ≈ 111
  evaluasi per run (≈ 121 dengan 10 evaluasi run itu sendiri), sehingga lengan surrogate
  dibandingkan secara eksploratori dengan baseline @100. Keterbatasan: angka amortisasi
  bergantung pada jumlah run.

### 1.5 Hipotesis konfirmatori dan analisis

Metrik: **D** = deviasi terbesar dari 50% (pp) di 6 sel antar-faksi pada validasi
20.000 game/sel. Uji: **Wilcoxon signed-rank eksak dua arah**, berpasangan per seed;
**Holm α = 0,05** atas 4 uji (3 uji jika H2 gugur). Efek minimum yang berarti (SESOI): **10 pp**.

| | Perbandingan | Pertanyaan |
|---|---|---|
| H1 | lengan 3 vs lengan 1 | apakah kalkulator membantu? |
| H2 | lengan 5 vs lengan 1 | apakah surrogate membantu? |
| H3 | lengan 2 vs lengan 1 | apakah thinking membantu? |
| H4 | lengan 3 vs rs@10 | apakah LLM + kalkulator mengalahkan random search beranggaran sama? |

Eksploratori/deskriptif: kalkulator vs surrogate, interaksi alat × thinking, lengan 4 dan 6,
perbandingan dengan rls, nsga2, rs@100.

### 1.6 Pilot (sebelum eksperimen utama)

- Lengan 2, 3, 4; **2 seed pilot** (§2) di luar 45 seed utama; K = 10.
- Ukur: panjang output thinking, prompt terpanjang, waktu per panggilan, tingkat gagal format
  tool calling (bawaan Ollama vs JSON).
- **Aturan penetapan (dikunci):** `num_predict` = output terpanjang × 1,5 dibulatkan ke atas;
  `num_ctx` = prompt terpanjang × 1,5 dibulatkan ke atas; format tool calling = yang tingkat
  gagalnya lebih rendah.
- Data pilot tidak masuk analisis; dilaporkan hanya sebagai pilot. Pilot dijalankan di mesin
  yang sama dengan eksperimen utama (§3.1).

---

## 2. Seed (keputusan manusia 2026-12-07)

Ditetapkan sebelum run apa pun dan **tidak ditambah setelah hasil terlihat**.

- **45 seed utama:** `run_seed = 50.000.000 + i × 200.000`, i = 0, …, 44
  (50.000.000 … 58.800.000). Sama untuk keenam lengan LLM dan semua baseline.
- **2 seed pilot:** 70.000.000 dan 70.200.000.
- Turunan mengikuti kode paper lama tanpa perubahan: evaluasi di loop = `run_seed`;
  validasi = `run_seed + 10.000.000` (`VALIDATION_SEED_OFFSET`); seed LLM = `run_seed + iterasi`;
  baseline `run_seed + rng_offset` (1/2/3).
- **Alasan jarak 200.000 (bukan 1.000.000 seperti paper lama):** dengan offset validasi
  10.000.000 dan jarak 1.000.000, seed run ke-(i+10) sama dengan seed validasi run ke-i
  (35 pasangan untuk 45 seed), sehingga game validasi satu run mengulang game di loop run lain.
  Satu evaluasi memakai 9 × (n + 1) seed game: 18.009 di loop, 180.009 di validasi. Dengan
  jarak 200.000 tidak ada rentang yang tumpang tindih, juga tidak dengan paper lama
  (21–40,2 juta) dan pilot desain (20.261.205). Kode tidak perlu diubah.
- **Seed data latih dan data uji surrogate** ditetapkan di spec fase surrogate, dari blok di
  luar semua rentang di atas.

---

## 3. Mesin dan lingkungan (keputusan manusia 2026-12-07)

### 3.1 Pembagian kerja

- **Keenam lengan LLM dan pilot dijalankan di satu mesin: PC Windows** (Intel Core
  i5-7400, 4 inti; RAM 16 GB DDR4-2133; NVIDIA GeForce GTX 1050 Ti; Windows 11). Lengan LLM
  tidak boleh dipindah antar-mesin, baik per lengan maupun di tengah run. Runner paper lama
  sudah menolak melanjutkan checkpoint dengan digest model lain
  (`experiments/ideahci/exp_phase2_llm.py`); runner studi ini wajib menjaga hal yang sama,
  ditambah versi Ollama.
- **Pekerjaan simulator saja** (baseline, data latih dan data uji surrogate) boleh dibagi
  antara PC dan Mac, karena cek §4 lolos di PC. Mesin lain yang ikut harus lolos cek yang sama
  lebih dulu.
- Operasional 24 jam: sleep dan hibernasi mati selama tersambung listrik; Windows Update
  ditunda selama run; **Ollama tidak di-update** selama pilot dan eksperimen utama.

### 3.2 Build model (perubahan dari paper lama)

Paper lama memakai `qwen3.5:9b` versi MLX di Mac (format safetensors, kuantisasi **nvfp4**,
runner `mlx`, digest `d63f830f28d5…`; `results/ideahci/phase2_llm.json`). Versi MLX hanya
berjalan di Apple Silicon. Di PC, tag yang sama menyajikan build **GGUF Q4_K_M** (9,0B
parameter, runner `llamacpp`, ID `56671c2ab938`, Ollama **0.40.21**). Konsekuensi:

- Perbandingan antar-lengan tetap adil karena semua lengan, termasuk kontrol, memakai build
  yang sama di mesin yang sama.
- Hasil studi ini **tidak setara-model** dengan paper lama dan tidak boleh digabung dengannya.
  Paper wajib menyebut build, kuantisasi, runner, dan versi Ollama dari artifact.
- Opsi yang tidak diset runner berasal dari Modelfile build ini (`ollama show`):
  `presence_penalty 1.5`, `top_k 20`, `top_p 0.95`. Runner studi ini wajib mencatat opsi efektif
  di artifact.

### 3.3 Pengukuran kecepatan (perkiraan perencanaan, bukan klaim)

Request terpanjang paper lama (`sim_lore`, seed 30.000.000, iterasi 10; 5.247 token prompt;
sha256 prompt cocok dengan yang tersimpan) dikirim sekali ke PC dengan pengaturan paper lama
(`experiments/llmtools/measure_ollama_speed.ps1`). Keluaran konsol, belum disimpan sebagai
artifact:

| | PC | Mac (request sama, tersimpan) |
|---|---|---|
| Waktu tanpa load | 175,1 s | 128,2 s |
| Memproses prompt | 164,6 tok/s | 68,0 tok/s |
| Generasi | 3,44 tok/s | 8,75 tok/s |
| CPU/GPU (`ollama ps`, `num_ctx` 12288) | 74% / 26% | — |

Diterapkan ke jumlah token 30 run paper lama: bagian LLM per run ±0,36 jam di PC vs 0,17 jam
di Mac (±2,1×). Pilot (§1.6) menggantikan angka ini dengan artifact.

### 3.4 Python

**Python 3.12** di PC (Aturan 7: 3.11+), library sesuai `requirements.txt` (numpy 2.0.2).
venv lama di Mac (3.9.6) menyimpang dari Aturan 7; hasil paper lama tidak terpengaruh.
Angka desimal bisa berbeda di digit terakhir antar-platform (Apple Silicon vs x86-64);
`tests/test_winrate.py` kini memakai toleransi (commit `801761e`).

---

## 4. Cek lintas platform simulator (selesai, PASS)

`experiments/llmtools/check_cross_platform.py` (config `configs/llmtools/check_cross_platform.yaml`)
menjalankan ulang seed 21.000.000 paper lama (referensi `SMART_START`, rs, rls, nsga2) dengan
fungsi runner lama tanpa perubahan, lalu membandingkan setiap nilai dengan
`results/ideahci/phase2_baselines.json` (dibuat di Mac): bilangan bulat, boolean, dan teks harus
sama persis; desimal dalam toleransi 1e-9.

Hasil di PC (`results/llmtools/check_cross_platform.json`, commit `e3f9dbf`, Python 3.12.10):
**0 ketidakcocokan di keempat unit**; selisih desimal terbesar 4,4e-16. Waktu: 24,7 menit
(Mac 21,1 menit).

---

## 5. Langkah 5 — Analisis daya uji sebagai script (belum)

Analisis daya uji untuk 45 seed dijalankan di notebook sesi 2026-12-07, belum di repo.
Wajib dijadikan **script + config + artifact** (Aturan 2):
`experiments/llmtools/power_analysis.py`, `configs/llmtools/power_analysis.yaml`,
`results/llmtools/power_analysis.json`.

- Sumber: `results/ideahci/phase2_analysis.json` (`per_run`, `max_cell_deviation_pp`).
- Metode: selisih berpasangan per seed paper lama, dipusatkan, di-resample dengan smoothed
  bootstrap (bandwidth Silverman, variansi dipertahankan), digeser 10 pp (SESOI);
  Wilcoxon eksak dua arah; 20.000 ulangan per sel; ambang α/4 = 0,0125 (batas bawah daya Holm).
  Model normal sebagai pembanding.
- Sebaran: `sim_lore − sim` untuk H1–H3; `sim_lore − rs@10` untuk H4; `sim − rs@10` sebagai
  pembanding. Seed: 10, 20, 30, 40, 45, 50.
- Fungsi Wilcoxon eksak (jika ditulis sendiri) wajib diuji terhadap nilai referensi
  (Aturan 7). Angka notebook (daya ±0,80 untuk H1–H3 dan ±0,90 untuk H4 pada 45 seed) **tidak
  dipakai** sebelum ada artifact.
- Keterbatasan yang harus ditulis: SD diperkirakan dari 10 seed saja; lengan alat mungkin
  punya sebaran berbeda.

**Acceptance:** artifact ada dan mencatat seed, commit, versi library, timestamp; tabel daya
per jumlah seed dicetak.

---

## 6. Usulan urutan fase (perlu persetujuan manusia)

| Fase | Isi | Mesin |
|---|---|---|
| LLMTOOLS-0 | spec ini, cek lintas platform, analisis daya uji | PC |
| LLMTOOLS-1 | kalkulator mekanik + antarmuka alat bersama; unit test terhadap nilai yang dihitung tangan | — |
| LLMTOOLS-2 | data latih surrogate (±8–10 jam), simulasi ulang 198 data uji (±1,8 jam), seleksi model 5-fold CV, gerbang (sekali) | PC/Mac |
| LLMTOOLS-3 | runner 6 lengan (alat interaktif, thinking) + pilot; penetapan `num_ctx`, `num_predict`, format tool calling | PC |
| LLMTOOLS-4 | eksperimen utama (45 seed × 6 atau 4 lengan) + baseline 45 seed (±14 jam) | PC (LLM), PC/Mac (baseline) |
| LLMTOOLS-5 | analisis pra-registrasi (H1–H4, Holm), figure dari script | — |
| LLMTOOLS-6 | penulisan; venue dan tenggat ditentukan manusia | — |

Perkiraan waktu bagian LLM lengan 1, 3, 5 di PC: ±49 jam (proyeksi §3.3), **belum termasuk**
panggilan alat di lengan 3 dan 5 (hingga 6 panggilan LLM per iterasi), simulasi, dan lengan
thinking (2, 4, 6), yang baru diketahui dari pilot.

---

## 7. Di luar cakupan fase ini

- Implementasi kalkulator, surrogate, runner, pilot, eksperimen utama.
- Perubahan simulator, kendala lore, `BOUNDS`, `SMART_START`.
- Pengecekan PDF final dan rapikan referensi Zotero paper lama.

---

## 8. Berhenti dan tanya manusia

- Venue dan jadwal artikel (ditunda).
- Persetujuan urutan fase §6.
- Blok seed untuk data surrogate (spec LLMTOOLS-2).
- `CLAUDE.md` masih merujuk `docs/IMPLEMENTATION_PLAN.md` (tidak ada) dan spec aktif
  `docs/FASE_E9_SPEC.md`: apakah rujukan itu diperbarui ke spec ini.
