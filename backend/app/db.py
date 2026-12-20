"""Connection pooling (psycopg_pool) and small query helpers."""
from __future__ import annotations

from contextlib import contextmanager
from typing import Any, Iterator

from psycopg.rows import dict_row
from psycopg.types.numeric import FloatLoader
from psycopg_pool import ConnectionPool

from .config import get_api_settings

_pool: ConnectionPool | None = None


def _configure(conn) -> None:
    s = get_api_settings()
    # NUMERIC (averages, percentages, SUM(bigint)) -> float, so JSON carries numbers, not strings
    conn.adapters.register_loader("numeric", FloatLoader)
    conn.execute(f"SET statement_timeout = {int(s.statement_timeout_ms)}")
    conn.execute("SET TIME ZONE 'UTC'")
    conn.commit()


def open_pool() -> ConnectionPool:
    global _pool
    if _pool is None:
        s = get_api_settings()
        _pool = ConnectionPool(
            s.database_url,
            min_size=s.pool_min,
            max_size=s.pool_max,
            kwargs={"row_factory": dict_row, "connect_timeout": 10},
            configure=_configure,
            open=False,
        )
        _pool.open(wait=False)
    return _pool


def close_pool() -> None:
    global _pool
    if _pool is not None:
        _pool.close()
        _pool = None


@contextmanager
def connection() -> Iterator[Any]:
    with open_pool().connection(timeout=15) as conn:
        yield conn


def fetch_all(sql: str, params: Any = None) -> list[dict[str, Any]]:
    with connection() as conn:
        return conn.execute(sql, params).fetchall()


def fetch_one(sql: str, params: Any = None) -> dict[str, Any] | None:
    with connection() as conn:
        return conn.execute(sql, params).fetchone()
