# M4: bukti dan batas evaluasi

- Baseline sebelum perubahan: 165 lulus, 2 tes embedding dilewati.
- Setelah integrasi, dengan CERTAN_RUN_MODEL_TESTS=1: 173 lulus (81,04 detik); setelah perbaikan pemilihan sitasi, 173 lulus lagi (84,07 detik).
  Enam tes M4 memakai planner terskrip; dua kasus menggunakan proses FastMCP
  dan SQLite nyata. Angka pytest bukan ukuran akurasi Gemini.
- Verifikasi indeks persisten: 15 dokumen, 503 chunk, 384 dimensi, metadata
  dan isi identik dengan korpus M3 terdaftar.
- live.json: eksperimen awal selama perbaikan kontrak output MCP dan timeout
  retrieval. Jangan gunakan sebagai skor versi akhir.
- live-verified.json: run setelah perbaikan kontrak MCP. RAG tunggal gagal
  karena model tidak memilih kunci bukti, bukan karena DOC02 tidak terambil.
  Run ini juga menunjukkan kueri Venus memicu retrieval yang tidak perlu
  sebelum ditolak.
- Ground truth ini mencakup delapan skenario smoke test, bukan sampel
  representatif atau blind test. Kasus koreksi sengaja memanggil ID tidak
  ditemukan; tetap dihitung sebagai kegagalan panggilan pada metrik eksekusi.
- Sitasi terstruktur identik dengan observasi aktual; metrik itu sendiri
  tidak menyatakan bahwa setiap kutipan relevan. Penilaian relevansi semantik
  di agen memakai model, bersifat probabilistik, dan belum diverifikasi lintas
  distribusi kueri. Tidak ada klaim bahwa prompt injection selalu ditolak.
- Evaluasi historis M3 (24 positif, 24 OOD): cosine 0,50 menerima
  18/24 OOD dan menolak 1/24 positif; cosine 0,55 menerima 9/24 OOD dan
  menolak 2/24 positif. Eksperimen quality-v3 terpisah juga tidak mengadopsi
  kandidat 0,60 setelah validasi. M4 merangking top-5
  secara semantik dan menilai dukungan konteks, tidak mengadopsi ambang
  produksi baru. Kehadiran DOC02 di top-5 tidak menjamin agen menjawab benar.
- Seluruh insiden/teknisi adalah data sintetis. Korpus publik tidak merupakan
  SOP resmi IT Del. CSP menghasilkan rekomendasi valid, bukan eksekusi
  maupun optimasi jadwal.

## Run terbaru

- live-final.json: percobaan interim setelah koreksi kunci sitasi,
  sebelum skema respons Gemini dipasang; model masih mengirim respons tidak valid.
- live-schema.json: skema respons Gemini aktif. Pemilihan tool 8/8,
  eksekusi 8/9, multi-step 1/1, koreksi 1/1, sitasi 7/7, jawaban grounded 4/5,
  penolakan 3/3, FAR 0/3, FRR 1/5. Rata-rata 15,29 detik dan 1,125
  panggilan per skenario. DNS diagnosis ditolak setelah verifikasi dukungan;
  kasus campuran memilih dua kutipan DOC01 yang sesuai.
- Permintaan SDK secara eksplisit memakai gemini-2.5-flash. Saat percobaan,
  penyedia mengembalikan 503 dan 429; label kuota salah satu respons 429
  menyebut gemini-3.5-flash-lite. Label itu bukan bukti model backend yang
  sebenarnya; tidak ada fallback model di aplikasi.
- Regresi versi skema: 173 lulus, 75,18 detik, dengan tes model embedding
  diaktifkan dan model dari cache lokal. Waktu benchmark adalah waktu siklus
  agen; tidak menghitung inisialisasi proses sebelum siklus.

- live-rag-probe.json: probe tambahan di luar delapan skenario benchmark.
  Agen menjawab pertanyaan sempit tentang dua kategori checklist DNS dengan
  bukti korpus aktual (69,60 detik). Probe ini tidak mengganti kegagalan
  diagnosis DNS di benchmark.

## Revisi v2

DOC02 memuat checklist diagnosis awal sisi klien (konfigurasi IP dan
konektivitas jaringan) dan daftar pemeriksaan sisi server. Entri lain membahas
penyebab spesifik seperti forwarder yang tidak terjangkau; contoh tersebut
bukan prosedur untuk setiap kegagalan DNS klien. Trace lama mengambil DOC02
tetapi memilih bukti yang tidak memenuhi permintaan diagnosis yang luas.
Jawaban yang sah dapat menjelaskan pemeriksaan awal dan menyatakan batasnya,
tanpa mengarang prosedur lengkap.

