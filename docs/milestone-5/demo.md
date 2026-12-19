# Bukti uji demo T05 — Grup 13

Untuk Doy (laporan) dan Indah (video): gunakan langkah penyiapan dari
[README](../../README.md#demonstrasi-milestone-5). Data FastMCP sintetis; slot dan
teknisi yang tampil adalah rekomendasi, bukan penugasan yang telah disimpan.

## Perilaku baseline sebelum prototipe streaming DNS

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

## Pengukuran latensi dan koreksi skema

**Tes terskrip.** Planner mengirim `incident_ids` berbentuk string, lalu
menghilangkan field itu. Kedua panggilan ditolak dengan koreksi yang menyebut
`recommend_assignments`, `incident_ids`, dan format daftar ID insiden.
FastMCP hanya menerima panggilan CSP dengan daftar yang valid. Tes dashboard
memeriksa kolom Planner, Alat, dan Reviewer, serta jumlah panggilan model
pada giliran berhasil dan ketika reviewer gagal. Suite terfokus: 39 lulus.

Jumlah panggilan model adalah jumlah pemanggilan planner dan reviewer oleh
agen, bukan jumlah permintaan HTTP; retry SDK dan fallback dari stream
tercakup dalam durasi pemanggilan model terkait.

**Uji live (16 Desember 2026).** Satu sesi dashboard, tanpa reset:
UCS → CSP → follow-up → DNS. Embedding dimuat dari cache lokal; Gemini,
FastMCP, dan ChromaDB digunakan langsung. Waktu browser dihitung sejak klik
Kirim: teks pertama berarti teks jawaban tervalidasi pertama, bukan status
aktivitas. Durasi fase dijumlahkan dari angka yang ditampilkan di jejak.

| Giliran | Teks pertama / total browser | Model | Planner / alat / reviewer | Hasil dan koreksi |
| --- | --- | --- | --- | --- |
| UCS → CSP | 56,73 / 58,33 dtk | 4 | 51,29 / 0,26 / 1,43 dtk | Selesai tanpa koreksi. UCS langkah 1 (0,16 dtk), CSP langkah 2 (0,10 dtk); rekomendasi pertama `INC011 → TECH004 → SLOT_3`. |
| Follow-up teknisi insiden pertama | Tidak ada / 59,70 dtk hingga koneksi antrean selesai¹ | 5 | 56,02 / 0,22 / — dtk | `invalid_citation` pada langkah 2 dan `invalid_claim` pada langkah 3. Planner gagal dengan HTTP 503 pada langkah 5 (24,05 dtk); tidak ada review atau jawaban tervalidasi. |
| Diagnosis DNS Windows | 34,26 / 34,72 dtk | 3 | 23,53 / 1,06 / 6,03 dtk | Selesai tanpa koreksi setelah follow-up gagal; jawaban mengutip `E1.2` dan `E1.6`. |

¹ Pengukur tampilan follow-up keliru membaca status giliran sebelumnya
saat indikator antrean muncul. Angka di tabel berasal dari akhir respons
`/queue/data` menurut browser, bukan waktu tampilan status akhir.

Dibanding sesi sebelumnya, total UCS–CSP turun 8,53 dtk (66,86 → 58,33),
tetapi DNS naik 9,64 dtk (25,08 → 34,72). Follow-up sebelumnya berhasil
dalam 23,88 dtk; percobaan ini gagal sehingga tidak sebanding. Sesi baru
tidak menuntaskan ketiga giliran dan satu sampel ini tidak membuktikan
penurunan latensi. Jejak menunjukkan planner menjadi fase terlama untuk
UCS–CSP. Tidak ada `invalid_arguments` pada sesi live ini; pemulihan
argumen CSP dibuktikan oleh tes terskrip. Pengukuran ulang diperlukan untuk
membandingkan latensi pada sesi-sesi yang sama-sama berhasil.

## Rencana terstruktur UCS → CSP

**Tes terskrip.** Rencana `plan_ucs_csp` memakai tiga panggilan model logis:
memilih rencana, menyusun jawaban, dan memeriksa klaim beserta sitasi. Jalur
lama memakai empat karena planner juga memilih CSP setelah hasil UCS.
Jejak tetap mencatat UCS dan CSP sebagai dua langkah dengan durasi dan
sitasi sendiri. CSP menerima daftar ID sesuai urutan hasil UCS, tanpa
disusun ulang oleh model. Jika UCS gagal atau daftar tidak lolos skema
CSP, panggilan CSP tidak dijalankan. Permintaan campuran tetap mencari
dokumen diagnosis/SOP; klaim yang ditolak reviewer tidak ditayangkan.
Suite terfokus: 46 lulus.

**Uji live (17 Desember 2026).** Satu sesi browser tanpa reset di antara
giliran, dengan Gemini, FastMCP, dan ChromaDB; embedding memakai cache lokal.
Waktu dihitung dari klik Kirim sampai teks jawaban tervalidasi pertama dan
sampai status akhir. Jumlah model adalah pemanggilan logis agen, bukan
jumlah permintaan HTTP ke Gemini.

| Giliran | Model | Teks pertama / total browser | Status |
| --- | ---: | --- | --- |
| UCS → CSP | 3 | 8,21 / 9,63 dtk | Selesai. Langkah 1 UCS (0,19 dtk, `E1.1`), langkah 2 CSP (0,09 dtk, `E2.1`) tanpa planner, langkah 3 jawaban dan review. Rekomendasi pertama `INC011 → TECH004 → SLOT_3`. |
| Follow-up teknisi insiden pertama | 11 | — / 20,46 dtk | `iteration_limit`. Argumen langkah 1 ditolak, lalu CSP berhasil pada langkah 2. `invalid_claim` dan `insufficient_support` mencegah jawaban terbit; batas tercapai pada langkah 8. |
| Diagnosis DNS Windows | 3 | 10,49 / 11,03 dtk | Selesai setelah follow-up gagal. `search_knowledge` menghasilkan sitasi `E1.2` dan `E1.6`. |

**Jumlah panggilan:** jalur UCS–CSP turun dari empat ke tiga pada jejak
live dan terverifikasi dalam tes terskrip. **Latensi terukur:** UCS–CSP
turun dari 58,33 ke 9,63 dtk dalam dua pengamatan ini (selisih 48,70 dtk).
Durasi planner juga berbeda jauh (51,29 vs. 3,53 dtk), jadi seluruh selisih
tidak bisa diatribusikan ke satu panggilan yang dihemat. Uji ini belum
membuktikan latensi yang konsisten atau kelulusan seluruh sesi: follow-up
gagal tanpa menayangkan klaim, tetapi DNS tetap bisa berjalan tanpa reset.
Kegagalan follow-up adalah batas langkah, bukan kegagalan HTTP yang tercatat.

## Follow-up rekomendasi historis

**Diagnosis.** Jejak lama menolak argumen pada langkah 1, menjalankan CSP
pada langkah 2, lalu menolak kandidat jawaban pada langkah 3–8: tiga
`invalid_claim` dan tiga `insufficient_support`. Alasan rinci reviewer
dan argumen CSP yang dikirim pada run lama tidak tercatat. Kode lama
menyimpan tanya-jawab sebagai teks dan selalu meminta bukti baru, sehingga
tidak bisa merujuk bukti CSP yang sudah disahkan. Reproduksi dengan data
demo membuktikan bahwa cakupan CSP mengubah hasil: ranking lengkap memberi
`INC011 → TECH004 → SLOT_3`, sedangkan menghitung INC011 saja memberi
`INC011 → TECH001 → SLOT_1`. Perbedaan ini tidak membuktikan alasan
internal reviewer pada run lama.

**Tes terskrip.** Hasil gabungan tetap memakai tiga panggilan model. Setelah
review lulus, sesi menyimpan ID pertama, teknisi, slot, dan bukti UCS/CSP.
Lookup historis menggunakan rujukan `G1-E1.1` dan `G1-E2.1` dengan
nol panggilan model atau alat. Reset dan sesi lain tidak memiliki rujukan
tersebut. Permintaan hitung ulang mengambil bukti CSP baru dan menampilkan
hasil sesuai cakupan permintaan. Batas langkah tidak berubah.

**Uji live (17 Desember 2026).** Browser mengukur dari klik Kirim hingga
teks tervalidasi pertama dan hingga status akhir. Setiap sesi memakai
dashboard yang sama dan tidak direset di antara giliran. Kolom Model
menghitung pemanggilan planner dan reviewer oleh agen, bukan retry HTTP.

| Sesi | Giliran | Model | Teks pertama / total browser | Status dan rujukan |
| --- | --- | ---: | --- | --- |
| 1 | UCS → CSP | 3 | 18,95 / 19,27 dtk | Lulus; `INC011 → TECH004 → SLOT_3`, `E1.1` dan `E2.1`. |
| 1 | Follow-up historis | 0 | 0,17 / 0,34 dtk | Lulus; hasil sama dari `G1-E1.1` dan `G1-E2.1`. Tidak ada pemanggilan UCS/CSP. |
| 1 | DNS | 3 | 18,23 / 18,90 dtk | Lulus; panel `E1.4` (`DOC02-0001`) dibuka dan menampilkan rujukan Microsoft Learn. |
| 2 (sesi baru) | UCS → CSP | 3 | 10,86 / 11,18 dtk | Lulus; `INC011 → TECH004 → SLOT_3`, `E1.1` dan `E2.1`. |
| 2 | Follow-up historis | 0 | 0,20 / 0,35 dtk | Lulus; hasil sama dari `G1-E1.1` dan `G1-E2.1`. Tidak ada pemanggilan UCS/CSP. |
| 2 | DNS | 3 | 19,98 / 20,58 dtk | Lulus; panel `E1.2` (`DOC02-0001`) dibuka dan menampilkan rujukan Microsoft Learn. |

Ketiga giliran lulus di kedua sesi pada versi yang sama. Follow-up turun
dari percobaan lama yang gagal setelah 11 panggilan menjadi nol karena
merujuk hasil yang sudah diperiksa, bukan meminta rekomendasi baru.
Tautan `DOC02-0001` membuka [Microsoft Learn](https://learn.microsoft.com/en-us/troubleshoot/windows-server/networking/troubleshoot-dns-guidance);
bagian *Client-side issues* memuat konfigurasi IP dan konektivitas jaringan.

## Prototipe streaming klaim DNS (17 Desember 2026)

Revisi yang diuji: commit dasar `326a782c24c66407bcf776fb16321e084d1ab88e`
dengan patch working tree. Hash blob diff kode dan tes:
`7bb76dfe56fcfe483773837669cf3c2b9a3e5f58` (keluaran
`git diff --binary -- app.py src/proyek_certan/agent_cli.py src/proyek_certan/agent_core.py src/proyek_certan/gemini.py tests/test_dashboard.py | git hash-object --stdin`).

**Tes terskrip.** Tes menahan fragmen dari model sebelum objek klaim kedua
lengkap. Gradio sudah menerima klaim pertama dan kartu sitasi yang sama
sebelum tes melepas respons kedua. ID palsu tidak dikirim ke reviewer.
HTTP 503 pada review klaim kedua menahan klaim tersebut, mempertahankan
klaim pertama yang telah lolos, dan sesi bisa melanjutkan pertanyaan.
Menutup generator dashboard juga menutup stream model yang tertahan.
Suite terfokus: 49 lulus.

**Uji live.** DNS mandiri lalu sesi baru UCS → CSP → follow-up → DNS tanpa
reset antargiliran. Embedding dari cache, retrieval ChromaDB, dan Gemini
nyata. Browser mengukur sejak klik Kirim; kolom *akhir model* di browser
adalah saat status akhir stream diterima. Jumlah model adalah panggilan
logis planner/generasi/reviewer, bukan permintaan HTTP akibat retry.

| Uji | Giliran | Model | Klaim pertama / akhir model / total browser | Hasil |
| --- | --- | ---: | --- | --- |
| Mandiri | DNS | 4 | 18,19 / 17,63 / 19,63 dtk | Lulus; dua klaim, dua review; panel `E1.4` dibuka. |
| Sesi lengkap | UCS → CSP | 3 | 15,35 / — / 16,03 dtk | Lulus; `INC011 → TECH004 → SLOT_3`, `E1.1` dan `E2.1`. |
| Sesi lengkap | Follow-up historis | 0 | 0,35 / — / 0,41 dtk | Lulus; `G1-E1.1` dan `G1-E2.1`. |
| Sesi lengkap | DNS | 4 | 16,12 / 15,42 / 17,06 dtk | Lulus; dua klaim, dua review; panel `E1.2` dibuka. |

Sejak awal **generasi DNS di server**, klaim terakhir diterima pada
1,766 / 1,720 dtk (mandiri / sesi lengkap), stream berakhir pada
1,783 / 1,725 dtk, dan klaim pertama lolos review pada 2,355 / 2,353 dtk.
Kedua sitasi yang dibuka mengarah ke `DOC02-0001`. Bagian
[*Client-side issues* di Microsoft Learn](https://learn.microsoft.com/en-us/troubleshoot/windows-server/networking/troubleshoot-dns-guidance#client-side-issues)
mencantumkan konfigurasi IP dan konektivitas jaringan, sesuai klaim pertama.

**Dampak dan kesimpulan rubrik.** Jumlah model DNS naik dari 3 ke 4 karena
dua review per klaim menggantikan satu review jawaban lengkap. UCS–CSP
tetap 3 dan follow-up tetap 0. Total DNS dalam sesi ini (17,06 dtk)
tidak lebih lambat dari dua sampel baseline (18,90 dan 20,58 dtk);
sampel ini belum cukup untuk menyimpulkan perubahan latensi yang konsisten.
Yang dikirim adalah **klaim tervalidasi dengan sitasi**, bukan token mentah
atau simulasi ketikan. Tes membuktikan klaim dapat tampil sebelum bagian
berikutnya selesai dihasilkan. Pada kedua uji live, review pertama lebih
lama daripada sisa generasi: klaim pertama tampil sebelum giliran selesai
diproses, **tetapi sesudah generasi Gemini berakhir**. Tumpang tindih
tayangan dengan generasi live belum terbukti. Naskah rubrik T05 terpisah tidak
ditemukan di repo atau Drive; kriteria di sini mengikuti brief tugas.

## Verifikasi T05 Bagian 2 (19 Desember 2026)

Branch `milestone-5`, SHA lokal yang diuji
`4f4e384e9b104777afeee3817a5a215506203aa5`. Working tree bersih sebelum
pengujian. Dashboard dijalankan dengan `uv run --locked python app.py`
dan konfigurasi Gemini lokal; terminal mencetak `http://127.0.0.1:7861`.

Pertanyaan DNS dikirim dari percakapan baru. Percobaan pertama berhasil
menjalankan `search_knowledge`, tetapi reviewer menolak klaim
(`insufficient_support`). Stream model berakhir pada 1,019 dtk; tidak ada
klaim yang disetujui atau sitasi yang diterbitkan. Pengulangan dari
percakapan baru menghasilkan dua klaim tervalidasi:

| Pengukuran | Peristiwa | Waktu (dtk) |
| --- | --- | ---: |
| Server, sejak generasi DNS dimulai | Stream model berakhir | 1,074 |
| Server, sejak generasi DNS dimulai | Klaim pertama disetujui | 1,610 |
| Browser, sejak klik Kirim | Status “Stream model DNS selesai” terlihat | 5,946 |
| Browser, sejak klik Kirim | Klaim konfigurasi IP dan kartu `[E1.4]` terlihat pada bingkai yang sama | 6,264 |
| Browser, sejak klik Kirim | Klaim pengujian konektivitas menyusul, juga dengan `[E1.4]` | 6,931 |
| Browser, sejak klik Kirim | Status akhir dan jejak server terlihat | 7,398 |

Kartu `[E1.4] DNS troubleshooting guidance` dibuka di browser. Kutipan
`DOC02-0001` memuat “client-side issues (such as IP configuration and
network connectivity)”; halaman [Microsoft Learn](https://learn.microsoft.com/en-us/troubleshoot/windows-server/networking/troubleshoot-dns-guidance#client-side-issues)
yang dibuka juga mencantumkan “IP configuration” dan “Network connectivity”
pada bagian *Client-side issues*. Keduanya cocok dengan klaim yang tampil.

**Kesimpulan untuk video:** klaim pertama tampil bersama sitasinya, 0,667 dtk
sebelum klaim kedua di browser. Jejak server menunjukkan stream berakhir
0,536 dtk sebelum review pertama lulus. Rekam pembaruan klaim bertahap,
pembukaan kartu `[E1.4]`, dan perbandingan waktu di jejak; jangan menyatakan
klaim tampil sebelum generasi Gemini berakhir. Tidak ada perubahan kode:
`on_claim` sudah meneruskan klaim dan bukti yang lulus ke satu pembaruan.
Payload reviewer tidak diubah karena pengukuran ini tidak mengisolasi
biaya metadata dari durasi review.

Suite terfokus `uv run --locked pytest -q tests/test_milestone4.py tests/test_dashboard.py`:
50 lulus, termasuk tes yang menahan klaim kedua dan memeriksa klaim pertama
beserta sitasinya sebelum stream berakhir.

**Regresi live, satu sesi browser tanpa reset** (waktu dari klik Kirim):

| Giliran | Status akhir browser | Hasil |
| --- | ---: | --- |
| UCS → CSP | 9,603 dtk | Kedua alat selesai. Klaim UCS mencantumkan `INC011` (`E1.1`); klaim CSP mencantumkan `TECH004` dan `SLOT_3` (`E2.1`), tetapi tidak mengulang ID insiden. |
| Follow-up historis | 0,222 dtk | Gagal: “Belum ada rekomendasi UCS–CSP tervalidasi dalam sesi ini.” Nol panggilan model. |
| DNS | 10,449 dtk | Lulus; klaim dan kartu `E1.2` terlihat pada 9,639 dtk, lalu klaim dan kartu baru `E1.6` pada 10,157 dtk. Jejak server: stream berakhir pada 1,099 dtk dan review pertama lulus pada 1,809 dtk. |

`reviewed_first_assignment` mensyaratkan ID insiden, teknisi, dan slot
dalam klaim yang sama dengan sitasi CSP. Jawaban UCS–CSP pada sesi ini
memisahkan ID insiden dari klaim CSP, sehingga tidak memenuhi syarat
penyimpanan konteks. Lulusnya DNS tidak berarti seluruh sesi lulus;
follow-up historis belum siap diklaim lulus pada sesi ini.

## Perbaikan follow-up historis T05 (19 Desember 2026)

Patch diuji di branch `milestone-5`, di atas HEAD lokal
`ceaaaf74100749d200665b3ad9083830d8365958`. Commit tersebut hanya menambah
catatan verifikasi di atas baseline `4f4e384`. Hash blob diff kode dan tes
yang diuji: `4d926f4a12d76f6e6366e715923f1e12e5077de1`.

**Penyebab dari sesi gagal.** Jejak menunjukkan UCS `E1.1` dan CSP `E2.1`
selesai, lalu jawaban lolos review. Klaim UCS menamai `INC011` sebagai
prioritas pertama. Klaim CSP menyebut “insiden peringkat pertama”,
`TECH004`, dan `SLOT_3`, tetapi tidak memuat `INC011`. Akibatnya
`reviewed_first_assignment` tidak mengembalikan hasil dan dashboard tidak
menyimpan `assignment_context`. Follow-up bukan gagal karena reset atau
karena alat tidak tersedia.

**Perbaikan.** Planner diminta menuliskan satu klaim rekomendasi dengan
sitasi CSP dan tiga ID dari baris yang sama. Pada rencana UCS → CSP,
kandidat yang belum memenuhi syarat dikembalikan ke planner dengan
koreksi berdasarkan bukti yang sudah diambil, tanpa memanggil ulang alat.
Kandidat yang lengkap tetap harus lolos review sebelum dashboard menyimpan
konteks. Jalur streaming DNS tidak diubah.

**Bukti terskrip.** Reproduksi gagal sebelum patch karena
`assignment_context` tidak ada. Setelah patch, tes menyuntikkan klaim CSP
tanpa `INC011`, memeriksa bahwa klaim itu tidak sampai ke reviewer, dan
memastikan klaim perbaikan lolos review. Follow-up mengembalikan
`INC011 → TECH004 → SLOT_3` dengan `G1-E1.1` dan `G1-E2.1`, tanpa panggilan
model atau UCS/CSP. Reset menghapus konteks. Permintaan hitung ulang
memanggil CSP sekali dengan `INC011` dan mengembalikan `TECH001 → SLOT_1`
menggunakan bukti baru `E1.1`, bukan rujukan sesi. Suite terfokus: 51 lulus;
`git diff --check` lulus.

**Bukti live.** Dashboard `uv run --locked python app.py` memakai Gemini,
FastMCP, dan indeks lokal. Ketiga giliran lulus dalam satu sesi browser
tanpa reset. Durasi browser dihitung dari klik Kirim:

| Giliran | Selesai (dtk) | Jejak dan hasil |
| --- | ---: | --- |
| UCS → CSP | 7,961 | Status MCP terhubung; UCS `E1.1` selesai (0,17 dtk), lalu CSP `E2.1` (0,08 dtk). Klaim CSP menamai `INC011 → TECH004 → SLOT_3` dalam satu klaim. Tiga panggilan model, tanpa koreksi. |
| Follow-up historis | 0,160 | `Rujukan sesi`; `INC011 → TECH004 → SLOT_3`, sitasi `G1-E1.1` dan `G1-E2.1`. Nol panggilan model dan tidak ada UCS/CSP baru di jejak. |
| DNS | 8,160 | Status akhir MCP terhubung; `search_knowledge` (1,00 dtk). Klaim IP/konektivitas dan kartu `E1.1` tampil bersamaan pada 7,237 dtk; klaim cache DNS dan kartu baru `E1.6` menyusul pada 7,824 dtk. Kartu `E1.1` dibuka: `DOC02-0001`, *DNS troubleshooting guidance* (Microsoft Learn), menyebut “IP configuration” dan “Network connectivity” di bagian *Client-side issues*. |

Pada browser, status akhir stream terlihat pada 6,804 dtk, sebelum klaim
pertama. Pada jam server, sejak generasi DNS dimulai, stream berakhir pada
1,128 dtk dan klaim pertama disetujui pada 1,547 dtk: selisih 0,419 dtk.
Untuk video, tunjukkan alur tiga giliran, rujukan historis, dan dua
pembaruan DNS dengan sitasi. Publikasi bertahap terverifikasi, tetapi
publikasi sebelum generasi selesai tidak terjadi pada pengukuran ini.

## Uji klaim DNS pertama yang lebih ringkas (19 Desember 2026)

Branch `milestone-5`, HEAD lokal `d17994aff8714b9befebecded09a5150907d7866`
dengan patch working tree; hash blob diff kode dan tes
`60d853b4822d50ca7292354fe2c2c788de2f21cd`. Prompt meminta satu pemeriksaan
awal yang singkat dengan satu sitasi bila cukup. Isi dan pemeriksaan kedua
tetap dipilih dari hasil retrieval. Tidak ada penundaan buatan atau panggilan
model tambahan untuk membuat tayangan tumpang tindih dengan generasi.

**Tes terskrip.** Stream test mengirim awal objek kedua saat review pertama
masih menunggu, tetapi tidak menyelesaikan objek itu sebelum dashboard
mengirim klaim dan kartu pertama. Ini membuktikan pembacaan stream tetap
berjalan selama review. Sitasi palsu tidak dikirim ke reviewer; HTTP 503
pada review kedua mempertahankan klaim dan kartu pertama beserta pesan
jawaban parsial. Pembatalan menutup stream. Suite terfokus: 51 lulus;
`git diff --check` lulus.

**Live: dua percakapan DNS baru dan satu sesi regresi.** Waktu server (detik) berasal dari satu
jam sejak generasi DNS dimulai. Angka positif pada kolom terakhir berarti
klaim disetujui *sesudah* stream berakhir.

| Uji | Klaim pertama lengkap | Review pertama selesai / disetujui | Stream berakhir | Selisih |
| --- | ---: | ---: | ---: | ---: |
| DNS mandiri 1 | 0,972 | 1,692 | 1,132 | +0,560 |
| DNS mandiri 2 | 0,911 | 1,527 | 1,029 | +0,498 |
| DNS dalam sesi regresi | 0,903 | 1,645 | 1,048 | +0,597 |

Waktu browser (detik) diukur terpisah dari klik Kirim:

| Uji | Indikator stream selesai | Klaim dan kartu pertama | Klaim kedua | Status akhir | Panggilan model |
| --- | ---: | ---: | ---: | ---: | ---: |
| DNS mandiri 1 | 7,918 | 8,496 | 9,181 | 9,843 | 4 |
| DNS mandiri 2 | 5,904 | 6,388 | 7,008 | 7,580 | 4 |
| DNS dalam sesi regresi | 6,570 | 7,156 | 7,811 | 8,206 | 4 |

Ketiga giliran DNS selesai dengan MCP terhubung. Klaim pertama memeriksa
konfigurasi IP; klaim kedua memeriksa konektivitas. Kartu `E1.2` (mandiri)
dan `E1.4` (regresi) dibuka; keduanya menampilkan `DOC02-0001`. Bagian *Client-side issues*
di [Microsoft Learn](https://learn.microsoft.com/en-us/troubleshoot/windows-server/networking/troubleshoot-dns-guidance#client-side-issues)
mencantumkan kedua pemeriksaan tersebut.

Dalam sesi regresi tanpa reset, UCS → CSP selesai pada 7,150 detik browser
(tiga panggilan model), dengan jejak UCS `E1.1` lalu CSP `E2.1`. Follow-up
selesai pada 0,234 detik, mengulang `INC011 → TECH004 → SLOT_3` dengan
`G1-E1.1` dan `G1-E2.1`, tanpa panggilan model atau alat. DNS menyusul
dan lulus; ketiga giliran pada sesi itu berhasil.

**Kesimpulan:** objek pertama sudah lengkap sebelum stream berakhir, tetapi
review belum selesai. Waktu dari objek lengkap ke persetujuan adalah 0,720,
0,616, dan 0,742 detik; sisa stream hanya 0,160, 0,118, dan 0,145 detik.
Dibanding baseline +0,595 detik, dua selisih lebih kecil dan satu hampir
sama; sampel ini tidak membuktikan efek latensi patch. Pada ketiga uji,
klaim terlihat sesudah indikator stream selesai. Yang siap direkam adalah
tayangan klaim bertahap dengan sitasi, bukan tayangan selama generasi Gemini.

## Alur video (maksimal 3 menit)

- **0:00–0:20** — Tunjukkan dashboard, data sintetis, dan status MCP.
- **0:20–1:05** — Kirim prompt UCS → CSP. Tunjukkan hasil tervalidasi,
  jejak urutan alat, dan cocokkan baris prioritas pertama dengan tabel.
- **1:05–1:35** — Kirim follow-up historis di sesi yang sama. Tunjukkan
  rujukan sesi ke hasil UCS dan CSP pada giliran pertama.
- **1:35–2:25** — Jalankan contoh DNS Windows dan buka panel sitasi.
  Cocokkan klaim IP/konektivitas dengan bagian klien pada dokumen sumber.
  Buka jejak untuk membandingkan persetujuan klaim pertama dan akhir stream;
  jangan menyebutnya tayangan selama generasi jika akhir stream lebih dulu.
- **2:25–2:50** — Tunjukkan Batalkan dan Percakapan baru, lalu jelaskan
  bahwa yang ditayangkan ialah unit klaim tervalidasi dengan sitasi,
  bukan fragmen JSON mentah Gemini.

Siapkan cache model dan coba DNS sekali pada proses demo sebelum merekam.
Jika waktu tunggu dipotong dalam video, beri tanda potongan dan gunakan
waktu aktual dari hasil uji pada laporan.
