"""Unit and API tests for PgTrace components."""

from __future__ import annotations

import pytest

from backend.analyzer.rules import (
    analyze_explain_trace,
    analyze_pg_stat_statements,
    extract_filter_columns,
)
from backend.app import create_app
from backend.collector.auto_explain_parser import (
    flatten_plan_tree,
    parse_auto_explain_log_text,
)
from backend.collector.stat_collector import fingerprint_sql, normalize_sql
from backend.security.crypto import CredentialCipher

SAMPLE_LOG = """
2026-11-30 13:25:10.123 UTC [19001] postgres@ecommerce_target LOG:  duration: 142.500 ms  plan:
\t{
\t  "Query Text": "SELECT id, total_amount FROM orders WHERE region = 'ru-msk' AND status = 'paid' AND created_at >= '2026-11-15' ORDER BY created_at DESC LIMIT 100;",
\t  "Plan": {
\t    "Node Type": "Limit",
\t    "Startup Cost": 1200.0,
\t    "Total Cost": 1210.5,
\t    "Plan Rows": 100,
\t    "Actual Startup Time": 141.9,
\t    "Actual Total Time": 142.4,
\t    "Actual Rows": 100,
\t    "Actual Loops": 1,
\t    "Shared Hit Blocks": 2100,
\t    "Shared Read Blocks": 450,
\t    "Plans": [
\t      {
\t        "Node Type": "Sort",
\t        "Sort Key": ["created_at DESC"],
\t        "Sort Method": "external merge",
\t        "Sort Space Used": 8192,
\t        "Sort Space Type": "Disk",
\t        "Startup Cost": 1200.0,
\t        "Total Cost": 1205.0,
\t        "Plan Rows": 150,
\t        "Actual Startup Time": 140.0,
\t        "Actual Total Time": 141.0,
\t        "Actual Rows": 100,
\t        "Actual Loops": 1,
\t        "Plans": [
\t          {
\t            "Node Type": "Seq Scan",
\t            "Relation Name": "orders",
\t            "Alias": "orders",
\t            "Startup Cost": 0.0,
\t            "Total Cost": 1050.0,
\t            "Plan Rows": 150,
\t            "Actual Startup Time": 0.2,
\t            "Actual Total Time": 95.0,
\t            "Actual Rows": 3200,
\t            "Actual Loops": 1,
\t            "Filter": "(((region)::text = 'ru-msk'::text) AND ((status)::text = 'paid'::text) AND (created_at >= '2026-11-15'::timestamp without time zone))",
\t            "Rows Removed by Filter": 176800
\t          }
\t        ]
\t      }
\t    ]
\t  }
\t}
"""


def test_credential_cipher_roundtrip():
    cipher = CredentialCipher("S3cur3#PgTrace_UnitTest_Key_2026!")
    token = cipher.encrypt("Str0ng#DbPass!987")
    assert token != "Str0ng#DbPass!987"
    assert cipher.decrypt(token) == "Str0ng#DbPass!987"
    assert cipher.encrypt("") == ""
    with pytest.raises(ValueError):
        cipher.decrypt("not-a-valid-fernet-token")
    with pytest.raises(ValueError):
        CredentialCipher("short")


def test_sql_normalization_and_fingerprint():
    q1 = "SELECT * FROM orders WHERE customer_id = 42 AND status = 'paid'"
    q2 = "SELECT   *  FROM orders WHERE customer_id = 999 AND status = 'shipped'"
    assert normalize_sql(q1) == normalize_sql(q2)
    assert fingerprint_sql(q1) == fingerprint_sql(q2)


def test_parse_auto_explain_log_and_exclusive_times():
    traces = parse_auto_explain_log_text(SAMPLE_LOG, target_db="ecommerce_target")
    assert len(traces) == 1
    tr = traces[0]
    assert tr.root_node_type == "Limit"
    assert tr.duration_ms == 142.5
    assert len(tr.nodes) == 3

    limit_node, sort_node, scan_node = tr.nodes
    assert limit_node.exclusive_time_ms == 1.4
    assert sort_node.exclusive_time_ms == 46.0
    assert scan_node.exclusive_time_ms == 95.0
    assert scan_node.rows_removed_by_filter == 176800


