"""Generate clean architectural, ER, and benchmark diagrams for the coursework report."""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.patches as patches
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parent.parent
DIAG_DIR = ROOT / "docs" / "diagrams"
DIAG_DIR.mkdir(parents=True, exist_ok=True)


def _draw_box(ax, x, y, w, h, title, lines, fc="#f8fafc", ec="#334155", title_fc="#e2e8f0", title_color="#0f172a"):
    box = patches.FancyBboxPatch(
        (x, y), w, h, boxstyle="round,pad=0.02,rounding_size=0.12",
        linewidth=1.5, edgecolor=ec, facecolor=fc
    )
    ax.add_patch(box)
    header_h = min(0.45, h * 0.34)
    hdr = patches.FancyBboxPatch(
        (x, y + h - header_h), w, header_h,
        boxstyle="round,pad=0.02,rounding_size=0.10",
        linewidth=1.2, edgecolor=ec, facecolor=title_fc
    )
    ax.add_patch(hdr)
    ax.text(x + w / 2, y + h - header_h / 2, title, ha="center", va="center",
            fontsize=10.5, fontweight="bold", color=title_color, family="DejaVu Sans")
    if lines:
        body = "\n".join(lines)
        ax.text(x + w / 2, y + (h - header_h) / 2, body, ha="center", va="center",
                fontsize=8.8, color="#1e293b", family="DejaVu Sans", linespacing=1.35)


def _arrow(ax, x1, y1, x2, y2, label="", rad=0.0):
    ax.annotate(
        "", xy=(x2, y2), xytext=(x1, y1),
        arrowprops=dict(arrowstyle="-|>", color="#475569", lw=1.6,
                        connectionstyle=f"arc3,rad={rad}")
    )
    if label:
        mx, my = (x1 + x2) / 2, (y1 + y2) / 2
        ax.text(mx, my + 0.14, label, ha="center", va="center", fontsize=8.3,
                color="#334155", bbox=dict(boxstyle="round,pad=0.15", fc="white", ec="none", alpha=0.85))


def make_architecture_diagram() -> None:
    fig, ax = plt.subplots(figsize=(11, 7.2), dpi=220)
    ax.set_xlim(0, 11)
    ax.set_ylim(0, 7.2)
    ax.axis("off")

    _draw_box(ax, 3.7, 5.6, 3.6, 1.25, "Frontend (Web UI)",
              ["Overview Dashboard | Trace Graph", "pg_stat_statements | Recommendations", "Benchmarks & Connections (HTML/JS/CSS)"],
              fc="#eff6ff", ec="#2563eb", title_fc="#dbeafe")

    _draw_box(ax, 2.5, 3.1, 6.0, 1.85, "PgTrace Core Backend (Python / Flask)",
              ["REST API (/api/v1/*) & CredentialCipher (AES/Fernet)",
               "StatCollector (pg_stat_statements) & AutoExplainParser (JSON)",
               "Rule-Based Analyzer (8 правил оптимизации)",
               "BenchmarkVerifier (EXPLAIN ANALYZE До / После)"],
              fc="#f8fafc", ec="#334155", title_fc="#e2e8f0")

    _draw_box(ax, 0.35, 0.45, 3.15, 1.85, "Target PostgreSQL 16",
              ["shared_preload_libraries:",
               "• pg_stat_statements",
               "• auto_explain (log_format = json)",
               "postgresql.log + системные каталоги"],
              fc="#ecfdf5", ec="#059669", title_fc="#d1fae5")

    _draw_box(ax, 3.9, 0.45, 3.2, 1.85, "Metadata DB (PostgreSQL 16)",
              ["connections, query_templates",
               "stat_snapshots, explain_traces",
               "plan_nodes, recommendations",
               "benchmark_runs"],
              fc="#fefce8", ec="#ca8a04", title_fc="#fef08a")

    _draw_box(ax, 7.5, 0.45, 3.15, 1.85, "Monitoring Stack",
              ["Endpoint /metrics",
               "Prometheus (scrape 15s)",
               "Метрики длительности, hit ratio",
               "и активных рекомендаций"],
              fc="#faf5ff", ec="#7c3aed", title_fc="#ede9fe")

    _arrow(ax, 5.5, 5.6, 5.5, 5.0, "HTTP / REST JSON")
    _arrow(ax, 3.4, 3.1, 2.1, 2.35, "SQL & Log tail")
    _arrow(ax, 5.5, 3.1, 5.5, 2.35, "CRUD & Snapshots")
    _arrow(ax, 7.6, 3.1, 9.0, 2.35, "/metrics")

    plt.tight_layout()
    fig.savefig(DIAG_DIR / "fig_2_1_architecture.png", bbox_inches="tight", facecolor="white")
    plt.close(fig)


