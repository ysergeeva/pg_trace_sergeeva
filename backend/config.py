"""Application configuration loaded from environment variables and .env."""

import os
import secrets
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
_LOCAL_KEY_FILE = _PROJECT_ROOT / ".pgtrace_local.key"


def _load_or_create_local_encrypt_key() -> str:
    """Generate and persist a random per-install key in a 0600 file if PGTRACE_ENCRYPT_KEY is unset."""
    env_val = os.environ.get("PGTRACE_ENCRYPT_KEY")
    if env_val:
        return env_val
    if _LOCAL_KEY_FILE.exists():
        stored = _LOCAL_KEY_FILE.read_text(encoding="utf-8").strip()
        if stored:
            return stored
    generated = secrets.token_urlsafe(32)
    try:
        _LOCAL_KEY_FILE.write_text(generated, encoding="utf-8")
        os.chmod(_LOCAL_KEY_FILE, 0o600)
    except OSError:
        # Read-only container filesystem fallback: keep ephemeral random key in memory
        pass
    return generated


class Settings(BaseSettings):
    app_name: str = "PgTrace"
    app_port: int = 8080

    # Metadata PostgreSQL connection (loaded from environment / .env)
    meta_host: str = "127.0.0.1"
    meta_port: int = 55432
    meta_db: str = "pgtrace_meta"
    meta_user: str = "pgtrace_meta_user"
    meta_password: str = ""

    # Default target PostgreSQL connection (seeded on startup)
    default_target_conn_id: str = "ecommerce_target"
    default_target_name: str = "E-Commerce Target DB (PG 16)"
    default_target_host: str = "127.0.0.1"
    default_target_port: int = 55432
    default_target_db: str = "ecommerce_target"
    default_target_user: str = "pgtrace_target_user"
    default_target_password: str = ""
    default_log_path: str = str(_PROJECT_ROOT / ".pgdata_local" / "log" / "postgresql.log")

    encrypt_key: str = Field(default_factory=_load_or_create_local_encrypt_key)
    psql_bin: str = "/Applications/Postgres.app/Contents/Versions/latest/bin/psql"

    model_config = {
        "env_prefix": "PGTRACE_",
        "env_file": str(_PROJECT_ROOT / ".env"),
        "extra": "ignore",
    }


settings = Settings()
