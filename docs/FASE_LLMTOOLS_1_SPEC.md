# FASE LLMTOOLS-1 — Kalkulator Mekanik dan Antarmuka Alat Bersama

> **Artikel:** studi lanjutan "LLM + alat prediksi" (`docs/FASE_LLMTOOLS_0_SPEC.md`).
> **Branch:** `llm-tools`. Fase sebelumnya: LLMTOOLS-0 (selesai).
>
> **Aturan di `CLAUDE.md` berlaku penuh**, terutama Aturan 1 (jangan fabrikasi hasil),
> Aturan 5 (keputusan domain), dan Aturan 7 (gaya kode, unit test terhadap nilai referensi).
>
> **Keputusan manusia yang sudah diambil (2026-12-08)**, setelah audit aturan simulator
> (`src/simulator/rules_spec.md` 1–4, `src/domain/models.py`, `src/simulator/fitness.py`):
> 1. **Matchup = pasangan karakter** (penyerang → bertahan), lintas faksi, dua arah:
>    3 pasangan faksi × 2 arah × 4 pasangan kartu = **24 baris**. Mirror match tidak dihitung.
> 2. **Perhitungan statis**: rumus tertutup dari HP penuh; efek yang mengubah HP atau damage
>    di tengah duel ditampilkan di kolom terpisah, tidak dimasukkan ke rumus.
> 3. **Hanya serangan utama** yang dihitung; aturan serangan cadangan ditulis sebagai satu
>    catatan tetap.
> 4. **Tata letak output:** dua tabel (per pasangan karakter; per karakter) + satu catatan,
>    semua nilai `jangkar → calon` (§2).
> 5. **Input alat = maksimal 5 perubahan terhadap jangkar** `{parameter: nilai}`, sama untuk
>    kedua alat.
> 6. **Alat tidak memeriksa lore**: output hanya prediksi alat. Panggilan tidak sah dibalas
>    pesan galat tanpa prediksi dan tetap dihitung sebagai salah satu dari 5 panggilan.
>
> Urutan fase di `docs/FASE_LLMTOOLS_0_SPEC.md` §6 disetujui manusia (2026-12-08).

## Status: SELESAI (2026-12-08)

| Langkah | Status | Bukti |
|---|---|---|
| 1. Spec ini | selesai | commit spec |
| 2. Modul kalkulator (§1–2) | selesai | `src/tools/mechanics_calculator.py` |
| 3. Antarmuka alat bersama (§3) | selesai | `src/tools/interface.py` |
| 4. Verifikasi (§4) | selesai; contoh output diperiksa dan fase ditutup oleh manusia (2026-12-08), juga di PC (593 tes lulus) | 232 tes baru lulus, termasuk uji silang 201 θ × 24 pasangan; contoh output: `python -m src.tools.mechanics_calculator` |
| 5. CLAIMS_LEDGER | tidak perlu | tidak ada klaim paper dan tidak ada artifact diagnostic baru |

---

## 0. Konteks dan batas fase

- Fase ini membangun **kalkulator mekanik** dan **antarmuka alat** yang nanti dipakai juga
  oleh surrogate (LLMTOOLS-2). Belum ada runner, prompt, atau panggilan ke Ollama: format
  tool calling (bawaan Ollama vs JSON) dan teks pengantar alat di prompt ditetapkan di
  LLMTOOLS-3 (pilot).
- Kalkulator **tidak memakai simulator dan tidak memakai bilangan acak**. Statistik kartu
  dibaca dari `build_faction_decks(θ)` (`src/simulator/fitness.py`), sumber yang sama dengan
  engine, supaya tidak ada salinan kedua dari data kartu.
- Simulator, kendala lore, `BOUNDS`, dan `SMART_START` **tidak diubah**.
- Teks output alat berbahasa **Inggris**, sama dengan prompt paper lama
  (`src/agents_llm/prompts.py`).

---

## 1. Definisi kalkulator (dari engine, dicek ke kode)

### 1.1 Pasangan dan serangan utama

- Baris = (penyerang, bertahan) untuk setiap pasangan faksi berbeda, dua arah, dikelompokkan
  per pasangan faksi: SATWIKA vs RAJASIKA, SATWIKA vs TAMASIKA, RAJASIKA vs TAMASIKA.
- **Serangan utama** = serangan dengan `base_damage` terbesar, yaitu yang dipilih engine bila
  terjangkau (`Player.attack`). Dengan `BOUNDS` sekarang: Sabda Rahayu (Yudhistira), Panah
  Pasupati (Arjuna, 40–65 > 20), Hantaman Nanggala (Balarama), Senjata Konta (Karna),
  Hasutan Amarta (Sengkuni), Angkara 100 Kurawa (Duryodana, 30–50 > 20).

