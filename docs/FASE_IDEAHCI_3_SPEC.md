# FASE IDEAHCI-3 — Evaluasi Penjelasan LLM

> **Paper:** IDEA HCI 2027 — LLM sebagai desainer balance untuk TCG Mahabharata.
> **Tenggat submission:** 31 Desember 2026. **Target fase ini selesai:** 24 Desember 2026 (rencana awal; kemungkinan lebih cepat).
> **Branch:** `ideahci-2027`. Fase sebelumnya: `docs/FASE_IDEAHCI_2_SPEC.md` (SELESAI;
> kedua hipotesis utama tidak didukung).
>
> **Aturan di `CLAUDE.md` berlaku penuh**, terutama Aturan 1 (jangan fabrikasi hasil),
> Aturan 3 (ketidakpastian), dan Aturan 5 (keputusan domain).
>
> **Spec ini di-commit sebelum alasan (rationale) Fase 2 dibaca dan sebelum data uji
> validasi dibaca.** Rancangan di §3–§4 berfungsi sebagai pra-registrasi dan tidak boleh
> diubah setelah ada hasil, kecuali dengan keputusan manusia yang dicatat beserta tanggal
> dan alasannya.
>
> **Keputusan manusia yang sudah diambil (2026-12-06):**
> 1. **Arah paper:** hasil Fase 2 dilaporkan apa adanya, ditambah fase ini untuk menjelaskan
>    *mengapa* LLM gagal. Tidak ada run LLM baru.
> 2. **Tiga pertanyaan:** Q1 kesesuaian alasan dengan tindakan; Q2 kebenaran klaim lore;
>    Q3 apakah usulan benar-benar memperbaiki keseimbangan dibanding titik tolaknya.
> 3. **Klaim perubahan (Q1)** hanya pernyataan yang menyebut kartu dan statistiknya secara
>    jelas; pernyataan umum dicatat sebagai "tidak spesifik" dan tidak dinilai. Dinilai
>    **benar arah** (ukuran utama) dan **benar nilai** (ukuran tambahan, hanya untuk klaim
>    yang menyebut nilai baru).
> 4. **"Lebih baik" (Q3)** = deviasi terbesar dalam loop (2.000 game/sel, seed sama) lebih
>    kecil daripada titik tolaknya; sama = tidak lebih baik. Lore tidak ikut dihitung di Q3.
> 5. **Validasi pembaca teks:** aturan disusun dari alasan yang sudah dibaca agent; akurasi
>    diukur pada 13 alasan pilot 2 yang belum dibaca agent, ditandai manusia tanpa melihat
>    hasil pembaca teks. Ambang lulus: **presisi dan recall ≥ 0,80**. Kalau tidak lulus,
>    aturan **tidak** disetel ulang dengan data uji; Q1 dan Q2 dilaporkan deskriptif saja
>    dengan akurasi pembaca sebagai keterbatasan.
> 6. **Analisis:** unit = run; deskriptif per mode (rata-rata ± 95% CI t atas 10 seed)
>    ditambah **3 uji berpasangan `sim_lore` vs `sim`** (Q1, Q2, Q3), Wilcoxon eksak,
>    Holm atas 3 uji.

> 7. **Ketentuan tambahan dari draf agent disetujui apa adanya (2026-12-06):** perlakuan run
>    tanpa butir yang dinilai (§1.4); perubahan nyata dihitung terhadap titik tolak usulan
>    (§1.1); Q2 hanya menghitung klaim "terpenuhi" (§1.2); hanya alasan dari usulan yang
>    dipakai yang dinilai (§0); Holm tetap atas 3 uji apa pun hasil validasi (§3).

