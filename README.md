# CERTAN

Prototipe akademik **Sistem Pendukung Keputusan Berbasis AI untuk Prioritisasi dan Penanganan Insiden Jaringan Kampus**, mata kuliah 10S3001 Kecerdasan Buatan, Institut Teknologi Del.

CERTAN mencakup prioritisasi insiden dengan UCS/FIFO (M1), penugasan teknisi menggunakan CSP (M2), dan basis pengetahuan dengan pencarian semantik (M3). Milestone 4 menghubungkan ketiganya melalui agen Gemini, retrieval ChromaDB, dan FastMCP; hasilnya tetap diperiksa manusia.

## Mulai di sini

- **Milestone 5:** [peluncuran dashboard Gradio](#demonstrasi-milestone-5).
- **Milestone 4:** [demonstrasi](#demonstrasi-milestone-4) dan [bukti teknis](evaluation/milestone-4/README.md).

- **Milestone 3:** [panduan dan demonstrasi](docs/milestone-3/README.md), [pipeline dan sumber](docs/milestone-3/pipeline.md), [evaluasi dan keterbatasan](docs/milestone-3/evaluation.md).
- **Milestone 1:** [penggunaan UCS/FIFO](docs/milestone-1/usage.md).
- **Milestone 2:** [penggunaan CSP](docs/milestone-2/usage.md).

## Instalasi

Python 3.11+ dan `uv`; jalankan dari root repository:

```bash
uv sync --locked
```

Model pertama kali memerlukan unduhan Hugging Face. Cache berada di `.cache/models/`; indeks ChromaDB berada di `.local/chroma-final-recursive/`. Kedua lokasi diabaikan Git. Versi dependency ada pada [uv.lock](uv.lock).

## Demonstrasi Milestone 3

Satu korpus aktif: **15 dokumen, 503 chunk**, profil `recursive_t96_w10`.

```bash
uv run --locked python -m proyek_certan.knowledge.final_cli verify
uv run --locked python -m proyek_certan.knowledge.final_cli build
uv run --locked python -m proyek_certan.knowledge.final_cli index
uv run --locked python -m proyek_certan.knowledge.final_cli verify --index
uv run --locked python -m proyek_certan.knowledge.final_cli search --query "Bagaimana diagnosis DNS pada klien?" --document-level --top-k 5
```

`build` mengulang ingestion teks terverifikasi, normalisasi dan chunking, lalu membandingkan hasilnya dengan korpus terdaftar. `index` mengisi database persisten; indeks campuran atau usang ditolak. Gunakan lokasi kosong melalui `--db` jika membutuhkan indeks terisolasi.

```mermaid
flowchart LR
  S[PDF dan HTML resmi] --> T[15 TXT terverifikasi]
  T --> C[Cleaning dan recursive chunking]
  C --> E[Embedding multilingual 384 dimensi]
  E --> V[ChromaDB persisten]
  Q[Kueri] --> R[Semantic retrieval]
  V --> R
```

Tiga belas TXT berasal dari HTML resmi dan dua dari PDF native. Snapshot TXT memungkinkan pembangunan ulang offline; 15 PDF asli tetap disimpan. Korpus eksternal ini belum merupakan SOP resmi kampus.

## Evaluasi dan pengujian

```bash
uv run --locked python -m pytest -q
uv run --locked python evaluation/benchmarks/final_pipeline.py
uv run --locked python evaluation/benchmarks/final_pipeline.py --live
```

Evaluator standar memeriksa korpus dan me-replay metrik baseline dari bukti beku. `--live` memeriksa reproduksibilitas, indeks, dan regresi kueri yang sudah pernah dilihat. Pengukuran baru dipisahkan dari final test penelitian lama. [Penjelasan evaluasi](docs/milestone-3/evaluation.md) menjelaskan hasil, threshold, dan kelemahannya.

Tes model asli dapat diaktifkan di PowerShell dengan `$env:CERTAN_RUN_MODEL_TESTS = "1"` sebelum pytest; tanpa itu tes terkait model ditandai skipped.

## Milestone 1 dan 2

```bash
uv run --locked proyek-certan --input data/sample_incidents.json
uv run --locked python -m proyek_certan.constraint_solver.assignment_cli --incidents data/sample_incidents.json --technicians data/sample_technicians.json
```

Implementasi M1/M2 dipertahankan. Data insiden/teknisi sintetis; solver CSP mencari assignment valid tanpa objective optimasi.

## Struktur dan arsip

| Lokasi | Fungsi |
|---|---|
| [src/proyek_certan](src/proyek_certan/) | Kode M1/M2, `corpus/` untuk preprocessing, `knowledge/` untuk M3 |
| [data/corpus/raw](data/corpus/raw/) | 15 PDF sumber |
| [data/corpus/final](data/corpus/final/) | Satu korpus aktif dan manifest provenance |
| [evaluation](evaluation/) | Evaluator, benchmark aktif dan bukti penelitian terpilih |
| [tests](tests/) | Pengujian implementasi aktif |

Riwayat lengkap sebelum pengurangan file tersimpan pada tag **`archive/m3-before-minimal-cleanup-20261106`**, commit `bc0c4c1a49d977236378c73e26794332b2056c54`. Buka arsip dalam worktree terpisah:

```bash
git -c core.autocrlf=false worktree add ../CERTAN-M3-research archive/m3-before-minimal-cleanup-20261106
```

Tag bersifat lokal sampai dikirim ke remote. Saat membagikan repository, sertakan tag tersebut dengan `git push origin archive/m3-before-minimal-cleanup-20261106`. [Inventaris cleanup dan checksum bukti](evaluation/evidence.json) mencatat file yang dikeluarkan. Laporan dan eksperimen historis dibaca menurut versi asalnya.

## Tim dan lisensi
Rony Reynaldy Pangaribuan, Doydenggan Simanjuntak, dan Indah Nainggolan. Kode berlisensi [MIT](LICENSE); hak penggunaan sumber korpus dicatat terpisah pada manifest.

## Demonstrasi Milestone 4

Dari root repository, jalankan PowerShell berikut setelah mengatur variabel
lingkungan GEMINI_API_KEY secara lokal. Jangan simpan nilainya di Git.
Operasi menggunakan SQLite sintetis, **bukan data IT Del**. Agen tidak
mengubah infrastruktur jaringan atau database operasional.

```powershell
uv sync --locked
uv run --locked python -m proyek_certan.knowledge.final_cli verify --index
uv run --locked python -m proyek_certan.mcp_server --seed
uv run --locked python -m proyek_certan.agent_cli "Prioritaskan insiden menggunakan UCS lalu rekomendasikan teknisi dan slot menggunakan CSP."
uv run --locked python -m proyek_certan.agent_cli "Bagaimana mendiagnosis masalah DNS pada klien Windows?"
uv run --locked pytest -q
```

Jika indeks belum tersedia, jalankan perintah M3 index lebih dahulu. Agen
menjalankan FastMCP sebagai proses terpisah melalui stdio. Jawaban berupa klaim Bahasa Indonesia yang masing-masing merujuk bukti
terpilih (kutipan dan metadata chunk, atau data/rekomendasi tool). Bukti
mentah tetap tersedia dalam keluaran JSON. Trace JSON menampilkan aksi, observasi, koreksi, dan status,
tanpa chain of thought. Lakukan demonstrasi dengan data contoh saja; trace
memuat argumen serta observasi. Tidak ada ambang cosine produksi yang diklaim.

Benchmark live (40 skenario; suite tersebut mencakup satu kasus DNS historis):
```powershell
$runId = Get-Date -Format "yyyyMMdd-HHmmss"
uv run --locked python evaluation/benchmarks/milestone4_v2.py --output ".local/m4-$runId.json"
```

Evaluator memeriksa klaim terhadap kriteria skenario, sumber, ID operasional,
dan urutan UCS ke CSP. Precision dan groundedness otomatis masih berupa proxy;
dukungan semantik lengkap memerlukan audit pembaca. Gunakan
`evaluation/benchmarks/adjudicate_milestone4.py TRACE REVIEW --output SCORE`
untuk menghitung skor dari keputusan per klaim dan per sitasi. File REVIEW
harus memuat hash SHA-256 trace, verdict beserta alasan, dan penilaian
ketepatan serta kelengkapan untuk setiap jawaban. Sumber alternatif boleh
diterima bila benar-benar mendukung klaim. Hasil live ditulis bertahap,
jadi hasil parsial dapat dibedakan dari run lengkap melalui jumlah kasus. Status kegagalan layanan bukan penolakan
out-of-domain. Tes planner terskrip tidak mengukur kualitas Gemini.

## Demonstrasi Milestone 5

Atur `GEMINI_API_KEY` di lingkungan lokal. Dari root repositori, siapkan
indeks ChromaDB dan basis data operasional sintetis lalu jalankan dashboard.

```bash
uv sync --locked
uv run --locked python -m proyek_certan.knowledge.final_cli index
uv run --locked python -m proyek_certan.knowledge.final_cli verify --index
uv run --locked python -m proyek_certan.mcp_server --seed
uv run --locked python app.py
```

Buka alamat lokal yang muncul di terminal. FastMCP diluncurkan melalui stdio
oleh aplikasi. Gunakan `python app.py` jika lingkungan proyek sudah aktif.
Pilihan **Tema** di bagian atas dashboard menyediakan mode Sistem, Terang,
dan Gelap tanpa mengubah percakapan atau bukti yang sedang ditampilkan.
Layout desktop menempatkan **Percakapan baru** di sidebar, percakapan dan
input operator di area utama, serta jejak aktivitas dan sumber di panel kanan.
Pada layar sempit, bagian-bagian itu tersusun vertikal.

- Pilih contoh UCS → CSP dan kirim. Cocokkan urutan insiden serta tabel
  teknisi/slot di **Bukti operasional FastMCP** dengan panggilan UCS lalu CSP
  di **Jejak aktivitas agen**. Tidak ada penugasan yang disimpan.
  Validasi klaim menolak penyebutan rekomendasi CSP sebagai penugasan yang
  sudah dilakukan; operator tetap memutuskan tindakan akhir.
- Lanjutkan dengan pertanyaan yang merujuk insiden dari jawaban sebelumnya.
  Agen menggunakan konteks empat giliran berhasil dan mengambil bukti untuk
  pertanyaan saat ini. Coba “Siapa teknisi untuk insiden yang tadi
  diprioritaskan?” dan periksa adanya panggilan alat baru. **Batalkan**
  menghentikan giliran aktif tanpa menghapus riwayat selesai; **Percakapan
  baru** juga mengosongkan konteks. Pekerjaan indeks yang sudah berjalan di
  thread dapat selesai di latar belakang, tetapi hasilnya tidak dipakai.
- Tanyakan cara diagnosis masalah DNS pada klien Windows dan buka kutipan
  dari **Rujukan dokumen** untuk memeriksa potongan sumber dan tautannya.
  Dokumen DNS saat ini terutama mendukung pemeriksaan awal konfigurasi IP dan
  konektivitas klien; jangan menganggap ringkasan itu sebagai prosedur diagnosis
  lengkap tanpa sumber tambahan. Jika bukti tidak cukup, agen harus membatasi
  jawaban atau menolak klaim yang tidak didukung.

Dashboard mengalirkan aktivitas nyata saat penemuan alat, perencanaan,
panggilan alat, dan pemeriksaan bukti. Setelah keputusan lengkap lolos
validasi sitasi dan review dukungan bukti, generator menayangkan teks klaim
tervalidasi token demi token beserta panel sumbernya. Riwayat sesi baru
disimpan pada pembaruan akhir. Dashboard menerima keputusan dari API streaming
Gemini dan merakit fragmen JSON di server. Chat hanya menampilkan hasil setelah
validasi, sehingga teks tidak muncul serentak dengan generasi mentah model.
Panel bukti dikirim sekali selama streaming agar kutipan tetap dapat dibuka
tanpa dirender ulang pada setiap potongan teks.
Permintaan agen diproses satu per satu pada antrean Gradio untuk menghindari
pemuatan embedding dan panggilan model bersamaan yang membebani demo lokal.

Jalankan `uv run --locked pytest` untuk regresi. Tes dashboard dengan
respons terskrip memeriksa integrasi antarmuka, bukan kualitas Gemini.

Dokumentasi laporan dapat merujuk SHA yang dipakai untuk menjalankan skenario
demo, hasil aktual, dan tangkapan layar dari giliran yang sama. Lihat
[hasil uji dan alur video T05](docs/milestone-5/demo.md). Jalankan satu
pertanyaan DNS sebelum merekam. Pada peluncuran, dashboard kini memuat model
embedding terlebih dahulu dan baru menerima koneksi setelah pesan
`Model embedding siap untuk pencarian dokumen.` muncul; proses pertama ini
dapat berlangsung lama. Bila indeks atau model tidak tersedia, dashboard
tetap dapat dibuka dan memberi status kegagalan pencarian yang spesifik.
