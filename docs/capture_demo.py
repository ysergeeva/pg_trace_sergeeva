"""End-to-end demo runner: seeds DB, triggers slow workload, verifies recommendations, captures UI screenshots."""

from __future__ import annotations

import json
import subprocess
import threading
import time
from pathlib import Path

import httpx
from playwright.sync_api import sync_playwright
from werkzeug.serving import make_server

from backend.app import create_app

ROOT = Path(__file__).resolve().parent.parent
PG_BIN = "/Applications/Postgres.app/Contents/Versions/latest/bin"
SCREENSHOT_DIR = ROOT / "docs" / "screenshots"
SCREENSHOT_DIR.mkdir(parents=True, exist_ok=True)


def reset_databases() -> None:
    subprocess.run(
        [
            f"{PG_BIN}/psql", "-h", "127.0.0.1", "-p", "55432", "-U", "postgres",
            "-d", "ecommerce_target", "-f", str(ROOT / "sql" / "init_demo_workload.sql"),
        ],
        check=True,
        capture_output=True,
    )
    subprocess.run(
        [
            f"{PG_BIN}/psql", "-h", "127.0.0.1", "-p", "55432", "-U", "postgres",
            "-d", "ecommerce_target", "-c", "SELECT pg_stat_statements_reset();",
        ],
        check=True,
        capture_output=True,
    )
    subprocess.run(
        [
            f"{PG_BIN}/psql", "-h", "127.0.0.1", "-p", "55432", "-U", "postgres",
            "-d", "pgtrace_meta", "-c",
            "TRUNCATE benchmark_runs, recommendations, plan_nodes, explain_traces, stat_snapshots, query_templates RESTART IDENTITY CASCADE;",
        ],
        check=True,
        capture_output=True,
    )
    log_file = ROOT / ".pgdata_local" / "log" / "postgresql.log"
    if log_file.exists():
        log_file.write_text("", encoding="utf-8")


def main() -> None:
    reset_databases()
    app = create_app()
    server = make_server("127.0.0.1", 8080, app, threaded=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    time.sleep(0.5)

    try:
        client = httpx.Client(base_url="http://127.0.0.1:8080", timeout=60.0)
        # 1. Run demo workload twice so pg_stat_statements & auto_explain accumulate clean stats
        workload_res = client.post("/api/v1/connections/ecommerce_target/demo-workload").json()
        # Run a second batch of queries for delta snapshots
        workload_res_2 = client.post("/api/v1/connections/ecommerce_target/demo-workload").json()

        overview_before = client.get("/api/v1/connections/ecommerce_target/overview").json()
        traces = client.get("/api/v1/connections/ecommerce_target/traces").json()["items"]
        stats = client.get("/api/v1/connections/ecommerce_target/stats").json()["items"]
        recs = client.get("/api/v1/connections/ecommerce_target/recommendations").json()["items"]

        # Verify up to 3 CREATE INDEX recommendations
        verified = []
        for r in recs:
            sql = r.get("suggested_sql", "")
            if sql.startswith("CREATE INDEX"):
                vres = client.post(f"/api/v1/recommendations/{r['id']}/verify", json={}).json()
                verified.append({"rec_id": r["id"], "title": r["title"], "sql": sql, "result": vres})
            if len(verified) >= 3:
                break

        benchmarks = client.get("/api/v1/connections/ecommerce_target/benchmarks").json()["items"]
        recs_after = client.get("/api/v1/connections/ecommerce_target/recommendations").json()["items"]
        metrics_txt = client.get("/metrics").text

        # Capture real screenshots with Playwright
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            page.goto("http://127.0.0.1:8080", wait_until="networkidle")
            page.wait_for_timeout(600)
            page.screenshot(path=str(SCREENSHOT_DIR / "01_overview.png"))

            tabs = [
                ("traces", "02_traces_graph.png"),
                ("stats", "03_pg_stat_statements.png"),
                ("recommendations", "04_recommendations.png"),
                ("benchmarks", "05_benchmarks.png"),
                ("connections", "06_connections.png"),
            ]
            for tab_name, fname in tabs:
                page.click(f'button.nav-item[data-tab="{tab_name}"]')
                page.wait_for_timeout(450)
                page.screenshot(path=str(SCREENSHOT_DIR / fname))
            browser.close()

        summary = {
            "workload_1": workload_res,
            "workload_2": workload_res_2,
            "overview": overview_before,
            "trace_count": len(traces),
            "sample_trace": client.get(f"/api/v1/traces/{traces[0]['id']}").json() if traces else None,
            "stats_count": len(stats),
            "top_stats": stats[:6],
            "recommendations": recs_after,
            "verified": verified,
            "benchmarks": benchmarks,
            "prometheus_metrics": metrics_txt,
        }
        (ROOT / "docs" / "real_run_metrics.json").write_text(
            json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(f"Traces: {len(traces)}, Stats: {len(stats)}, Recs: {len(recs_after)}, Benchmarks: {len(benchmarks)}")
        for b in benchmarks:
            print(f"  Benchmark: {b['scenario_name']} -> {b['before_ms']} ms -> {b['after_ms']} ms (x{b['speedup_factor']})")
    finally:
        server.shutdown()


if __name__ == "__main__":
    main()
