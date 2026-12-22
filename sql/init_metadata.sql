-- ============================================================================
-- Схема базы данных метаданных PgTrace (pgtrace_meta, PostgreSQL 16)
-- Хранит профили подключений, снимки pg_stat_statements, трассировки
-- auto_explain, декомпозированные узлы планов, рекомендации и историю замеров.
-- ============================================================================

-- 1. Подключения к наблюдаемым базам данных.
--    Пароли никогда не хранятся в открытом виде: поле password_enc содержит
--    симметричный токен Fernet (AES-128-CBC + HMAC-SHA256) и не отдается в UI.
CREATE TABLE IF NOT EXISTS connections (
    id SERIAL PRIMARY KEY,
    conn_id VARCHAR(128) NOT NULL UNIQUE,
    name VARCHAR(255) NOT NULL,
    host VARCHAR(255) NOT NULL,
    port INTEGER NOT NULL DEFAULT 5432 CHECK (port BETWEEN 1 AND 65535),
    database_name VARCHAR(255) NOT NULL,
    username VARCHAR(255) NOT NULL,
    password_enc TEXT NOT NULL DEFAULT '',
    log_path TEXT NOT NULL DEFAULT '',
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMP NOT NULL DEFAULT NOW()
);

COMMENT ON TABLE connections IS 'Профили наблюдаемых БД с зашифрованными учетными данными (Fernet)';
COMMENT ON COLUMN connections.password_enc IS 'Зашифрованный пароль подключения (симметричное шифрование Fernet)';

-- 2. Нормализованные шаблоны SQL-запросов из pg_stat_statements.
--    Связываются с логами auto_explain через 32-символьный fingerprint_hash (SHA-256).
--    ON DELETE CASCADE удаляет шаблоны при удалении профиля подключения.
CREATE TABLE IF NOT EXISTS query_templates (
    id SERIAL PRIMARY KEY,
    connection_id INTEGER NOT NULL REFERENCES connections(id) ON DELETE CASCADE,
    queryid VARCHAR(64) NOT NULL,
    normalized_query TEXT NOT NULL,
    fingerprint_hash VARCHAR(64) NOT NULL,
    first_seen TIMESTAMP NOT NULL DEFAULT NOW(),
    last_seen TIMESTAMP NOT NULL DEFAULT NOW(),
    UNIQUE (connection_id, queryid)
);

CREATE INDEX IF NOT EXISTS idx_query_templates_conn_hash
    ON query_templates(connection_id, fingerprint_hash);

