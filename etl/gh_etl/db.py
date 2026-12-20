"""Database helpers: connections and warehouse initialization."""
from __future__ import annotations

import logging
import time

import psycopg

from .config import Settings

log = logging.getLogger("gh_etl.db")

SCHEMA_FILES = ["01_schema.sql", "02_dim_date.sql", "03_views.sql"]
ETL_LOCK_ID = 74_210_001  # pg advisory lock key: only one ETL run at a time


def connect(settings: Settings, autocommit: bool = False, retries: int = 10) -> psycopg.Connection:
    last: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            return psycopg.connect(settings.database_url, autocommit=autocommit, connect_timeout=10)
        except psycopg.OperationalError as exc:
            last = exc
            log.warning("database not reachable (attempt %d/%d): %s", attempt, retries, exc)
            time.sleep(min(2 * attempt, 10))
    raise RuntimeError(f"could not connect to database: {last}")


def init_warehouse(settings: Settings, include_views: bool = True) -> None:
    """Apply schema, Dim_Date population and analytical views (idempotent)."""
    files = SCHEMA_FILES if include_views else SCHEMA_FILES[:2]
    with connect(settings) as conn:
        for name in files:
            path = settings.sql_dir / name
            log.info("applying %s", path)
            conn.execute(path.read_text(encoding="utf-8"))
        conn.commit()


def warehouse_ready(conn: psycopg.Connection) -> bool:
    row = conn.execute("SELECT to_regclass('dw.fact_repo_snapshot') IS NOT NULL").fetchone()
    return bool(row and row[0])
