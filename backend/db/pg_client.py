"""PostgreSQL database adapter supporting psycopg with psql CLI fallback."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from dataclasses import dataclass
from typing import Any, Optional

try:
    import psycopg
    from psycopg.rows import dict_row
except ImportError:  # pragma: no cover - local Mac fallback
    psycopg = None
    dict_row = None


@dataclass(frozen=True)
class PgConnParams:
    host: str
    port: int
    dbname: str
    user: str
    password: str = ""


def _sql_literal(value: Any) -> str:
    """Safely format a Python scalar or dict/list as a PostgreSQL literal."""
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, (dict, list)):
        s = json.dumps(value, ensure_ascii=False)
        return "'" + s.replace("'", "''") + "'::jsonb"
    s = str(value)
    return "'" + s.replace("'", "''") + "'"


def _bind_named_params(sql: str, params: Optional[dict[str, Any]]) -> str:
    """Replace %(name)s placeholders with safely escaped PostgreSQL literals."""
    if not params:
        return sql
    rendered = sql
    # Sort longest keys first to prevent partial prefix collisions
    for key in sorted(params.keys(), key=len, reverse=True):
        placeholder = f"%({key})s"
        if placeholder in rendered:
            rendered = rendered.replace(placeholder, _sql_literal(params[key]))
    return rendered


class PgClient:
    """Unified synchronous PostgreSQL client."""

    def __init__(self, conn: PgConnParams, psql_bin: str = "psql") -> None:
        self.conn = conn
        self.psql_bin = psql_bin if os.path.exists(psql_bin) else (shutil.which("psql") or "psql")

    def _use_psycopg(self) -> bool:
        return psycopg is not None

    def query_all(self, sql: str, params: Optional[dict[str, Any]] = None) -> list[dict[str, Any]]:
        if self._use_psycopg():
            dsn = (
                f"host={self.conn.host} port={self.conn.port} "
                f"dbname={self.conn.dbname} user={self.conn.user} "
                f"password={self.conn.password}"
            )
            with psycopg.connect(dsn, row_factory=dict_row) as cx:
                with cx.cursor() as cur:
                    cur.execute(sql, params or {})
                    return list(cur.fetchall())

        rendered_sql = _bind_named_params(sql, params).strip().rstrip(";")
        wrapped = (
            f"WITH _pgtrace_res AS ({rendered_sql}) "
            "SELECT COALESCE(json_agg(row_to_json(_pgtrace_res)), '[]'::json)::text "
            "FROM _pgtrace_res;"
        )
        out = self._run_psql(wrapped)
        if not out:
            return []
        return json.loads(out)

    def query_one(
        self, sql: str, params: Optional[dict[str, Any]] = None
    ) -> Optional[dict[str, Any]]:
        rows = self.query_all(sql, params)
        return rows[0] if rows else None

    def execute(self, sql: str, params: Optional[dict[str, Any]] = None) -> None:
        if self._use_psycopg():
            dsn = (
                f"host={self.conn.host} port={self.conn.port} "
                f"dbname={self.conn.dbname} user={self.conn.user} "
                f"password={self.conn.password}"
            )
            with psycopg.connect(dsn, autocommit=True) as cx:
                with cx.cursor() as cur:
                    cur.execute(sql, params or {})
            return

        rendered_sql = _bind_named_params(sql, params)
        self._run_psql(rendered_sql)

    def execute_workload(self, sql: str, params: Optional[dict[str, Any]] = None) -> None:
        """Execute a raw SQL query without json_agg wrapping so pg_stat_statements and auto_explain record clean SQL."""
        if self._use_psycopg():
            dsn = (
                f"host={self.conn.host} port={self.conn.port} "
                f"dbname={self.conn.dbname} user={self.conn.user} "
                f"password={self.conn.password}"
            )
            with psycopg.connect(dsn, row_factory=dict_row) as cx:
                with cx.cursor() as cur:
                    cur.execute(sql, params or {})
                    if cur.description:
                        cur.fetchall()
            return

        rendered_sql = _bind_named_params(sql, params)
        self._run_psql(rendered_sql)

    def explain_json(self, sql: str, analyze: bool = True) -> dict[str, Any]:
        """Run EXPLAIN (FORMAT JSON) directly without json_agg wrapping."""
        opts = "ANALYZE, BUFFERS, FORMAT JSON" if analyze else "FORMAT JSON"
        explain_sql = f"EXPLAIN ({opts}) {sql.strip().rstrip(';')}"
        if self._use_psycopg():
            dsn = (
                f"host={self.conn.host} port={self.conn.port} "
                f"dbname={self.conn.dbname} user={self.conn.user} "
                f"password={self.conn.password}"
            )
            with psycopg.connect(dsn) as cx:
                with cx.cursor() as cur:
                    cur.execute(explain_sql)
                    raw = cur.fetchone()[0]
                    if isinstance(raw, str):
                        raw = json.loads(raw)
                    return raw[0] if isinstance(raw, list) else raw

        out = self._run_psql(explain_sql)
        parsed = json.loads(out)
        return parsed[0] if isinstance(parsed, list) else parsed

    def test_connection(self) -> dict[str, Any]:
        row = self.query_one(
            "SELECT version() AS version, current_database() AS database_name, "
            "inet_server_port() AS port"
        )
        return row or {}

    def _run_psql(self, sql: str) -> str:
        env = os.environ.copy()
        if self.conn.password:
            env["PGPASSWORD"] = self.conn.password
        cmd = [
            self.psql_bin,
            "-h",
            self.conn.host,
            "-p",
            str(self.conn.port),
            "-U",
            self.conn.user,
            "-d",
            self.conn.dbname,
            "-X",
            "-q",
            "-A",
            "-t",
            "-v",
            "ON_ERROR_STOP=1",
            "-c",
            sql,
        ]
        proc = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=60)
        if proc.returncode != 0:
            raise RuntimeError(proc.stderr.strip() or f"psql exited with code {proc.returncode}")
        return proc.stdout.strip()