def make_dataflow_diagram() -> None:
    fig, ax = plt.subplots(figsize=(11.5, 4.4), dpi=220)
    ax.set_xlim(0, 11.5)
    ax.set_ylim(0, 4.4)
    ax.axis("off")

    _draw_box(ax, 0.25, 0.8, 2.4, 2.8, "1. Источники данных",
              ["Логи auto_explain", "(JSON-планы)", "", "pg_stat_statements", "(агрегаты вызовов)", "", "pg_stat_user_tables", "pg_indexes"],
              fc="#ecfdf5", ec="#059669", title_fc="#d1fae5")

    _draw_box(ax, 3.1, 0.8, 2.5, 2.8, "2. Сбор и парсинг",
              ["Нормализация SQL", "и вычисление дельт", "", "Декомпозиция дерева", "плана в plan_nodes", "", "Расчёт exclusive_time", "и time_share_pct"],
              fc="#eff6ff", ec="#2563eb", title_fc="#dbeafe")

    _draw_box(ax, 6.05, 0.8, 2.55, 2.8, "3. Движок анализа",
              ["Поиск Seq Scan,", "составных индексов,", "GIN для JSONB", "", "Диагностика Sort Disk,", "Hash Spill, N+1,", "ошибок кардинальности"],
              fc="#fff7ed", ec="#ea580c", title_fc="#ffedd5")

    _draw_box(ax, 9.05, 0.8, 2.2, 2.8, "4. Верификация",
              ["Генерация DDL", "CREATE/DROP INDEX", "", "EXPLAIN ANALYZE", "До и После", "", "Расчёт ускорения", "и сохранение отчёта"],
              fc="#faf5ff", ec="#7c3aed", title_fc="#ede9fe")

    _arrow(ax, 2.68, 2.2, 3.07, 2.2)
    _arrow(ax, 5.63, 2.2, 6.02, 2.2)
    _arrow(ax, 8.63, 2.2, 9.02, 2.2)

    plt.tight_layout()
    fig.savefig(DIAG_DIR / "fig_2_2_dataflow.png", bbox_inches="tight", facecolor="white")
    plt.close(fig)


