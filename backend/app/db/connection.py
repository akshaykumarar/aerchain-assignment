"""PostgreSQL connection helper with auto-schema creation and read-only guard."""

from __future__ import annotations

import re
from contextlib import contextmanager
from typing import Iterator

import psycopg
from psycopg import sql
from psycopg.rows import dict_row

from backend.app.config import get_settings

_SCHEMA_IDENT_RE = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]*$")


def _validated_schema_name() -> str:
    schema = get_settings().db_schema.strip()
    if not _SCHEMA_IDENT_RE.match(schema):
        raise ValueError(f"Invalid DB_SCHEMA identifier: {schema!r}")
    return schema


def ensure_schema_exists() -> str:
    """Create DB_SCHEMA if it does not already exist (idempotent startup guard)."""
    settings = get_settings()
    schema = _validated_schema_name()
    with psycopg.connect(**settings.pg_conninfo(), autocommit=True) as conn:
        with conn.cursor() as cur:
            cur.execute(sql.SQL("CREATE SCHEMA IF NOT EXISTS {}").format(sql.Identifier(schema)))
    return schema


@contextmanager
def get_conn(*, read_only: bool = False) -> Iterator[psycopg.Connection]:
    """Open a PostgreSQL connection scoped to DB_SCHEMA with dict rows.

    Using explicit SET search_path per transaction keeps Neon pooler (PgBouncer
    transaction pooling) safe.
    """
    settings = get_settings()
    schema = _validated_schema_name()
    conn = psycopg.connect(**settings.pg_conninfo(), row_factory=dict_row)
    try:
        with conn.cursor() as cur:
            cur.execute(sql.SQL("SET LOCAL search_path TO {}, public").format(sql.Identifier(schema)))
            if read_only:
                cur.execute("SET LOCAL TRANSACTION READ ONLY")
                cur.execute("SET LOCAL statement_timeout = '5000'")
        yield conn
        if read_only:
            conn.rollback()
        else:
            conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