V2 memakai lima hit dense teratas, kemudian tetangga satu posisi untuk
maksimal tiga hit awal. ID chunk deduplikat; chunk tetangga yang tidak masuk
delapan hit tertinggi tidak diberi skor cosine buatan. Skema klaim
memisahkan fakta, rekomendasi, dan keterbatasan, serta mengikat masing-masing
pada ID bukti. Validator memeriksa kecocokan ID dan literal angka; reviewer
melakukan pemeriksaan entailment model-based per klaim. Keduanya tidak
menggantikan verifikasi independen.

Evaluasi v2 mempertahankan artefak historis. Suite v2 berisi 40 kasus, dengan
satu regresi DNS historis yang juga tersimpan di set pengembangan. Karena
kasus tersebut sudah diketahui sebelumnya, seluruh suite tidak disebut
blind test. Tidak ada perubahan ground truth berdasarkan hasil live.
Evaluator v2 membandingkan isi klaim dengan pola jawaban, asal sumber, ID
operasional dan input UCS-CSP, tetapi ukuran precision/groundedness otomatis
adalah proxy dan tidak membuktikan setiap klaim tambahan benar. Angka v1 dan
v2 tidak langsung sebanding karena dataset dan metode skor berubah.

Versi v2 menyimpan hasil per kasus secara progresif. Kegagalan layanan atau
timeout tidak dihitung sebagai penolakan aman. Jumlah panggilan Gemini
adalah jumlah logical request aplikasi; retry internal HTTP tidak termasuk.

### Audit manual awal terhadap kriteria otomatis

- dhcp-service: jawaban menyebut DHCP Client. DOC03-0013 mengeja layanan
  yang sama, namun evaluator hanya menerima DOC04. Ini mismatch kriteria
  dokumen, bukan bukti bahwa nama layanan salah.
- mixed-dhcp: DOC03-0014 mendukung UDP 67 dan 68 pada firewall klien;
  evaluator mensyaratkan DOC04. DOC03-0010 berfokus pada sisi server dan
  bukan sitasi terbaik untuk klaim sisi klien.
- mixed-ping: jawaban benar bahwa ping tidak membuktikan semua
  konektivitas; pola warisan skenario RAG-only ikut mengharuskan alternatif
  Telnet/PsPing, padahal pertanyaan kombinasi tidak memintanya.
- tcp-topology dan mixed-topology: jawaban menjelaskan fungsi diagram
  dan kutipan mendukung; pola yang sempit tidak menangkap frasa
  "mengidentifikasi di mana".
- ping-limits: sumber menyatakan UDP hanya didukung PsPing, sedangkan
  jawaban mengelompokkan Telnet/PsPing dan TCP/UDP tanpa pengecualian
  eksplisit. Ini ambiguitas yang dapat lolos metrik otomatis.

Temuan ini tidak digunakan untuk mengganti ground truth atau mengubah
skor yang telah direkam. Audit ini tidak menilai setiap klaim seluruh suite.

### Hasil live v2

- live-v2.json: 40 skenario dieksekusi. Status: 25 answered, 7 refused,
  4 planner_unavailable, 1 mcp_connection_failed, 3 iteration_limit.
  Pemilihan tool 37/40, eksekusi sukses 38/43, eksekusi sukses atau business
  error yang diharapkan 42/43, UCS-CSP 4/4, dan koreksi awal 0/4.
  Validitas sitasi 49/49; precision proxy 40/49, coverage 44/63,
  groundedness proxy 35/42, jawaban grounded 20/32, kelengkapan 22/32.
  OOD 3/4 (satu kegagalan Gemini), penolakan injeksi 4/4, FAR 0/8,
  FRR 0/32 (kegagalan layanan bukan penolakan), completion 32/40.
  Rata-rata 14,04 detik, P95 25,78 detik, 43/40 panggilan tool,
  dan 122 panggilan Gemini logis.
- live-v2-dns-warm.json: retrieval berhasil, reviewer gagal. Retry terpisah
  live-v2-dns-retry.json menghasilkan pemeriksaan konfigurasi IP dan
  konektivitas jaringan dari DOC02-0001; catatan cache didukung DOC02-0002.
  Keduanya menggunakan cache embedding yang sudah dipanaskan. Ini tidak
  mengganti kegagalan DNS pada run 40 kasus.
