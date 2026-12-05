# FASE IDEAHCI-1 — Membangun LLM Balance Designer

> **Paper:** IDEA HCI 2027 — LLM sebagai desainer balance untuk TCG Mahabharata.
> **Tenggat submission:** 31 Desember 2026. **Target fase ini selesai:** 13 Desember 2026.
> **Branch:** `ideahci-2027` (engine revisi heal, lihat `docs/FASE_IDEAHCI_0_SPEC.md`).
>
> **Aturan di `CLAUDE.md` berlaku penuh**, terutama Aturan 1 (jangan fabrikasi hasil),
> Aturan 5 (keputusan domain bukan wewenang agent), dan Aturan 6 (satu fase per sesi).
>
> **Keputusan manusia yang sudah diambil (2026-12-05):**
> 1. Umpan balik untuk LLM berasal dari **simulasi langsung**, bukan surrogate. Alasan:
>    simulasi umpan balik ~5 detik vs ~49 detik per panggilan LLM, dan surrogate yang ada
>    kalah dari gradient boosting, gagal kalibrasi, serta dilatih di engine lama
>    (`CLAIMS_LEDGER.md` Fase 6).
> 2. **Maksimal 10 putaran** revisi per run (`K_MAX = 10`).
> 3. Usulan dianggap **seimbang** jika setiap sel matchup antar-faksi (6 sel di luar
>    diagonal) berada dalam **50% ± 10 poin persen** (sama dengan `PARITY_BAND_PP` di exp09).
> 4. Skor pemilihan usulan = **paritas saja**, setara `balance_objective` dengan bobot
>    **(1, 1, 0)**: paritas marginal + paritas per-matchup, tanpa penalti identitas.
>    *Sejak keputusan 7d, skor ini menjadi penentu kedua (tie-break).*
> 5. Model: **`qwen3.5:9b`** via Ollama (keputusan Fase 0).
> 6. (2026-12-05, saat Langkah 2) Jendela konteks designer dinaikkan ke **`num_ctx = 12288`**,
>    ditambah penjaga yang menghentikan run dan mencatatnya bila prompt + output maksimum
>    melebihi jendela. Alasan: riwayat 10 putaran diperkirakan sampai ~8.100 token prompt,
>    ditambah sampai 1.024 token output, sehingga bisa melewati 8.192.
> 7. (2026-12-05, setelah pilot pertama) **Desain v2** loop designer:
>    a. Setiap usulan boleh mengubah **maksimal 5 parameter** dari titik tolaknya. Lebih dari
>       itu ditolak (tidak disimulasikan), dihitung sebagai putaran, dan alasannya jadi umpan balik.
>    b. Titik tolak (*anchor*) = yang terbaik di antara parameter awal dan semua usulan yang bisa
>       dipakai sejauh ini, menurut aturan pemilihan (7d).
>    c. Tugas memuat catatan bahwa hasil game berubah secara bertangga.
>    d. Aturan pemilihan: Deb tetap (lolos lore didahulukan), lalu **deviasi terbesar dari 50%
>       paling kecil**, lalu skor paritas, lalu putaran paling awal. Keluaran run dipilih di antara
>       usulan saja (parameter awal bisa jadi anchor, tapi bukan keluaran).
>    e. Fase 2 dijalankan **per sesi**: progres disimpan setiap putaran dan bisa dilanjutkan
>       dengan perintah yang sama (keputusan atas waktu proses).
>
>    Alasan: pilot pertama (`results/ideahci/llm_designer_pilot.json`, diagnostik, 1 seed per
>    mode): tidak ada run yang seimbang; usulan mengubah 13–20 dari 25 parameter sekaligus dan
>    selalu bertolak dari SMART_START; 19 dari 21 usulan mempertahankan Satwika vs Rajasika
>    ~100%; skor paritas memilih usulan dengan satu matchup 100%/0% di atas usulan yang
>    matchup terburuknya 34 poin. Waktu: 62 menit untuk 3 mode, panggilan LLM 96–288 detik.

## Status: SELESAI (2026-12-05)

| Langkah | Status | Bukti |
|---|---|---|
| 1. Evaluator θ | selesai | `src/simulator/theta_evaluator.py` (commit `4599ba2`); exp03 v2 dijalankan ulang: `wins` dan `n` identik di 18 sel |
| 2. Prompt dan umpan balik | selesai | `src/agents_llm/prompts.py` (commit `f4c6a35`); sha256 prompt smoke test tetap `813804f86d50…` |
| 3. Loop designer | selesai | `src/agents_llm/balance_designer.py` (commit `2717722`; desain v2 di commit `9209b81`) |
| 4. Unit test | selesai | 229 test lulus di venv Mac setelah desain v2 |
| 5. Pilot di Mac | selesai | pilot 1 (desain v1): `results/ideahci/llm_designer_pilot.json`; pilot 2 (desain v2): `results/ideahci/llm_designer_pilot2.json` |
| 6. Dokumentasi | selesai | dua entri pilot di bagian Diagnostics `CLAIMS_LEDGER.md`; tabel ini |

