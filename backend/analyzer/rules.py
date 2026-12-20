"""Rule-based query plan and statistics analyzer generating optimization recommendations."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from typing import Any, Optional


@dataclass
class RecommendationCandidate:
    rule_code: str
    severity: str  # CRITICAL | HIGH | MEDIUM | LOW
    title: str
    description: str
    suggested_sql: str
    target_table: Optional[str]
    estimated_gain_pct: float
    trace_id: Optional[int] = None
    query_template_id: Optional[int] = None

    def dedup_key(self, connection_id: int) -> str:
        raw = f"{connection_id}|{self.rule_code}|{self.target_table or ''}|{self.suggested_sql}"
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:48]


def extract_filter_columns(
    filter_expr: str, known_columns: list[str]
) -> tuple[list[str], list[str]]:
    """
    Parse PostgreSQL Filter expressions into equality columns and range/other columns.

    Example filter:
      "(((region)::text = 'ru-msk'::text) AND ((status)::text = 'paid'::text)
        AND (created_at >= '2026-11-15'::timestamp))"
    Returns: (['region', 'status'], ['created_at'])
    """
    if not filter_expr or not known_columns:
        return [], []

    eq_cols: list[str] = []
    range_cols: list[str] = []
    col_set = set(known_columns)

    # Match patterns like: (col)::type = ... or col = ...
    eq_pattern = re.compile(r"\(?\b([a-zA-Z_][a-zA-Z0-9_]*)\)?(?:::[a-zA-Z0-9_ ]+)?\s*=\s*")
    range_pattern = re.compile(
        r"\(?\b([a-zA-Z_][a-zA-Z0-9_]*)\)?(?:::[a-zA-Z0-9_ ]+)?\s*(?:>=|<=|>|<|~~|\b(?:BETWEEN|IN|ILIKE|LIKE)\b)",
        re.IGNORECASE,
    )

    for col in eq_pattern.findall(filter_expr):
        if col in col_set and col not in eq_cols:
            eq_cols.append(col)

    for col in range_pattern.findall(filter_expr):
        if col in col_set and col not in eq_cols and col not in range_cols:
            range_cols.append(col)

    return eq_cols, range_cols


def extract_join_columns(
    hash_cond: Optional[str],
    table_name: str,
    alias: Optional[str],
    known_columns: list[str],
) -> list[str]:
    """Extract join key columns belonging to relation/alias from Hash Cond or Merge Cond."""
    if not hash_cond or not known_columns:
        return []
    prefixes = {table_name}
    if alias:
        prefixes.add(alias)
    cols: list[str] = []
    col_set = set(known_columns)
    for prefix in prefixes:
        pattern = re.compile(rf"\b{re.escape(prefix)}\.([a-zA-Z_][a-zA-Z0-9_]*)\b")
        for col in pattern.findall(hash_cond):
            if col in col_set and col not in cols:
                cols.append(col)
    return cols


def analyze_explain_trace(
    trace: dict[str, Any],
    nodes: list[dict[str, Any]],
    schema_meta: dict[str, Any],
) -> list[RecommendationCandidate]:
    """Run plan-tree rules against a single auto_explain trace and its flattened nodes."""
    candidates: list[RecommendationCandidate] = []
    trace_id = trace.get("id")
    tpl_id = trace.get("query_template_id")
    table_stats = {t["table_name"]: t for t in schema_meta.get("tables", [])}
    table_cols_map = {
        tbl: [c["column_name"] for c in cols]
        for tbl, cols in schema_meta.get("table_columns", {}).items()
    }
    existing_indexes = schema_meta.get("indexes", [])

    # Check if any Sort node sits above a Seq Scan on the same relation
    sort_keys_all: list[str] = []
    for node in nodes:
        if node.get("node_type") == "Sort":
            extra = node.get("extra_json") or {}
            for sk in extra.get("Sort Key") or []:
                col_match = re.search(r"([a-zA-Z_][a-zA-Z0-9_]*)$", sk.split()[0].split(".")[-1])
                if col_match:
                    sort_keys_all.append(col_match.group(1))

    # Build parent lookup for join context
    node_by_idx = {int(n["node_index"]): n for n in nodes}

    for node in nodes:
        ntype = node.get("node_type")
        rel = node.get("relation_name")
        alias = node.get("alias")
        actual_rows = int(node.get("actual_rows") or 0)
        plan_rows = int(node.get("plan_rows") or 0)
        excl_ms = float(node.get("exclusive_time_ms") or 0.0)
        share_pct = float(node.get("time_share_pct") or 0.0)
        removed = int(node.get("rows_removed_by_filter") or 0)
        filter_expr = node.get("filter_expr") or ""
        extra = node.get("extra_json") or {}

        # Rule 1: Seq Scan with heavy filtering or join pressure on large tables
        if ntype == "Seq Scan" and rel:
            tstat = table_stats.get(rel, {})
            live_tup = int(tstat.get("live_tuples") or (actual_rows + removed))
            known_cols = table_cols_map.get(rel, [])
            eq_cols, range_cols = extract_filter_columns(filter_expr, known_cols)

            # Check if parent is a Hash Join / Nested Loop without filter columns
            parent_idx = node.get("parent_node_index")
            join_cols: list[str] = []
            if parent_idx is not None and parent_idx in node_by_idx:
                p_extra = node_by_idx[parent_idx].get("extra_json") or {}
                join_cols = extract_join_columns(
                    p_extra.get("Hash Cond") or p_extra.get("Merge Cond"),
                    rel,
                    alias,
                    known_cols,
                )

            idx_cols = eq_cols + range_cols
            for jc in join_cols:
                if jc not in idx_cols:
                    idx_cols.append(jc)
            for sk in sort_keys_all:
                if sk in known_cols and sk not in idx_cols and len(idx_cols) < 3:
                    idx_cols.append(sk)

            # Trigger when table is nontrivial and either rows are filtered heavily or node is costly
            if live_tup >= 5000 and idx_cols and (removed > actual_rows or excl_ms >= 15.0):
                idx_name = f"idx_{rel}_{'_'.join(idx_cols[:4])}"[:60]
                cols_sql = ", ".join(idx_cols[:4])
                already_exists = any(
                    ix["table_name"] == rel and f"({cols_sql})" in ix.get("index_def", "")
                    for ix in existing_indexes
                )
                if not already_exists:
                    is_composite = len(idx_cols) > 1
                    rule_code = (
                        "COMPOSITE_INDEX_RECOMMENDATION"
                        if is_composite
                        else "SEQ_SCAN_MISSING_INDEX"
                    )
                    selectivity = (
                        round((removed / max(removed + actual_rows, 1)) * 100.0, 1)
                        if removed > 0
                        else 0.0
                    )
                    severity = "CRITICAL" if (excl_ms >= 50.0 or selectivity >= 90.0) else "HIGH"
                    est_gain = min(98.5, max(55.0, round(share_pct * 0.9, 1)))
                    candidates.append(
                        RecommendationCandidate(
                            rule_code=rule_code,
                            severity=severity,
                            title=f"Отсутствует индекс на таблице {rel} ({cols_sql})",
                            description=(
                                f"Узел Seq Scan по таблице '{rel}' (~{live_tup} строк) занял "
                                f"{excl_ms:.2f} мс ({share_pct:.1f}% времени плана). "
                                f"Фильтром отброшено {removed} строк (селективность отсева {selectivity}%). "
                                f"Рекомендуется {'составной ' if is_composite else ''}B-Tree индекс "
                                f"(равенство -> диапазон/сортировка) по колонкам ({cols_sql})."
                            ),
                            suggested_sql=f"CREATE INDEX CONCURRENTLY IF NOT EXISTS {idx_name} ON {rel} ({cols_sql});",
                            target_table=rel,
                            estimated_gain_pct=est_gain,
                            trace_id=trace_id,
                            query_template_id=tpl_id,
                        )
                    )

        # Rule 2: JSONB containment / operator scan without GIN index
        if ntype == "Seq Scan" and rel and "@>" in filter_expr:
            known_cols = table_cols_map.get(rel, [])
            json_cols = [
                c
                for c in known_cols
                if re.search(rf"\b{re.escape(c)}\b\s*@>", filter_expr)
            ]
            if json_cols:
                col = json_cols[0]
                idx_name = f"idx_{rel}_{col}_gin"[:60]
                candidates.append(
                    RecommendationCandidate(
                        rule_code="JSONB_GIN_INDEX",
                        severity="HIGH",
                        title=f"Требуется GIN-индекс для JSONB-фильтра на {rel}.{col}",
                        description=(
                            f"Обнаружен поиск по JSONB (@>) с полным сканированием таблицы '{rel}' "
                            f"({excl_ms:.2f} мс). Обычный B-Tree индекс не ускоряет оператор '@>'."
                        ),
                        suggested_sql=f"CREATE INDEX CONCURRENTLY IF NOT EXISTS {idx_name} ON {rel} USING GIN ({col});",
                        target_table=rel,
                        estimated_gain_pct=88.0,
                        trace_id=trace_id,
                        query_template_id=tpl_id,
                    )
                )

        # Rule 3: External Disk Sort
        if ntype == "Sort" and (
            node.get("sort_space_type") == "Disk"
            or (node.get("sort_method") and "external" in str(node.get("sort_method")).lower())
            or (excl_ms >= 20.0 and share_pct >= 25.0)
        ):
            sort_keys = extra.get("Sort Key") or []
            sort_cols_str = ", ".join(str(k) for k in sort_keys) or "ключу сортировки"
            is_disk = node.get("sort_space_type") == "Disk"
            candidates.append(
                RecommendationCandidate(
                    rule_code="EXTERNAL_DISK_SORT" if is_disk else "EXPENSIVE_SORT",
                    severity="CRITICAL" if is_disk else "MEDIUM",
                    title=(
                        "Сортировка вытеснена на диск (external merge Disk)"
                        if is_disk
                        else f"Дорогостоящая сортировка ({excl_ms:.1f} мс)"
                    ),
                    description=(
                        f"Узел Sort ({node.get('sort_method') or 'quicksort'}, "
                        f"память: {node.get('sort_space_type') or 'Memory'}, "
                        f"{extra.get('Sort Space Used', '?')} КБ) по ({sort_cols_str}) "
                        f"занял {excl_ms:.2f} мс ({share_pct:.1f}% плана). "
                        f"Добавьте покрывающий индекс под ORDER BY или увеличьте work_mem на сессию."
                    ),
                    suggested_sql="SET LOCAL work_mem = '32MB'; -- или добавьте индекс по колонкам ORDER BY",
                    target_table=rel,
                    estimated_gain_pct=65.0 if is_disk else 40.0,
                    trace_id=trace_id,
                    query_template_id=tpl_id,
                )
            )

        # Rule 4: Hash Join / Hash Batch Spill
        hash_batches = int(extra.get("Hash Batches") or 1)
        if hash_batches > 1:
            candidates.append(
                RecommendationCandidate(
                    rule_code="HASH_BATCH_SPILL",
                    severity="HIGH",
                    title=f"Недостаточно памяти для Hash-таблицы ({hash_batches} батчей)",
                    description=(
                        f"Узел {ntype} разбил хеш-таблицу на {hash_batches} батчей с временным "
                        f"сбросом на диск (Peak Memory: {extra.get('Peak Memory Usage', '?')} КБ). "
                        f"Увеличение work_mem устранит дисковый пролив."
                    ),
                    suggested_sql="SET work_mem = '64MB';",
                    target_table=rel,
                    estimated_gain_pct=45.0,
                    trace_id=trace_id,
                    query_template_id=tpl_id,
                )
            )

        # Rule 5: Cardinality Misestimation (Plan Rows vs Actual Rows)
        if rel and max(plan_rows, actual_rows) >= 1000:
            ratio = max(plan_rows, 1) / max(actual_rows, 1)
            inv_ratio = max(actual_rows, 1) / max(plan_rows, 1)
            if max(ratio, inv_ratio) >= 10.0:
                candidates.append(
                    RecommendationCandidate(
                        rule_code="STALE_STATISTICS_CARDINALITY",
                        severity="MEDIUM",
                        title=f"Ошибка оценки кардинальности на таблице {rel}",
                        description=(
                            f"Планировщик ожидал {plan_rows} строк, фактически получено {actual_rows} "
                            f"(расхождение в {max(ratio, inv_ratio):.1f}x). Устаревшая статистика или "
                            f"корреляция столбцов приводят к выбору неоптимального плана."
                        ),
                        suggested_sql=f"ANALYZE {rel};",
                        target_table=rel,
                        estimated_gain_pct=35.0,
                        trace_id=trace_id,
                        query_template_id=tpl_id,
                    )
                )

    return candidates


def analyze_pg_stat_statements(
    stat_rows: list[dict[str, Any]],
    schema_meta: dict[str, Any],
) -> list[RecommendationCandidate]:
    """Generate aggregate workload recommendations from pg_stat_statements and index stats."""
    candidates: list[RecommendationCandidate] = []
    if not stat_rows:
        return candidates

    total_workload_ms = sum(float(r.get("total_exec_time_ms") or 0.0) for r in stat_rows) or 1.0

    for row in stat_rows:
        calls = int(row.get("calls") or 0)
        mean_ms = float(row.get("mean_exec_time_ms") or 0.0)
        total_ms = float(row.get("total_exec_time_ms") or 0.0)
        hit = int(row.get("shared_blks_hit") or 0)
        read = int(row.get("shared_blks_read") or 0)
        tpl_id = row.get("query_template_id")
        query_preview = str(row.get("normalized_query") or "")[:140]
        share = round((total_ms / total_workload_ms) * 100.0, 1)

        # Rule 6: N+1 / High-Frequency Query Bottleneck
        if calls >= 40 and mean_ms < 15.0 and share >= 15.0:
            candidates.append(
                RecommendationCandidate(
                    rule_code="HIGH_FREQ_N_PLUS_ONE",
                    severity="HIGH",
                    title=f"Высокочастотный запрос (паттерн N+1): {calls} вызовов ({share}% нагрузки)",
                    description=(
                        f"Запрос «{query_preview}...» выполняется в среднем быстро ({mean_ms:.2f} мс), "
                        f"но из-за {calls} вызовов суммарно потребил {total_ms:.1f} мс ({share}% от всей нагрузки). "
                        f"Рекомендуется объединение в пакетный запрос (ANY($1) / JOIN) или кэширование."
                    ),
                    suggested_sql="-- Перепишите цикл запросов на: WHERE id = ANY($1::bigint[]) или JOIN",
                    target_table=None,
                    estimated_gain_pct=70.0,
                    query_template_id=tpl_id,
                )
            )

        # Rule 7: Low Cache Hit Ratio
        total_blks = hit + read
        if total_blks >= 1000:
            hit_ratio = (hit / total_blks) * 100.0
            if hit_ratio < 85.0:
                candidates.append(
                    RecommendationCandidate(
                        rule_code="LOW_CACHE_HIT_RATIO",
                        severity="MEDIUM",
                        title=f"Низкий Cache Hit Ratio ({hit_ratio:.1f}%) для ресурсоёмкого запроса",
                        description=(
                            f"Запрос «{query_preview}...» прочитал с диска {read} блоков при {hit} "
                            f"попаданиях в shared_buffers. Рекомендуется оптимизировать выборку/индекс "
                            f"или увеличить параметр shared_buffers."
                        ),
                        suggested_sql="ALTER SYSTEM SET shared_buffers = '512MB'; -- требует перезапуска PostgreSQL",
                        target_table=None,
                        estimated_gain_pct=40.0,
                        query_template_id=tpl_id,
                    )
                )

    # Rule 8: Unused Indexes
    for idx in schema_meta.get("indexes", []):
        if idx.get("indisprimary") or idx.get("indisunique"):
            continue
        idx_scan = int(idx.get("idx_scan") or 0)
        idx_bytes = int(idx.get("index_bytes") or 0)
        if idx_scan == 0 and idx_bytes >= 512 * 1024:
            size_mb = round(idx_bytes / (1024 * 1024), 2)
            idx_name = idx["index_name"]
            tbl_name = idx["table_name"]
            candidates.append(
                RecommendationCandidate(
                    rule_code="UNUSED_INDEX",
                    severity="LOW",
                    title=f"Неиспользуемый индекс {idx_name} ({size_mb} МБ)",
                    description=(
                        f"Индекс '{idx_name}' на таблице '{tbl_name}' имеет 0 обращений (idx_scan = 0), "
                        f"но занимает {size_mb} МБ и замедляет операции INSERT/UPDATE/DELETE."
                    ),
                    suggested_sql=f"DROP INDEX CONCURRENTLY IF EXISTS {idx_name};",
                    target_table=tbl_name,
                    estimated_gain_pct=15.0,
                )
            )

    return candidates
