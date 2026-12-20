"""Application configuration loaded from environment variables."""

from pathlib import Path
from pydantic_settings import BaseSettings

_PROJECT_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    app_name: str = "PgTrace"
    app_port: int = 8080

    # Metadata PostgreSQL connection
    meta_host: str = "127.0.0.1"
    meta_port: int = 55432
    meta_db: str = "pgtrace_meta"
    meta_user: str = "postgres"
    meta_password: str = ""

    # Default target PostgreSQL connection (seeded on startup)
    default_target_conn_id: str = "ecommerce_target"
    default_target_name: str = "E-Commerce Target DB (PG 16)"
    default_target_host: str = "127.0.0.1"
    default_target_port: int = 55432
    default_target_db: str = "ecommerce_target"
    default_target_user: str = "postgres"
    default_target_password: str = ""
    default_log_path: str = str(_PROJECT_ROOT / ".pgdata_local" / "log" / "postgresql.log")

    encrypt_key: str = "pgtrace-coursework-secret-key-2026"
    psql_bin: str = "/Applications/Postgres.app/Contents/Versions/latest/bin/psql"

    model_config = {"env_prefix": "PGTRACE_", "extra": "ignore"}


settings = Settings()
