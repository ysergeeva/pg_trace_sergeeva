"""Parser for PostgreSQL auto_explain JSON logs and plan tree decomposition."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

HEADER_RE = re.compile(
    r"^(?P<ts>\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:\s+\S+)?)\s+"
    r"\[\d+\]\s+(?:(?P<user>[^@\s]+)@(?P<db>\S+)\s+)?LOG:\s+duration:\s+"
    r"(?P<duration>[\d.]+)\s+ms\s+plan:\s*$"
)


@dataclass
class ParsedPlanNode:
    node_index: int
    parent_node_index: Optional[int]
    node_path: str
    node_type: str
    relation_name: Optional[str]
    alias: Optional[str]
    index_name: Optional[str]
    startup_cost: float
    total_cost: float
    plan_rows: int
    actual_rows: int
    actual_startup_ms: float
    actual_total_ms: float
    exclusive_time_ms: float
    time_share_pct: float
    rows_removed_by_filter: int
    sort_method: Optional[str]
    sort_space_type: Optional[str]
    filter_expr: Optional[str]
    extra_json: dict[str, Any] = field(default_factory=dict)


@dataclass
class ParsedExplainTrace:
    captured_at: str
    database_name: Optional[str]
    duration_ms: float
    query_text: str
    raw_plan_json: dict[str, Any]
    root_node_type: str
    total_cost: float
    actual_rows: int
    shared_hit_blocks: int
    shared_read_blocks: int
    temp_read_blocks: int
    temp_written_blocks: int
    trace_hash: str
    nodes: list[ParsedPlanNode]


def _parse_timestamp(ts_str: str) -> str:
    clean = re.sub(r"\s+[A-Z]{2,5}$", "", ts_str.strip())
    for fmt in ("%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(clean, fmt).isoformat()
        except ValueError:
            continue
    return datetime.utcnow().isoformat()


def _node_inclusive_ms(node: dict[str, Any]) -> float:
    total = float(node.get("Actual Total Time") or 0.0)
    loops = float(node.get("Actual Loops") or 1.0)
    return total * max(loops, 1.0)


def flatten_plan_tree(
    root_plan: dict[str, Any], total_duration_ms: Optional[float] = None
) -> list[ParsedPlanNode]:
    """Flatten nested PostgreSQL Plan JSON into nodes with exclusive execution timings."""
    nodes: list[ParsedPlanNode] = []
    root_inclusive = _node_inclusive_ms(root_plan)
    denom = max(total_duration_ms or root_inclusive, 0.001)

    def walk(node: dict[str, Any], parent_idx: Optional[int], path: str) -> None:
        idx = len(nodes)
        children = node.get("Plans") or []
        inclusive_ms = _node_inclusive_ms(node)

        # For InitPlan / SubPlan or regular children, subtract children's inclusive time
        # Note: Parallel workers are reported inside the node's own timing; regular child
        # inclusive time is accumulated under the parent.
        children_ms = sum(_node_inclusive_ms(ch) for ch in children)
        exclusive_ms = max(0.0, inclusive_ms - children_ms)
        time_share = min(100.0, round((exclusive_ms / denom) * 100.0, 2))

        extra_keys = (
            "Join Type",
            "Hash Cond",
            "Index Cond",
            "Merge Cond",
            "Recheck Cond",
            "Sort Key",
            "Group Key",
            "Hash Batches",
            "Original Hash Batches",
            "Peak Memory Usage",
            "Sort Space Used",
            "Actual Loops",
            "Parallel Aware",
            "Workers Planned",
            "Workers Launched",
            "Parent Relationship",
            "Operation",
        )
        extra = {k: node[k] for k in extra_keys if k in node}

        parsed = ParsedPlanNode(
            node_index=idx,
            parent_node_index=parent_idx,
            node_path=path,
            node_type=str(node.get("Node Type", "Unknown")),
            relation_name=node.get("Relation Name"),
            alias=node.get("Alias"),
            index_name=node.get("Index Name"),
            startup_cost=float(node.get("Startup Cost") or 0.0),
            total_cost=float(node.get("Total Cost") or 0.0),
            plan_rows=int(node.get("Plan Rows") or 0),
            actual_rows=int(node.get("Actual Rows") or 0),
            actual_startup_ms=float(node.get("Actual Startup Time") or 0.0),
            actual_total_ms=float(node.get("Actual Total Time") or 0.0),
            exclusive_time_ms=round(exclusive_ms, 3),
            time_share_pct=time_share,
            rows_removed_by_filter=int(node.get("Rows Removed by Filter") or 0),
            sort_method=node.get("Sort Method"),
            sort_space_type=node.get("Sort Space Type"),
            filter_expr=node.get("Filter"),
            extra_json=extra,
        )
        nodes.append(parsed)

        for child_i, child in enumerate(children):
            walk(child, idx, f"{path}.{child_i}")

    walk(root_plan, None, "0")
    return nodes


def parse_auto_explain_log_text(
    log_text: str, target_db: Optional[str] = None
) -> list[ParsedExplainTrace]:
    """Extract all auto_explain JSON plan blocks from PostgreSQL log text."""
    lines = log_text.splitlines()
    traces: list[ParsedExplainTrace] = []
    i = 0
    n = len(lines)

    while i < n:
        match = HEADER_RE.match(lines[i])
        if not match:
            i += 1
            continue

        ts_iso = _parse_timestamp(match.group("ts"))
        db_name = match.group("db")
        duration_ms = float(match.group("duration"))

        if target_db and db_name and db_name != target_db:
            i += 1
            continue

        # Collect JSON block starting from the next line
        i += 1
        json_lines: list[str] = []
        brace_depth = 0
        started = False
        while i < n:
            line = lines[i]
            if not started:
                stripped = line.lstrip()
                if stripped.startswith("{"):
                    started = True
                else:
                    break
            json_lines.append(line)
            brace_depth += line.count("{") - line.count("}")
            i += 1
            if started and brace_depth <= 0:
                break

        if not json_lines:
            continue

        raw_json_str = "\n".join(json_lines)
        try:
            payload = json.loads(raw_json_str)
        except json.JSONDecodeError:
            continue

        root_plan = payload.get("Plan")
        if not isinstance(root_plan, dict):
            continue

        query_text = str(payload.get("Query Text") or "").strip()
        if not query_text:
            continue

        # Skip internal PgTrace, seed, EXPLAIN, and client catalog introspection queries
        lowered = query_text.lower()
        if (
            "pg_stat_statements" in lowered
            or "json_agg(row_to_json" in lowered
            or "pg_catalog." in lowered
            or "generate_series(" in lowered
            or lowered.startswith("explain ")
        ):
            continue

        nodes = flatten_plan_tree(root_plan, total_duration_ms=duration_ms)
        trace_hash = hashlib.sha256(
            f"{ts_iso}|{db_name}|{duration_ms}|{query_text}".encode("utf-8")
        ).hexdigest()

        traces.append(
            ParsedExplainTrace(
                captured_at=ts_iso,
                database_name=db_name,
                duration_ms=duration_ms,
                query_text=query_text,
                raw_plan_json=payload,
                root_node_type=str(root_plan.get("Node Type", "Unknown")),
                total_cost=float(root_plan.get("Total Cost") or 0.0),
                actual_rows=int(root_plan.get("Actual Rows") or 0),
                shared_hit_blocks=int(root_plan.get("Shared Hit Blocks") or 0),
                shared_read_blocks=int(root_plan.get("Shared Read Blocks") or 0),
                temp_read_blocks=int(root_plan.get("Temp Read Blocks") or 0),
                temp_written_blocks=int(root_plan.get("Temp Written Blocks") or 0),
                trace_hash=trace_hash,
                nodes=nodes,
            )
        )

    return traces


def parse_auto_explain_log_file(
    log_path: str, target_db: Optional[str] = None, max_bytes: int = 5 * 1024 * 1024
) -> list[ParsedExplainTrace]:
    """Read tail of PostgreSQL log file and parse auto_explain entries."""
    path = Path(log_path)
    if not path.exists() or not path.is_file():
        return []
    size = path.stat().st_size
    with path.open("r", encoding="utf-8", errors="replace") as fh:
        if size > max_bytes:
            fh.seek(size - max_bytes)
            fh.readline()  # align to line boundary
        content = fh.read()
    return parse_auto_explain_log_text(content, target_db=target_db)
