#!/bin/sh
set -eu
php artisan config:cache
php artisan route:cache
exec php artisan octane:start --server=frankenphp --host=0.0.0.0 --port=8000 \
  --workers="${PHP_WORKERS:-8}" --max-requests="${PHP_MAX_REQUESTS:-500}" --log-level=error
