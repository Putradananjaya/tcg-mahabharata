# FASE IDEAHCI-2 — Eksperimen: LLM Designer vs Pembanding

> **Paper:** IDEA HCI 2027 — LLM sebagai desainer balance untuk TCG Mahabharata.
> **Tenggat submission:** 31 Desember 2026. **Target fase ini selesai:** 22 Desember 2026.
> **Branch:** `ideahci-2027`. Fase sebelumnya: `docs/FASE_IDEAHCI_1_SPEC.md` (SELESAI).
>
> **Aturan di `CLAUDE.md` berlaku penuh**, terutama Aturan 1 (jangan fabrikasi hasil),
> Aturan 3 (ketidakpastian), Aturan 4 (baseline), dan Aturan 5 (keputusan domain).
>
> **Spec ini di-commit sebelum run Fase 2 mana pun.** Rancangan analisis di §4 berfungsi
> sebagai pra-registrasi: tidak boleh diubah setelah ada hasil, kecuali dengan keputusan
> manusia yang dicatat beserta tanggal dan alasannya.
>
> **Keputusan manusia yang sudah diambil (2026-12-05):**
> 1. **Budget:** semua lengan dibandingkan pada budget LLM, yaitu **10 evaluasi simulator**.
>    Pembanding juga dijalankan pada **100 evaluasi** (10× budget LLM).
> 2. **Pembanding:** random search (10 dan 100 evaluasi), random local search (10 dan 100),
>    dan NSGA-II lore-constrained (100). Targetnya sama dengan lengan LLM. Kandidat yang
>    melanggar lore **tidak disimulasikan dan tidak memakan budget**, karena pemeriksaan lore
>    tidak butuh simulasi. Lengan LLM tetap menyimulasikan usulan yang melanggar lore.
>    Ketimpangan ini menguntungkan pembanding dan **harus ditulis di paper**.
> 3. **Batas output LLM `num_predict = 2048`** (Fase 1: 1024). Alasan: di pilot 2, 2 dari 20
>    jawaban terpotong di 1024 token, dan satu-satunya jawaban mode `none` memakai 928 token.
>    Setelan LLM lainnya sama dengan desain v2.
> 4. **10 seed per lengan.** Seed run ke-i = **21.000.000 + i × 1.000.000** (i = 0, …, 9),
>    sama untuk semua lengan sehingga perbandingan bisa dipasangkan per seed. Jumlah seed
>    **tidak ditambah setelah hasil terlihat**.
> 5. **Metrik utama:** deviasi terbesar dari 50% (poin persen) di 6 sel antar-faksi, pada
>    desain terpilih, di validasi akhir 20.000 game per sel. Makin kecil makin baik. Run yang
>    **tidak menghasilkan usulan yang bisa dipakai**, atau yang **desain terpilihnya melanggar
>    lore**, diberi nilai deviasi SMART_START di seed validasi yang sama ("tidak ada
>    perbaikan"). Jumlah kejadiannya dilaporkan terpisah. **Tidak ada run yang dibuang.**
> 6. **Dua hipotesis utama**, dengan koreksi Holm di antara keduanya:
>    H1 `sim_lore` vs `sim`, dan H2 `sim_lore` vs random local search @10.
>    Lima perbandingan lainnya sekunder (§4.3).
> 7. **Versi Python tetap 3.9.6** (numpy 2.0.2), sama dengan artifact Fase 0–1. Ini
>    **penyimpangan dari Aturan 7** (Python 3.11+) yang disengaja demi konsistensi antarfase,
>    dan versinya tercatat di provenance setiap artifact.

## Status: SELESAI (2026-12-06)

| Langkah | Status | Bukti |
|---|---|---|
| 1. Fungsi statistik | selesai | `src/metrics/inference.py`; 35 test di `tests/test_inference.py`, dicocokkan dengan scipy 1.18.1, statsmodels 0.15.0, dan enumerasi langsung |
| 2. Pembanding | selesai | `src/optim/ideahci_baselines.py`; 32 test di `tests/test_ideahci_baselines.py` |
| 3. Runner pembanding | selesai | `experiments/ideahci/exp_phase2_baselines.py`, `configs/ideahci/exp_phase2_baselines.yaml`; protokol bersama di `src/infrastructure/ideahci_phase2.py` (4 test); artifact `results/ideahci/phase2_baselines.json` (commit `6805467`, kode `b61c5eb` untuk semua unit, tanpa perubahan yang belum di-commit, 3,3 jam) |
| 4. Runner LLM | selesai | `experiments/ideahci/exp_phase2_llm.py`, `configs/ideahci/exp_phase2_llm.yaml`; artifact `results/ideahci/phase2_llm.json` (commit `1b637b9`, 31 sesi dengan kode `6bd9ae2` dan model digest `d63f830f28d5`, tanpa perubahan yang belum di-commit) |
| 5. Analisis | selesai | `experiments/ideahci/analyze_phase2.py`, `configs/ideahci/analyze_phase2.yaml`; aturan per run di `src/metrics/phase2_scoring.py` (8 test); artifact `results/ideahci/phase2_analysis.json` dan gambar `figures/ideahci/phase2_*` (commit `545c614`, Python 3.9.6, tanpa perubahan yang belum di-commit) |
| 6. Dokumentasi | selesai | baris Fase IDEAHCI-2 di `CLAIMS_LEDGER.md` ditulis ulang dengan angka persis dari artifact analisis (2026-12-06); tabel ini |

**Hasil (ringkas; angka lengkap di `CLAIMS_LEDGER.md`):** kedua hipotesis utama **tidak didukung**.
H1: `sim_lore` tidak lebih baik dari `sim` (selisih rata-rata +10,14 poin, arah berlawanan, Holm p = 0,168).
H2: `sim_lore` tidak lebih baik dari random local search @10 (+4,18 poin, Holm p = 0,492).
Temuan sekunder yang signifikan: `sim` lebih baik dari `none` (umpan balik simulasi membantu), dan
ketiga pembanding dengan 100 evaluasi lebih baik dari `sim_lore`. Hasil ini dilaporkan apa adanya
(Aturan 1). Arah paper setelah hasil ini adalah keputusan manusia (Aturan 5).

---

## 0. Konteks dan batas fase

- Engine, 18 kendala lore, batas 25 parameter, titik awal `SMART_START`, aturan pemilihan,
  dan loop designer v2 **dibekukan** sesuai akhir Fase 1. Satu-satunya perubahan setelan
  adalah `num_predict` (keputusan 3).
- Artifact Fase 0 dan Fase 1 tidak diubah dan tidak ditimpa.
- Seed dan hasil pilot (20261205) **tidak dipakai** dalam analisis Fase 2. Pilot dipakai untuk
  merancang desain v2, jadi memakainya lagi akan mencampur data perancangan dengan data uji.
- Evaluasi penjelasan (Fase 3) dan penulisan naskah (Fase 4) di luar cakupan.

---

## 1. Protokol yang sama untuk semua lengan

| Unsur | Ketentuan |
|---|---|
| Titik awal | `SMART_START` (lolos ke-18 kendala lore) |
| Satu evaluasi | `evaluate_theta(θ, N_FEEDBACK = 2000, base_seed = run_seed)`: matriks 3×3, 2.000 game per sel |
| Seed evaluasi | sama untuk semua evaluasi dan semua lengan di seed ke-i (common random numbers) |
| Evaluasi titik awal | sekali per run, **gratis untuk semua lengan** (tidak dihitung budget) |
| Budget | jumlah kandidat yang **disimulasikan**, tidak termasuk titik awal; angka budget adalah batas atas |
| Aturan berhenti | sama dengan designer: berhenti begitu ada usulan yang lolos lore dan seimbang (semua 6 sel dalam 50% ± 10 poin) |
| Pemilihan desain akhir | `selection_key` yang sama dengan designer (diimpor, bukan disalin): lolos lore didahulukan, lalu deviasi terbesar paling kecil, lalu `parity_score`, lalu evaluasi paling awal. Dipilih di antara usulan saja, bukan titik awal |
| Validasi akhir | `evaluate_theta(θ_terpilih, N_VALIDATE = 20000, run_seed + 10^7)`, Wilson CI per sel |
| Nilai rujukan | `SMART_START` divalidasi sekali per seed dengan seed validasi yang sama, untuk aturan keputusan 5 |

---

## 2. Lengan

| Lengan | Pembangkit usulan | Budget maksimum |
|---|---|---|
| `none` | LLM, 1 jawaban tanpa revisi | 1 |
| `sim` | LLM, revisi dengan umpan balik simulasi | 10 |
| `sim_lore` | LLM, revisi dengan umpan balik simulasi + pelanggaran lore | 10 |
| `rs@10`, `rs@100` | random search | 10, 100 |
| `rls@10`, `rls@100` | random local search | 10, 100 |
| `nsga2@100` | NSGA-II lore-constrained | 99 (lihat §2.3) |

### 2.1 Lengan LLM

- Loop designer v2 tanpa perubahan, `K_MAX = 10`, `MAX_CHANGES = 5`, model `qwen3.5:9b`
  (digest dicatat saat run), `num_ctx = 12288`, **`num_predict = 2048`**, temperature 0.7,
  `think = false`. Penjaga konteks tetap berlaku (prompt + 2048 ≤ 12288).
- Jawaban yang tidak valid, termasuk yang terpotong, dicatat apa adanya, tanpa perbaikan,
  dan tetap dihitung sebagai putaran.
- Urutan run: **per seed**, ketiga mode untuk seed ke-i diselesaikan sebelum seed ke-(i+1),
  supaya kondisi mesin (suhu, beban) tersebar merata di antara mode.
- Checkpoint per (mode, seed) dan bisa dilanjutkan per sesi, seperti di pilot 2.

### 2.2 Random search (`rs`)

- Setiap kandidat: tiap parameter diambil acak seragam (bilangan bulat) dalam batasnya.
- Kandidat yang melanggar lore diambil ulang, tidak disimulasikan, tidak memakan budget.
  Jumlah pengambilan ulang dicatat.

### 2.3 Random local search (`rls`)

- Antarmukanya sama dengan designer: titik tolak = yang terbaik sejauh ini menurut
  `selection_key` (titik awal termasuk), lalu ubah **k** parameter, dengan k acak seragam di
  {1, …, `MAX_CHANGES` = 5}. Parameter dipilih acak tanpa pengulangan, dan nilai barunya acak
  seragam dalam batas, berbeda dari nilai sekarang.
- Kandidat yang melanggar lore diambil ulang seluruhnya, tanpa simulasi dan tanpa budget.

### 2.4 NSGA-II lore-constrained (`nsga2`)

- Dua objektif yang diminimalkan: deviasi terbesar dari 50% dan `parity_score`.
- Populasi 10: `SMART_START` (memakai evaluasi titik awal yang gratis) + 9 kandidat acak yang
  lolos lore. Lalu 9 generasi × 10 keturunan, sehingga total **99 evaluasi**.
- Operator sama dengan E9 (`src/optim/ga.py`, `src/optim/nsga2.py`): tournament selection,
  uniform crossover, mutasi Gaussian (laju 0,15, simpangan 10% rentang).
- Keturunan yang melanggar lore diambil ulang. Ini setara dengan aturan Deb ketika
  pemeriksaan lore gratis: kandidat yang melanggar selalu kalah dari yang lolos, jadi tidak
  pernah bertahan, dan tidak ada gunanya disimulasikan.
- Desain akhir dipilih dari **semua kandidat yang pernah dievaluasi**, dengan `selection_key`.

### 2.5 Ketentuan teknis pembanding

- Setiap pembanding memakai **generator acak sendiri** (`random.Random`), dengan seed
  `run_seed + offset lengan` (offset di config). Fungsi di `src/optim/ga.py` memakai modul
  `random` global, padahal simulator mereset `random` global di setiap game
  (`seed_everything`), sehingga urutan acaknya akan bergantung pada simulasi. Logika operator
  E9 ditulis ulang di atas generator sendiri, dan logikanya tidak diubah.
- Budget 10 untuk `rs` dan `rls` dibaca dari **10 evaluasi pertama** run 100. Ini identik dengan
  menjalankannya terpisah, karena urutan acak dan titik tolaknya sama. Unit test membuktikannya.
  Validasi akhir @10 dan @100 dijalankan terpisah.
- Pengambilan ulang dibatasi (konstanta di config). Kalau batas tercapai, run berhenti dan
  dicatat, tanpa nilai pengganti.

---

## 3. Perkiraan waktu (dari pilot 2 di Mac)

| Bagian | Per seed | 10 seed |
|---|---|---|
| Lengan LLM (`none`, `sim`, `sim_lore`) | ~36–40 menit | ~6–7 jam |
| Pembanding (`rs@100`, `rls@100`, `nsga2@100` + validasi + rujukan) | ~28 menit | ~4,5–5 jam |

Satu evaluasi ~4,6 detik dan satu validasi akhir ~48 detik. Pembanding tidak memakai Ollama
dan bisa dijalankan tanpa ditunggui. Keduanya dibagi per sesi dan bisa dihentikan dengan Ctrl+C.

---

## 4. Rancangan analisis (pra-registrasi)

### 4.1 Nilai per run

- **Metrik utama** sesuai keputusan 5, termasuk aturan "tidak ada perbaikan".
- **Metrik pendukung:** seimbang atau tidak (semua 6 sel dalam 50% ± 10 poin di validasi
  akhir), desain terpilih lolos lore atau tidak, jumlah evaluasi terpakai, dan untuk lengan
  LLM: jumlah jawaban valid, jawaban terpotong, serta waktu per panggilan.

### 4.2 Per lengan

- Metrik utama: **rata-rata ± 95% CI berbasis distribusi t** (df = n − 1). Fase E9/exp07
  memakai 1,96 × SEM. Dengan n = 10, nilai kritis t (≈ 2,26) lebih tepat dan CI-nya lebih lebar.
- Proporsi seimbang dan lolos lore: Wilson 95% CI. Hanya deskriptif.
- Jumlah run yang terkena aturan "tidak ada perbaikan", per penyebab.

### 4.3 Perbandingan berpasangan (per seed)

Untuk setiap perbandingan: selisih rata-rata dengan 95% CI (t), **uji Wilcoxon signed-rank
dengan p eksak** (seluruh 2^n pola tanda atas peringkat sebenarnya, selisih nol dibuang),
dan effect size rank-biserial r. Uji dua arah.

| # | Perbandingan | Keluarga |
|---|---|---|
| 1 | `sim_lore` vs `sim` (efek umpan balik lore) | **utama (H1)** |
| 3 | `sim_lore` vs `rls@10` (LLM vs desainer tanpa pengetahuan, antarmuka dan budget sama) | **utama (H2)** |
| 2 | `sim` vs `none` (efek umpan balik simulasi) | sekunder |
| 4 | `sim_lore` vs `rs@10` | sekunder |
| 5 | `sim_lore` vs `rls@100` | sekunder |
| 6 | `sim_lore` vs `rs@100` | sekunder |
| 7 | `sim_lore` vs `nsga2@100` | sekunder |

- Koreksi **Holm** dengan α = 0,05, terpisah untuk keluarga utama (2 uji) dan keluarga
  sekunder (5 uji). Temuan sekunder ditulis sebagai temuan pendukung.
- Untuk 10 pasangan tanpa seri, p eksak dua arah ≤ 0,025 butuh W ≤ 5, dan ≤ 0,05 butuh W ≤ 8.
  Selisih yang nyata tapi tidak konsisten antar-seed bisa tidak signifikan. Hal ini harus
  dilaporkan apa adanya.
- Tidak signifikan **tidak** berarti setara. Paper tidak boleh mengklaim kesetaraan, karena
  tidak ada uji ekuivalensi.

### 4.4 Gambar (dibuat script dari `results/`)

1. Metrik utama per lengan: titik per seed, ditambah rata-rata ± 95% CI.
2. Deviasi terbaik sejauh ini (evaluasi dalam loop, 2.000 game per sel) terhadap jumlah
   evaluasi, rata-rata antar-seed per lengan. Diberi label bahwa nilai ini berasal dari
   evaluasi dalam loop, bukan validasi akhir.

---

## 5. Langkah kerja

### Langkah 1 — Fungsi statistik

Di `src/metrics/`: Wilcoxon signed-rank dengan p eksak, CI berbasis distribusi t, dan koreksi
Holm. Fungsi Wilcoxon lama (pendekatan normal) tidak diubah, karena dipakai exp07 dan E9.

**Acceptance:** unit test terhadap nilai referensi yang diketahui (Aturan 7), misalnya
t₀.₉₇₅ dengan df = 9 ≈ 2,2622, p eksak untuk n = 10 dengan W = 0, 5, dan 8, contoh Holm dari
literatur, serta kasus seri dan selisih nol.

### Langkah 2 — Pembanding

`src/optim/ideahci_baselines.py` untuk `rs`, `rls`, dan `nsga2`, sesuai §2.2–2.5.

**Acceptance** (unit test dengan evaluator fixture):
- kandidat yang melanggar lore tidak pernah dievaluasi
- jumlah evaluasi tepat sama dengan budget (`nsga2`: 99)
- 10 evaluasi pertama run 100 identik dengan run budget 10
- hasilnya sama walaupun `random` global diubah di antara evaluasi
- seed yang sama menghasilkan run yang sama
- pemilihan memakai `selection_key` designer

### Langkah 3 — Runner pembanding

`experiments/ideahci/exp_phase2_baselines.py` + `configs/ideahci/exp_phase2_baselines.yaml`
→ `results/ideahci/phase2_baselines.json`. Isinya `rs`, `rls`, dan `nsga2` untuk 10 seed,
validasi @10 dan @100, serta nilai rujukan `SMART_START` per seed. Ada checkpoint per
(lengan, seed), provenance lengkap, dan bisa dilanjutkan per sesi.

**Berhenti dan tunjukkan** hasilnya sebelum Langkah 4.

### Langkah 4 — Runner LLM

`experiments/ideahci/exp_phase2_llm.py` + `configs/ideahci/exp_phase2_llm.yaml`
→ `results/ideahci/phase2_llm.json`. Isinya 3 mode × 10 seed, urutan per seed (§2.1),
dengan checkpoint per (mode, seed).

**Berhenti dan tunjukkan** hasilnya sebelum Langkah 5.

### Langkah 5 — Analisis

`experiments/ideahci/analyze_phase2.py` + config → `results/ideahci/phase2_analysis.json`
dan gambar di `figures/ideahci/`. Script ini hanya membaca dua artifact di atas, tanpa
simulasi dan tanpa angka yang di-hardcode.

**Berhenti dan tunjukkan** hasilnya ke manusia.

### Langkah 6 — Dokumentasi

- Baris `planned` di `CLAIMS_LEDGER.md` untuk H1, H2, dan perbandingan sekunder, ditambahkan
  di Langkah 1. Statusnya diperbarui ke `verified` atau `retracted` setelah Langkah 5,
  apa pun arah hasilnya.
- Tabel status di spec ini.

---

## 6. Butir terbuka

Tidak ada. Satu-satunya butir di draf (versi Python) diputuskan manusia pada 2026-12-05:
tetap 3.9.6 (keputusan 7).

---

## 7. Di luar cakupan fase ini

- Evaluasi penjelasan atau rationale LLM (Fase 3) dan penulisan naskah (Fase 4)
- Perubahan aturan simulator, kendala lore, aturan pemilihan, atau loop designer
- Menambah seed, lengan, atau perbandingan setelah hasil terlihat
