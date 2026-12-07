"""API key hashing, verification, and FastAPI authentication dependency."""

from __future__ import annotations

import hashlib
import hmac
import logging
import secrets

from fastapi import Depends, Header, HTTPException, Request

from app.db.connection import get_repository
from app.db.repository import Repository, UserRecord

logger = logging.getLogger("investagent.auth")


def generate_api_key() -> str:
    """Generate a high-entropy random API key for a newly provisioned user."""
    return f"ia_{secrets.token_urlsafe(32)}"


def hash_api_key(raw_key: str) -> str:
    """Return the lowercase SHA-256 hex digest of a raw API key."""
    return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()


def verify_api_key_hash(raw_key: str, stored_hash: str) -> bool:
    """Compare a raw API key's SHA-256 digest against ``stored_hash`` in constant time."""
    candidate = hash_api_key(raw_key)
    return hmac.compare_digest(candidate.encode("ascii"), stored_hash.encode("ascii"))


def current_user(
    request: Request,
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
    repo: Repository = Depends(get_repository),
) -> UserRecord:
    """Authenticate the caller via X-API-Key and return their UserRecord."""
    if not x_api_key or not x_api_key.strip():
        logger.warning("auth denied reason=missing_key path=%s", request.url.path)
        raise HTTPException(status_code=401, detail="Missing X-API-Key header.")

    key_hash = hash_api_key(x_api_key)
    user = repo.get_user_by_key_hash(key_hash)
    if user is None or not verify_api_key_hash(x_api_key, user.api_key_hash):
        logger.warning("auth denied reason=invalid_key path=%s", request.url.path)
        raise HTTPException(status_code=401, detail="Invalid API key.")

    if user.disabled:
        logger.warning(
            "auth denied reason=disabled user_id=%s path=%s",
            user.id,
            request.url.path,
        )
        raise HTTPException(status_code=401, detail="API key is disabled.")

    return user
