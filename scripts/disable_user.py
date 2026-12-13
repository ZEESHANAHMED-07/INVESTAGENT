"""Revoke (disable) an InvestAgent user's API key by username."""

from __future__ import annotations

import argparse

from app.config import settings
from app.db.connection import close_pool, get_repository
from app.logging_config import setup_logging


def main() -> None:
    setup_logging()
    parser = argparse.ArgumentParser(description="Disable an InvestAgent user's API key.")
    parser.add_argument("--name", required=True, help="Username to disable (e.g. alice)")
    args = parser.parse_args()

    name = args.name.strip()
    if not name:
        raise SystemExit("User name must not be empty.")
    if not settings.database_url:
        raise SystemExit("DATABASE_URL is empty. Set DATABASE_URL in .env first.")

    repo = get_repository()
    try:
        updated = repo.disable_user(name)
    finally:
        close_pool()

    if updated:
        print(f"Disabled user name={name}. Existing API key will now receive 401.")
    else:
        raise SystemExit(f"User '{name}' not found.")


if __name__ == "__main__":
    main()
