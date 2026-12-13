"""Simple thread-safe per-user sliding-window rate limiter."""

from __future__ import annotations

import logging
import math
import threading
import time
from collections import defaultdict, deque
from typing import Callable

from fastapi import Depends, HTTPException

from app.auth import current_user
from app.config import settings
from app.db.repository import UserRecord

logger = logging.getLogger("investagent.rate_limit")


class SlidingWindowRateLimiter:
    """In-memory per-(scope, user_id) sliding-window rate limiter."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self._events: dict[tuple[str, str], deque[float]] = defaultdict(deque)

    def check(self, scope: str, user_id: str, limit: int, window_seconds: int) -> None:
        """Record a hit or raise HTTP 429 with Retry-After if quota is exceeded."""
        if limit <= 0 or window_seconds <= 0:
            return

        now = self._clock()
        cutoff = now - window_seconds
        key = (scope, user_id)

        with self._lock:
            dq = self._events[key]
            while dq and dq[0] <= cutoff:
                dq.popleft()

            if len(dq) >= limit:
                retry_after = max(1, math.ceil(dq[0] + window_seconds - now))
                logger.warning(
                    "rate limit exceeded scope=%s user_id=%s limit=%d window=%ds retry_after=%ds",
                    scope,
                    user_id,
                    limit,
                    window_seconds,
                    retry_after,
                )
                raise HTTPException(
                    status_code=429,
                    detail=f"Rate limit exceeded for {scope}. Retry after {retry_after}s.",
                    headers={"Retry-After": str(retry_after)},
                )

            dq.append(now)


_default_limiter = SlidingWindowRateLimiter()


def get_rate_limiter() -> SlidingWindowRateLimiter:
    """FastAPI dependency returning the process-wide rate limiter."""
    return _default_limiter


def rate_limit(
    scope: str,
    limit_getter: Callable[[], int],
    window_getter: Callable[[], int] = lambda: settings.rate_limit_window_seconds,
):
    """Build a FastAPI dependency enforcing a per-user rate limit for ``scope``."""

    def _dependency(
        user: UserRecord = Depends(current_user),
        limiter: SlidingWindowRateLimiter = Depends(get_rate_limiter),
    ) -> None:
        limiter.check(
            scope=scope,
            user_id=user.id,
            limit=limit_getter(),
            window_seconds=window_getter(),
        )

    return _dependency
