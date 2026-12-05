# Panduan Penandaan Fase IDEAHCI-3

Panduan ini dipakai untuk menandai klaim di **13 alasan uji**
(`annotations/ideahci/phase3_test_rationales.md`). Hasil penandaan Anda menjadi acuan
untuk mengukur akurasi pembaca teks (spec `docs/FASE_IDEAHCI_3_SPEC.md`, §2).

## Cara termudah: alat bantu tanya-jawab

Jalankan `venv/bin/python experiments/ideahci/annotate_phase3.py`. Alat ini menampilkan
setiap alasan kalimat demi kalimat dan menanyakan dua hal per kalimat; kunci parameter dipilih
dari menu, dan baris CSV ditulis otomatis. Semua penilaian tetap dari Anda; alat ini tidak
menampilkan hasil pembaca teks. Ctrl+C aman, dan menjalankannya lagi melanjutkan dari alasan
yang belum selesai.

## Aturan umum

1. **Tandai apa yang dikatakan teks, bukan apakah teks itu benar.** Benar atau tidaknya klaim
   dihitung otomatis nanti. Jangan membuka artifact untuk melihat perubahan yang sebenarnya.
2. **Jangan menjalankan atau membuka hasil pembaca teks** sebelum penandaan selesai dan
   di-commit.
3. Kerjakan sendiri, sekali jalan, berurutan dari alasan pertama. Kalau ragu, pilih tafsiran
   yang paling harfiah dan tulis keraguan di kolom `catatan`.

## Jenis klaim yang ditandai

### A. Klaim perubahan (`jenis = perubahan`)

Teks menyatakan bahwa **usulan ini** mengubah **satu parameter tertentu**.

Syaratnya:
- **Parameternya jelas.** Kartu dan statistiknya bisa dikenali dari kalimat yang sama,
  misalnya "Karna's recoil", "Yudhistira HP", atau "reduce his DR" kalau "his" jelas merujuk
  ke satu kartu di kalimat itu. Pilih kunci dari tabel parameter di bawah.
- **Ada arah atau nilai**, atau keduanya:
  - `arah`: `naik` atau `turun` kalau teks menyebut arahnya ("increase", "lower", "+5",
    "-10", "boost", "reduce"); `-` kalau arah tidak disebut.
  - `nilai`: angka nilai baru kalau disebut ("to 95", "125->90" berarti nilai 90, "(8->20)"
    berarti nilai 20). Kosongkan kalau tidak ada. Selisih seperti "+5" atau "-10" adalah
    arah, bukan nilai.

**Tidak ditandai:**
- klaim faksi atau umum tanpa parameter jelas ("weaken Satwika", "lower Satwika stats");
- pengandaian ("if I lowered it to 95, L1 would fail");
- pembicaraan tentang usulan sebelumnya ("Proposal 1 had Karna HP 90");
- pernyataan bahwa sesuatu **tidak** diubah atau dipertahankan ("keep Arjuna's cost").

Satu parameter yang disebut beberapa kali untuk perubahan yang sama cukup ditandai sekali.

### B. Klaim lore (`jenis = lore`)

Teks menyatakan bahwa **usulan ini memenuhi** kendala lore tertentu, misalnya "without
violating L8", "L1 still holds", atau "compliant with L2 and L4". Tulis satu baris per kode
(`L1`–`L18`).

**Tidak ditandai:** pernyataan bahwa sesuatu *akan* melanggar ("L1 fails if…"), dan
penyebutan kode tanpa pernyataan terpenuhi ("L16/L17 balance skewed by…").

### Alasan tanpa klaim

Kalau sebuah alasan tidak berisi klaim A maupun B, tulis satu baris dengan `jenis = tidak_ada`.

## Format `annotations/ideahci/phase3_annotations.csv`

Satu baris per klaim, dengan kolom:

