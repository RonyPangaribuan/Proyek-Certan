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
