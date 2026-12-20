"""Collector for pg_stat_statements snapshots and PostgreSQL schema metadata."""

from __future__ import annotations

import hashlib
import re
from typing import Any

from backend.db.pg_client import PgClient


def normalize_sql(sql: str) -> str:
    """Normalize SQL string literals and whitespace to build a stable fingerprint."""
    cleaned = re.sub(r"\s+", " ", sql.strip())
    cleaned = re.sub(r"'[^']*'", "'?'", cleaned)
    cleaned = re.sub(r"\b\d+\b", "?", cleaned)
    return cleaned


def fingerprint_sql(sql: str) -> str:
    return hashlib.sha256(normalize_sql(sql).lower().encode("utf-8")).hexdigest()[:32]


class StatCollector:
    """Collects query statistics and schema metadata from a target PostgreSQL instance."""

    def __init__(self, target_client: PgClient, meta_client: PgClient) -> None:
        self.target = target_client
        self.meta = meta_client

    def collect_pg_stat_statements(self, connection_id: int, limit: int = 100) -> dict[str, Any]:
        """Pull current pg_stat_statements rows and persist snapshot deltas."""
        rows = self.target.query_all(
            """
            SELECT
                queryid::text AS queryid,
                query,
                calls,
                ROUND(total_exec_time::numeric, 3) AS total_exec_time_ms,
                ROUND(mean_exec_time::numeric, 3) AS mean_exec_time_ms,
                ROUND(min_exec_time::numeric, 3) AS min_exec_time_ms,
                ROUND(max_exec_time::numeric, 3) AS max_exec_time_ms,
                rows AS rows_total,
                shared_blks_hit,
                shared_blks_read,
                temp_blks_written
            FROM pg_stat_statements
            WHERE dbid = (SELECT oid FROM pg_database WHERE datname = current_database())
              AND query NOT ILIKE '%pg_stat_statements%'
              AND query NOT ILIKE '%json_agg(row_to_json%'
              AND query NOT ILIKE 'EXPLAIN%'
            ORDER BY total_exec_time DESC
            LIMIT %(limit)s
            """,
            {"limit": limit},
        )

        inserted = 0
        for row in rows:
            qid = str(row["queryid"])
            q_text = str(row["query"]).strip()
            fp = fingerprint_sql(q_text)

            tpl = self.meta.query_one(
                """
                INSERT INTO query_templates (
                    connection_id, queryid, normalized_query, fingerprint_hash, last_seen
                )
                VALUES (%(cid)s, %(qid)s, %(nq)s, %(fp)s, NOW())
                ON CONFLICT (connection_id, queryid) DO UPDATE
                    SET normalized_query = EXCLUDED.normalized_query,
                        last_seen = NOW()
                RETURNING id
                """,
                {"cid": connection_id, "qid": qid, "nq": q_text, "fp": fp},
            )
            tpl_id = int(tpl["id"])

            prev = self.meta.query_one(
                """
                SELECT calls, total_exec_time_ms
                FROM stat_snapshots
                WHERE connection_id = %(cid)s AND query_template_id = %(tid)s
                ORDER BY captured_at DESC
                LIMIT 1
                """,
                {"cid": connection_id, "tid": tpl_id},
            )

            calls = int(row["calls"])
            total_ms = float(row["total_exec_time_ms"])
            prev_calls = int(prev["calls"]) if prev else 0
            prev_total = float(prev["total_exec_time_ms"]) if prev else 0.0

            delta_calls = max(0, calls - prev_calls) if calls >= prev_calls else calls
            delta_ms = max(0.0, total_ms - prev_total) if total_ms >= prev_total else total_ms

            self.meta.execute(
                """
                INSERT INTO stat_snapshots (
                    connection_id, query_template_id, calls, delta_calls,
                    total_exec_time_ms, delta_exec_time_ms, mean_exec_time_ms,
                    min_exec_time_ms, max_exec_time_ms, rows_total,
                    shared_blks_hit, shared_blks_read, temp_blks_written
                ) VALUES (
                    %(cid)s, %(tid)s, %(calls)s, %(dcalls)s,
                    %(tot)s, %(dtot)s, %(mean)s,
                    %(min)s, %(max)s, %(rows)s,
                    %(hit)s, %(read)s, %(temp)s
                )
                """,
                {
                    "cid": connection_id,
                    "tid": tpl_id,
                    "calls": calls,
                    "dcalls": delta_calls,
                    "tot": total_ms,
                    "dtot": round(delta_ms, 3),
                    "mean": float(row["mean_exec_time_ms"]),
                    "min": float(row["min_exec_time_ms"]),
                    "max": float(row["max_exec_time_ms"]),
                    "rows": int(row["rows_total"]),
                    "hit": int(row["shared_blks_hit"]),
                    "read": int(row["shared_blks_read"]),
                    "temp": int(row["temp_blks_written"]),
                },
            )
            inserted += 1

        return {"collected_queries": inserted}

    def collect_schema_metadata(self) -> dict[str, Any]:
        """Fetch table sizes, tuple stats, and index usage from the target database."""
        tables = self.target.query_all(
            """
            SELECT
                s.relname AS table_name,
                COALESCE(s.n_live_tup, 0) AS live_tuples,
                COALESCE(s.seq_scan, 0) AS seq_scan,
                COALESCE(s.idx_scan, 0) AS idx_scan,
                pg_relation_size(s.relid) AS table_bytes
            FROM pg_stat_user_tables s
            ORDER BY pg_relation_size(s.relid) DESC
            """
        )

        indexes = self.target.query_all(
            """
            SELECT
                ui.relname AS table_name,
                ui.indexrelname AS index_name,
                ui.idx_scan,
                pg_relation_size(ui.indexrelid) AS index_bytes,
                ix.indisunique,
                ix.indisprimary,
                pg_get_indexdef(ui.indexrelid) AS index_def
            FROM pg_stat_user_indexes ui
            JOIN pg_index ix ON ix.indexrelid = ui.indexrelid
            ORDER BY pg_relation_size(ui.indexrelid) DESC
            """
        )

        columns = self.target.query_all(
            """
            SELECT table_name, column_name, data_type
            FROM information_schema.columns
            WHERE table_schema = 'public'
            ORDER BY table_name, ordinal_position
            """
        )

        table_columns: dict[str, list[dict[str, str]]] = {}
        for col in columns:
            table_columns.setdefault(col["table_name"], []).append(
                {"column_name": col["column_name"], "data_type": col["data_type"]}
            )

        return {
            "tables": tables,
            "indexes": indexes,
            "table_columns": table_columns,
        }
