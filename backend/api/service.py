"""Core orchestration service for PgTrace."""

from __future__ import annotations

import time
from typing import Any, Optional

from backend.analyzer.rules import (
    RecommendationCandidate,
    analyze_explain_trace,
    analyze_pg_stat_statements,
)
from backend.analyzer.verifier import BenchmarkVerifier
from backend.collector.auto_explain_parser import parse_auto_explain_log_file
from backend.collector.stat_collector import StatCollector, fingerprint_sql
from backend.config import settings
from backend.db.pg_client import PgClient, PgConnParams
from backend.security.crypto import CredentialCipher


class PgTraceService:
    """Coordinates metadata storage, target DB profiling, tracing, and recommendations."""

    def __init__(self) -> None:
        self.meta = PgClient(
            PgConnParams(
                host=settings.meta_host,
                port=settings.meta_port,
                dbname=settings.meta_db,
                user=settings.meta_user,
                password=settings.meta_password,
            ),
            psql_bin=settings.psql_bin,
        )
        self.cipher = CredentialCipher(settings.encrypt_key)

    def ensure_default_connection(self) -> None:
        existing = self.meta.query_one(
            "SELECT id FROM connections WHERE conn_id = %(cid)s",
            {"cid": settings.default_target_conn_id},
        )
        if existing:
            return
        self.meta.execute(
            """
            INSERT INTO connections (
                conn_id, name, host, port, database_name, username, password_enc, log_path
            ) VALUES (
                %(cid)s, %(name)s, %(host)s, %(port)s, %(db)s, %(user)s, %(pw)s, %(log_path)s
            )
            """,
            {
                "cid": settings.default_target_conn_id,
                "name": settings.default_target_name,
                "host": settings.default_target_host,
                "port": settings.default_target_port,
                "db": settings.default_target_db,
                "user": settings.default_target_user,
                "pw": self.cipher.encrypt(settings.default_target_password),
                "log_path": settings.default_log_path,
            },
        )

    def _get_connection_row(self, conn_id: str) -> dict[str, Any]:
        row = self.meta.query_one(
            "SELECT * FROM connections WHERE conn_id = %(cid)s",
            {"cid": conn_id},
        )
        if not row:
            raise KeyError(f"Connection '{conn_id}' not found")
        return row

    def _build_target_client(self, conn_row: dict[str, Any]) -> PgClient:
        pw = self.cipher.decrypt(conn_row.get("password_enc") or "")
        return PgClient(
            PgConnParams(
                host=conn_row["host"],
                port=int(conn_row["port"]),
                dbname=conn_row["database_name"],
                user=conn_row["username"],
                password=pw,
            ),
            psql_bin=settings.psql_bin,
        )

    def list_connections(self) -> list[dict[str, Any]]:
        rows = self.meta.query_all(
            """
            SELECT id, conn_id, name, host, port, database_name, username, log_path, is_active, created_at
            FROM connections
            ORDER BY id ASC
            """
        )
        return rows

    def create_connection(self, payload: dict[str, Any]) -> dict[str, Any]:
        conn_id = payload["conn_id"].strip()
        enc_pw = self.cipher.encrypt(payload.get("password") or "")
        row = self.meta.query_one(
            """
            INSERT INTO connections (
                conn_id, name, host, port, database_name, username, password_enc, log_path
            ) VALUES (
                %(cid)s, %(name)s, %(host)s, %(port)s, %(db)s, %(user)s, %(pw)s, %(log_path)s
            )
            RETURNING id, conn_id, name, host, port, database_name, username, log_path, is_active, created_at
            """,
            {
                "cid": conn_id,
                "name": payload.get("name") or conn_id,
                "host": payload["host"],
                "port": int(payload.get("port") or 5432),
                "db": payload["database_name"],
                "user": payload["username"],
                "pw": enc_pw,
                "log_path": payload.get("log_path") or "",
            },
        )
        return row or {}

    def test_connection(self, conn_id: str) -> dict[str, Any]:
        row = self._get_connection_row(conn_id)
        client = self._build_target_client(row)
        info = client.test_connection()
        return {"status": "ok", "conn_id": conn_id, "server_info": info}

    def delete_connection(self, conn_id: str) -> None:
        self.meta.execute("DELETE FROM connections WHERE conn_id = %(cid)s", {"cid": conn_id})

    def collect_and_analyze(self, conn_id: str) -> dict[str, Any]:
        conn_row = self._get_connection_row(conn_id)
        cid = int(conn_row["id"])
        target = self._build_target_client(conn_row)
        collector = StatCollector(target, self.meta)

        stat_res = collector.collect_pg_stat_statements(cid)

        traces_saved = 0
        log_path = conn_row.get("log_path") or ""
        if log_path:
            parsed_traces = parse_auto_explain_log_file(
                log_path, target_db=conn_row["database_name"]
            )
            for tr in parsed_traces:
                existing = self.meta.query_one(
                    "SELECT id FROM explain_traces WHERE trace_hash = %(th)s",
                    {"th": tr.trace_hash},
                )
                if existing:
                    continue

                fp = fingerprint_sql(tr.query_text)
                tpl = self.meta.query_one(
                    """
                    SELECT id FROM query_templates
                    WHERE connection_id = %(cid)s AND fingerprint_hash = %(fp)s
                    LIMIT 1
                    """,
                    {"cid": cid, "fp": fp},
                )
                tpl_id = int(tpl["id"]) if tpl else None

                inserted_trace = self.meta.query_one(
                    """
                    INSERT INTO explain_traces (
                        connection_id, query_template_id, captured_at, duration_ms,
                        query_text, raw_plan_json, root_node_type, total_cost,
                        actual_rows, shared_hit_blocks, shared_read_blocks,
                        temp_read_blocks, temp_written_blocks, log_source, trace_hash
                    ) VALUES (
                        %(cid)s, %(tid)s, %(cat)s::timestamp, %(dur)s,
                        %(q)s, %(raw)s, %(root)s, %(cost)s,
                        %(rows)s, %(hit)s, %(read)s,
                        %(tread)s, %(twrite)s, 'auto_explain', %(th)s
                    )
                    RETURNING id
                    """,
                    {
                        "cid": cid,
                        "tid": tpl_id,
                        "cat": tr.captured_at,
                        "dur": tr.duration_ms,
                        "q": tr.query_text,
                        "raw": tr.raw_plan_json,
                        "root": tr.root_node_type,
                        "cost": tr.total_cost,
                        "rows": tr.actual_rows,
                        "hit": tr.shared_hit_blocks,
                        "read": tr.shared_read_blocks,
                        "tread": tr.temp_read_blocks,
                        "twrite": tr.temp_written_blocks,
                        "th": tr.trace_hash,
                    },
                )
                trace_id = int(inserted_trace["id"])
                for nd in tr.nodes:
                    self.meta.execute(
                        """
                        INSERT INTO plan_nodes (
                            trace_id, node_index, parent_node_index, node_path, node_type,
                            relation_name, alias, index_name, startup_cost, total_cost,
                            plan_rows, actual_rows, actual_startup_ms, actual_total_ms,
                            exclusive_time_ms, time_share_pct, rows_removed_by_filter,
                            sort_method, sort_space_type, filter_expr, extra_json
                        ) VALUES (
                            %(tid)s, %(nidx)s, %(pidx)s, %(path)s, %(ntype)s,
                            %(rel)s, %(alias)s, %(idx)s, %(sc)s, %(tc)s,
                            %(pr)s, %(ar)s, %(as_ms)s, %(at_ms)s,
                            %(ex_ms)s, %(pct)s, %(rem)s,
                            %(sm)s, %(sst)s, %(filt)s, %(extra)s
                        )
                        """,
                        {
                            "tid": trace_id,
                            "nidx": nd.node_index,
                            "pidx": nd.parent_node_index,
                            "path": nd.node_path,
                            "ntype": nd.node_type,
                            "rel": nd.relation_name,
                            "alias": nd.alias,
                            "idx": nd.index_name,
                            "sc": nd.startup_cost,
                            "tc": nd.total_cost,
                            "pr": nd.plan_rows,
                            "ar": nd.actual_rows,
                            "as_ms": nd.actual_startup_ms,
                            "at_ms": nd.actual_total_ms,
                            "ex_ms": nd.exclusive_time_ms,
                            "pct": nd.time_share_pct,
                            "rem": nd.rows_removed_by_filter,
                            "sm": nd.sort_method,
                            "sst": nd.sort_space_type,
                            "filt": nd.filter_expr,
                            "extra": nd.extra_json,
                        },
                    )
                traces_saved += 1

        # Analyze traces and stats to generate recommendations
        schema_meta = collector.collect_schema_metadata()
        recent_traces = self.meta.query_all(
            """
            SELECT * FROM explain_traces
            WHERE connection_id = %(cid)s
            ORDER BY duration_ms DESC
            LIMIT 40
            """,
            {"cid": cid},
        )

        candidates: list[RecommendationCandidate] = []
        for tr_row in recent_traces:
            nodes = self.meta.query_all(
                "SELECT * FROM plan_nodes WHERE trace_id = %(tid)s ORDER BY node_index ASC",
                {"tid": int(tr_row["id"])},
            )
            candidates.extend(analyze_explain_trace(tr_row, nodes, schema_meta))

        latest_stats = self.list_stat_statements(conn_id, limit=50)
        candidates.extend(analyze_pg_stat_statements(latest_stats, schema_meta))

        recs_saved = 0
        for cand in candidates:
            dkey = cand.dedup_key(cid)
            res = self.meta.query_one(
                """
                INSERT INTO recommendations (
                    connection_id, query_template_id, trace_id, rule_code, severity,
                    title, description, suggested_sql, target_table, estimated_gain_pct,
                    status, dedup_key
                ) VALUES (
                    %(cid)s, %(tid)s, %(trid)s, %(rc)s, %(sev)s,
                    %(title)s, %(desc)s, %(sql)s, %(tbl)s, %(gain)s,
                    'NEW', %(dkey)s
                )
                ON CONFLICT (dedup_key) DO UPDATE
                    SET description = EXCLUDED.description,
                        estimated_gain_pct = EXCLUDED.estimated_gain_pct,
                        updated_at = NOW()
                RETURNING id
                """,
                {
                    "cid": cid,
                    "tid": cand.query_template_id,
                    "trid": cand.trace_id,
                    "rc": cand.rule_code,
                    "sev": cand.severity,
                    "title": cand.title,
                    "desc": cand.description,
                    "sql": cand.suggested_sql,
                    "tbl": cand.target_table,
                    "gain": cand.estimated_gain_pct,
                    "dkey": dkey,
                },
            )
            if res:
                recs_saved += 1

        return {
            "collected_stat_queries": stat_res["collected_queries"],
            "new_traces_parsed": traces_saved,
            "recommendations_evaluated": recs_saved,
        }

    def run_demo_workload(self, conn_id: str) -> dict[str, Any]:
        """Execute realistic slow queries against target DB so auto_explain & pg_stat_statements capture them."""
        conn_row = self._get_connection_row(conn_id)
        target = self._build_target_client(conn_row)

        queries = [
            (
                "Filtered Orders Scan (Missing Composite Index)",
                "SELECT id, customer_id, total_amount, created_at FROM orders "
                "WHERE region = 'ru-msk' AND status = 'paid' AND created_at >= NOW() - interval '15 days' "
                "ORDER BY created_at DESC LIMIT 100;",
            ),
            (
                "Customer Orders + Items Join (Missing FK Indexes)",
                "SELECT o.id AS order_id, o.total_amount, p.title, oi.quantity "
                "FROM orders o "
                "JOIN order_items oi ON oi.order_id = o.id "
                "JOIN products p ON p.id = oi.product_id "
                "WHERE o.customer_id = 4242;",
            ),
            (
                "Top Expensive Orders External Sort",
                "SELECT id, customer_id, region, total_amount, created_at "
                "FROM orders WHERE total_amount > 850 ORDER BY total_amount DESC, created_at DESC LIMIT 500;",
            ),
            (
                "JSONB Event Payload Containment Scan",
                "SELECT id, service_name, created_at, payload "
                "FROM event_logs WHERE payload @> '{\"status_code\": 500}'::jsonb LIMIT 100;",
            ),
        ]

        executed = []
        for label, sql in queries:
            t0 = time.perf_counter()
            target.execute_workload(sql)
            elapsed = round((time.perf_counter() - t0) * 1000.0, 2)
            executed.append({"scenario": label, "elapsed_ms": elapsed})

        # Simulate N+1 high-frequency pattern
        t0 = time.perf_counter()
        for cid_val in range(100, 160):
            target.execute_workload(
                "SELECT id, email, tier FROM customers WHERE id = %(id)s",
                {"id": cid_val},
            )
        n1_elapsed = round((time.perf_counter() - t0) * 1000.0, 2)
        executed.append({"scenario": "N+1 Customer Lookups (60 calls)", "elapsed_ms": n1_elapsed})

        # Give PostgreSQL logging collector a moment to flush log lines
        time.sleep(0.35)
        sync_res = self.collect_and_analyze(conn_id)
        return {"executed_scenarios": executed, "sync": sync_res}

    def get_overview(self, conn_id: str) -> dict[str, Any]:
        conn_row = self._get_connection_row(conn_id)
        cid = int(conn_row["id"])
        target = self._build_target_client(conn_row)
        collector = StatCollector(target, self.meta)
        schema_meta = collector.collect_schema_metadata()

        trace_agg = self.meta.query_one(
            """
            SELECT
                COUNT(*) AS trace_count,
                COALESCE(ROUND(AVG(duration_ms)::numeric, 2), 0) AS avg_duration_ms,
                COALESCE(ROUND(MAX(duration_ms)::numeric, 2), 0) AS max_duration_ms
            FROM explain_traces
            WHERE connection_id = %(cid)s
            """,
            {"cid": cid},
        ) or {}

        recs_agg = self.meta.query_all(
            """
            SELECT severity, status, COUNT(*) AS cnt
            FROM recommendations
            WHERE connection_id = %(cid)s
            GROUP BY severity, status
            """,
            {"cid": cid},
        )

        stats = self.list_stat_statements(conn_id, limit=10)
        total_hit = sum(int(s.get("shared_blks_hit") or 0) for s in stats)
        total_read = sum(int(s.get("shared_blks_read") or 0) for s in stats)
        hit_ratio = round((total_hit / (total_hit + total_read)) * 100.0, 2) if (total_hit + total_read) > 0 else 100.0

        benchmarks = self.list_benchmarks(conn_id)

        return {
            "connection": {
                "conn_id": conn_row["conn_id"],
                "name": conn_row["name"],
                "host": conn_row["host"],
                "port": conn_row["port"],
                "database_name": conn_row["database_name"],
            },
            "kpis": {
                "trace_count": int(trace_agg.get("trace_count") or 0),
                "avg_duration_ms": float(trace_agg.get("avg_duration_ms") or 0.0),
                "max_duration_ms": float(trace_agg.get("max_duration_ms") or 0.0),
                "cache_hit_ratio_pct": hit_ratio,
                "tracked_templates": len(stats),
            },
            "recommendations_summary": recs_agg,
            "top_queries": stats[:6],
            "tables": schema_meta["tables"][:8],
            "benchmarks": benchmarks[:6],
        }

    def list_stat_statements(self, conn_id: str, limit: int = 50) -> list[dict[str, Any]]:
        conn_row = self._get_connection_row(conn_id)
        cid = int(conn_row["id"])
        return self.meta.query_all(
            """
            SELECT DISTINCT ON (s.query_template_id)
                s.id,
                s.query_template_id,
                qt.queryid,
                qt.normalized_query,
                s.captured_at,
                s.calls,
                s.delta_calls,
                s.total_exec_time_ms,
                s.delta_exec_time_ms,
                s.mean_exec_time_ms,
                s.min_exec_time_ms,
                s.max_exec_time_ms,
                s.rows_total,
                s.shared_blks_hit,
                s.shared_blks_read,
                s.temp_blks_written
            FROM stat_snapshots s
            JOIN query_templates qt ON qt.id = s.query_template_id
            WHERE s.connection_id = %(cid)s
            ORDER BY s.query_template_id, s.captured_at DESC
            LIMIT %(lim)s
            """,
            {"cid": cid, "lim": limit},
        )

    def list_traces(self, conn_id: str, limit: int = 50) -> list[dict[str, Any]]:
        conn_row = self._get_connection_row(conn_id)
        cid = int(conn_row["id"])
        return self.meta.query_all(
            """
            SELECT
                t.id, t.captured_at, t.duration_ms, t.query_text,
                t.root_node_type, t.total_cost, t.actual_rows,
                t.shared_hit_blocks, t.shared_read_blocks,
                t.temp_read_blocks, t.temp_written_blocks, t.log_source,
                (SELECT COUNT(*) FROM plan_nodes pn WHERE pn.trace_id = t.id) AS node_count
            FROM explain_traces t
            WHERE t.connection_id = %(cid)s
            ORDER BY t.duration_ms DESC, t.captured_at DESC
            LIMIT %(lim)s
            """,
            {"cid": cid, "lim": limit},
        )

    def get_trace_detail(self, trace_id: int) -> dict[str, Any]:
        trace = self.meta.query_one(
            "SELECT * FROM explain_traces WHERE id = %(tid)s",
            {"tid": trace_id},
        )
        if not trace:
            raise KeyError(f"Trace {trace_id} not found")
        nodes = self.meta.query_all(
            "SELECT * FROM plan_nodes WHERE trace_id = %(tid)s ORDER BY node_index ASC",
            {"tid": trace_id},
        )
        recs = self.meta.query_all(
            "SELECT * FROM recommendations WHERE trace_id = %(tid)s ORDER BY id DESC",
            {"tid": trace_id},
        )
        return {"trace": trace, "nodes": nodes, "recommendations": recs}

    def list_recommendations(self, conn_id: str) -> list[dict[str, Any]]:
        conn_row = self._get_connection_row(conn_id)
        cid = int(conn_row["id"])
        return self.meta.query_all(
            """
            SELECT r.*, et.query_text AS trace_query_text, et.duration_ms AS trace_duration_ms
            FROM recommendations r
            LEFT JOIN explain_traces et ON et.id = r.trace_id
            WHERE r.connection_id = %(cid)s
            ORDER BY
                CASE r.status WHEN 'NEW' THEN 0 WHEN 'APPLIED' THEN 1 ELSE 2 END,
                CASE r.severity WHEN 'CRITICAL' THEN 0 WHEN 'HIGH' THEN 1 WHEN 'MEDIUM' THEN 2 ELSE 3 END,
                r.estimated_gain_pct DESC
            """,
            {"cid": cid},
        )

    def verify_recommendation(
        self, rec_id: int, probe_query: Optional[str] = None
    ) -> dict[str, Any]:
        rec = self.meta.query_one(
            """
            SELECT r.*, et.query_text AS trace_query_text, qt.normalized_query
            FROM recommendations r
            LEFT JOIN explain_traces et ON et.id = r.trace_id
            LEFT JOIN query_templates qt ON qt.id = r.query_template_id
            WHERE r.id = %(rid)s
            """,
            {"rid": rec_id},
        )
        if not rec:
            raise KeyError(f"Recommendation {rec_id} not found")

        conn_row = self.meta.query_one(
            "SELECT * FROM connections WHERE id = %(id)s",
            {"id": int(rec["connection_id"])},
        )
        target = self._build_target_client(conn_row)
        verifier = BenchmarkVerifier(target, self.meta)

        query_to_probe = (
            probe_query
            or rec.get("trace_query_text")
            or rec.get("normalized_query")
            or f"SELECT COUNT(*) FROM {rec.get('target_table') or 'orders'};"
        )
        result = verifier.apply_and_verify(
            connection_id=int(rec["connection_id"]),
            rec_id=rec_id,
            suggested_sql=rec["suggested_sql"],
            probe_query=query_to_probe,
            scenario_name=rec["title"],
        )
        return result

    def dismiss_recommendation(self, rec_id: int) -> None:
        self.meta.execute(
            "UPDATE recommendations SET status = 'DISMISSED', updated_at = NOW() WHERE id = %(rid)s",
            {"rid": rec_id},
        )

    def explain_ad_hoc(self, conn_id: str, sql: str, analyze: bool = True) -> dict[str, Any]:
        conn_row = self._get_connection_row(conn_id)
        target = self._build_target_client(conn_row)
        verifier = BenchmarkVerifier(target, self.meta)
        return verifier.explain_query(sql, analyze=analyze)

    def list_benchmarks(self, conn_id: str) -> list[dict[str, Any]]:
        conn_row = self._get_connection_row(conn_id)
        cid = int(conn_row["id"])
        return self.meta.query_all(
            """
            SELECT * FROM benchmark_runs
            WHERE connection_id = %(cid)s
            ORDER BY created_at DESC
            LIMIT 25
            """,
            {"cid": cid},
        )
