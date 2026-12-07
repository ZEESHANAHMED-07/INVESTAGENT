"""Apply SQL migrations in app/db/migrations against DATABASE_URL."""

from __future__ import annotations

import psycopg

from app.config import settings
from app.db.migrate import apply_migrations
from app.logging_config import setup_logging


def main() -> None:
    setup_logging()
    if not settings.database_url:
        raise SystemExit("DATABASE_URL is empty. Set DATABASE_URL in .env before migrating.")

    # prepare_threshold=None is safe for Supabase transaction-mode pooler (:6543).
    with psycopg.connect(settings.database_url, prepare_threshold=None) as conn:
        applied = apply_migrations(conn)

    if applied:
        print(f"Applied migrations: {', '.join(applied)}")
    else:
        print("Database is already up to date (0 new migrations).")


if __name__ == "__main__":
    main()
