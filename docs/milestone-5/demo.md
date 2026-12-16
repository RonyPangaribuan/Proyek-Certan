# Bukti uji demo T05 — Grup 13

Untuk Doy (laporan) dan Indah (video): gunakan langkah penyiapan dari
[README](../../README.md#demonstrasi-milestone-5). Data FastMCP sintetis; slot dan
teknisi yang tampil adalah rekomendasi, bukan penugasan yang telah disimpan.

## Perilaku yang didemonstrasikan

Status alat tampil selama pemrosesan. Teks jawaban pertama muncul setelah
keputusan JSON lengkap lolos validasi sitasi dan review bukti; generator Gradio
menayangkan teks klaim tervalidasi token demi token dengan bukti tersedia di
panel. Riwayat hanya disimpan pada akhir giliran. Dashboard menggunakan API
streaming Gemini untuk keputusan; fragmen mentah tidak dirender ke chat. Probe
`generate_content_stream` dengan skema asli menghasilkan tiga fragmen yang
setelah digabung lolos validasi sebagai keputusan `call`. Fragmen mentah tidak
dikirim ke chat.

Uji browser pada perubahan streaming: 390 px tanpa overflow horizontal
(lebar konten 375 px), contoh mengisi input, Batalkan menghentikan giliran,
dan Percakapan baru mengosongkan chat. Desktop 1440 px dipakai untuk mengukur
giliran UCS → CSP dan follow-up.

## Hasil pengukuran live (14 Desember 2026)

Tiga prompt berurutan memakai satu sesi `gradio_client` menuju dashboard
`uv run --locked python app.py`, dengan Gemini, ChromaDB, dan FastMCP asli.
Waktu pertama dihitung sejak pengiriman sampai frame teks pertama diterima;
waktu total sampai hasil akhir. Indeks lolos verifikasi: 503 chunk, 15
dokumen, dimensi 384. Input kosong ditolak dalam 0,91 detik dan sesi yang
sama melanjutkan semua prompt di bawah.

| Prompt | Pertama / total | Hasil dan bukti yang diperiksa |
| --- | --- | --- |
| Prioritaskan insiden dengan UCS, lalu rekomendasikan teknisi dan slot dengan CSP. | 9,28 / 9,59 dtk | Dua pembaruan teks; jejak UCS `E1.1` → CSP `E2.1`. Baris pertama tabel: `INC011 → TECH004 → SLOT_3`. |
| Siapa teknisi untuk insiden pertama yang tadi diprioritaskan? | 9,70 / 9,97 dtk | Dua pembaruan teks; agen mengambil ulang prioritas `E3.1` dan rekomendasi `E4.1` untuk menjawab `INC011 → TECH004 → SLOT_3`. |
| Bagaimana cara mendiagnosis masalah DNS pada klien Windows? | 122,66 / 122,88 dtk | Dua pembaruan teks, dua timeout pencarian sebelum berhasil. `DOC02-0001` (`E3.2`) mendukung pemeriksaan IP/konektivitas; `DOC02-0002` (`E3.6`) mendukung rekomendasi agar cache DNS klien tidak dinonaktifkan. |

Uji DNS tambahan dengan cache proses hangat di browser: teks pertama
11,22 detik, selesai 11,27 detik; pencarian ChromaDB 0,54 detik. Accordion
jejak dan panel sitasi dibuka; tautannya menuju [Microsoft Learn](https://learn.microsoft.com/en-us/troubleshoot/windows-server/networking/troubleshoot-dns-guidance).
Pada uji sebelumnya proses sempat gagal alokasi memori setelah dua pemuatan
bobot bersamaan; pengulangan dengan pemuatan tunggal selesai tanpa crash,
tetapi latensi dingin masih menjadi batas stabilitas.

## Perbaikan kesiapan startup

Pada revisi berikutnya, `app.py` memuat embedding sebelum Gradio membuka
alamat lokal. Uji DNS pertama setelah alamat tersedia: teks pertama 20,22
detik, selesai 20,53 detik, dua frame klaim, dan status MCP selesai dalam
8,1 detik. Pemanasan startup sendiri dapat lama; pengukuran durasi startup
yang konsisten belum diperoleh, sehingga hasil ini tidak membuktikan latensi
ujung-ke-ujung sejak proses dijalankan. Kegagalan indeks/model tetap
menampilkan pesan dan dashboard masih dapat dibuka.

Suite akhir: 193 lulus, 2 dilewati. Kegagalan checksum historis tidak muncul
lagi pada run ini; pemeriksaan dan bukti historis tidak diubah.
Tes terskrip terpisah memeriksa dua frame multi-klaim, sumber di setiap frame,
penolakan klaim yang tidak lolos review atau sitasi, pembatalan generator,
serta kasus indeks hilang. Indeks live tidak dihapus untuk menguji kegagalan.

## Uji ulang dashboard (16 Desember 2026)

Dua sesi lokal terpisah melalui antrean Gradio, memakai Gemini, FastMCP,
dan ChromaDB nyata dengan cache embedding lokal. Kriteria: giliran UCS-CSP
menampilkan kedua alat, follow-up mengembalikan INC011 dan TECH004,
dan DNS menampilkan pencarian serta kutipan DOC02.

| Sesi | UCS-CSP | Follow-up | DNS | Reset |
| --- | --- | --- | --- | --- |
| 1 | Gagal pada planner (39,00 dtk) | Jawaban sesuai (28,10 dtk), tetapi giliran sebelumnya gagal sehingga bukan bukti konteks | Lulus (11,90 dtk) | Lulus |
| 2 | Lulus (28,22 dtk) | Gagal pada planner (34,13 dtk) | Lulus (29,00 dtk) | Lulus |

Sebelum penambahan fallback stream, satu sesi menuntaskan ketiga skenario
secara berurutan dengan konteks dan sumber baru. Pada kode terakhir, kegagalan
planner di dua sesi tidak merusak chat: pertanyaan DNS sesudahnya tetap
berhasil. Fallback akibat stream terputus diverifikasi terpisah dengan tes
deterministik, bukan dianggap berhasil pada dua gangguan live tersebut.
Regresi kode terakhir: 201 lulus, 2 skip. Latensi dan ketersediaan Gemini
masih membatasi klaim stabilitas maksimal.

Pemeriksaan terfokus lanjutan pada branch `milestone-5`, satu sesi Gradio:
`planner_unavailable` tidak terulang. Giliran UCS-CSP (32,22 dtk) berhasil
memanggil kedua alat, tetapi enam kandidat jawaban (langkah 3–8) ditolak
sebagai `invalid_claim` sehingga giliran gagal. Log Gemini menunjukkan stream
selesai tanpa galat transport; alasan spesifik penolakan klaim tidak
tercatat oleh probe. Follow-up (10,02 dtk) berhasil dengan panggilan UCS dan
CSP baru, tetapi bukan bukti penggunaan konteks dari giliran pertama yang
gagal. Penyebab kegagalan planner sebelumnya tetap belum terverifikasi.
Tidak ada perubahan kode atau pengulangan sesi.

Verifikasi logging (16 Desember 2026, satu sesi Gradio): UCS → CSP lulus
dalam 36,63 dtk setelah empat `invalid_claim` yang berhasil dikoreksi.
Pertanyaan lanjutan lulus dalam 17,93 dtk setelah satu `invalid_arguments`;
giliran itu mengambil rekomendasi baru dan menampilkan INC011/TECH004.
`planner_unavailable` tidak terulang dan tidak ada log kegagalan planner
atau reviewer pada sesi ini. Empat tes logging terkait lulus, termasuk
HTTP 429/503, exception tanpa status, dan kegagalan reviewer dengan status
dari objek respons. Log tidak memuat pesan exception atau data permintaan.

### Verifikasi stabilitas satu sesi (16 Desember 2026)

Satu sesi browser baru pada dashboard lokal branch `milestone-5`; aplikasi
menyiapkan embedding dari cache. Durasi diukur dari klik Kirim hingga status
akhir di browser. Tidak ada reset atau pengulangan.

| Giliran | Status | Durasi |
| --- | --- | --- |
| 1. UCS → CSP | UCS selesai pada langkah 1 (0,11 dtk), lalu CSP pada langkah 2 (0,06 dtk). Tiga kandidat ditolak sebagai `invalid_claim`, lalu planner gagal pada langkah 6. | 26,66 dtk |
| 2. Teknisi untuk insiden pertama | Tidak dikirim setelah Gemini menolak permintaan pada giliran 1; konteks tidak terverifikasi. | — |
| 3. Diagnosis DNS Windows | Tidak dikirim; retrieval ChromaDB dan pembukaan sitasi DNS tidak terverifikasi pada sesi ini. | — |

Log server: `planner_unavailable step=6 exception_type=ClientError http_status=429 duration_seconds=2.9421`.
Tidak ada timeout atau kegagalan reviewer yang tercatat. Percobaan dihentikan
karena respons HTTP 429, bukan karena batas waktu.

## Regresi HTTP 503 pada reviewer

**Tes terskrip (bukan Gemini live).** Transport HTTP uji menyuntikkan respons
ke SDK Google Gen AI yang dipakai reviewer, tanpa mengganti mekanisme retry.
Konfigurasi yang ada dipertahankan: dua percobaan total, timeout transport
15 detik, jeda retry maksimal 2 detik, dan batas 180 detik untuk giliran agen.
Tidak ada retry tambahan di aplikasi.

| Respons reviewer | Hasil |
| --- | --- |
| 503 → 200 | Klaim dan panel sitasi tampil setelah reviewer menyetujui jawaban. |
| 503 → 503 | Status `review_unavailable` dan pesan “Dokumen ditemukan. Layanan pemeriksaan sitasi sedang tidak tersedia. Coba lagi sebentar.” muncul. Jejak pencarian dan riwayat giliran sebelumnya tetap tersedia; klaim dan sitasi giliran gagal tidak diterbitkan. Pertanyaan berikutnya berhasil dalam sesi yang sama. |

`uv run --locked pytest -q tests/test_milestone4.py tests/test_dashboard.py`:
39 lulus.

**Uji live dashboard (16 Desember 2026).** DNS mandiri berhasil: 20,41 dtk
dari klik Kirim sampai status akhir di browser (15,8 dtk menurut agen).
`search_knowledge` selesai dalam 0,93 dtk. Sitasi `E1.4` (`DOC02-0001`)
dibuka; kutipan mendukung pemeriksaan konfigurasi IP dan konektivitas klien.
Tautannya berhasil membuka [Microsoft Learn](https://learn.microsoft.com/en-us/troubleshoot/windows-server/networking/troubleshoot-dns-guidance).

Sesi lengkap terpisah berhasil tanpa reset di antara giliran. Durasi browser
diukur dari klik Kirim sampai status akhir; durasi agen berasal dari dashboard.

| Giliran | Status dan bukti | Browser / agen |
| --- | --- | --- |
| UCS → CSP | Selesai; UCS `E1.1` (0,26 dtk), lalu CSP `E2.1` (0,07 dtk). Rekomendasi pertama: `INC011 → TECH004 → SLOT_3`. | 66,86 / 61,2 dtk |
| Follow-up teknisi insiden pertama | Selesai; satu `invalid_arguments` dikoreksi, lalu `recommend_assignments` mengambil bukti baru `E2.1` (0,09 dtk). Jawaban merujuk `INC011 → TECH004 → SLOT_3`. | 23,88 / 19,9 dtk |
| Diagnosis DNS Windows | Selesai; `search_knowledge` (0,43 dtk) menghasilkan sitasi `E1.1` dan `E1.6`. Panel sitasi `E1.1` (`DOC02-0001`) dibuka dan tautan cocok dengan Microsoft Learn. | 25,08 / 20,1 dtk |

Tidak ada kegagalan reviewer yang muncul di dashboard pada kedua uji live.
Pemulihan dari 503 dibuktikan oleh tes terskrip, bukan oleh hasil live ini.

## Alur video (maksimal 3 menit)

- **0:00–0:20** — Tunjukkan dashboard, data sintetis, dan status MCP.
- **0:20–1:05** — Kirim prompt UCS → CSP. Tunjukkan teks tervalidasi yang mengalir,
  jejak urutan alat, dan cocokkan baris prioritas pertama dengan tabel.
- **1:05–1:35** — Kirim follow-up di sesi yang sama. Buka jejak
  `recommend_assignments` untuk memperlihatkan bukti baru.
- **1:35–2:25** — Jalankan DNS Windows dan buka panel sitasi. Cocokkan
  pemeriksaan IP/konektivitas dengan bagian klien pada dokumen sumber.
- **2:25–2:50** — Tunjukkan Batalkan dan Percakapan baru, lalu jelaskan
  bahwa token yang ditayangkan berasal dari klaim yang sudah divalidasi,
  bukan fragmen JSON mentah Gemini.

Siapkan cache model dan coba DNS sekali pada proses demo sebelum merekam.
Jika waktu tunggu dipotong dalam video, beri tanda potongan dan gunakan
waktu aktual dari hasil uji pada laporan.