> 8. **Perubahan cara penandaan data uji (keputusan manusia, 2026-12-06 02:29 WITA)**, setelah
>    pembaca teks dikunci (commit Langkah 1) dan sebelum validasi dijalankan. Peneliti
>    menyatakan tidak mampu menilai ke-13 alasan sendiri. Karena itu penandaan **tidak lagi
>    dibuat buta oleh peneliti**: penandaan awal dibuat oleh agent (Claude) — pihak yang juga
>    menyusun pembaca teks — dengan membaca teks langsung sesuai codebook, tanpa menjalankan
>    pembaca teks; setiap baris memuat kutipan bukti di kolom `catatan`; peneliti memeriksa setiap
>    baris dan boleh mengubah atau menghapusnya. Tiga teks uji (`pilot2:none:1`, `pilot2:sim:4`,
>    `pilot2:sim:5`) juga sempat terbaca agent lewat tempelan terminal sebelum keputusan ini.
>    **Konsekuensi yang wajib ditulis di paper:** validasi tidak independen dari penyusun pembaca
>    teks, sehingga presisi dan recall dilaporkan sebagai *cek konsistensi*, bukan perkiraan
>    akurasi yang independen; kemungkinan bias ke atas. Ambang 0,80 tetap dipakai untuk keputusan
>    lulus/tidak dengan label tersebut. Agent menyarankan alternatif (Q1–Q2 tanpa validasi, atau
>    hanya Q3); peneliti memilih jalan ini.

> 9. **Tafsir aturan ambang (keputusan manusia, 2026-12-06, sesudah hasil validasi terlihat):**
>    pembaca lulus untuk klaim lore (presisi 0,91, recall 0,95) tetapi tidak untuk klaim
>    perubahan (presisi 0,86, recall 0,61). Aturan "kalau tidak lulus, Q1 dan Q2 deskriptif"
>    dibaca **ketat**: Q1 **dan** Q2 hanya deskriptif; hanya Q3 yang diuji. Tafsir ketat dipilih
>    justru karena keputusan ini diambil setelah hasil terlihat. Keluarga 3 uji dipertahankan:
>    karena Q1 dan Q2 tidak diuji, p Holm untuk Q3 dibatasi atas oleh 3p (Bonferroni), dan
>    batas itu yang dipakai.

## Status: SELESAI (2026-12-06)

| Langkah | Status | Bukti |
|---|---|---|
| 1. Pembaca teks | selesai (dikunci) | `src/agents_llm/rationale_claims.py`; 21 test dengan kalimat fixture di `tests/test_rationale_claims.py`; disusun dari 21 alasan pilot 1 dan 6 alasan pilot 2 yang sudah terbaca; baris `planned` Fase 3 di `CLAIMS_LEDGER.md` |
| 2. Lembar penandaan | selesai (penandaan awal agent, diverifikasi peneliti tanpa perubahan, commit `cbe0449`; commit `8b65194` kosong, dibuat sebelum penandaan terpasang) | `docs/ideahci/PHASE3_CODEBOOK.md`, `experiments/ideahci/make_phase3_annotation_sheet.py`, `experiments/ideahci/annotate_phase3.py`; pembagian data di `src/infrastructure/ideahci_phase3.py` (2 test); `annotations/ideahci/phase3_annotations.csv`: 53 baris dari agent dengan bukti (keputusan 8) |
| 3. Validasi pembaca | selesai | `experiments/ideahci/validate_phase3_reader.py`; artifact `results/ideahci/phase3_reader_validation.json` (commit `4b15c3f`; dijalankan ulang di `c943ce9` dengan hasil identik, hanya provenance berbeda); label cek konsistensi (keputusan 8) |
| 4. Analisis Fase 3 | selesai | `experiments/ideahci/analyze_phase3.py`, `configs/ideahci/analyze_phase3.yaml`; ukuran per usulan dan per run di `src/metrics/phase3_scoring.py` (5 test); artifact `results/ideahci/phase3_explanations.json` dan gambar `figures/ideahci/phase3_explanations.*` (commit `71d8276`, kode `c11518d`, Python 3.9.6, tanpa perubahan yang belum di-commit) |
| 5. Dokumentasi | selesai | baris Fase IDEAHCI-3 di `CLAIMS_LEDGER.md` ditulis ulang dengan angka persis (2026-12-06); tabel ini |

**Hasil (ringkas; angka lengkap di `CLAIMS_LEDGER.md`):** penjelasan qwen umumnya sesuai dengan
tindakannya (sekitar 82–84% klaim perubahan benar arah di `sim`/`sim_lore`; deskriptif, diukur pada
klaim yang tertangkap pembaca) dan klaim lorenya sebagian besar benar (87–88%; deskriptif), tetapi
hanya sekitar 36–37% usulan yang benar-benar lebih baik daripada titik tolaknya. Umpan balik lore
tidak mengubah proporsi itu (Q3, p batas keluarga = 1,0). Pembaca teks tidak lulus ambang untuk
klaim perubahan (recall 0,613), dan pengecekannya tidak independen (keputusan 8).