-- 3. Периодические снимки статистики pg_stat_statements.
--    Поля delta_calls и delta_exec_time_ms фиксируют прирост между соседними опросами,
--    что позволяет отслеживать деградацию нагрузки на конкретном интервале времени.
CREATE TABLE IF NOT EXISTS stat_snapshots (
    id BIGSERIAL PRIMARY KEY,
    connection_id INTEGER NOT NULL REFERENCES connections(id) ON DELETE CASCADE,
    query_template_id INTEGER NOT NULL REFERENCES query_templates(id) ON DELETE CASCADE,
    captured_at TIMESTAMP NOT NULL DEFAULT NOW(),
    calls BIGINT NOT NULL DEFAULT 0,
    delta_calls BIGINT NOT NULL DEFAULT 0,
    total_exec_time_ms DOUBLE PRECISION NOT NULL DEFAULT 0,
    delta_exec_time_ms DOUBLE PRECISION NOT NULL DEFAULT 0,
    mean_exec_time_ms DOUBLE PRECISION NOT NULL DEFAULT 0,
    min_exec_time_ms DOUBLE PRECISION NOT NULL DEFAULT 0,
    max_exec_time_ms DOUBLE PRECISION NOT NULL DEFAULT 0,
    rows_total BIGINT NOT NULL DEFAULT 0,
    shared_blks_hit BIGINT NOT NULL DEFAULT 0,
    shared_blks_read BIGINT NOT NULL DEFAULT 0,
    temp_blks_written BIGINT NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_stat_snapshots_conn_time
    ON stat_snapshots(connection_id, captured_at DESC);
CREATE INDEX IF NOT EXISTS idx_stat_snapshots_template
    ON stat_snapshots(query_template_id, captured_at DESC);

-- 4. Перехваченные планы выполнения медленных запросов из журналов auto_explain.
--    Ограничение UNIQUE по trace_hash (SHA-256) предотвращает дублирование записей
--    при повторном чтении хвоста файла postgresql.log.
CREATE TABLE IF NOT EXISTS explain_traces (
    id BIGSERIAL PRIMARY KEY,
    connection_id INTEGER NOT NULL REFERENCES connections(id) ON DELETE CASCADE,
    query_template_id INTEGER REFERENCES query_templates(id) ON DELETE SET NULL,
    captured_at TIMESTAMP NOT NULL DEFAULT NOW(),
    duration_ms DOUBLE PRECISION NOT NULL,
    query_text TEXT NOT NULL,
    raw_plan_json JSONB NOT NULL,
    root_node_type VARCHAR(128) NOT NULL,
    total_cost DOUBLE PRECISION NOT NULL DEFAULT 0,
    actual_rows BIGINT NOT NULL DEFAULT 0,
    shared_hit_blocks BIGINT NOT NULL DEFAULT 0,
    shared_read_blocks BIGINT NOT NULL DEFAULT 0,
    temp_read_blocks BIGINT NOT NULL DEFAULT 0,
    temp_written_blocks BIGINT NOT NULL DEFAULT 0,
    log_source VARCHAR(255) NOT NULL DEFAULT 'auto_explain',
    trace_hash VARCHAR(64) NOT NULL UNIQUE
);

CREATE INDEX IF NOT EXISTS idx_explain_traces_conn_dur
    ON explain_traces(connection_id, duration_ms DESC);
CREATE INDEX IF NOT EXISTS idx_explain_traces_captured
    ON explain_traces(captured_at DESC);

-- 5. Плоская иерархия операторов плана с рассчитанным собственным временем узла
--    (exclusive_time_ms = Actual Total Time * Loops - сумма дочерних узлов).
CREATE TABLE IF NOT EXISTS plan_nodes (
    id BIGSERIAL PRIMARY KEY,
    trace_id BIGINT NOT NULL REFERENCES explain_traces(id) ON DELETE CASCADE,
    node_index INTEGER NOT NULL,
    parent_node_index INTEGER,
    node_path VARCHAR(255) NOT NULL,
    node_type VARCHAR(128) NOT NULL,
    relation_name VARCHAR(255),
    alias VARCHAR(255),
    index_name VARCHAR(255),
    startup_cost DOUBLE PRECISION NOT NULL DEFAULT 0,
    total_cost DOUBLE PRECISION NOT NULL DEFAULT 0,
    plan_rows BIGINT NOT NULL DEFAULT 0,
    actual_rows BIGINT NOT NULL DEFAULT 0,
    actual_startup_ms DOUBLE PRECISION NOT NULL DEFAULT 0,
    actual_total_ms DOUBLE PRECISION NOT NULL DEFAULT 0,
    exclusive_time_ms DOUBLE PRECISION NOT NULL DEFAULT 0,
    time_share_pct DOUBLE PRECISION NOT NULL DEFAULT 0,
    rows_removed_by_filter BIGINT NOT NULL DEFAULT 0,
    sort_method VARCHAR(128),
    sort_space_type VARCHAR(64),
    filter_expr TEXT,
    extra_json JSONB NOT NULL DEFAULT '{}'::jsonb
);

CREATE INDEX IF NOT EXISTS idx_plan_nodes_trace
    ON plan_nodes(trace_id, node_index);

-- 6. Сформированные рекомендации по индексации и параметрам планировщика.
--    Поле dedup_key (UNIQUE) сохраняет статус APPLIED/DISMISSED между прогонами.
CREATE TABLE IF NOT EXISTS recommendations (
    id BIGSERIAL PRIMARY KEY,
    connection_id INTEGER NOT NULL REFERENCES connections(id) ON DELETE CASCADE,
    query_template_id INTEGER REFERENCES query_templates(id) ON DELETE SET NULL,
    trace_id BIGINT REFERENCES explain_traces(id) ON DELETE SET NULL,
    rule_code VARCHAR(64) NOT NULL,
    severity VARCHAR(16) NOT NULL,
    title VARCHAR(255) NOT NULL,
    description TEXT NOT NULL,
    suggested_sql TEXT NOT NULL,
    target_table VARCHAR(255),
    estimated_gain_pct DOUBLE PRECISION NOT NULL DEFAULT 0,
    status VARCHAR(32) NOT NULL DEFAULT 'NEW',
    verification_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    dedup_key VARCHAR(128) NOT NULL UNIQUE,
    created_at TIMESTAMP NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMP NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_recommendations_conn_status
    ON recommendations(connection_id, status, severity);

-- 7. Журнал экспериментальной верификации (До / После применения индекса).
CREATE TABLE IF NOT EXISTS benchmark_runs (
    id BIGSERIAL PRIMARY KEY,
    connection_id INTEGER NOT NULL REFERENCES connections(id) ON DELETE CASCADE,
    scenario_name VARCHAR(255) NOT NULL,
    query_sql TEXT NOT NULL,
    before_ms DOUBLE PRECISION NOT NULL,
    after_ms DOUBLE PRECISION NOT NULL,
    before_cost DOUBLE PRECISION NOT NULL,
    after_cost DOUBLE PRECISION NOT NULL,
    speedup_factor DOUBLE PRECISION NOT NULL,
    applied_sql TEXT NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT NOW()
);

-- Принцип наименьших привилегий: отзываем права по умолчанию у роли PUBLIC
-- и выдаем доступ только владельцу схемы / рабочей роли приложения.
REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO CURRENT_USER;
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM PUBLIC;