### 1.2 Rumus

- **Damage per pukulan** = `max(0, base_damage + bonus − DR bertahan)`.
  - Pasupati: bonus **+15** tetap. Engine menambah `min(5 × ukuran bench penyerang, 15)`;
    bench berisi 5 kartu di awal (7 kartu ditarik, 1 aktif, sisanya Basic Tokoh, batas 5) dan
    hanya berkurang saat kartu aktif penyerang sendiri di-KO, paling banyak 2 kali sebelum
    pertandingan selesai, jadi bench ≥ 3 dan bonus selalu 15. Nilai `bench_scaling: 20` di
    data kartu tidak dipakai engine.
  - Angkara: bonus dihitung pada **discard lawan = 0** (bonus 0); tambahan per kartu discard
    ditampilkan di Tabel 2.
  - DR: hanya Yudhistira yang punya `damage_reduction` (`stw_yudhistira_dr`); lainnya 0.
- **Pukulan sampai KO** = `ceil(HP bertahan / damage per pukulan)`, dari HP penuh, tanpa heal,
  recoil, atau mill. Damage 0 → **"cannot KO"**.
- **Giliran serangan terjangkau** (per karakter) = total cost serangan utama (bertipe +
  Universal). Setiap giliran menambah 1 prana bertipe faksi karakter itu, yang juga bisa
  membayar Universal; dihitung dari pool kosong. Setelah menyerang, serangan berikutnya
  terjangkau lagi setiap sejumlah giliran yang sama.

### 1.3 Efek per serangan (Tabel 2)

| Karakter | Efek | Parameter |
|---|---|---|
| Yudhistira | heal diri sendiri setelah menyerang, tidak melebihi HP maksimum | `stw_yudhistira_heal` |
| Arjuna | Pasupati +15 (tetap) | — |
| Balarama | — | — |
| Karna | recoil ke diri sendiri setelah menyerang | `rjs_karna_recoil` |
| Sengkuni | mill: kartu dari deck lawan ke discard lawan | `tms_sengkuni_mill` |
| Duryodana | +s damage per kartu di discard lawan | `tms_duryodana_scale_value` |

Discard lawan hanya bertambah lewat mill Sengkuni; kartu yang di-KO tidak masuk discard.

### 1.4 Contoh nilai referensi (SMART_START, dihitung tangan; dipakai di unit test)

| Penyerang → bertahan | Damage per pukulan | Pukulan sampai KO |
|---|---|---|
| Yudhistira → Balarama | 30 | ceil(70/30) = 3 |
| Arjuna → Balarama | 50 + 15 = 65 | ceil(70/65) = 2 |
| Karna → Yudhistira | 60 − 20 = 40 | ceil(130/40) = 4 |
| Sengkuni → Yudhistira | 35 − 20 = 15 | ceil(130/15) = 9 |
| Duryodana → Yudhistira | 40 − 20 = 20 | ceil(130/20) = 7 |

Giliran terjangkau: Yudhistira 1 + 1 = 2, Arjuna 3, Balarama 1, Karna 2, Sengkuni 1 + 1 = 2,
Duryodana 2.

---

## 2. Format output (teks yang dilihat LLM)

```
MECHANICS CALCULATOR (fixed formulas, not a simulation). Values: anchor -> candidate.

Table 1 - per character pair (attacker -> defender)
SATWIKA vs RAJASIKA
attacker -> defender     damage per hit   hits to KO
Yudhistira -> Balarama   30 -> 30         3 -> 3
...
(24 rows in 3 groups; a damage of 0 is written "cannot KO")

Table 2 - per character
character    attack affordable on turn   effect per attack
Yudhistira   2 -> 2                      self-heal +20 -> +20
Arjuna       3 -> 3                      Pasupati +15 (fixed)
Balarama     1 -> 1                      -
Karna        2 -> 2                      self-recoil -10 -> -10
Sengkuni     2 -> 2                      mills 2 -> 2 cards of the opponent's deck
Duryodana    2 -> 2                      +5 -> +5 per card in the opponent's discard

Note: from an empty pool, 1 prana is added per turn; after an attack the same attack is
affordable again after the same number of turns. Panah Kendali (Arjuna, 20 damage, cost 1)
and Gada Kelana (Duryodana, 20 damage, cost 2) are used only at HP <= 40% while the main
attack is not affordable.
```

