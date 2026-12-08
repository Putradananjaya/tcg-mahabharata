# FASE LLMTOOLS-2 — Surrogate Baru: Data, Seleksi Model, Gerbang Validasi

> **Artikel:** studi lanjutan "LLM + alat prediksi" (`docs/FASE_LLMTOOLS_0_SPEC.md` §1.4).
> **Branch:** `llm-tools`. Fase sebelumnya: LLMTOOLS-1 (selesai).
>
> **Aturan di `CLAUDE.md` berlaku penuh**, terutama Aturan 1 (jangan fabrikasi hasil;
> hasil negatif dilaporkan apa adanya), Aturan 2 (reproducibility), Aturan 4 (baseline),
> dan Aturan 7 (unit test terhadap nilai referensi).
>
> **Spec ini di-commit sebelum data surrogate dibangkitkan.** Gerbang (§5) dikunci di sini
> dan **diuji sekali saja**; data uji tidak pernah dipakai melatih atau memilih model.
>
> **Keputusan yang sudah dikunci di Fase 0 (2026-12-07):** data latih 10.000 desain ×
> 2.000 game/sel (80% jalan acak dari θ0, 1–10 langkah, tiap langkah mengubah 1–5 parameter;
> 20% acak seragam; desain pelanggar lore ikut; desain yang sama dengan data uji dibuang);
> seleksi GB vs MLP ensemble lewat 5-fold CV pada data latih, kriteria MAE D, seri → GB;
> gerbang tiga syarat; jika gagal, lengan 5–6 tidak dijalankan dan H2 gugur.
>
> **Keputusan manusia (2026-12-08), setelah audit `src/surrogate/` dan data uji:**
> 1. **Target = win rate 6 sel antar-faksi**; D̂ dihitung dari prediksi itu:
>    D̂ = maks |ŵ − 50| (pp). Satu model; D̂ selalu konsisten dengan tabel sel.
> 2. **Prediktor konstan pembanding** di syarat gerbang (1) = **median D data latih**,
>    dipakai sebagai tebakan D untuk setiap desain uji.
> 3. **Data uji = 193 desain berbeda.** Dari 198 usulan LLM yang bisa dipakai di paper lama,
>    5 punya θ yang sama persis dengan usulan lain; tiap desain dipakai sekali.
> 4. **Seed:** pembangkit desain `random.Random(90.000.000)`; evaluasi desain latih ke-k
>    (k = 0…9.999) dengan seed `300.000.000 + k × 20.000`; simulasi ulang desain uji ke-j
>    (j = 0…192, urut kemunculan pertama di `results/ideahci/phase2_llm.json`) dengan seed
>    `600.000.000 + j × 200.000`. **Seed berbeda per desain** (bukan common random numbers).
> 5. **Grid hyperparameter kecil**, dikunci di sini, dipilih hanya lewat 5-fold CV pada data
>    latih (§4).
>
> **Keputusan manusia (2026-12-08), setelah langkah 2:** 6. grid **tetap** seperti §4. Pada data uji
> sintetis, MLP repo dengan setelan `exp06` (learning rate 0,03, 2.500 epoch) hampir tidak bergerak
> dari 50%, sehingga kedua kandidat MLP kemungkinan kalah dari GB; hal ini dilaporkan di paper,
> tanpa menambah pilihan tuning baru.

## Status

| Langkah | Status | Bukti |
|---|---|---|
| 1. Spec ini | selesai | commit spec |
| 2. Kode + unit test (§2–6), tanpa run panjang | selesai, menunggu tinjauan manusia (§8) | `src/surrogate/llmtools_data.py`, `src/surrogate/llmtools_models.py`, `src/metrics/rank_correlation.py`, `src/tools/surrogate_tool.py`, `experiments/llmtools/surrogate_{data,cv,gate}.py` |
| 3. Data latih: 10.000 desain × 2.000 game/sel (§2) | selesai | `results/llmtools/surrogate_train_data.json` (PC, 4 proses; 16,67 jam CPU simulasi) |
| 4. Data uji: 193 desain × 20.000 game/sel (§3) | selesai | `results/llmtools/surrogate_test_data.json` (193 desain, 198 usulan) |
| 5. Seleksi model: 5-fold CV, 6 kandidat (§4) | belum | — |
| 6. CLAIMS_LEDGER: baris gerbang berstatus `planned` **sebelum** gerbang | selesai | bagian LLMTOOLS-2 di `CLAIMS_LEDGER.md` |
| 7. Model final + gerbang, sekali (§5) | belum | — |

