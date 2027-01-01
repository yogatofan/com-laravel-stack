# Laravel workload benchmark

**Google Cloud:** lihat [panduan konfigurasi dua VM](docs/GCP.md). Profil `config/gcp.json` mempertahankan matriks eksperimen dan menyesuaikan alokasi vCPU guest.

Repository penelitian untuk perbandingan Laravel PHP (Octane/FrankenPHP), Laravel Go, dan Laravel Rust dengan kontrak REST API yang setara. Docker Compose berjalan di homelab Linux, sementara k6 dan orkestrator Python berjalan secara native pada Mac mini.

Fokus utama adalah pengaruh campuran read/write, intensitas beban, goodput, tail latency, efisiensi CPU/memori, serta kapasitas layanan berdasarkan SLO. Tahap A, B, dan C memiliki 12 pengulangan per kondisi yang terjadwal. Tahap D tersedia setelah B dan C selesai.

## Struktur

    laravel-benchmark/
    ├── apps/
    │   ├── php/          Laravel 13.42.0, Octane 2.24.0, FrankenPHP
    │   ├── go/           Laravel Go 0.5.0
    │   └── rust/         Laravel Rust 0.5.0
    ├── compose.yaml      Container aplikasi dan PostgreSQL
    ├── config/
    │   └── homelab.json  Konfigurasi hardware, workload, SLO, replikasi
    ├── db/
    │   ├── init.sql      Skema dan pg_stat_statements
    │   └── reset.sql     Reset deterministik setiap run
    ├── k6/
    │   └── benchmark.js  Closed/open model, validasi respons, goodput
    ├── scripts/
    │   ├── bench.py      Deploy, build, pilot, freeze, orchestration
    │   ├── server.sh     Pengendali Compose pada homelab
    │   ├── monitor.py    Sampling cgroup v2
    │   ├── metrics.py    Ekstraksi metrik dan SLO
    │   └── analyze.py    CSV, confidence interval, paired effect, capacity
    ├── docs/             Protokol metodologi dan versi upstream
    └── results/          Artefak per sesi dan per run (diabaikan Git)

## 1. Hardware

| Komponen | Homelab Lenovo | Mac mini |
|---|---|---|
| CPU | Ryzen 5 2400GE, 4 core fisik / 8 thread | Apple M2, arm64 |
| RAM | 14 GiB | 8 GiB |
| OS | Ubuntu 22.04 LTS | macOS |
| Peran | Docker Engine + aplikasi + PostgreSQL 17 | k6, Python 3, SSH |

Alokasi awal aplikasi 2 logical CPU pada dua core fisik, RAM 4 GiB, dan database 2 logical CPU pada dua core fisik lain, RAM 4 GiB. Orkestrator membaca topologi CPU aktual dan memilih CPU sets yang terpisah secara fisik. Core siblings dan kapasitas RAM tersisa dapat dipakai Linux.

Batas CPU adalah quota container dengan affinity; bukan jaminan adanya dua core dedicated sepenuhnya. Aktivitas host lain dan SMT contention tetap perlu diperhatikan. File audit penelitian lama hanya digunakan sebagai inventaris perangkat keras dan OS.

## 2. Mengapa k6

K6 dipilih karena mendukung closed model dengan VU tetap dan open model dengan arrival rate yang ditetapkan secara independen. K6 juga menyediakan dropped iterations, percentile metrics, dan scripting JavaScript yang cocok untuk otomasi mixed workload. JMeter dapat digunakan sebagai alat pembanding dalam penelitian berbeda, tetapi engine load generator dipertahankan satu jenis pada eksperimen ini untuk menjaga konsistensi.

Dokumentasi: https://grafana.com/docs/k6/latest/using-k6/scenarios/concepts/open-vs-closed/