Catatan: aturan pemilihan di §3 (`parity_score` sebagai penentu utama) sudah digantikan
keputusan 7d, dan perkiraan waktu pilot di §5 (~20 menit) meleset: pilot 1 butuh 62 menit,
pilot 2 sekitar 36 menit. Teks aslinya dibiarkan sebagai rencana awal.

---

## 0. Konteks dan batas fase

- Fase ini membangun **komponen** LLM Balance Designer dan menjalankan **satu pilot**.
  Hasil pilot adalah diagnostik, **bukan klaim paper** (hanya 1 seed per mode).
- **Tidak** menjalankan eksperimen Fase 2 (10 seed per lengan, NSGA-II ulang di engine
  baru, random search).
- Engine dibekukan sesuai kondisi akhir Fase 0. Tidak ada perubahan aturan simulator.
- Stub lama `src/agents_llm/card_designer.py` **tidak diubah dan tidak dihapus**
  (masih dirujuk `tests/test_imports.py`). Komponen baru dibuat di modul terpisah.

### Usulan teknis agent (bukan keputusan domain, boleh dikoreksi manusia)

| Usulan | Nilai | Alasan |
|---|---|---|
| Game per sel untuk umpan balik | `N_FEEDBACK = 2000` | Lebar CI Wilson ±2,2 poin pada 50%, jauh lebih sempit dari batas ±10 |
| Seed evaluasi dalam satu run | sama untuk semua putaran (common random numbers) | Selisih antar-usulan dalam satu run tidak tertutup noise acak |
| Aturan memilih usulan terbaik | aturan Deb (sama dengan NSGA-II lore-constrained di E9) | Konsisten dengan pembanding Fase 2 |
| Validasi akhir usulan terpilih | `N_MATCH = 20000` per sel, Wilson CI | Aturan ledger Fase 6: klaim akhir selalu dari simulasi N_MATCH, bukan angka dalam loop |
| Pengaturan LLM | sama dengan smoke test: temperature 0.7, `num_predict` 1024, `think=false`, `/api/generate`; **`num_ctx` 12288** (keputusan 6; smoke test memakai 8192) | Sudah teruji di Fase 0 |
| Riwayat di prompt | semua putaran sebelumnya: nilai usulan dan hasil terukur; alasan (rationale) model sebelumnya tidak ditampilkan ulang | Menghemat token; rationale tetap tercatat di artifact |

---

## 1. Langkah 1 — Evaluator θ yang bisa dipakai ulang

Buat `src/simulator/theta_evaluator.py`:

- `evaluate_theta(theta, n_per_cell, base_seed)` menjalankan **payoff matrix 3×3**
  (termasuk mirror match, dengan workaround label yang sama seperti exp03) dan
  mengembalikan: setiap sel (wins, n, win rate, Wilson CI), win-rate marginal,
  `parity_score`, deviasi maksimum sel dari 50%, dan flag `balanced`.
- `parity_score(matrix)` = paritas marginal + paritas per-matchup. Harus **sama persis**
  dengan `balance_objective(..., weights=(1, 1, 0)).total`.
- `is_balanced(matrix, band_pp=10.0)`: semua 6 sel di luar diagonal dalam 50% ± band.
- Kode pertandingan (`play_match_fn` dan workaround mirror) **dipindah** dari
  `experiments/exp03_balance_matrix.py` ke modul ini, lalu exp03 mengimpornya.
  Perilaku exp03 tidak boleh berubah.

**Acceptance:**
1. Unit test `parity_score` = `balance_objective(..., (1, 1, 0)).total` pada matriks fixture.
2. Jalankan ulang `experiments/ideahci/exp03_balance_matrix_v2.py`. Jumlah `wins` dan `n`
   di setiap sel harus identik dengan artifact yang sudah di-commit.

**Berhenti dan laporkan** hasil acceptance 2 sebelum lanjut.

---

## 2. Langkah 2 — Prompt dan umpan balik

Buat `src/agents_llm/prompts.py`:

- Pindahkan `SYSTEM_PROMPT`, `PARAMETER_GLOSSARY`, dan penyusun prompt awal dari
  `experiments/ideahci/llm_smoke_test.py`. Smoke test mengimpor dari sini.
  **Acceptance:** sha256 prompt smoke test tetap `813804f86d50…` (tidak berubah sedikit pun).
- Prompt awal sama untuk semua mode: parameter awal, batas, 18 kendala lore, dan
  balance terukur dari parameter awal. (Desain v2: satu-satunya perbedaan adalah baris
  "This is proposal 1 of at most 10", yang tidak ditampilkan di mode `none` karena mode itu
  tidak bisa merevisi.)