---

## 0. Konteks dan batas fase

- Engine, kendala lore, `BOUNDS`, `SMART_START` tidak diubah (`data` @ `bbbf2bb`, sama dengan
  paper lama dan data uji).
- Surrogate lama (`results/exp06_surrogate_validation.json`, engine lama) **tidak dipakai
  ulang**; hanya kode modelnya (`src/surrogate/`).
- Teks surrogate untuk LLM (§6) dibuat di fase ini, tetapi baru dipakai oleh runner di
  LLMTOOLS-3, dan **hanya jika gerbang lolos**.
- Simulasi panjang boleh dibagi antara PC dan Mac (cek lintas platform di Fase 0 lolos):
  setiap desain punya seed sendiri, sehingga hasilnya tidak bergantung pada mesin atau
  jumlah proses paralel.

---

## 1. Definisi

- **Sel**: 6 sel antar-faksi (off-diagonal) `ROW_vs_COL` dari `evaluate_theta`, sama dengan
  yang dilihat LLM di umpan balik (`src/agents_llm/prompts.py` `_matchup_lines`).
- **D** = `max_cell_deviation_pp` (deviasi terbesar dari 50% di 6 sel, pp).
- **Input model**: 25 parameter θ, dinormalisasi dengan mean dan SD data latih
  (seperti `exp06`); untuk CV, mean dan SD dihitung dari fold latih saja.
- **Output model**: 6 win rate dalam persen (0–100). D̂ dihitung dari 6 prediksi itu.

---

## 2. Data latih (langkah 3)

- 8.000 desain jalan acak dari θ0 = `SMART_START`: jumlah langkah uniform {1, …, 10}; setiap
  langkah = `local_move` milik rls (`src/optim/ideahci_baselines.py`): 1–5 parameter, masing-
  masing ke nilai lain yang uniform di dalam `BOUNDS`. 2.000 desain acak seragam
  (`random_theta`). Urutan pembangkitan: 8.000 jalan acak dulu, lalu 2.000 seragam.
- Desain yang sama persis dengan salah satu dari 193 desain uji, atau dengan desain latih
  sebelumnya, **dibuang dan diambil ulang** dari pembangkit yang sama, sampai ada 10.000
  desain berbeda. Jumlah yang dibuang dicatat di artifact.
- Setiap desain dievaluasi dengan `evaluate_theta(θ, 2000, 300.000.000 + k × 20.000)`.
  Satu evaluasi memakai 18.009 seed game; jarak 20.000 mencegah tumpang tindih. Seluruh blok
  (300.000.000–499.998.008) tidak bersinggungan dengan seed lain di repo.
- Runner mendukung beberapa proses paralel dan rentang indeks k (supaya bisa dibagi antar
  mesin), checkpoint per potongan, dan langkah penggabungan yang memeriksa bahwa setiap k
  ada tepat sekali. Waktu per desain dicatat (biaya latih, Fase 0 §1.4).
- Artifact: `results/llmtools/surrogate_train_data.json`: θ, jumlah menang dan n per sel
  (9 sel), D, seed, sumber (jalan acak/seragam, jumlah langkah), lore feasible, waktu.

## 3. Data uji (langkah 4)

- 193 desain berbeda dari usulan `usable` di `results/ideahci/phase2_llm.json`, urut
  kemunculan pertama (mode, seed, iterasi seperti tersimpan). Daftar asal setiap desain
  (termasuk 5 duplikat) dicatat di artifact.
- Setiap desain dievaluasi dengan `evaluate_theta(θ, 20000, 600.000.000 + j × 200.000)`
  (180.009 seed game per desain).
- Artifact: `results/llmtools/surrogate_test_data.json`. **Tidak dibaca** oleh langkah 5.

## 4. Seleksi model (langkah 5)

Enam kandidat, dikunci sekarang:

