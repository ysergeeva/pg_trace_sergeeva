#!/usr/bin/env bash
# Скрипт безопасного локального запуска PgTrace (PostgreSQL 16 + Flask) на macOS.
# При первичной инициализации создается локальный файл .env (права 0600) со случайно
# сгенерированными стойкими паролями и ключом шифрования Fernet, а аутентификация
# PostgreSQL настраивается по стандарту scram-sha-256 (без режима trust).
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PG_BIN="/Applications/Postgres.app/Contents/Versions/latest/bin"
PGDATA="$ROOT_DIR/.pgdata_local"
ENV_FILE="$ROOT_DIR/.env"

if [ ! -f "$ENV_FILE" ]; then
  GEN_META_PW="$(python3 -c 'import secrets; print(secrets.token_urlsafe(20))')"
  GEN_TARGET_PW="$(python3 -c 'import secrets; print(secrets.token_urlsafe(20))')"
  GEN_ENC_KEY="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
  umask 077
  cat > "$ENV_FILE" << EOF
PGTRACE_META_HOST=127.0.0.1
PGTRACE_META_PORT=55432
PGTRACE_META_DB=pgtrace_meta
PGTRACE_META_USER=pgtrace_meta_user
PGTRACE_META_PASSWORD=$GEN_META_PW
PGTRACE_DEFAULT_TARGET_HOST=127.0.0.1
PGTRACE_DEFAULT_TARGET_PORT=55432
PGTRACE_DEFAULT_TARGET_DB=ecommerce_target
PGTRACE_DEFAULT_TARGET_USER=pgtrace_target_user
PGTRACE_DEFAULT_TARGET_PASSWORD=$GEN_TARGET_PW
PGTRACE_ENCRYPT_KEY=$GEN_ENC_KEY
EOF
fi

set -a
# shellcheck source=/dev/null
source "$ENV_FILE"
set +a

if [ ! -d "$PGDATA" ]; then
  echo "Initializing local PostgreSQL 16 cluster with scram-sha-256..."
  PW_TMP="$(mktemp)"
  chmod 600 "$PW_TMP"
  printf '%s\n' "$PGTRACE_META_PASSWORD" > "$PW_TMP"
  "$PG_BIN/initdb" -D "$PGDATA" -U "$PGTRACE_META_USER" --auth=scram-sha-256 --pwfile="$PW_TMP" --encoding=UTF8 --locale=C
  rm -f "$PW_TMP"
  cat >> "$PGDATA/postgresql.conf" << 'EOF'
port = 55432
listen_addresses = '127.0.0.1'
password_encryption = scram-sha-256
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
  export PGPASSWORD="$PGTRACE_META_PASSWORD"
  "$PG_BIN/psql" -h 127.0.0.1 -p 55432 -U "$PGTRACE_META_USER" -d postgres -v ON_ERROR_STOP=1 -v target_user="$PGTRACE_DEFAULT_TARGET_USER" -v target_pw="$PGTRACE_DEFAULT_TARGET_PASSWORD" << 'SQL'
CREATE ROLE :"target_user" WITH LOGIN PASSWORD :'target_pw';
CREATE DATABASE pgtrace_meta;
CREATE DATABASE ecommerce_target OWNER :"target_user";
\connect ecommerce_target
CREATE EXTENSION IF NOT EXISTS pg_stat_statements;
SQL
  "$PG_BIN/psql" -h 127.0.0.1 -p 55432 -U "$PGTRACE_META_USER" -d pgtrace_meta -v ON_ERROR_STOP=1 -f "$ROOT_DIR/sql/init_metadata.sql"
  PGPASSWORD="$PGTRACE_DEFAULT_TARGET_PASSWORD" "$PG_BIN/psql" -h 127.0.0.1 -p 55432 -U "$PGTRACE_DEFAULT_TARGET_USER" -d ecommerce_target -v ON_ERROR_STOP=1 -f "$ROOT_DIR/sql/init_demo_workload.sql"
elif ! "$PG_BIN/pg_ctl" -D "$PGDATA" status >/dev/null 2>&1; then
  "$PG_BIN/pg_ctl" -D "$PGDATA" -l "$PGDATA/startup.log" start
fi

cd "$ROOT_DIR"
export PYTHONPATH="$ROOT_DIR"
exec python3 -m flask --app backend.app:create_app run --host 127.0.0.1 --port 8080
