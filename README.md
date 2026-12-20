# PgTrace — Система трассировки и профилирования медленных запросов PostgreSQL с автоматическими рекомендациями

PgTrace — клиент-серверная платформа для сбора, парсинга и анализа телеметрии производительности PostgreSQL на базе расширений `auto_explain` и `pg_stat_statements` с автоматической генерацией и верификацией рекомендаций по оптимизации.

## Основные возможности

- **Трассировка планов (`auto_explain`):** автоматический разбор JSON-планов из логов PostgreSQL, построение иерархии узлов (`plan_nodes`), расчёт собственного времени (`exclusive_time_ms`), доли узла в общем времени (`time_share_pct`) и потерь на фильтрацию.
- **Профилирование (`pg_stat_statements`):** сбор снимков агрегированной статистики, расчёт дельт между снимками, анализ `Buffer Cache Hit Ratio` и интенсивности временных файлов.
- **Движок автоматических рекомендаций:**
  - `SEQ_SCAN_MISSING_INDEX` и `COMPOSITE_INDEX_RECOMMENDATION` — выявление полных сканирований с высокой селективностью отбора и построение оптимального порядка колонок индекса (`равенство -> диапазон/сортировка`).
  - `JSONB_GIN_INDEX` — обнаружение операторов `@>` без GIN-индекса.
  - `EXTERNAL_DISK_SORT` / `HASH_BATCH_SPILL` — диагностика вытеснения сортировки и хеш-таблиц на диск (`work_mem`).
  - `STALE_STATISTICS_CARDINALITY` — расхождение оценки кардинальности планировщика (`Plan Rows` vs `Actual Rows`).
  - `HIGH_FREQ_N_PLUS_ONE`, `LOW_CACHE_HIT_RATIO`, `UNUSED_INDEX` — анализ нагрузки по `pg_stat_statements` и `pg_stat_user_indexes`.
- **Верификация оптимизации (До / После):** применение предложенных DDL-изменений с замером реального времени выполнения и стоимости `Cost` через `EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)`.
- **Безопасное хранение подключений:** симметричное шифрование паролей целевых БД (`Fernet` / AES-128-CBC + HMAC-SHA256).
- **Мониторинг:** экспорт метрик в формате Prometheus (`/metrics`).

## Запуск через Docker Compose

```bash
docker compose up --build
```

Веб-интерфейс будет доступен по адресу `http://localhost:8080`, Prometheus — `http://localhost:9090`.

## Локальный запуск (macOS / Postgres.app)

```bash
python3 -m flask --app backend.app:create_app run --host 127.0.0.1 --port 8080
```

## Тестирование

```bash
PYTHONPATH=. pytest -v tests/
```