def test_extract_filter_columns_orders_equality_before_range():
    filt = "(((region)::text = 'ru-msk'::text) AND ((status)::text = 'paid'::text) AND (created_at >= '2026-11-15'))"
    eq_cols, range_cols = extract_filter_columns(
        filt, ["id", "customer_id", "status", "region", "total_amount", "created_at"]
    )
    assert eq_cols == ["region", "status"]
    assert range_cols == ["created_at"]


def test_recommendation_rules_detect_index_sort_and_cardinality():
    traces = parse_auto_explain_log_text(SAMPLE_LOG)
    tr = traces[0]
    trace_dict = {"id": 1, "query_template_id": 10}
    node_dicts = [
        {
            "node_index": n.node_index,
            "parent_node_index": n.parent_node_index,
            "node_type": n.node_type,
            "relation_name": n.relation_name,
            "alias": n.alias,
            "actual_rows": n.actual_rows,
            "plan_rows": n.plan_rows,
            "exclusive_time_ms": n.exclusive_time_ms,
            "time_share_pct": n.time_share_pct,
            "rows_removed_by_filter": n.rows_removed_by_filter,
            "sort_method": n.sort_method,
            "sort_space_type": n.sort_space_type,
            "filter_expr": n.filter_expr,
            "extra_json": n.extra_json,
        }
        for n in tr.nodes
    ]
    schema_meta = {
        "tables": [{"table_name": "orders", "live_tuples": 180000}],
        "table_columns": {
            "orders": [
                {"column_name": "id", "data_type": "bigint"},
                {"column_name": "region", "data_type": "character varying"},
                {"column_name": "status", "data_type": "character varying"},
                {"column_name": "created_at", "data_type": "timestamp"},
            ]
        },
        "indexes": [],
    }
    recs = analyze_explain_trace(trace_dict, node_dicts, schema_meta)
    codes = {r.rule_code for r in recs}
    assert "COMPOSITE_INDEX_RECOMMENDATION" in codes
    assert "EXTERNAL_DISK_SORT" in codes
    assert "STALE_STATISTICS_CARDINALITY" in codes

    idx_rec = next(r for r in recs if r.rule_code == "COMPOSITE_INDEX_RECOMMENDATION")
    assert "ON orders (region, status, created_at)" in idx_rec.suggested_sql


def test_pg_stat_statements_and_unused_index_rules():
    stat_rows = [
        {
            "query_template_id": 1,
            "normalized_query": "SELECT id, email FROM customers WHERE id = $1",
            "calls": 150,
            "mean_exec_time_ms": 1.2,
            "total_exec_time_ms": 180.0,
            "shared_blks_hit": 200,
            "shared_blks_read": 900,
        }
    ]
    schema_meta = {
        "indexes": [
            {
                "table_name": "event_logs",
                "index_name": "idx_event_logs_unused_source",
                "idx_scan": 0,
                "index_bytes": 2 * 1024 * 1024,
                "indisprimary": False,
                "indisunique": False,
            }
        ]
    }
    recs = analyze_pg_stat_statements(stat_rows, schema_meta)
    codes = {r.rule_code for r in recs}
    assert "HIGH_FREQ_N_PLUS_ONE" in codes
    assert "LOW_CACHE_HIT_RATIO" in codes
    assert "UNUSED_INDEX" in codes


def test_flask_health_route():
    app = create_app()
    client = app.test_client()
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.get_json()["status"] == "ok"


def test_flatten_plan_tree_non_negative_exclusive():
    plan = {
        "Node Type": "Hash Join",
        "Actual Total Time": 10.0,
        "Actual Loops": 1,
        "Plans": [
            {"Node Type": "Seq Scan", "Actual Total Time": 7.0, "Actual Loops": 1},
            {"Node Type": "Hash", "Actual Total Time": 5.0, "Actual Loops": 1},
        ],
    }
    nodes = flatten_plan_tree(plan, total_duration_ms=10.0)
    assert all(n.exclusive_time_ms >= 0.0 for n in nodes)
