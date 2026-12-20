"""Recommendation verifier and before/after benchmark runner."""

from __future__ import annotations

import json
import re
from typing import Any

from backend.db.pg_client import PgClient


class BenchmarkVerifier:
    """Runs EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) and verifies optimization impact."""

    def __init__(self, target_client: PgClient, meta_client: PgClient) -> None:
        self.target = target_client
        self.meta = meta_client

    def explain_query(self, sql: str, analyze: bool = True) -> dict[str, Any]:
        plan_doc = self.target.explain_json(sql, analyze=analyze)
        if not plan_doc:
            raise RuntimeError("Empty EXPLAIN output")
        plan = plan_doc.get("Plan", {})
        exec_ms = float(plan_doc.get("Execution Time") or plan.get("Actual Total Time") or 0.0)
        return {
            "execution_time_ms": round(exec_ms, 3),
            "planning_time_ms": round(float(plan_doc.get("Planning Time") or 0.0), 3),
            "total_cost": float(plan.get("Total Cost") or 0.0),
            "root_node_type": str(plan.get("Node Type") or "Unknown"),
            "actual_rows": int(plan.get("Actual Rows") or 0),
            "plan": plan,
        }

    def apply_and_verify(
        self,
        connection_id: int,
        rec_id: int,
        suggested_sql: str,
        probe_query: str,
        scenario_name: str = "Automated Recommendation Verification",
    ) -> dict[str, Any]:
        """Measure query before applying DDL, execute DDL, re-measure, and record benchmark."""
        before = self.explain_query(probe_query, analyze=True)

        # CONCURRENTLY cannot run inside implicit multi-statement blocks; safe single-stmt DDL
        ddl = suggested_sql.strip().rstrip(";")
        # Support safe execution for CREATE INDEX / DROP INDEX / ANALYZE
        ddl_exec = re.sub(r"\bCONCURRENTLY\b", "", ddl, flags=re.IGNORECASE).strip()
        if ddl_exec.upper().startswith(("CREATE INDEX", "DROP INDEX", "ANALYZE")):
            self.target.execute(ddl_exec + ";")
            # Refresh planner stats on the affected table
            m = re.search(r"\bON\s+([a-zA-Z_][a-zA-Z0-9_]*)", ddl_exec, flags=re.IGNORECASE)
            if m:
                self.target.execute(f"ANALYZE {m.group(1)};")
        else:
            raise ValueError("Автоматическое применение поддерживается только для CREATE INDEX / DROP INDEX / ANALYZE.")

        after = self.explain_query(probe_query, analyze=True)
        before_ms = max(before["execution_time_ms"], 0.001)
        after_ms = max(after["execution_time_ms"], 0.001)
        speedup = round(before_ms / after_ms, 2)

        verification = {
            "before_ms": before["execution_time_ms"],
            "after_ms": after["execution_time_ms"],
            "before_cost": before["total_cost"],
            "after_cost": after["total_cost"],
            "before_root_node": before["root_node_type"],
            "after_root_node": after["root_node_type"],
            "speedup_factor": speedup,
            "probe_query": probe_query,
        }

        self.meta.execute(
            """
            UPDATE recommendations
            SET status = 'APPLIED',
                verification_json = %(vjson)s,
                updated_at = NOW()
            WHERE id = %(rid)s
            """,
            {"vjson": verification, "rid": rec_id},
        )

        self.meta.execute(
            """
            INSERT INTO benchmark_runs (
                connection_id, scenario_name, query_sql,
                before_ms, after_ms, before_cost, after_cost,
                speedup_factor, applied_sql
            ) VALUES (
                %(cid)s, %(sc)s, %(q)s,
                %(bms)s, %(ams)s, %(bcost)s, %(acost)s,
                %(sp)s, %(ddl)s
            )
            """,
            {
                "cid": connection_id,
                "sc": scenario_name,
                "q": probe_query,
                "bms": before["execution_time_ms"],
                "ams": after["execution_time_ms"],
                "bcost": before["total_cost"],
                "acost": after["total_cost"],
                "sp": speedup,
                "ddl": ddl_exec,
            },
        )

        return verification
