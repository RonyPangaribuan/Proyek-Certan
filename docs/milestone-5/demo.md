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
