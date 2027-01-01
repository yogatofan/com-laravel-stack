#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
compose=(docker compose --project-name laravel-workload-bench --profile php --profile go --profile rust)
db() { "${compose[@]}" exec -T db psql -X -U bench -d bench -v ON_ERROR_STOP=1 "$@"; }
stop_apps() {
  "${compose[@]}" stop php go rust >/dev/null
  "${compose[@]}" rm -f php go rust >/dev/null
}
case "${1:-}" in
  audit)
    uname -a
    lscpu
    free -h
    df -h /var/lib/docker
    lsblk -o NAME,SIZE,TYPE,MOUNTPOINT
    printf '\nDocker\n'
    docker version
    docker compose version
    docker info --format '{{json .}}' | python3 -c 'import sys,json; d=json.load(sys.stdin); print({k:d.get(k) for k in ("CgroupDriver","CgroupVersion","NCPU","MemTotal","Architecture","KernelVersion","ServerVersion")})'
    printf '\nRunning containers\n'
    docker ps --format '{{.Names}}\t{{.Image}}\t{{.Status}}'
    ;;
  topology)
    lscpu -p=CPU,CORE,SOCKET
    ;;
  clock)
    python3 -c 'import time; print(time.time_ns())'
    ;;
  config)
    "${compose[@]}" config --quiet
    ;;
  build)
    "${compose[@]}" pull db
    for stack in php go rust; do
      "${compose[@]}" build "$stack"
    done
    ;;
  build-time)
    stack="${2:?stack required}"
    [[ "$stack" =~ ^(php|go|rust)$ ]] || exit 2
    docker build --no-cache --progress=plain --tag "laravel-workload-bench/buildtime-$stack:local" "apps/$stack"
    ;;
  images)
    for stack in php go rust; do
      docker image inspect --format '{{json .Id}} {{json .Architecture}} {{json .RepoDigests}}' "laravel-workload-bench/$stack:local"
    done
    docker image inspect --format '{{json .Id}} {{json .Architecture}} {{json .RepoDigests}}' postgres:17.9-bookworm
    ;;
  start-db)
    "${compose[@]}" up -d db
    for attempt in $(seq 1 60); do
      if db -Atc 'SELECT 1' >/dev/null 2>&1; then
        db -f /docker-entrypoint-initdb.d/01-schema.sql >/dev/null
        exit 0
      fi
      sleep 2
    done
    echo 'Database did not reach readiness' >&2
    exit 1
    ;;
  reset)
    rows="${2:?seed rows required}"
    [[ "$rows" =~ ^[1-9][0-9]*$ ]] || exit 2
    stop_apps
    db -v rows="$rows" -f /benchmark/reset.sql
    ;;
  start)
    stack="${2:?stack required}"
    [[ "$stack" =~ ^(php|go|rust)$ ]] || exit 2
    "${compose[@]}" up -d --no-deps --no-build "$stack"
    ;;
  stop-apps)
    stop_apps
    ;;
  stop)
    "${compose[@]}" down --remove-orphans
    ;;
  container)
    "${compose[@]}" ps -q "${2:?service required}"
    ;;
  limits)
    stack="${2:?stack required}"
    app=$("${compose[@]}" ps -q "$stack")
    pg=$("${compose[@]}" ps -q db)
    docker inspect "$app" "$pg" | python3 -c 'import json,sys; xs=json.load(sys.stdin); keys=("NanoCpus","CpuQuota","CpuPeriod","CpusetCpus","Memory","MemorySwap"); print(json.dumps({name:{k:x["HostConfig"].get(k) for k in keys} for name,x in zip(("app","db"),xs)}))'
    ;;
  pgstats)
    db -Atc "SELECT json_build_object(
      'ts', extract(epoch FROM clock_timestamp()),
      'rows_estimate', (SELECT n_live_tup FROM pg_stat_user_tables WHERE relname='users'),
      'connections', (SELECT count(*) FROM pg_stat_activity WHERE datname='bench' AND backend_type='client backend'),
      'db', (SELECT row_to_json(s) FROM pg_stat_database s WHERE datname='bench'),
      'queries', COALESCE((SELECT json_agg(row_to_json(q)) FROM (
        SELECT queryid, query, calls, total_exec_time, rows, shared_blks_hit, shared_blks_read,
               temp_blks_written, wal_bytes FROM pg_stat_statements
        WHERE query ~* '^[[:space:]]*(select|insert)[[:space:]]' AND query ILIKE '%users%'
        ORDER BY queryid
      ) q), '[]'::json)
    )"
    ;;
  row-count)
    db -Atc 'SELECT count(*) FROM users'
    ;;
  verify-contract)
    db -Atc "SELECT count(*) FROM users WHERE email = 'contract-check@benchmark.test'"
    ;;
  logs)
    "${compose[@]}" logs --no-color --tail 100 "${2:?service required}"
    ;;
  monitor)
    app=$("${compose[@]}" ps -q "${2:?stack required}")
    pg=$("${compose[@]}" ps -q db)
    exec python3 scripts/monitor.py "$app" "$pg" --seconds "${3:-500}"
    ;;
  *)
    echo "Usage: server.sh audit|topology|clock|config|build|images|start-db|reset ROWS|start STACK|stop-apps|stop|container SVC|pgstats|row-count|verify-contract|logs SVC|monitor STACK SECONDS" >&2
    exit 2
    ;;
esac
