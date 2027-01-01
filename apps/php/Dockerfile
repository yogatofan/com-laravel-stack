FROM composer:2.9 AS composer
FROM dunglas/frankenphp:1.14.2-php8.5-bookworm
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends git unzip && rm -rf /var/lib/apt/lists/* \
    && install-php-extensions pdo_pgsql opcache pcntl mbstring
COPY --from=composer /usr/bin/composer /usr/local/bin/composer
COPY . .
RUN composer install --no-dev --no-interaction --prefer-dist --optimize-autoloader \
    && mkdir -p storage/framework/sessions storage/framework/views storage/framework/cache bootstrap/cache \
    && chmod +x start.sh
COPY benchmark.ini /usr/local/etc/php/conf.d/99-benchmark.ini
ENTRYPOINT ["/app/start.sh"]
