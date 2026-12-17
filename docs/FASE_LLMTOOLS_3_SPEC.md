# FASE LLMTOOLS-3 — Runner 6 Lengan dan Pilot

> **Artikel:** studi lanjutan "LLM + alat prediksi" (`docs/FASE_LLMTOOLS_0_SPEC.md`).
> **Branch:** `llm-tools`. Fase sebelumnya: LLMTOOLS-2 (selesai; gerbang surrogate lolos, X = 4,8 pp).
>
> **Aturan di `CLAUDE.md` berlaku penuh**, terutama Aturan 1, 2, 5, dan 7.
>
> **Keputusan manusia (2026-12-09), setelah audit runner paper lama** (`src/agents_llm/`,
> `experiments/ideahci/exp_phase2_llm.py`):
> 1. **Satu jalur permintaan untuk keenam lengan.** Cara angkut yang dipilih pilot (bawaan
>    Ollama atau JSON) berlaku untuk semua lengan, termasuk kontrol. Perbedaan antar-lengan hanya:
>    alat ditawarkan atau tidak, dan thinking nyala atau mati.
> 2. **Riwayat panggilan alat tidak dibawa ke iterasi berikutnya.** Di dalam satu iterasi, LLM
>    melihat semua panggilan alat dan hasilnya; iterasi berikutnya dimulai dengan prompt revisi
>    paper lama (riwayat usulan final + hasil simulasi dan lore), sama untuk keenam lengan.
> 3. **Label surrogate tetap** "prediction, mean error +/- 4.8 pp" (Fase 0 §1.2;
>    LLMTOOLS-2 §9.3). Galat yang lebih besar untuk desain hampir seimbang ditulis di paper,
>    tidak di prompt.
> 4. **Teks pengantar alat disetujui** (§3.1).
> 5. **Pilot bertahap** (§5): tahap A memilih cara angkut di lengan 3 saja; tahap B mengukur
>    lengan 2 dan 4 dengan cara angkut terpilih. Perbedaan dari Fase 0 §1.6: perbandingan cara
>    angkut hanya di lengan 3.
>
> **Keputusan manusia (2026-12-14):** 6. **Balasan dibaca ketat**, sama dengan paper lama: seluruh
> teks balasan harus satu objek JSON (spasi di awal/akhir boleh). Teks pengantar atau pembungkus
> ```` ``` ```` membuat balasan "bukan keduanya" (gagal format). Berlaku untuk kedua cara angkut.
>
> **Keputusan manusia (2026-12-17), setelah pilot (§9):**
> 7. **`num_ctx` = ceil(1,5 × prompt terpanjang) + `num_predict`.** Aturan Fase 0 §1.6 apa adanya
>    (1,5 × prompt terpanjang = 7.965) tidak menyisakan ruang untuk output di jendela Ollama dan
>    memicu aturan batas konteks di 58 dari 58 giliran pilot. Penyimpangan dari aturan yang dikunci.
> 8. **`num_predict` = ceil(1,5 × output terpanjang) = 24.576**, aturan apa adanya, walau output
>    terpanjang terpotong di batas pilot (16.384). Teks thinking yang terpotong tidak berulang.
> 9. **Lengan 4 dan 6 (eksploratori, Fase 0 §1.5) dengan 10 seed**: 10 seed utama pertama
>    (i = 0–9), agar berpasangan dengan lengan lain. Lengan 1, 2, 3, 5 tetap 50 seed; H1–H4 tidak
>    berubah. Penyimpangan dari Fase 0 §1.5 ("50 seed per lengan"), demi waktu (§9.5).

## Status

| Langkah | Status | Bukti |
|---|---|---|
| 1. Spec ini | selesai | commit spec |
| 2. Kode + unit test (§1–4, §6), dengan LLM tiruan; tanpa Ollama | selesai, menunggu tinjauan manusia | `src/agents_llm/tool_{designer,transports,prompts}.py`, `experiments/llmtools/pilot.py`, `configs/llmtools/pilot.yaml`, `tests/test_llmtools_{tool_designer,transports,tool_prompts,pilot_runner}.py` |
| 3. Pilot tahap A: lengan 3 × 2 seed × 2 cara angkut (§5.1) | selesai: JSON terpilih | `results/llmtools/pilot_stage_a.json` |
| 4. Pilot tahap B: lengan 2 dan 4 × 2 seed, cara angkut terpilih (§5.2) | selesai | `results/llmtools/pilot_stage_b.json` |
| 5. Penetapan `num_predict`, `num_ctx`, cara angkut; proyeksi waktu (§5.3) | keputusan 7–9 selesai; artifact dibuat di PC | `experiments/llmtools/pilot_settings.py` → `results/llmtools/pilot_settings.json` |

Fase: menunggu `pilot_settings.json` dan penutupan manusia.

---

## 0. Konteks dan batas fase

- Fase ini membangun runner untuk keenam lengan dan menjalankan **pilot saja**. Eksperimen
  utama (50 seed) adalah LLMTOOLS-4 dan baru dimulai setelah keputusan manusia di §5.3.
- Simulator, kendala lore, `BOUNDS`, `SMART_START`, rumus kalkulator, dan model surrogate
  (`results/llmtools/surrogate_model.pkl`) **tidak diubah**.
- Semua lengan LLM dan pilot berjalan di PC Windows (Fase 0 §3.1), dengan Ollama **0.40.21**
  dan `qwen3.5:9b` build GGUF Q4_K_M. Runner menolak jalan jika versi Ollama atau digest model
  berbeda dari yang tercatat di run pertama.
- Kode paper lama (`src/agents_llm/balance_designer.py`, `prompts.py`) tidak diubah; runner baru
  memakai fungsinya (prompt, umpan balik, aturan Deb, validasi) dan menambah bagian alat.

---

## 1. Lengan dan pengaturan

| Lengan | Alat | Thinking |
|---|---|---|
| 1 | — (kontrol) | mati |
| 2 | — | nyala |
| 3 | `mechanics_calculator` | mati |
| 4 | `mechanics_calculator` | nyala |
| 5 | `surrogate` | mati |
| 6 | `surrogate` | nyala |

Sama dengan paper lama: mode umpan balik `sim_lore`; temperature 0,7; K = 10 usulan; maks 5
perubahan per usulan terhadap jangkar; jangkar = usulan terbaik menurut aturan Deb; 2.000
game/sel di loop dan 20.000 game/sel di validasi; common random numbers (`run_seed`); seed LLM
iterasi i = `run_seed + i`; berhenti jika usulan diterima (lore terpenuhi dan seimbang), jika
batas konteks tercapai, atau setelah K usulan; run yang terputus dilanjutkan dari checkpoint.

## 2. Satu iterasi

1. Prompt dasar = prompt paper lama (`build_designer_initial_prompt` di iterasi 1,
   `build_revision_prompt` setelahnya), ditambah bagian alat (§3.1) untuk lengan 3–6.
2. Lengan alat boleh memanggil alat **maks 5 kali**, lewat antarmuka LLMTOOLS-1
   (`src/tools/interface.py`): input ≤ 5 perubahan terhadap jangkar; panggilan tidak sah
   dibalas galat dan tetap dihitung; tanpa cek lore. Setelah 5 panggilan, alat tidak ditawarkan
   lagi dan LLM harus memberi usulan final.
3. Setiap giliran LLM berakhir dengan satu dari tiga hasil:
   - **panggilan alat** → dijalankan, hasilnya masuk ke giliran berikutnya;
   - **usulan final** → divalidasi dan dievaluasi persis seperti paper lama (usable bila skema
     benar, di dalam `BOUNDS`, dan ≤ 5 perubahan);
   - **bukan keduanya** (balasan tidak bisa dibaca) → iterasi berakhir sebagai usulan yang
     tidak bisa dipakai, dengan alasan dicatat.
4. Riwayat panggilan alat tidak dibawa ke iterasi berikutnya (keputusan 2).

## 3. Teks dan cara angkut

### 3.1 Bagian alat di prompt (lengan 3–6; disetujui 2026-12-09)

```
## Prediction tool
Before your final proposal you may test candidate changes with the tool `<name>`:
<description>. Give it the parameters you want to change from your starting point
(at most 5, integers within their ranges); every other value stays as in your
starting point. It returns its numbers for your starting point and for the
candidate, side by side. You may use it at most 5 times for this proposal. Tool
calls do not count as proposals, and the tool does not check lore constraints.
After that, give your final proposal as described in the task.
```

- `mechanics_calculator`: "fixed formulas from the game rules, not a simulation: damage per hit
  and hits needed for a knockout for every pair of characters, the turn on which each attack is
  first affordable, and each attack's side effects"
- `surrogate`: "a statistical model trained on simulated games, not a simulation of these values:
  the predicted win rate of each faction pair and the predicted largest deviation from 50%"

### 3.2 Cara angkut "JSON" (`/api/generate`, jalur paper lama)

- Lengan 1–2: skema usulan paper lama (`theta_json_schema`), satu giliran per iterasi, sama
  dengan paper lama.
- Lengan 3–6, selama panggilan tersisa: skema `format` = salah satu dari
  `{"action": "call_tool", "changes": {parameter: integer}}` atau
  `{"action": "propose", "rationale": ..., <25 parameter>}`. Satu kalimat tetap ditambahkan
  di bawah §3.1: *"Reply with one JSON object: {"action": "call_tool", "changes": {...}} to use
  the tool, or {"action": "propose", ...} with your rationale and all 25 values for your final
  proposal."* Setelah 5 panggilan: skema usulan saja.
- Giliran berikutnya: prompt dasar + bagian *"## Tool calls for this proposal"* (setiap
  panggilan: input dan teks output alat; jumlah panggilan tersisa). Thinking giliran
  sebelumnya tidak dimasukkan.

### 3.3 Cara angkut "bawaan Ollama" (`/api/chat` dengan `tools`)

- Pesan: `system` (system prompt paper lama) + `user` (prompt dasar + §3.1).
- Selama panggilan tersisa, `tools` berisi satu fungsi bernama sesuai alat
  (`mechanics_calculator` atau `surrogate`) dengan satu argumen `changes` (objek
  parameter → integer); tanpa `format`, karena skema output akan menghalangi panggilan alat.
  Usulan final yang diberikan pada giliran ini divalidasi dari teksnya.
- Hasil alat dikirim sebagai pesan `{"role": "tool", "tool_name": ..., "content": ...}`;
  pesan asisten dikembalikan apa adanya, dan template model yang menentukan apakah thinking
  giliran sebelumnya dipakai.
- Satu giliran dengan beberapa panggilan alat: setiap panggilan dihitung dan dijalankan
  berurutan sampai kuota habis; panggilan di luar kuota tidak dijalankan, tidak dibalas, dan
  dicatat. Panggilan dengan nama fungsi lain atau tanpa argumen `changes` dihitung sebagai
  panggilan tidak sah dan dibalas galat alat (seperti LLMTOOLS-1 §3).
- Setelah 5 panggilan, dan untuk lengan 1–2: tanpa `tools`, dengan `format` = skema usulan.
  Risiko issue Ollama #14645 (`format` diabaikan di `/api/chat` saat thinking mati) diukur di
  tahap A.

## 4. Kegagalan format (kriteria tahap A)

- **Gagal format** = giliran yang hasilnya "bukan keduanya" (§2.3), atau usulan final yang
  tidak lolos skema atau `BOUNDS`. Usulan dengan lebih dari 5 perubahan, dan panggilan alat
  dengan nama parameter atau nilai yang salah, **bukan** gagal format; keduanya dicatat terpisah.
- Tingkat gagal = gagal format / semua giliran LLM, per cara angkut, dengan Wilson 95%.
- **Cara angkut terpilih** = tingkat gagal lebih rendah; jika sama persis, JSON (jalur paper lama).

## 5. Pilot

Seed pilot: 70.000.000 dan 70.200.000 (Fase 0 §2). Data pilot tidak masuk analisis.
Batas selama pilot, sengaja longgar agar pengukuran tidak terpotong: `num_ctx` 32768
(jika memori PC tidak cukup, 24576, dicatat), `num_predict` 16384, timeout 7.200 detik per
panggilan.

### 5.1 Tahap A (memilih cara angkut)

Lengan 3 × 2 seed × {JSON, bawaan Ollama} = 4 run. Hasil: tingkat gagal per cara angkut
(§4), panggilan alat per iterasi, waktu per panggilan.

### 5.2 Tahap B (mengukur thinking)

Lengan 2 dan 4 dengan cara angkut terpilih. **Seed 70.000.000 dulu**; setelah itu berhenti
dan laporkan waktu serta proyeksinya ke manusia sebelum seed 70.200.000.

### 5.3 Setelah pilot

- Dari semua panggilan dengan cara angkut terpilih (tahap A dan B): `num_predict` =
  ceil(1,5 × `eval_count` terbesar, termasuk token thinking); `num_ctx` =
  ceil(1,5 × `prompt_eval_count` terbesar) (aturan Fase 0 §1.6).
- Proyeksi waktu eksperimen utama: 6 lengan × 50 seed di PC.
- **Berhenti dan tanya manusia**: apakah eksperimen utama layak seperti direncanakan, terutama
  lengan thinking.

## 6. Catatan per panggilan dan artifact

- Per giliran: endpoint, cara angkut, isi permintaan (sha256), balasan mentah, thinking (teks dan
  panjang), `prompt_eval_count`, `eval_count`, durasi, `done_reason`, hasil (panggilan alat /
  usulan / bukan keduanya), catatan antarmuka alat (LLMTOOLS-1 §3).
- Per run: versi Ollama, digest model, opsi efektif (termasuk opsi Modelfile:
  `presence_penalty`, `top_k`, `top_p`), commit, provenance.
- Artifact: `results/llmtools/pilot_stage_a.json`, `results/llmtools/pilot_stage_b.json`,
  `results/llmtools/pilot_settings.json` (§5.3).

## 7. Di luar cakupan

- Eksperimen utama 50 seed (LLMTOOLS-4); analisis (LLMTOOLS-5).
- Perubahan prompt paper lama, simulator, kalkulator, surrogate.

## 8. Berhenti dan tanya manusia

- Setelah langkah 2: tinjau kode sebelum pilot.
- Setelah tahap A: tunjukkan tingkat gagal dan cara angkut terpilih.
- Setelah seed pertama tahap B (§5.2) dan setelah §5.3.

---

## 9. Hasil pilot (2026-12-14 s.d. 2026-12-17)

Semua angka dari `results/llmtools/pilot_stage_a.json`, `pilot_stage_b.json`, dan
`pilot_settings.json` (§5.3). Data pilot tidak masuk analisis.

### 9.1 Tahap A: cara angkut (lengan 3, thinking mati)

| Cara angkut | Giliran | Gagal format | Tingkat | Wilson 95% | Panggilan alat (20 iterasi) | Waktu LLM per run |
|---|---|---|---|---|---|---|
| JSON | 23 | 0 | 0,000 | 0,000–0,143 | 3 | 0,82 / 0,76 jam |
| bawaan | 68 | 14 (13 tidak terbaca, 1 usulan tidak sah) | 0,206 | 0,127–0,316 | 48 | 3,05 / 3,23 jam |

Cara angkut terpilih: **JSON** (§4). Dengan JSON, model hampir tidak memanggil alat; temuan ini
dilaporkan di paper.

### 9.2 Tahap B: thinking (JSON)

| Run | Giliran | Gagal format | Panggilan alat | Waktu LLM |
|---|---|---|---|---|
| lengan 2, seed 70.000.000 | 10 | 2 | — | 11,19 jam |
| lengan 4, seed 70.000.000 | 10 | 3 | 0 | 9,87 jam |
| lengan 2, seed 70.200.000 | 5 (diterima di iterasi 5) | 0 | — | 4,14 jam |
| lengan 4, seed 70.200.000 | 10 | 0 | 0 | 5,56 jam |

- Kelima gagal format adalah giliran yang **terpotong di `num_predict` 16.384** (`done_reason`
  `length`): 5/35 = 0,143 (Wilson 95% 0,063–0,294); empat terpotong saat berpikir (tanpa teks
  jawaban), satu di tengah JSON. Teks thinking yang terpotong tidak berulang (rasio kompresi ekor
  dan baris berulang setara giliran thinking panjang yang selesai normal).
- Output thinking: median 10.727 token (tanpa thinking: 568); kecepatan 2,92 token/s; median
  60 menit per giliran (tanpa thinking: 3,0).

### 9.3 Penetapan (keputusan 7 dan 8)

Atas 58 giliran JSON: output terpanjang 16.384 (terpotong), prompt terpanjang 5.310 →
**`num_predict` 24.576, `num_ctx` 32.541**, cara angkut **JSON**.

### 9.4 Proyeksi waktu eksperimen utama (PC, berjalan terus)

Dari waktu tiap run pilot JSON: tanpa thinking 0,81 jam/run; thinking 7,71 jam/run (4,16–11,21),
ditambah ≤ 0,98 jam/run bila giliran yang dulu terpotong berlanjut ke 24.576 token.

| Pilihan | Hari (rentang) |
|---|---|
| a. 6 lengan × 50 seed | ±53 (31–81) |
| **b. lengan 4 dan 6 dengan 10 seed (dipilih, keputusan 9)** | **±28 (17–41)** |
| c. lengan 4 dan 6 dihapus | ±21 (14–30) |
| d. semua lengan thinking dihapus | ±5 |

### 9.5 Catatan untuk paper

- Pilihan cara angkut mengubah pemakaian alat secara besar (JSON 3 vs bawaan 48 panggilan di
  lengan 3); dengan thinking dan JSON, lengan 4 tidak memanggil alat dalam 20 iterasi.
- Penyimpangan dari Fase 0: perbandingan cara angkut hanya di lengan 3 (keputusan 5); aturan
  `num_ctx` (keputusan 7); seed lengan 4 dan 6 (keputusan 9).
