# Protokol eksperimen

## Research questions

1. Bagaimana perbedaan routing, read, dan write pada tiga varian resmi Laravel?
2. Bagaimana perubahan komposisi read/write dan offered load memengaruhi throughput valid, tail latency, dan goodput?
3. Bagaimana perbandingan efisiensi CPU/memori untuk pelayanan API yang setara?
4. Berapa kapasitas layanan yang memenuhi latency SLO dan error budget?
5. Bagaimana pengaruh penambahan write arrival rate terhadap read tail latency ketika read rate dikunci? (Tahap D)

## Unit pengujian dan kontrol

Satu run independen adalah satu kondisi framework, workload, arrival rate (atau 500 VU), profil CPU, dan satu replikasi. Dalam satu blok tetap, urutan ketiga framework mengikuti satu dari enam permutasi. Setiap permutasi digunakan dua kali pada 12 replikasi. Urutan kondisi diacak tiap replikasi menggunakan seed yang tetap. Run satu framework pada suatu waktu; reset aplikasi dan database dilakukan setiap run.

Route stateless yang diukur: GET /api/ping (JSON statis), GET /api/users (20 record dengan ID tertinggi), POST /api/users (INSERT satu record dengan email unik dan respons 201 setelah query autocommit). INSERT menggunakan semantik transaksi dan durabilitas standar PostgreSQL yang sama; fsync dan synchronous_commit aktif.

Semua endpoint menggunakan parameterized SQL melalui database API masing-masing framework. Query read melakukan konversi timestamp pada SQL yang sama agar format payload identik. GET tidak memicu session database. PHP memakai Octane dan FrankenPHP dengan persisten worker dan request quota 500. Go dan Rust memakai batas pool 32; PHP menggunakan jumlah worker tidak lebih dari 32. Verifikasi pg_stat_activity untuk jumlah koneksi aktual dan evaluasi dampaknya.

## Model workload

B menghasilkan saturated throughput closed-loop melalui constant-vus 500 dengan satu request per iterasi tanpa think time. RPS antar-framework merupakan hasil eksperimen.

C menghasilkan fixed offered rate melalui dua skenario k6 constant-arrival-rate yang paralel. Setiap iterasi menjalankan tepat satu request. Proporsi read/write 100/0, 80/20, 50/50, 0/100. Rate adalah total offered requests per second, sehingga proporsi read yang berbeda mengubah read rate. Interpretasi C adalah pengaruh komposisi pada total rate tetap.

D mempertahankan read arrival rate yang sama dan menambahkan write rate, sehingga memberi pembanding read-only terhadap read yang berjalan bersama write. Dcpu memeriksa sensitivitas budget CPU pada read-heavy.

## Data dan warm-up

B dimulai dengan 10.000 pengguna sintetis; A/C/D dengan 100.000. Seed deterministik, TRUNCATE RESTART IDENTITY, INSERT generate_series, ANALYZE, CHECKPOINT. Snapshot logis dipulihkan sebelum setiap run. DB server tetap hidup, sehingga cache OS dan shared memory mungkin hangat; kebijakan ini berlaku konsisten. Urutan eksperimen diseimbangkan. Dataset tumbuh karena INSERT, sehingga catat final_rows dan jumlah successful write ketika menafsirkan perubahan performa.

Warm-up dan measurement memakai proses k6 terpisah. Pool dan state server tetap hangat, koneksi client baru dibuka saat measurement. Tahap pilot 15/25 detik dan utama 60/120 detik. Request yang dimulai dalam measurement diperbolehkan selesai pada grace window (timeout 5 detik + 1 detik). Throughput = jumlah sukses measurement cohort dibagi periode penjadwalan; CPU cost memakai interval sampel yang mencakup drain yang teramati. Resource timestamps dikoreksi dengan estimasi offset dari clock probe SSH terbaik dan interval sampel aktual dilaporkan.

## Kualitas dan validitas hasil

