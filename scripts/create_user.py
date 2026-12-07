"""Provision a new InvestAgent user and print its API key exactly once."""

from __future__ import annotations

import argparse

from app.auth import generate_api_key, hash_api_key
from app.config import settings
from app.db.connection import close_pool, get_repository
from app.logging_config import setup_logging


def main() -> None:
    setup_logging()
    parser = argparse.ArgumentParser(
        description="Create an InvestAgent user and print their one-time API key."
    )
    parser.add_argument("--name", required=True, help="Unique username (e.g. alice)")
    args = parser.parse_args()

    name = args.name.strip()
    if not name:
        raise SystemExit("User name must not be empty.")
    if not settings.database_url:
        raise SystemExit("DATABASE_URL is empty. Set DATABASE_URL in .env before creating users.")

    raw_key = generate_api_key()
    key_hash = hash_api_key(raw_key)

    repo = get_repository()
    try:
        user = repo.create_user(name=name, api_key_hash=key_hash)
    finally:
        close_pool()

    print(f"Created user id={user.id} name={user.name}")
    print(f"API Key (save now — it will never be shown again): {raw_key}")


if __name__ == "__main__":
    main()