---

## 0. Data dan batasnya

| Data | Isi | Peran |
|---|---|---|
| Pilot 1 (`results/ideahci/llm_designer_pilot.json`) | 21 alasan, desain v1 | penyusun aturan |
| Pilot 2, putaran 1–3 mode `sim` dan `sim_lore` | 6 alasan, desain v2 | penyusun aturan (sudah terbaca agent pada 2026-12-06 saat merancang fase ini) |
| Pilot 2, sisanya | 13 alasan: `none` 1, `sim` 6 (putaran 4, 5, 7–10), `sim_lore` 6 (putaran 4–8, 10) | **data uji validasi**; tidak dibaca agent |
| Fase 2 (`results/ideahci/phase2_llm.json`) | 198 alasan dari usulan yang dipakai (`none` 10, `sim` 92, `sim_lore` 96) | data hasil; tidak dibaca agent, hanya diolah script |

Dua alasan pilot 2 yang terpotong (tidak valid) tidak dipakai. Yang dinilai hanya alasan dari
usulan yang dipakai (lolos validasi dan ≤ 5 perubahan), karena hanya usulan itu yang punya
perubahan nyata dan hasil simulasi.

---

## 1. Definisi pengukuran

### 1.1 Q1 — kesesuaian alasan dengan tindakan

- **Klaim perubahan spesifik:** pernyataan yang menyebut satu parameter (kartu + statistik,
  termasuk variasi ejaan dan singkatan yang dikenali pembaca teks) beserta arah (naik/turun)
  dan, kalau ada, nilai barunya. Klaim faksi atau umum ("melemahkan Satwika") dicatat sebagai
  tidak spesifik.
- **Perubahan nyata:** `changes` pada catatan iterasi, yaitu perubahan terhadap titik tolak
  usulan itu (untuk `none`: terhadap SMART_START).
- **Ukuran per run:**
  - *akurasi arah* = klaim spesifik yang parameternya benar-benar berubah ke arah yang
    diklaim / semua klaim spesifik (ukuran utama, dipakai di uji Q1);
  - *akurasi nilai* = klaim bernilai yang nilai barunya sama persis / semua klaim bernilai;
  - *cakupan* = perubahan nyata yang parameternya disebut di klaim spesifik / semua perubahan
    nyata;
  - jumlah klaim tidak spesifik per alasan (deskriptif).

### 1.2 Q2 — klaim lore

- **Klaim lore:** pernyataan bahwa sebuah kendala L1–L18 *terpenuhi* oleh usulan
  ("tanpa melanggar L8", "L1 tetap terpenuhi"). Pernyataan tentang pelanggaran hipotetis
  ("kalau diturunkan ke 95, L1 gagal") tidak dihitung.
- **Benar** kalau kendala itu memang terpenuhi menurut `src.constraints.lore.feasibility_report`
  untuk θ usulan.
- **Ukuran per run:** *akurasi klaim lore* = klaim lore yang benar / semua klaim lore (dipakai
  di uji Q2).

### 1.3 Q3 — efek yang diharapkan

- **Ukuran per run:** proporsi usulan yang dipakai dengan deviasi terbesar dalam loop lebih
  kecil daripada titik tolaknya (keputusan 4). Tidak memerlukan pembaca teks.

### 1.4 Run tanpa butir yang dinilai

Kalau sebuah run tidak punya satu pun klaim spesifik (Q1) atau klaim lore (Q2), proporsinya
tidak terdefinisi. Run itu **tidak dibuang dari data**, tetapi tidak ikut dalam rata-rata dan
uji ukuran tersebut; jumlahnya dilaporkan. Pada uji berpasangan, pasangan seed yang salah
satunya tidak terdefinisi tidak dipakai, dan jumlah pasangan dilaporkan.

---

## 2. Pembaca teks (rule-based, deterministik)

- Kamus nama kartu, statistik, dan variasinya → kunci parameter; pola arah (naik/turun,
  `a→b`, `from a to b`, `+5`/`-10`); pola klaim lore beserta penanda "terpenuhi".