def make_er_diagram() -> None:
    fig, ax = plt.subplots(figsize=(12, 7.6), dpi=220)
    ax.set_xlim(0, 12)
    ax.set_ylim(0, 7.6)
    ax.axis("off")

    _draw_box(ax, 0.3, 4.7, 2.6, 2.4, "connections",
              ["PK id : SERIAL", "conn_id : VARCHAR(128) UQ", "name : VARCHAR(255)", "host, port, database_name", "username, password_enc", "log_path : TEXT"],
              fc="#f8fafc", ec="#334155", title_fc="#dbeafe")

    _draw_box(ax, 3.6, 5.0, 2.7, 2.1, "query_templates",
              ["PK id : SERIAL", "FK connection_id -> connections", "queryid : VARCHAR(64)", "normalized_query : TEXT", "fingerprint_hash : VARCHAR(64)"],
              fc="#f8fafc", ec="#334155", title_fc="#dbeafe")

    _draw_box(ax, 7.2, 4.8, 2.9, 2.3, "stat_snapshots",
              ["PK id : BIGSERIAL", "FK connection_id", "FK query_template_id", "calls, delta_calls", "total/mean/max_exec_time_ms", "shared_blks_hit/read"],
              fc="#f8fafc", ec="#334155", title_fc="#d1fae5")

    _draw_box(ax, 3.5, 1.8, 3.0, 2.5, "explain_traces",
              ["PK id : BIGSERIAL", "FK connection_id", "FK query_template_id", "duration_ms, total_cost", "query_text, raw_plan_json", "shared_hit/read, trace_hash"],
              fc="#f8fafc", ec="#334155", title_fc="#fef08a")

    _draw_box(ax, 0.3, 0.4, 2.8, 2.7, "plan_nodes",
              ["PK id : BIGSERIAL", "FK trace_id -> explain_traces", "node_index, parent_node_index", "node_type, relation_name", "plan_rows, actual_rows", "exclusive_time_ms, time_share_pct", "filter_expr, extra_json"],
              fc="#f8fafc", ec="#334155", title_fc="#fef08a")

    _draw_box(ax, 7.2, 1.8, 3.0, 2.5, "recommendations",
              ["PK id : BIGSERIAL", "FK connection_id, trace_id", "FK query_template_id", "rule_code, severity, status", "suggested_sql, target_table", "estimated_gain_pct, verification_json"],
              fc="#f8fafc", ec="#334155", title_fc="#ffedd5")

    _draw_box(ax, 7.2, 0.1, 3.0, 1.35, "benchmark_runs",
              ["PK id : BIGSERIAL | FK connection_id", "scenario_name, applied_sql", "before_ms, after_ms, speedup_factor"],
              fc="#f8fafc", ec="#334155", title_fc="#ede9fe")

    _arrow(ax, 2.92, 6.0, 3.58, 6.0, "1:N")
    _arrow(ax, 6.32, 6.0, 7.18, 6.0, "1:N")
    _arrow(ax, 4.95, 4.98, 4.95, 4.35, "1:N")
    _arrow(ax, 2.2, 4.68, 3.48, 3.35, "1:N")
    _arrow(ax, 3.48, 2.4, 3.12, 2.0, "1:N")
    _arrow(ax, 6.52, 3.0, 7.18, 3.0, "1:N")
    _arrow(ax, 8.7, 4.78, 8.7, 4.35, "")
    # Clean orthogonal route for connections -> benchmark_runs along bottom margin
    ax.plot([1.6, 1.6, 3.35, 3.35, 7.15], [4.68, 3.65, 3.65, 0.75, 0.75], color="#475569", lw=1.4, linestyle="--", zorder=0)
    ax.annotate("", xy=(7.18, 0.75), xytext=(7.05, 0.75), arrowprops=dict(arrowstyle="-|>", color="#475569", lw=1.6))
    ax.text(5.1, 0.92, "1:N (connection_id)", ha="center", va="center", fontsize=8.3,
            color="#334155", bbox=dict(boxstyle="round,pad=0.15", fc="white", ec="none", alpha=0.9))

    plt.tight_layout()
    fig.savefig(DIAG_DIR / "fig_2_3_er_diagram.png", bbox_inches="tight", facecolor="white")
    plt.close(fig)


def make_benchmark_chart() -> None:
    metrics = json.loads((ROOT / "docs" / "real_run_metrics.json").read_text(encoding="utf-8"))
    bms = metrics.get("benchmarks", [])
    if not bms:
        return

    labels = []
    before_vals = []
    after_vals = []
    speedups = []
    for b in bms:
        sc = b["scenario_name"].replace("Отсутствует индекс на таблице ", "")
        labels.append(sc)
        before_vals.append(float(b["before_ms"]))
        after_vals.append(float(b["after_ms"]))
        speedups.append(float(b["speedup_factor"]))

    x = list(range(len(labels)))
    width = 0.34

    fig, ax = plt.subplots(figsize=(9.5, 4.6), dpi=220)
    b1 = ax.bar([i - width / 2 for i in x], before_vals, width, label="До оптимизации (мс)", color="#ef4444", alpha=0.88)
    b2 = ax.bar([i + width / 2 for i in x], after_vals, width, label="После применения индекса (мс)", color="#10b981", alpha=0.92)

    ax.set_ylabel("Время выполнения (мс)", fontsize=10.5)
    ax.set_title("Экспериментальное сравнение времени выполнения запросов (До и После)", fontsize=11.5, fontweight="bold")
    ax.set_xticks(x)
    ax.set_xticklabels(labels, fontsize=9.2)
    ax.grid(axis="y", linestyle="--", alpha=0.35)
    ax.legend()

    for rect in b1:
        h = rect.get_height()
        ax.text(rect.get_x() + rect.get_width() / 2, h + 0.4, f"{h:.2f} мс", ha="center", va="bottom", fontsize=8.5)
    for rect, sp in zip(b2, speedups):
        h = rect.get_height()
        ax.text(rect.get_x() + rect.get_width() / 2, h + 0.4, f"{h:.2f} мс\n(x{sp})", ha="center", va="bottom", fontsize=8.5, fontweight="bold", color="#047857")

    ax.set_ylim(0, max(before_vals) * 1.24)
    plt.tight_layout()
    fig.savefig(DIAG_DIR / "fig_3_5_benchmark_chart.png", bbox_inches="tight", facecolor="white")
    plt.close(fig)


if __name__ == "__main__":
    make_architecture_diagram()
    make_dataflow_diagram()
    make_er_diagram()
    make_benchmark_chart()
    print("Diagrams generated successfully.")
