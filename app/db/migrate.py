"""Ordered plain-SQL migration runner tracked via schema_migrations."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

logger = logging.getLogger("investagent.db.migrate")

DEFAULT_MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"


def discover_migrations(migrations_dir: Path | None = None) -> list[Path]:
    """Return *.sql migration files sorted lexicographically by filename."""
    directory = migrations_dir or DEFAULT_MIGRATIONS_DIR
    if not directory.is_dir():
        return []
    return sorted(directory.glob("*.sql"), key=lambda p: p.name)


def _is_sqlite(conn: Any) -> bool:
    return type(conn).__module__.startswith("sqlite3")


def apply_migrations(conn: Any, migrations_dir: Path | None = None) -> list[str]:
    """Apply pending .sql migrations in order inside a transaction per file.

    Supports both psycopg connections and sqlite3 connections (for offline tests).
    Returns the list of newly applied migration filenames.
    """
    files = discover_migrations(migrations_dir)
    placeholder = "?" if _is_sqlite(conn) else "%s"

    with conn.cursor() if not _is_sqlite(conn) else _sqlite_cursor(conn) as cur:
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version TEXT PRIMARY KEY,
                applied_at TEXT NOT NULL
            )
            """
        )
        cur.execute("SELECT version FROM schema_migrations")
        applied = {row[0] for row in cur.fetchall()}
    conn.commit()

    newly_applied: list[str] = []
    for path in files:
        version = path.name
        if version in applied:
            continue
        sql = path.read_text(encoding="utf-8")
        now_iso = datetime.now(timezone.utc).isoformat()
        try:
            if _is_sqlite(conn):
                conn.executescript(sql)
                conn.execute(
                    f"INSERT INTO schema_migrations (version, applied_at) VALUES ({placeholder}, {placeholder})",
                    (version, now_iso),
                )
            else:
                with conn.cursor() as cur:
                    cur.execute(sql)
                    cur.execute(
                        f"INSERT INTO schema_migrations (version, applied_at) VALUES ({placeholder}, {placeholder})",
                        (version, now_iso),
                    )
            conn.commit()
        except Exception:
            conn.rollback()
            logger.exception("Migration failed version=%s", version)
            raise
        logger.info("Applied migration version=%s", version)
        newly_applied.append(version)

    return newly_applied


class _sqlite_cursor:
    """Context manager wrapper for sqlite3 cursor compatibility."""

    def __init__(self, conn: Any) -> None:
        self._conn = conn
        self._cur: Any = None

    def __enter__(self) -> Any:
        self._cur = self._conn.cursor()
        return self._cur

    def __exit__(self, exc_type, exc, tb) -> None:
        if self._cur is not None:
            self._cur.close()
