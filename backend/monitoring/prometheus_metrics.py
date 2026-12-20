"""Prometheus text-format metrics exporter."""

from __future__ import annotations

from backend.db.pg_client import PgClient


def render_prometheus_metrics(meta_client: PgClient) -> str:
    traces_count = meta_client.query_one("SELECT COUNT(*) AS cnt, COALESCE(AVG(duration_ms), 0) AS avg_ms FROM explain_traces") or {}
    recs_rows = meta_client.query_all(
        "SELECT severity, status, COUNT(*) AS cnt FROM recommendations GROUP BY severity, status"
    )
    stat_agg = meta_client.query_one(
        """
        SELECT
            COALESCE(SUM(shared_blks_hit), 0) AS hit,
            COALESCE(SUM(shared_blks_read), 0) AS read
        FROM (
            SELECT DISTINCT ON (query_template_id) shared_blks_hit, shared_blks_read
            FROM stat_snapshots
            ORDER BY query_template_id, captured_at DESC
        ) latest
        """
    ) or {}

    hit = int(stat_agg.get("hit") or 0)
    read = int(stat_agg.get("read") or 0)
    hit_ratio = (hit / (hit + read)) * 100.0 if (hit + read) > 0 else 100.0

    lines = [
        "# HELP pgtrace_explain_traces_total Total parsed auto_explain traces",
        "# TYPE pgtrace_explain_traces_total counter",
        f"pgtrace_explain_traces_total {int(traces_count.get('cnt') or 0)}",
        "# HELP pgtrace_mean_slow_query_ms Average duration of traced slow queries in ms",
        "# TYPE pgtrace_mean_slow_query_ms gauge",
        f"pgtrace_mean_slow_query_ms {round(float(traces_count.get('avg_ms') or 0.0), 3)}",
        "# HELP pgtrace_cache_hit_ratio_percent Overall buffer cache hit ratio",
        "# TYPE pgtrace_cache_hit_ratio_percent gauge",
        f"pgtrace_cache_hit_ratio_percent {round(hit_ratio, 2)}",
        "# HELP pgtrace_recommendations_count Number of recommendations by severity and status",
        "# TYPE pgtrace_recommendations_count gauge",
    ]
    for r in recs_rows:
        sev = r["severity"]
        st = r["status"]
        lines.append(
            f'pgtrace_recommendations_count{{severity="{sev}",status="{st}"}} {int(r["cnt"])}'
        )
    return "\n".join(lines) + "\n"
