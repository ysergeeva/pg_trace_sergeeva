"""Flask HTTP API and frontend static entrypoint for PgTrace."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from flask import Flask, Response, jsonify, request, send_from_directory

from backend.api.service import PgTraceService
from backend.config import settings
from backend.monitoring.prometheus_metrics import render_prometheus_metrics

FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"


def create_app() -> Flask:
    app = Flask(__name__, static_folder=str(FRONTEND_DIR), static_url_path="")
    service = PgTraceService()
    try:
        service.ensure_default_connection()
    except Exception:
        # Allows unit tests or cold boot before DB readiness
        pass

    @app.errorhandler(KeyError)
    def handle_not_found(err: KeyError) -> tuple[Response, int]:
        return jsonify({"error": str(err)}), 404

    @app.errorhandler(Exception)
    def handle_error(err: Exception) -> tuple[Response, int]:
        return jsonify({"error": str(err)}), 400

    @app.get("/")
    def index() -> Any:
        return send_from_directory(str(FRONTEND_DIR), "index.html")

    @app.get("/health")
    def health() -> Response:
        return jsonify({"status": "ok", "service": settings.app_name})

    @app.get("/metrics")
    def metrics() -> Response:
        body = render_prometheus_metrics(service.meta)
        return Response(body, mimetype="text/plain; version=0.0.4")

    # Connections
    @app.get("/api/v1/connections")
    def list_connections() -> Response:
        return jsonify({"items": service.list_connections()})

    @app.post("/api/v1/connections")
    def create_connection() -> tuple[Response, int]:
        payload = request.get_json(force=True)
        return jsonify(service.create_connection(payload)), 201

    @app.post("/api/v1/connections/<conn_id>/test")
    def test_connection(conn_id: str) -> Response:
        return jsonify(service.test_connection(conn_id))

    @app.delete("/api/v1/connections/<conn_id>")
    def delete_connection(conn_id: str) -> Response:
        service.delete_connection(conn_id)
        return jsonify({"deleted": conn_id})

    # Sync / Workload
    @app.post("/api/v1/connections/<conn_id>/sync")
    def sync_connection(conn_id: str) -> Response:
        return jsonify(service.collect_and_analyze(conn_id))

    @app.post("/api/v1/connections/<conn_id>/demo-workload")
    def demo_workload(conn_id: str) -> Response:
        return jsonify(service.run_demo_workload(conn_id))

    # Dashboard & Stats
    @app.get("/api/v1/connections/<conn_id>/overview")
    def overview(conn_id: str) -> Response:
        return jsonify(service.get_overview(conn_id))

    @app.get("/api/v1/connections/<conn_id>/stats")
    def stat_statements(conn_id: str) -> Response:
        limit = int(request.args.get("limit", 50))
        rows = service.list_stat_statements(conn_id, limit=limit)
        # Sort by total_exec_time_ms desc
        rows.sort(key=lambda r: float(r.get("total_exec_time_ms") or 0), reverse=True)
        return jsonify({"items": rows})

    # auto_explain Traces
    @app.get("/api/v1/connections/<conn_id>/traces")
    def traces(conn_id: str) -> Response:
        limit = int(request.args.get("limit", 50))
        return jsonify({"items": service.list_traces(conn_id, limit=limit)})

    @app.get("/api/v1/traces/<int:trace_id>")
    def trace_detail(trace_id: int) -> Response:
        return jsonify(service.get_trace_detail(trace_id))

    # Recommendations & Verification
    @app.get("/api/v1/connections/<conn_id>/recommendations")
    def recommendations(conn_id: str) -> Response:
        return jsonify({"items": service.list_recommendations(conn_id)})

    @app.post("/api/v1/recommendations/<int:rec_id>/verify")
    def verify_recommendation(rec_id: str | int) -> Response:
        body = request.get_json(silent=True) or {}
        return jsonify(service.verify_recommendation(int(rec_id), body.get("probe_query")))

    @app.post("/api/v1/recommendations/<int:rec_id>/dismiss")
    def dismiss_recommendation(rec_id: int) -> Response:
        service.dismiss_recommendation(rec_id)
        return jsonify({"status": "DISMISSED"})

    @app.post("/api/v1/connections/<conn_id>/explain")
    def explain_ad_hoc(conn_id: str) -> Response:
        body = request.get_json(force=True)
        return jsonify(
            service.explain_ad_hoc(
                conn_id, body["sql"], analyze=bool(body.get("analyze", True))
            )
        )

    @app.get("/api/v1/connections/<conn_id>/benchmarks")
    def benchmarks(conn_id: str) -> Response:
        return jsonify({"items": service.list_benchmarks(conn_id)})

    return app


if __name__ == "__main__":
    create_app().run(host="127.0.0.1", port=settings.app_port, debug=False)
