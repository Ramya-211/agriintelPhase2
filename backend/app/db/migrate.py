"""Minimal forward-only migration runner: applies migrations/*.sql in filename order, once each."""
import hashlib
import re
from pathlib import Path

from . import pool

MIGRATIONS_DIR = Path(__file__).parent / "migrations"


def _statements(sql: str) -> list[str]:
    sql = re.sub(r"--[^\n]*", "", sql)  # strip line comments (migrations never contain '--' in strings)
    return [s.strip() for s in sql.split(";") if s.strip()]


def migrate() -> list[str]:
    applied_now: list[str] = []
    with pool.connection() as conn:
        pool.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations ("
            "version VARCHAR(100) PRIMARY KEY, checksum CHAR(64) NOT NULL, "
            "applied_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP) ENGINE=InnoDB", conn=conn)
        done = {r["version"]: r["checksum"] for r in pool.fetch_all("SELECT version, checksum FROM schema_migrations", conn=conn)}
        for path in sorted(MIGRATIONS_DIR.glob("*.sql")):
            text = path.read_text(encoding="utf-8")
            checksum = hashlib.sha256(text.encode()).hexdigest()
            if path.name in done:
                if done[path.name] != checksum:
                    raise RuntimeError(f"Migration {path.name} was modified after being applied.")
                continue
            for stmt in _statements(text):
                pool.execute(stmt, conn=conn)
            pool.execute("INSERT INTO schema_migrations (version, checksum) VALUES (%s, %s)", (path.name, checksum), conn=conn)
            applied_now.append(path.name)
    return applied_now


def pending() -> list[str]:
    """Migration files not yet applied to the connected database."""
    try:
        done = {r["version"] for r in pool.fetch_all("SELECT version FROM schema_migrations")}
    except Exception:  # table missing: nothing has been applied yet
        done = set()
    return [p.name for p in sorted(MIGRATIONS_DIR.glob("*.sql")) if p.name not in done]


if __name__ == "__main__":
    print("applied:", migrate() or "nothing (up to date)")