| Kandidat | Model | Setelan |
|---|---|---|
| gb_60_d3 | `GradientBoostingBaseline` | 60 pohon, learning rate 0,1, kedalaman 3 (setelan `exp06`) |
| gb_60_d5 | `GradientBoostingBaseline` | 60 pohon, 0,1, kedalaman 5 |
| gb_300_d3 | `GradientBoostingBaseline` | 300 pohon, 0,1, kedalaman 3 |
| gb_300_d5 | `GradientBoostingBaseline` | 300 pohon, 0,1, kedalaman 5 |
| mlp_h16 | `MLPEnsemble` | 5 anggota, 25-16-6, 2.500 epoch, learning rate 0,03 (setelan `exp06`) |
| mlp_h64 | `MLPEnsemble` | 5 anggota, 25-64-6, 2.500 epoch, learning rate 0,03 |

- 5-fold CV pada 10.000 desain latih; pembagian fold dengan `numpy.random.default_rng(90.000.001)`.
- Kriteria: **MAE D** (|D̂ − D| rata-rata atas semua prediksi out-of-fold). MAE per sel
  dilaporkan juga, tetapi tidak menentukan.
- Pemenang = MAE D terendah. Jika sama persis dengan kandidat MLP: GB menang; antar-GB:
  pohon lebih sedikit, lalu kedalaman lebih kecil.
- Artifact: `results/llmtools/surrogate_cv.json`, termasuk waktu latih per kandidat.

## 5. Model final dan gerbang (langkah 7, sekali)

- Model pemenang dilatih ulang pada **seluruh** 10.000 desain latih; parameter model dan
  sha256-nya disimpan (`results/llmtools/surrogate_model.*`).
- Prediksi untuk 193 desain uji; D = hasil simulasi ulang 20.000 game/sel (§3).
- **Lolos jika ketiganya terpenuhi:**
  1. galat absolut surrogate |D̂ − D| lebih kecil daripada galat prediktor konstan
     |median D latih − D|: uji Wilcoxon signed-rank eksak dua arah berpasangan per desain
     (`src/metrics/inference.py`), **p < 0,05 dan median selisih galat < 0**;
  2. **MAE D ≤ 5 pp**;
  3. **Spearman(D̂, D) ≥ 0,7** (fungsi baru dengan rank rata-rata untuk nilai sama, diuji
     terhadap nilai referensi).
- Dilaporkan juga: MAE per sel, galat prediktor konstan, korelasi, sebaran galat, dan n.
- **Jika gagal:** lengan 5 dan 6 tidak dijalankan, H2 gugur, desain turun ke 2 × 2, dan
  hasilnya dilaporkan sebagai hasil negatif (Fase 0 §1.4). Gerbang **tidak diulang** dengan
  model, data, atau setelan lain.
- **X** untuk label surrogate (§6) = MAE D di gerbang, dibulatkan 1 desimal.
- Artifact: `results/llmtools/surrogate_gate.json`.

## 6. Teks surrogate untuk LLM (antarmuka LLMTOOLS-1)

Surrogate menjadi alat `surrogate` dengan antarmuka yang sama dengan kalkulator
(`src/tools/interface.py`): input ≤ 5 perubahan terhadap jangkar, tanpa cek lore. Teksnya:

```
SURROGATE MODEL (prediction, mean error +/- X pp on held-out designs). Values: anchor -> candidate.
Predicted win rate:
- SATWIKA vs RAJASIKA: 62.1% -> 55.3%
- ... (6 lines, same order as the measured feedback)
Predicted largest deviation from 50%: 24.6 -> 12.3 points.
```

Angka di contoh ini hanya tata letak, bukan hasil. X diisi dari artifact gerbang.

---

## 7. Perkiraan waktu (perencanaan)

- Data latih: ±8,3–10,2 jam di Mac dengan satu proses (Fase 0); PC sekitar 1,17× (cek lintas
  platform). Dengan beberapa proses paralel, lebih singkat.
- Data uji: ±1,8 jam di Mac dengan satu proses.
- Seleksi model: ±20–30 menit; gerbang: beberapa menit.

## 8. Berhenti dan tanya manusia

- Setelah langkah 2: tinjau kode dan tes sebelum run panjang dimulai.
- Setelah langkah 5: tunjukkan hasil CV sebelum gerbang.
- Setelah langkah 7: laporkan hasil gerbang apa adanya; keputusan desain 3 × 2 atau 2 × 2
  mengikuti aturan di §5, bukan dirundingkan ulang.