K6 dijalankan native di Mac, mengingat RAM 8 GiB. Pilot menguji apakah generator sanggup memenuhi target. Pada titik beban yang terlalu tinggi, gunakan data client CPU/RSS, dropped_iterations, serta kondisi target untuk menentukan apakah observasinya terbatas oleh generator. Jangan menginterpretasikan titik generator-limited sebagai kapasitas server.

## 3. Persiapan

Pindahkan arsip `laravel-benchmark.zip` ke Mac mini, ekstrak, lalu jalankan perintah berikut dari root repository. Arsip ini berisi kode orkestrator lokal dan sumber Docker. Image yang sudah dibangun berada pada homelab.

**Catatan verifikasi:** smoke test pada 23 Desember 2026 menggunakan MacBook Pro. Mac mini di kantor saat itu mati. Hardware Mac mini pada tabel di atas bersumber dari audit penelitian sebelumnya. Versi k6, kesiapan Python, dan akses SSH Mac mini perlu diperiksa kembali ketika perangkat tersedia.

    python3 --version
    k6 version
    ssh benchmark@benchmark-target.example.org 'docker compose version'

Ubah `config/homelab.json` jika URL akses berbeda. SSH target dan base URL adalah dua pengaturan terpisah. Misalnya SSH memakai alias, sedangkan base URL memakai IP LAN.

- Default SSH: `benchmark@benchmark-target.example.org`
- Default API: `http://homelab:18080`
- Remote path: `benchmarks/laravel-workload-bench` relatif terhadap home user SSH
- Project Compose: `laravel-workload-bench`
- Database dan volume benchmark khusus; database tidak diekspos melalui port host.
- Konfigurasi koneksi di Compose hanya akun sintetis untuk benchmark di jaringan privat.

Jika aplikasi homelab lain perlu dihentikan selama eksperimen, isi `quiesce_containers` dengan nama container yang spesifik. Sebagai contoh, lihat nama melalui `ssh benchmark@benchmark-target.example.org 'docker ps --format "{{.Names}}"'`. Orkestrator menghentikan container yang memang sedang running sebelum tahap pilot/utama dan memulihkannya pada akhir tahap, termasuk ketika terjadi error normal. Default daftar kosong.

Jika orkestrator dihentikan paksa, gunakan perintah `recover` untuk memulihkan container yang tercatat. Jangan menjalankan dua sesi benchmark sekaligus pada host yang sama.

## 4. Lihat matriks sebelum menyentuh server

    python3 scripts/bench.py plan --phase BC --out results/planned-BC.json
    python3 scripts/bench.py plan --phase A-calibrate
    python3 scripts/bench.py plan --phase A-tune
    python3 scripts/bench.py plan --phase A-grid
    python3 scripts/bench.py plan --phase D
    python3 scripts/bench.py plan --phase Dcpu

| Tahap | Kondisi | Run standar |
|---|---|---:|
| A-calibrate | Rust ping pada 5 calon arrival rate x 12 | 60 |
| A-tune | PHP 4 worker settings x 2 calon arrival rate x 12 | 96 |
| A-grid | 3 framework x 4 mix x 5 calon rate x 12 | 720 |
| B | 3 framework x 3 endpoint x 500 VU x 12 | 108 |
| C | 3 framework x 4 mix x 5 rate x 12 | 720 |
| D | 3 framework x 3 fixed-read/write scenario x 12 | 108 |
| Dcpu | 3 framework x read-heavy x 5 rate x 12 pada 1 CPU | 180 |

Dengan 12 run untuk seluruh A, B, dan C, total awal 1.704 run, ditambah kontrak API dan smoke checks. Pilot lebih singkat (15 s warm-up, 25 s pengukuran). B/C sekitar 2–3 hari machine time tergantung reset database, cooldown, dan health checks. Waktu aktual dicatat secara terpisah.

Jika pilot terlalu panjang, tentukan pengulangan pilot yang lebih sedikit secara eksploratif sebelum memulai campaign formal 12 replikasi; konfigurasi resmi saat ini memakai 12.

## 5. Deploy dan verifikasi

