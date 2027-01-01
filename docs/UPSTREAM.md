# Upstream dan versi

- Laravel PHP 13.42.0 dan Laravel Octane 2.24.0: composer.json dan composer.lock dari benchmark resmi Laravel, commit 820bd6cde24f4b7cd7d0956874f724309ea0cb3e. Bootstrap, routes, deployment, dan konfigurasi benchmark disesuaikan untuk REST API sintetis. https://github.com/laravel/laravel-framework-benchmarking-2026
- Laravel Go 0.5.0: go.mod dan go.sum dari skeleton resmi tag v0.5.0, commit c849ba1bbb40510e741e1e896210f492895a72f8. Endpoint dan entrypoint dibuat untuk studi ini. https://github.com/laravel/go
- Laravel Rust 0.5.0: crate versi persis 0.5.0, memakai Cargo.lock hasil resolusi dari lock crate resmi. Skeleton resmi v0.5.0 (2b825621c61a6118256dcc3186a084f18ef2da4b) digunakan sebagai rujukan konfigurasi database. https://github.com/laravel/rust
- FrankenPHP 1.14.2 / PHP 8.5 image, Go 1.27.5, Rust 1.100.1, PostgreSQL 17.9.

Image ID hasil build, arsitektur, repo digest jika ada, versi k6, dan fingerprint sumber direkam pada setiap sesi. Untuk replikasi lintas waktu, arsipkan image final atau pin digest image dari eksperimen yang sebenarnya.
