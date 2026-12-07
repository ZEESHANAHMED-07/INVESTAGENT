"""PostgreSQL connection pool management via psycopg 3 and psycopg_pool.

Supabase connection-mode caveats:
- Supabase's Supavisor transaction-mode pooler (port 6543) multiplexes clients
  across different backend Postgres sessions on every transaction boundary.
- Psycopg 3 automatically creates server-side prepared statements after a threshold
  of repeated executions; in transaction mode this triggers
  ``prepared statement "s_1" does not exist`` when the next transaction lands on
  a different backend connection.
- Passing ``kwargs={"prepare_threshold": None}`` disables automatic statement
  preparation across all pooled connections, making the pool safe for both
  Supabase Transaction Mode (:6543) and Session Mode (:5432) or direct Postgres.
- Application code connects with a server role and enforces user_id scoping in the
  repository layer rather than relying on Supabase RLS alone.
"""

from __future__ import annotations

import logging
from urllib.parse import urlparse

from psycopg_pool import ConnectionPool

from app.config import settings
from app.db.repository import PostgresRepository, Repository

logger = logging.getLogger("investagent.db")

_pool: ConnectionPool | None = None


class DatabaseNotConfiguredError(RuntimeError):
    """Raised when a DB-backed feature is used while DATABASE_URL is unset."""


def describe_database_target(database_url: str) -> str:
    """Return a non-secret host:port/dbname summary for safe startup logging."""
    if not database_url:
        return "unset"
    parsed = urlparse(database_url)
    host = parsed.hostname or "unknown"
    port = f":{parsed.port}" if parsed.port else ""
    db = parsed.path or ""
    return f"{parsed.scheme}://{host}{port}{db}"


def create_pool(
    database_url: str,
    min_size: int = 1,
    max_size: int = 10,
) -> ConnectionPool:
    """Create and open a psycopg_pool ConnectionPool safe for Supabase poolers."""
    if not database_url:
        raise DatabaseNotConfiguredError(
            "DATABASE_URL is not configured. Set DATABASE_URL in .env to enable Postgres features."
        )
    return ConnectionPool(
        conninfo=database_url,
        min_size=min_size,
        max_size=max_size,
        open=True,
        # Required for Supabase Supavisor transaction-mode pooling (:6543).
        kwargs={"prepare_threshold": None},
    )


def get_pool() -> ConnectionPool:
    """Return the process-wide ConnectionPool, initializing it on first use."""
    global _pool
    if _pool is None:
        _pool = create_pool(
            settings.database_url,
            min_size=settings.db_pool_min_size,
            max_size=settings.db_pool_max_size,
        )
        logger.info("Postgres pool initialized target=%s", describe_database_target(settings.database_url))
    return _pool


def close_pool() -> None:
    """Close the process-wide ConnectionPool cleanly on shutdown."""
    global _pool
    if _pool is not None:
        _pool.close()
        _pool = None
        logger.info("Postgres pool closed")


def get_repository() -> Repository:
    """FastAPI dependency returning the PostgresRepository backed by the pool."""
    return PostgresRepository(get_pool())
