# Verifikasi implementasi

**23 Desember 2026 — homelab / MacBook Pro**

Verifikasi dilakukan menggunakan Docker Engine pada homelab (`benchmark@benchmark-target.example.org`) dengan Docker Compose v2.24.7 dan cgroup v2. K6 v2.4.0 dijalankan secara native dari MacBook Pro yang sedang digunakan untuk Codex (hostname audit: `Yoga-MacBook-Pro.local`, arm64). Mac mini Apple M2 di kantor merupakan load generator yang direncanakan untuk kampanye formal dan saat verifikasi ini dalam kondisi mati. Versi k6 dan konektivitas jaringan pada Mac mini perlu diperiksa ketika perangkat tersebut tersedia.

## Kontrol yang terverifikasi

| Komponen | CPUSet | Quota | RAM | Swap limit total |
|---|---|---:|---:|---:|
| Aplikasi | 0,2 | 2 CPU | 4 GiB | 4 GiB |
| PostgreSQL | 4,6 | 2 CPU | 4 GiB | 4 GiB |

CPUSet memilih thread pada empat core fisik yang berbeda. Nilai quota dan batas memori diverifikasi melalui Docker inspect.

## Hasil contract test

| Framework | Ping | Read | Write | Commit DB |
|---|---|---|---|---|
| PHP + Octane | HTTP 200 | 20 record identik | HTTP 201, ID 10001 | Berhasil |
| Go | HTTP 200 | 20 record identik | HTTP 201, ID 10001 | Berhasil |
| Rust | HTTP 200 | 20 record identik | HTTP 201, ID 10001 | Berhasil |

Seed awal 10.000 record. Contract test memeriksa kesetaraan seluruh record read, pembuatan ID, dan visibilitas data setelah commit.

## Smoke test orkestrasi

Mixed workload 80% read dan 20% write pada nominal 20 RPS selama 5 detik. Seluruh request valid; perbedaan 1–2 event dari target nominal berasal dari penjadwalan k6 pada batas durasi. Counter terjadwal merekonsiliasi target dan event yang benar-benar dimulai.

| Framework | Event terjadwal direkonsiliasi | Request sukses | Dropped iterations | Statistik DB dan cgroup |
|---|---:|---:|---:|---|
| PHP | 101 | 101 | 0 | Terekam |
| Go | 102 | 102 | 0 | Terekam |
| Rust | 102 | 102 | 0 | Terekam |

Semua smoke test selesai dengan SLO lulus dan tanpa flag keterbatasan client. Sampling cgroup aplikasi dan database memiliki bracket lengkap untuk interval pengukuran.

Data ini merupakan verifikasi fungsional dengan beban singkat menggunakan MacBook Pro. Validasi singkat pada Mac mini harus dilakukan kembali sebelum kampanye formal. Campaign penelitian A, B, C, dan D akan menggunakan durasi, grid workload, dan replikasi resmi dari konfigurasi penelitian.

## Pemeriksaan lokal

- Kompilasi Go dengan dependency lock: lulus.
- Cargo check Rust dengan lock: lulus.
- Docker release builds ketiga aplikasi di homelab: lulus.
- Smoke test k6 closed model dan open model terhadap server HTTP uji: lulus.
- Lima regression test Python untuk ukuran matriks, urutan seimbang, Tahap D, scheduled/dropped accounting, dan resource counters: lulus.
- Ekspor analysis CSV dari tiga smoke run: lulus.

Implementasi disesuaikan selama verifikasi untuk kompatibilitas profil Compose, dependency Composer, registrasi middleware PHP, konfigurasi database Go, dan rekonsiliasi iterasi batas k6. Versi final memuat perbaikan tersebut.

Artefak mentah verifikasi di folder `results/verification-20261223/` pada workspace asli tersedia untuk pemeriksaan. Arsip source portable tidak mencakup audit host dan data verifikasi lokal.

## 23 Desember 2026 — konfigurasi Google Cloud

Sesi `cloud-study-001` berhasil disiapkan dan diverifikasi pada dua VM `n2-standard-4` (Intel Cascade Lake, Ubuntu 24.04 LTS) di `asia-southeast2-a` dalam VPC khusus penelitian. Setiap VM memiliki 4 vCPU (2 core yang dilaporkan guest, 2 thread per core) dan 16 GiB RAM konfigurasi. Host memiliki persistent disk 100 GB; client 50 GB. Alokasi Docker aplikasi `0,2`, database `1,3`, masing-masing 2 vCPU dan batas 4 GiB. Pengelompokan berdasarkan topologi guest tidak membuktikan penempatan core fisik oleh hypervisor.

Versi software: Docker Engine 29.1.3, Docker Compose 2.40.3, PostgreSQL 17.9 dan k6 2.4.0 Linux amd64. Ketiga image aplikasi berhasil dibangun. Ketujuh regression test Python, contract test ping/read/write/commit dan pengujian smoke k6 lulus.

| Framework | Request dimulai | Request sukses | Dropped iterations | SLO | Statistik resource |
|---|---:|---:|---:|---|---|
| PHP | 101 | 101 | 0 | Lulus | Lengkap |
| Go | 101 | 101 | 0 | Lulus | Lengkap |
| Rust | 102 | 102 | 0 | Lulus | Lengkap |

Smoke test menggunakan 20 RPS dengan 80% read/20% write selama 5 detik. Seluruh run merekam CPU steal 0% pada host/client selama interval yang diukur dan tidak menghasilkan flag kapasitas client. Hasil hanya menunjukkan kesiapan fungsional pada beban tersebut. Kapasitas client pada beban tinggi dievaluasi pada A-calibrate.

Data mentah termasuk audit, manifest yang mengunci image serta hash source, hasil contract, log pembangunan image dan metrik setiap percobaan telah disalin ke `results/cloud-study-001/`. Fingerprint source lokal cocok dengan manifest VM. Tahap A belum dimulai; gunakan sesi `cloud-study-001` yang telah disiapkan tanpa mengganti atau membangun ulang image.