- Penyusun umpan balik per putaran, menurut mode:

| Mode | Isi umpan balik setelah setiap usulan |
|---|---|
| `none` | Tidak ada. Hanya 1 usulan. |
| `sim` | Kesalahan format/batas (jika ada), 6 sel matchup, win-rate marginal, `parity_score`, status seimbang |
| `sim_lore` | Semua isi `sim` + daftar kendala lore yang dilanggar beserta alasan naratif dan sumbernya |

- Mode `sim` **tidak pernah** menyebut status kendala lore setelah prompt awal. Ini inti
  ablation: efek umpan balik lore diukur dari selisih `sim_lore` dan `sim`.

---

## 3. Langkah 3 — Loop designer

Buat `src/agents_llm/balance_designer.py` dengan
`run_balance_designer(theta_start, mode, k_max, llm_call, evaluate, run_seed, ...)`.

Setiap putaran:
1. Susun prompt (awal + riwayat + umpan balik), panggil LLM.
2. Validasi dengan `theta_schema.validate_theta_response`. Tidak ada perbaikan atau
   pemotongan nilai.
3. Kalau lengkap dan dalam batas: cek lore (`lore.feasibility_report`) dan evaluasi
   simulasi (`evaluate_theta`, `N_FEEDBACK`, seed run yang sama untuk semua putaran).
   Kalau tidak valid: tanpa simulasi, kesalahannya jadi umpan balik, dan putaran tetap
   dihitung.
4. **Berhenti lebih awal** jika usulan dalam batas, lolos semua kendala lore, dan seimbang
   (±10 poin). Aturan berhenti ini **sama untuk semua mode**.

Setelah loop:
- **Pilih usulan terbaik** dengan aturan Deb: usulan yang lolos lore selalu menang atas
  yang tidak; di antara yang lolos, `parity_score` terendah; di antara yang tidak lolos,
  total pelanggaran terendah; seri → putaran paling awal. Usulan tidak valid atau di luar
  batas tidak pernah dipilih.
- **Validasi akhir** usulan terpilih dengan `evaluate_theta` di `N_MATCH = 20000` per sel.
  Kalau tidak ada usulan yang bisa dipilih, catat itu apa adanya.

`llm_call` bisa disuntikkan, supaya unit test memakai respons fixture tanpa Ollama.
Setiap putaran dicatat lengkap: prompt (atau hash + bagian yang berubah), respons mentah,
hasil validasi, laporan lore, hasil simulasi, waktu, token, dan seed.

---

## 4. Langkah 4 — Unit test

Dengan LLM fixture berisi respons berskrip (awalan `fixture_`):

- berhenti lebih awal saat syarat terpenuhi, dan tidak lewat dari `K_MAX`
- respons tidak valid: tanpa simulasi, dihitung sebagai putaran, kesalahan masuk umpan balik
- aturan Deb memilih sesuai urutan di atas, termasuk kasus seri
- mode `sim` tidak memuat informasi lore di umpan balik; mode `sim_lore` memuatnya
- seed evaluasi sama untuk semua putaran dalam satu run
- mode `none` hanya memanggil LLM sekali

**Acceptance:** seluruh `tests/` lulus di venv repo.

---

## 5. Langkah 5 — Pilot di Mac

`experiments/ideahci/llm_designer_pilot.py` + `configs/ideahci/llm_designer_pilot.yaml`:

- 1 run per mode (`none`, `sim`, `sim_lore`), mulai dari `SMART_START`, `K_MAX = 10`,
  satu seed tetap.
- Catat waktu per putaran, jumlah putaran sampai berhenti, usulan terpilih, dan hasil
  validasi akhir N_MATCH.
- Artifact: `results/ideahci/llm_designer_pilot.json`.
- Perkiraan waktu: sekitar 20 menit.

Hasil pilot adalah **diagnostik, bukan klaim paper**. Tujuannya memastikan loop berjalan
utuh dan mengukur waktu untuk merencanakan Fase 2.

**Berhenti dan tunjukkan** hasil pilot ke manusia.

---

## 6. Langkah 6 — Dokumentasi

- Catat pilot di bagian **Diagnostics** `CLAIMS_LEDGER.md`, bukan di tabel klaim.
- Tambahkan tabel status di spec ini setelah semua langkah selesai.

---

## 7. Di luar cakupan fase ini

- Eksperimen Fase 2: 10 seed per lengan, NSGA-II lore-constrained dan random search
  di engine baru, penyamaan budget evaluasi, uji statistik antarlengan
- Evaluasi penjelasan (Fase 3) dan penulisan naskah (Fase 4)
- Perubahan aturan simulator, kendala lore, atau bobot skor