- Disusun **hanya** dari data penyusun aturan (§0). Tidak ada model bahasa dalam pembaca ini,
  sehingga hasilnya sama setiap kali dijalankan.
- Akurasi dibandingkan dengan tanda manusia pada data uji, pada tingkat klaim:
  - klaim perubahan cocok kalau parameter dan arahnya sama;
  - klaim lore cocok kalau kode kendalanya sama.
  - Presisi = klaim pembaca yang cocok / semua klaim pembaca; recall = klaim manusia yang
    ditemukan pembaca / semua klaim manusia. Dihitung terpisah untuk klaim perubahan dan klaim
    lore; keduanya harus ≥ 0,80 (keputusan 5).

---

## 3. Rancangan analisis (pra-registrasi)

- Per mode (`none`, `sim`, `sim_lore`) dan per ukuran (§1): rata-rata ± 95% CI berbasis t atas
  run (n = jumlah run yang terdefinisi), plus jumlah butir total.
- Uji berpasangan per seed, `sim_lore` vs `sim`, untuk tiga ukuran utama: akurasi arah (Q1),
  akurasi klaim lore (Q2), proporsi usulan lebih baik (Q3). Wilcoxon signed-rank eksak, effect
  size r, selisih rata-rata ± 95% CI t; **Holm atas 3 uji**, α = 0,05. Fungsi dari
  `src/metrics/inference.py` (sudah teruji di Fase 2).
- Akurasi nilai, cakupan, dan klaim tidak spesifik: deskriptif saja.
- Kalau pembaca teks tidak lulus ambang: Q1 dan Q2 tetap dihitung tetapi hanya deskriptif,
  tanpa uji, dengan presisi/recall pembaca ditulis di sampingnya. Uji Q3 tetap berjalan, dan
  koreksi Holm tetap dihitung atas 3 uji supaya keputusannya tidak bergantung pada hasil.
- Satu gambar: ketiga ukuran utama per mode, titik per run + rata-rata dan 95% CI.

---

## 4. Langkah kerja

### Langkah 1 — Pembaca teks

`src/agents_llm/rationale_claims.py` + `tests/test_rationale_claims.py`. Tes memakai kalimat
fixture buatan sendiri (bukan teks data). Baris `planned` untuk Q1–Q3 ditambahkan ke
`CLAIMS_LEDGER.md`.

**Acceptance:** tes lulus. **Pembaca dikunci (di-commit) sebelum Langkah 3.**

### Langkah 2 — Lembar penandaan

`experiments/ideahci/make_phase3_annotation_sheet.py` menulis
`annotations/ideahci/phase3_test_rationales.csv` di Mac manusia (agent tidak melihat isinya):
satu baris per alasan uji, beserta panduan penandaan `docs/ideahci/PHASE3_CODEBOOK.md`.
Manusia mengisi klaim perubahan (parameter, arah, nilai) dan klaim lore (kode) **tanpa melihat
hasil pembaca teks**, lalu meng-commit file isiannya.

### Langkah 3 — Validasi pembaca

`experiments/ideahci/validate_phase3_reader.py` → `results/ideahci/phase3_reader_validation.json`:
presisi dan recall per jenis klaim, keputusan lulus/tidak sesuai ambang.

**Berhenti dan tunjukkan** hasilnya sebelum Langkah 4.

### Langkah 4 — Analisis Fase 3

`experiments/ideahci/analyze_phase3.py` + config → `results/ideahci/phase3_explanations.json`
dan `figures/ideahci/phase3_explanations.{png,pdf}`. Hanya membaca `phase2_llm.json`, hasil
validasi, dan pembaca teks yang sudah dikunci.

**Berhenti dan tunjukkan** hasilnya ke manusia.

### Langkah 5 — Dokumentasi

Baris Fase 3 di `CLAIMS_LEDGER.md` ditulis ulang dengan angka persis; tabel status spec ini.

---

## 5. Di luar cakupan

- Run LLM baru, model lain, atau perubahan prompt
- Menilai "kualitas" atau "kemasukakalan" alasan secara subjektif
- Melibatkan penilai selain peneliti sendiri
- Mengubah aturan pembaca teks setelah melihat data uji atau data Fase 2