Gunakan session baru untuk setiap campaign formal. Contoh:

    python3 scripts/bench.py --session study-001 prepare
    python3 scripts/bench.py --session study-001 verify

`prepare`:
- membaca topologi CPU dan audit server;
- menyinkronkan source ke direktori remote;
- memvalidasi Compose;
- menarik PostgreSQL, build ketiga image, dan mengunci image IDs serta fingerprint source.

`verify`:
- menjalankan contract test ketiga aplikasi (GET statis, read setara, INSERT benar-benar committed);
- menjalankan smoke test k6 mixed workload 5 detik per framework;
- menyimpan artefak verifikasi terpisah dari B/C.

Build log ada pada `results/study-001/build.log`. Server tidak perlu menjalankan container k6. Jangan rebuild image atau mengubah source setelah prepare jika masih menggunakan session yang sama.

## 6. Tahap A: pilot

    python3 scripts/bench.py --session study-001 pilot
    python3 scripts/analyze.py --session study-001

Perintah pilot berjalan berurutan: contract, generator calibration, PHP worker tuning, dan grid eksploratif menggunakan seed 100.000 record. Worker PHP dipilih berdasarkan rata-rata median goodput ratio pada dua rate tuning, kemudian p95 read sebagai tie-break dan jumlah worker terkecil jika masih sama. Semua konfigurasi produksi kemudian tetap di C.

Tinjau:
- `analysis/runs.csv` dan `capacity.csv` untuk batas bracket tiap framework/mix;
- apakah rentang rate menutup kondisi low load hingga overload;
- `client_review_required`, `client_peak_cpu_pct`, `client_peak_rss_mib` dan dropped iterations;
- `pilot-selection.json` untuk worker PHP.
- data query PostgreSQL, app CPU dan DB CPU untuk indikasi bottleneck.

## 7. Freeze konfigurasi dan jalankan B/C

Setelah pilot di Mac mini, pilih grid common rate yang layak. Jika grid awal layak digunakan, jalankan freeze tanpa argumen tambahan.

    python3 scripts/bench.py --session study-001 freeze
    # Alternatif jika hasil pilot mendukung rate berbeda:
    # python3 scripts/bench.py --session study-001 freeze --rates 100 400 1200 3000 6000
    # Sesuaikan VU budget bila didukung hasil pilot (contoh):
    # python3 scripts/bench.py --session study-001 freeze --max-vus-total 1400 --vu-budget-seconds 0.20

    python3 scripts/bench.py --session study-001 run --phase BC

B: closed model, 500 VU, operasi ping/read/write individu dengan seed 10.000 record. C: open model, seed 100.000 record, 4 proporsi read/write dan common rate yang sama untuk tiga framework, dengan 12 pengulangan.

Orkestrator mereset database, menjalankan hanya satu container aplikasi, menunggu readiness, memonitor resource, warm-up, menjalankan measurement, menyimpan k6 dan statistik DB, berhenti, kemudian berpindah ke run berikutnya.

Setiap perintah dapat diulang; run yang lengkap dilewati, attempt invalid tetap disimpan dan dapat diulang. Untuk uji batch singkat gunakan `--limit 1`, kemudian ulangi perintah tanpa limit untuk melanjutkan.

    python3 scripts/analyze.py --session study-001

## 8. Tahap D (setelah B/C)

Default fixed-read interference 500 read RPS plus 0, 125, atau 500 write RPS. Nilai tersedia di konfigurasi dan dapat dipilih sebelum freeze menurut pilot. CPU extension menggunakan 1 logical CPU pada salah satu core aplikasi, RAM dan database tetap, workload read-heavy dan common rate C.

    python3 scripts/bench.py --session study-001 run --phase D
    python3 scripts/bench.py --session study-001 run --phase Dcpu
    python3 scripts/analyze.py --session study-001

Untuk menetapkan D berdasarkan hasil B/C, gunakan opsi sekali pada awal Tahap D:

    python3 scripts/bench.py --session study-001 run --phase D --read-rps 400 --write-rps 0 100 400