- Run yang gagal karena infrastruktur (contoh aplikasi tidak siap atau k6 tidak menghasilkan summary) dicatat invalid dan dapat diulang tanpa menimpa attempt.
- Overload aplikasi yang menghasilkan respons error, timeout, atau drops tetap dicatat. Dropped iterations bisa diakibatkan kapasitas target maupun alokasi VU/client yang tidak memadai. Client CPU/RSS, fixed VU allocation dan kalibrasi perlu ditinjau sebelum atribusi; report memuat flag dan hasil mentah.
- Tidak ada pembuangan outlier otomatis. Jangan menghapus run karena hasil yang merugikan framework.
- K6 allocated VUs dihitung dari rate dan budget latency, dengan batas Mac 8 GiB. Pada rate > kapasitas generator, tingkatkan secara hati-hati jika RAM/headroom memadai atau turunkan grid dan report censoring. Jangan membiarkan alokasi VU yang menjadi bottleneck tersembunyi.
- CPU dan RAM diambil pada host melalui cgroup v2, mencakup seluruh worker aplikasi. memory.current memasukkan cache yang dibebankan ke cgroup; peak sample menggunakan interval 1 detik, sehingga merupakan sampled peak. Statistik DB per query berasal dari selisih pg_stat_statements sebelum dan sesudah measurement.
- Validasi throughput lewat status HTTP dan struktur JSON. Read contract penuh membandingkan seluruh respons antar-framework sebelum load. CPU per valid response dihitung dari counter usage_usec. Jika container crash atau sampel tidak mencakup window lengkap, resource metric tertentu kosong dan outcome request tetap tersedia.
- Capture image ID, versi k6, fingerprint, konfigurasi, hardware audit dan clock RTT. Hindari workload homelab lain selama run eksperimen resmi. Pastikan jaringan LAN, penggunaan client CPU, swap, throttling, dan ruang disk tidak membatasi observasi.
- Batasi klaim pada stack, versi beta, konfigurasi, perangkat, seed dan skenario yang diukur. Latency p99 adalah persentil, bukan maximum latency.

## Analisis

Tahap utama: tabel per-run dan per-sel, median, mean, SD, kuartil, bootstrap CI 95% pada median; rasio/selisih per blok dengan CI untuk pair framework. Hitung p95/p99 per endpoint secara terpisah dan laporkan jumlah sampel sukses. Selama overload, latency sukses dapat mengabaikan request gagal, sehingga interpretasikan bersama attainment, error, dan dropped_iterations. Hindari menggunakan individual HTTP request sebagai unit replikasi statistik.

SLO utama: minimal 0.95 timely valid/scheduled pada 200 ms, failure fraction maksimal 0.01 per endpoint aktif. Sukses per condition: sekurangnya 10 dari 12 run. Capacity dilaporkan sebagai rate tertinggi pada rangkaian lulus dari load terendah serta first failed rate. Jika semua lulus maka lower bound/censored; jika semua gagal maka kapasitas di bawah minimum grid. Lakukan sensitivity analysis threshold 100/500 ms dari set data yang sama. Pada titik client-review, kapasitas masih provisional.

Untuk naskah Q3, pertimbangkan analisis kontras berpasangan atau factorial/mixed model pada run summaries; tetapkan primary endpoint dan hipotesis sebelum C, misalnya attainment read pada high common load dan perubahan antara W1/W3; laporkan effect size dan kontrol multiplicity bila menguji beberapa kontras. Gunakan D untuk menilai gangguan read karena tambahan write, bukan sekadar perubahan komposisi pada total beban tetap.

## Referensi

- Di Meglio & Starace (2024), https://doi.org/10.1109/ACCESS.2024.3489892.
- Henning & Hasselbring (2022), https://doi.org/10.1007/s10664-022-10162-1.
- Kalibera & Jones (2013), https://doi.org/10.1145/2464157.2464160.
- Cooper et al. (2010), https://doi.org/10.1145/1807128.1807152.
- Dean & Barroso (2013), https://doi.org/10.1145/2408776.2408794.
- Schroeder et al. (2006), https://www.usenix.org/conference/nsdi-06/open-versus-closed-cautionary-tale.