- Nilai contoh di atas adalah `SMART_START → SMART_START`; teks akhir dihasilkan kode, bukan
  disalin dari spec ini.
- Semua 24 baris dan 6 karakter selalu ditampilkan, juga yang tidak berubah.
- Kalkulator bersifat eksak, jadi tidak diberi label galat (berbeda dengan surrogate,
  keputusan 12 di spec Fase 0).

---

## 3. Antarmuka alat bersama (untuk kalkulator dan surrogate)

- **Input:** objek JSON `{parameter: nilai}`. Calon desain = desain jangkar dengan perubahan
  itu. Nilai yang sama dengan jangkar tidak dihitung sebagai perubahan.
- **Panggilan tidak sah**, dibalas pesan galat singkat (bahasa Inggris) tanpa prediksi:
  bukan objek JSON; nama parameter tidak ada di `BOUNDS`; nilai bukan bilangan bulat; nilai di
  luar `BOUNDS`; lebih dari `MAX_CHANGES` (5) perubahan efektif; tidak ada perubahan efektif.
- **Anggaran:** maksimal `MAX_TOOL_CALLS_PER_ITERATION` (5) panggilan per iterasi; panggilan
  tidak sah ikut dihitung. Penegakan anggaran di runner (LLMTOOLS-3); antarmuka menyediakan
  penghitung dan menolak panggilan ke-6.
- **Output:** hanya prediksi alat (kalkulator: §2; surrogate: spec LLMTOOLS-2). **Tidak ada
  pemeriksaan lore.**
- **Catatan per panggilan** (untuk artifact runner nanti): input mentah, perubahan efektif,
  sah/tidak, pesan galat, teks output, sha256 teks output.
- Panggilan alat tidak memakan anggaran evaluasi simulator.

---

## 4. Verifikasi (acceptance)

1. **Unit test nilai referensi** (Aturan 7): semua baris §1.4 dan giliran terjangkau
   SMART_START; batas `ceil` (HP habis dibagi damage); damage 0 → "cannot KO"; bonus
   Pasupati dan Angkara; setiap jenis panggilan tidak sah di §3 dan penghitung anggaran.
2. **Uji silang dengan mekanik engine** (tanpa simulator, tanpa bilangan acak): untuk 24
   pasangan pada `SMART_START` dan pada 200 θ acak di dalam `BOUNDS` (data uji `fixture_`,
   seed tetap), kartu dibangun dengan `build_faction_decks`, lalu `Player.attack` dipanggil
   berulang dengan prana cukup dan HP penyerang dipulihkan sebelum tiap serangan (supaya
   recoil tidak mengakhiri duel); bench penyerang berisi 5 kartu. Damage per pukulan dan
   pukulan sampai KO dari engine **harus sama persis** dengan kalkulator. Giliran terjangkau:
   jumlah `attach_prana` dari pool kosong sampai `can_afford` = nilai kalkulator.
3. **Contoh output** dicetak untuk `SMART_START → SMART_START` dan satu calon dengan
   perubahan, untuk diperiksa manusia.

**Acceptance:** `python -m pytest tests/` lulus semua; contoh output (poin 3) ditunjukkan.

---

## 5. Berkas

| Berkas | Isi |
|---|---|
| `src/tools/mechanics_calculator.py` | rumus §1, teks §2 |
| `src/tools/interface.py` | validasi input, penghitung anggaran, catatan panggilan §3 |
| `configs/llmtools/tools.yaml` | `MAX_CHANGES`, `MAX_TOOL_CALLS_PER_ITERATION`, bonus Pasupati, teks catatan |
| `tests/test_mechanics_calculator.py` | §4.1 |
| `tests/test_mechanics_calculator_engine.py` | §4.2 |
| `tests/test_tool_interface.py` | §4.1 bagian antarmuka |

---

## 6. Di luar cakupan fase ini

- Surrogate baru (LLMTOOLS-2); runner, prompt, format tool calling, pilot (LLMTOOLS-3).
- Pemeriksaan lore di dalam alat (keputusan 6).
- Perubahan simulator, kendala lore, `BOUNDS`, `SMART_START`.

---

## 7. Berhenti dan tanya manusia

- Setelah langkah 2–4: tunjukkan contoh output dan hasil uji silang sebelum fase ditutup.
- Jika uji silang menemukan selisih dengan engine: berhenti dan laporkan, jangan
  menyesuaikan rumus agar cocok tanpa keputusan manusia.