Angka di atas adalah contoh, dan harus ditentukan berdasarkan pilot serta B/C. Opsi tersebut disimpan pada extension-D.json dan berlaku untuk resume berikutnya.

D hanya dijalankan setelah seluruh B/C berstatus complete. Gunakan indikator client-review dan diagnostic DB untuk mengecek validitas pengujian dan penjelasan fenomena, serta catat batasan generalisasi.

### Build time sebagai metrik operasional tambahan

Setelah campaign runtime, cold Docker image build dapat diulang secara otomatis tanpa menimpa image benchmark yang telah dikunci.

    python3 scripts/bench.py --session study-001 build-times --repetitions 12

Log BuildKit merekam durasi tiap build step dan wall time keseluruhan mencakup instalasi dependency. Gunakan log compiler step jika ingin membahas compile time Go/Rust. PHP tetap memiliki biaya instalasi/deployment walaupun tanpa kompilasi aplikasi menjadi binary. Jangan campurkan cold image build dengan kompilasi saja.

## 9. Artefak eksperimen

    results/study-001/
        prepared.json
        frozen.json
        server-audit.txt
        cpu-topology.csv
        client-audit.txt
        build.log
        contract.json
        pilot-selection.json
        plan-*.json
        runs/<stage>/<run_id>/attempt-001/
            run.json
            status.json
            clock.json
            limits.json
            warmup-k6.json
            measure-k6.json
            warmup-client.json
            measure-client.json
            resources.jsonl
            pg-before.json
            pg-after.json
            metrics.json
        analysis/
            runs.csv
            invalid-attempts.csv
            descriptive.csv
            capacity.csv
            paired-effects.csv
            workload-effects.csv
            build-times.csv

Unit observasi analisis adalah satu run. Perbandingan pair menggunakan nomor rep yang sama dalam blok workload/load. Confidence interval median bootstrap awal dapat dipakai untuk eksplorasi dan dikembangkan dalam analisis paper. Capacity CSV memuat batas dari grid diskret, status censoring, dan apakah masih perlu ditinjau akibat keterbatasan client atau jumlah run.

K6 dapat menghasilkan satu iterasi tambahan pada batas waktu skenario. Target nominal, starts, drops, dan penyebut terjadwal yang direkonsiliasi disimpan per endpoint.

K6 menyimpan ringkasan agregat per run dan endpoint, beserta timestamp, jumlah request berhasil, latency percentiles, goodput untuk 100/200/500 ms, dan dropped iterations. Raw per-request event log tidak dinyalakan pada campaign besar untuk mengurangi overhead generator dan storage. Sampel resource per detik dan statistik database disimpan.

## 10. SLO

Default:
- per endpoint aktif, sekurang-kurangnya 95% request yang dijadwalkan valid dalam ≤200 ms;
- kegagalan total per endpoint maksimum 1%, termasuk scheduled request yang tidak terselesaikan;
- pada setiap condition, minimal 10 dari 12 run memenuhi SLO;
- sustainable capacity adalah rate tertinggi pada rangkaian passing dari rate terendah;
- jika batas kapasitas belum tercapai, laporkan sebagai censored.

Goodput dan attainment 100/200/500 ms dihitung dari pengujian yang sama. Error rate dan unsent tetap dilaporkan walaupun request tidak muncul di distribusi latency.

## 11. Menghentikan benchmark dan recovery

    python3 scripts/bench.py --session study-001 stop
    python3 scripts/bench.py --session study-001 recover

Perintah stop menghentikan Compose project benchmark tanpa menghapus named volume. Recover menghentikan aplikasi benchmark dan memulai kembali container yang eksplisit tercatat pada quiesce state.

Lihat `docs/PROTOCOL.md` untuk detail asumsi, validitas, dan metode analisis, serta `docs/UPSTREAM.md` untuk versi dependency.