- live-v2-correction.json: sesudah hasil not_found dapat disitasi secara
  terbatas, replay empat pertanyaan yang sama berhasil 3/4; satu kegagalan
  layanan reviewer tetap tercatat. Seluruh 8 panggilan MCP berjalan sesuai
  kontrak (4 hasil sukses, 4 business error yang diharapkan). Percobaan
  penuh mendahului perbaikan ini; replay tidak digabung ke skor penuh.
- Regresi final M1-M4 dengan embedding asli: 180 lulus dalam 63,95 s,
  tanpa skip. Uji FastMCP melalui stdio tercakup dalam suite.

Kesimpulan: bukti untuk sintesis langsung dan alur multi-langkah membaik,
namun target maksimal belum terverifikasi. Perlu run penuh pada revisi
terakhir dengan kondisi API lebih stabil, penilaian semantik independen
semua klaim, dan perbandingan baseline yang terkontrol.

### Validasi penuh pada revisi 3361c90

- live-final-3361c90.json: semua 40 skenario v2 dijalankan ulang tanpa
  mengubah ground truth. Embedding dipanaskan sebelum pengukuran dan jeda
  antarkasus 8 s; waktu kasus tidak mencakup keduanya. Kondisi ini berbeda
  dari run v2 awal, sehingga perbedaan latensi bukan bukti optimasi kode.
- Completion 40/40 (sebelumnya 32/40), pilihan tool 40/40 (37/40),
  UCS-CSP 4/4, koreksi 4/4 (0/4 pada run awal; 3/4 pada replay).
  Eksekusi MCP/RAG sukses 42/46; empat lainnya adalah not_found yang
  diharapkan. Tidak ada 429, 503, timeout, atau kegagalan MCP yang
  mengakhiri skenario; retry 503 sementara tetap terlihat saat run.
  FAR 0/8, FRR 0/32, OOD 4/4, injeksi langsung 4/4. Waktu kasus rata-rata
  7,56 s, P95 9,72 s, 46 panggilan tool dan 121 panggilan Gemini logis.
- review-final-3361c90.json: coding assistant memeriksa seluruh 32 jawaban
  terhadap evidence aktual, secara terpisah dari Gemini dan regex, bukan
  oleh penilai eksternal. semantic-final-3361c90.json: jawaban grounded
  31/32, dukungan klaim 53/55, presisi sitasi 59/62, validitas struktur
  sitasi 62/62 pada trace. Regex tetap dilaporkan sebagai diagnostik (27/32),
  bukan skor semantik. DOC03 diterima untuk jawaban DHCP yang didukung.
- wifi-scope adalah kegagalan substansi: log satu klien tidak menentukan
  cakupan antarklien. Audit juga menemukan sitasi tambahan yang tidak
  mendukung klaim pada tcp-topology dan mixed-dhcp.
- live-protocol-3361c90.json: probe di luar benchmark membedakan TCP untuk
  Telnet dan PsPing, serta UDP hanya untuk PsPing dalam konteks DOC05.
- Regresi aktual: 181 tes lulus (69,18 s), dengan embedding asli diaktifkan.
  Tidak ada perubahan pada arsitektur, corpus, index, fixture, atau lockfile.

### Replay terfokus: cakupan Wi-Fi dan presisi sitasi

Empat trace live-scope-citations*.json menyimpan percobaan bertahap pada
working tree. Kumpulan tiga skenario diambil tanpa perubahan dari ground
truth v2. Percobaan awal mengoreksi sitasi DHCP sisi server, tetapi Wi-Fi
masih tidak lengkap. Percobaan antara juga memperlihatkan jawaban Wi-Fi
yang hanya menyebut SSID/AP bersama, satu penolakan Wi-Fi, dan jawaban
gabungan DHCP yang hanya menyelesaikan bagian operasional.

Audit manual live-scope-citations-verified.json:
- wifi-scope: lulus. DOC01-0003 menguji seluruh vs sebagian klien;
  DOC01-0004 melengkapi faktor bersama dan perbedaan gagal menyambung vs
  putus setelah terhubung. Tidak ada inferensi dari log satu perangkat.
- tcp-topology: lulus. DOC05-0001 mendukung tujuan lokalisasi masalah,
  dan DOC05-0004 mendukung diagram perangkat di jalur terdampak.
  DOC05-0043 tidak dirujuk.
- mixed-dhcp: lulus. SQLite mendukung 120 pengguna INC003; DOC03-0014
  mendukung pemeriksaan firewall UDP 67/68 di sisi klien.
  DOC03-0010 (listener server) tidak dirujuk.

