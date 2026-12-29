"""Idempotent PostgreSQL schema migration runner."""

from __future__ import annotations

from pathlib import Path
from backend.app.db.connection import ensure_schema_exists, get_conn

SCHEMA_SQL_PATH = Path(__file__).resolve().parent / "schema.sql"


def apply_schema() -> str:
    """Ensure DB_SCHEMA exists and apply schema.sql idempotently."""
    schema = ensure_schema_exists()
    ddl = SCHEMA_SQL_PATH.read_text(encoding="utf-8")
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(ddl)
    return schema


if __name__ == "__main__":
    applied = apply_schema()
    print(f"Schema '{applied}' verified and migrations applied.")
