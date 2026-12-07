"""MySQL access layer. Parameterized SQL only; every query goes through these helpers."""
from contextlib import contextmanager
from typing import Any, Iterator, Sequence

import mysql.connector
from mysql.connector import pooling

from ..config import get_settings

_pool: pooling.MySQLConnectionPool | None = None


def _make_pool() -> pooling.MySQLConnectionPool:
    s = get_settings()
    return pooling.MySQLConnectionPool(
        pool_name="agriintel", pool_size=8, pool_reset_session=True,
        host=s.db_host, port=s.db_port, user=s.db_user, password=s.db_password,
        database=s.db_name, charset="utf8mb4", use_pure=True, autocommit=False,
        time_zone="+00:00",
    )


def reset_pool() -> None:
    """Drop the pool (used by tests after settings change)."""
    global _pool
    _pool = None


@contextmanager
def connection() -> Iterator[mysql.connector.MySQLConnection]:
    """Borrow a connection; commit on success, roll back on any exception."""
    global _pool
    if _pool is None:
        _pool = _make_pool()
    conn = _pool.get_connection()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def fetch_all(sql: str, params: Sequence[Any] = (), conn=None) -> list[dict]:
    def run(c):
        cur = c.cursor(dictionary=True)
        try:
            cur.execute(sql, tuple(params))
            return cur.fetchall()
        finally:
            cur.close()
    if conn is not None:
        return run(conn)
    with connection() as c:
        return run(c)


def fetch_one(sql: str, params: Sequence[Any] = (), conn=None) -> dict | None:
    rows = fetch_all(sql, params, conn)
    return rows[0] if rows else None


def execute(sql: str, params: Sequence[Any] = (), conn=None) -> tuple[int, int]:
    """Returns (lastrowid, rowcount)."""
    def run(c):
        cur = c.cursor()
        try:
            cur.execute(sql, tuple(params))
            return cur.lastrowid, cur.rowcount
        finally:
            cur.close()
    if conn is not None:
        return run(conn)
    with connection() as c:
        return run(c)


import json as _json


def jdump(value: Any) -> str | None:
    return None if value is None else _json.dumps(value, ensure_ascii=False, default=str)


def jload(value: Any) -> Any:
    if value is None or isinstance(value, (dict, list)):
        return value
    if isinstance(value, (bytes, bytearray)):
        value = value.decode("utf-8")
    return _json.loads(value)