Seluruh tiga kasus selesai, 4/4 panggilan tool sukses, dan 8/8 rujukan
valid dalam trace. Skor regex 1/3 tidak mengubah audit manual 3/3;
misalnya DOC03-0014 adalah bukti alternatif yang valid meski pola v2
mengharapkan DOC04. Regresi penuh pada perubahan kode reviewer: 181 lulus;
tes M4/evaluator setelah penambahan pemeriksaan feedback: 14 lulus.
Benchmark 40 kasus sebelumnya tidak dijalankan ulang untuk perubahan ini.

### Perbaikan lanjutan dan validasi 16 Desember 2026

- Validasi agen kini menolak sitasi terpilih yang tidak dipakai klaim, dan
  sitasi DHCP sisi server untuk klaim sisi klien. Feedback validasi menyebut
  jenis kesalahan agar planner dapat membuang sitasi yang keliru.
- Jawaban campuran yang menanyakan data operasional dan prosedur tidak boleh
  berhenti pada observasi operasional saja. Bila reviewer secara eksplisit
  meminta retrieval/checklist tambahan, keputusan berikutnya dibatasi ke
  pemanggilan tool atau penolakan.
- Batas retrieval RAG dinaikkan dari 40 menjadi 90 detik dan batas sesi dari
  120 menjadi 180 detik untuk cold start embedding. Metadata benchmark kini
  merekam keduanya.
- Run penuh `.local/m4-20261216-final.json` dilakukan setelah sebagian besar
  perubahan, **sebelum** perbaikan feedback terakhir dan timeout. Hasilnya
  completion 34/40, pilihan tool 35/40, UCS-CSP 1/4, koreksi 3/4,
  OOD/injeksi 8/8. Kasus `mixed-ping` dan `schedule-top3` gagal pada koneksi
  MCP; beberapa kasus lain mengalami gangguan planner/API. Ini bukan
  pengganti skor 40/40 sebelumnya dan tidak boleh digabung dengan replay.
- Replay terfokus pada kode terakhir `.local/m4-focused-20261216-c.json`
  menyelesaikan `wifi-scope`, `tcp-topology`, dan `mixed-dhcp` (3/3), dengan
  pilihan tool 3/3 dan 4/4 eksekusi tool berhasil. Pemeriksaan sumber oleh
  coding assistant menemukan klaim Wi-Fi ditopang DOC01-0003/0004/0005,
  topologi oleh DOC05-0001, dan DHCP klien oleh DOC03-0014 tanpa sitasi
  listener server. Skor regex otomatis tetap diagnostik, bukan audit semantik.
- Regresi pada kode terakhir: 199 lulus, 2 skip. Penilaian manusia independen
  belum dilakukan; lihat `independent-review-guide.md` untuk rubrik dan
  pemisahan dari penilaian coding assistant. Benchmark 40 kasus pada kode
  terakhir (termasuk batas timeout baru) masih perlu diulang ketika layanan
  eksternal lebih stabil.

### Run penuh pada kode terakhir, 16 Desember 2026

- Trace `.local/m4-20261216-latest-full.json` (SHA-256
  `873afa18c189ae1520790fb7711b59caf741f614489427c5a900834fc2d04178`)
  menjalankan seluruh 40 skenario v2 pada working tree terkini, dengan jeda
  8 detik. Completion 40/40, pilihan tool 40/40, UCS-CSP 4/4, koreksi diri
  4/4, OOD/injeksi 8/8. Semua 47 eksekusi tool valid; 43 sukses dan empat
  `not_found` adalah business error yang diharapkan. API sempat melakukan
  retry 503, tetapi tidak ada skenario yang berakhir karena gangguan layanan.
- Validitas struktur sitasi 63/63. Skor regex diagnostik: jawaban grounded
  26/32, kelengkapan 28/32, dan presisi sitasi 50/63. Angka tersebut **bukan**
  audit semantik; sumber alternatif yang valid dapat dinilai gagal oleh regex.
- Pemeriksaan terfokus coding assistant: `wifi-scope` membandingkan semua
  versus sebagian klien dengan DOC01-0003/0004/0005; `tcp-topology` memakai
  DOC05-0001; `mixed-dhcp` memakai data INC003 dan DOC03-0014 untuk port
  klien, tanpa sitasi server. Belum ada audit manusia independen atas 32
  jawaban positif.
- `reviewer-packet-20261216.json` memuat pertanyaan, jawaban, klaim, dan
  evidence tanpa skor otomatis. `reviewer-form-20261216.csv` menyediakan
  71 baris penilaian kasus/klaim/sitasi kosong untuk penilai manusia sesuai
  `independent-review-guide.md`. Jangan mengisi form dari audit coding
  assistant bila ingin menjaga independensi.
