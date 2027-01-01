\set ON_ERROR_STOP on
TRUNCATE TABLE users RESTART IDENTITY;
INSERT INTO users (name, email, created_at)
SELECT 'User ' || lpad(n::text, 10, '0'),
       'seed' || lpad(n::text, 10, '0') || '@benchmark.test',
       timestamptz '2026-01-01T00:00:00Z' + n * interval '1 second'
FROM generate_series(1, :rows) AS n;
ANALYZE users;
CHECKPOINT;
SELECT count(*) FROM users;
