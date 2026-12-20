#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PG_BIN="/Applications/Postgres.app/Contents/Versions/latest/bin"
PGDATA="$ROOT_DIR/.pgdata_local"

if [ ! -d "$PGDATA" ]; then
  echo "Initializing local PostgreSQL 16 cluster..."
  "$PG_BIN/initdb" -D "$PGDATA" -U postgres --auth=trust --encoding=UTF8 --locale=C
  cat >> "$PGDATA/postgresql.conf" << 'EOF'
port = 55432
listen_addresses = '127.0.0.1'
shared_buffers = 256MB
work_mem = 4MB
shared_preload_libraries = 'pg_stat_statements,auto_explain'
pg_stat_statements.max = 10000
pg_stat_statements.track = all
pg_stat_statements.track_utility = on
auto_explain.log_min_duration = '5ms'
auto_explain.log_analyze = on
auto_explain.log_buffers = on
auto_explain.log_timing = on
auto_explain.log_nested_statements = on
auto_explain.log_format = 'json'
logging_collector = on
log_directory = 'log'
log_filename = 'postgresql.log'
log_line_prefix = '%m [%p] %q%u@%d '
log_timezone = 'UTC'
EOF
  "$PG_BIN/pg_ctl" -D "$PGDATA" -l "$PGDATA/startup.log" start
  "$PG_BIN/psql" -h 127.0.0.1 -p 55432 -U postgres -c "CREATE DATABASE pgtrace_meta;"
  "$PG_BIN/psql" -h 127.0.0.1 -p 55432 -U postgres -c "CREATE DATABASE ecommerce_target;"
  "$PG_BIN/psql" -h 127.0.0.1 -p 55432 -U postgres -d pgtrace_meta -f "$ROOT_DIR/sql/init_metadata.sql"
  "$PG_BIN/psql" -h 127.0.0.1 -p 55432 -U postgres -d ecommerce_target -f "$ROOT_DIR/sql/init_demo_workload.sql"
elif ! "$PG_BIN/pg_ctl" -D "$PGDATA" status >/dev/null 2>&1; then
  "$PG_BIN/pg_ctl" -D "$PGDATA" -l "$PGDATA/startup.log" start
fi

cd "$ROOT_DIR"
export PYTHONPATH="$ROOT_DIR"
exec python3 -m flask --app backend.app:create_app run --host 127.0.0.1 --port 8080