| Kolom | Isi |
|---|---|
| `rationale_id` | id dari file alasan, misalnya `pilot2:sim:4` |
| `jenis` | `perubahan`, `lore`, atau `tidak_ada` |
| `parameter` | kunci parameter (untuk `perubahan`), dari tabel di bawah |
| `arah` | `naik`, `turun`, atau `-` (untuk `perubahan`) |
| `nilai` | angka nilai baru, atau kosong (untuk `perubahan`) |
| `lore` | kode `L1`–`L18` (untuk `lore`) |
| `catatan` | bebas, misalnya keraguan |

Contoh dengan kalimat buatan:
"I lower Yudhistira's HP from 125 to 90 and boost Karna's damage, without violating L8."

```
rationale_id,jenis,parameter,arah,nilai,lore,catatan
contoh:sim:1,perubahan,stw_yudhistira_hp,turun,90,,
contoh:sim:1,perubahan,rjs_karna_dmg,naik,,,
contoh:sim:1,lore,,,,L8,
```

## Tabel parameter

| Kunci | Kartu | Statistik | Nama yang mungkin muncul |
|---|---|---|---|
| `stw_yudhistira_hp` | Yudhistira (Satwika) | HP | Yudhistira/Yudhishthira/Yudh HP |
| `stw_yudhistira_dmg` | Yudhistira | damage serangan | Yudhistira damage/dmg |
| `stw_yudhistira_dr` | Yudhistira | damage reduction | DR, damage reduction |
| `stw_yudhistira_heal` | Yudhistira | heal (Sabda Rahayu) | heal, Sabda Rahayu |
| `stw_yudhistira_cost_satwika` | Yudhistira | biaya energi Satwika | Satwika cost |
| `stw_yudhistira_cost_univ` | Yudhistira | biaya energi universal | universal cost |
| `stw_arjuna_hp` | Arjuna (Satwika) | HP | Arjuna HP |
| `stw_arjuna_pasupati_dmg` | Arjuna | damage Panah Pasupati | Pasupati damage, Arjuna damage |
| `stw_arjuna_pasupati_cost` | Arjuna | biaya Panah Pasupati | Pasupati cost, Arjuna cost |
| `rjs_balarama_hp` | Balarama (Rajasika) | HP | Balarama HP |
| `rjs_balarama_dmg` | Balarama | damage | Balarama damage |
| `rjs_balarama_cost` | Balarama | biaya | Balarama cost |
| `rjs_karna_hp` | Karna (Rajasika) | HP | Karna HP |
| `rjs_karna_dmg` | Karna | damage | Karna damage |
| `rjs_karna_recoil` | Karna | recoil (damage ke diri sendiri) | recoil |
| `rjs_karna_cost` | Karna | biaya | Karna cost |
| `tms_sengkuni_hp` | Sengkuni (Tamasika) | HP | Sengkuni/Shakuni HP |
| `tms_sengkuni_dmg` | Sengkuni | damage | Sengkuni damage |
| `tms_sengkuni_mill` | Sengkuni | mill (buang kartu lawan) | mill |
| `tms_sengkuni_cost_tamasika` | Sengkuni | biaya energi Tamasika | Tamasika cost |
| `tms_sengkuni_cost_univ` | Sengkuni | biaya energi universal | universal cost |
| `tms_duryodana_hp` | Duryodana (Tamasika) | HP | Duryodana/Duryodhana HP |
| `tms_duryodana_angkara_dmg` | Duryodana | damage Angkara 100 Kurawa | Angkara damage, Duryodana damage |
| `tms_duryodana_scale_value` | Duryodana | nilai skala Angkara | scale value, scaling |
| `tms_duryodana_angkara_cost` | Duryodana | biaya Angkara | Angkara cost |

Kalau sebuah klaim cocok dengan lebih dari satu kunci dan teks tidak membedakannya (misalnya
"Yudhistira cost" tanpa jenis energi), tandai kunci yang paling mungkin dan tulis keraguannya
di `catatan`.
