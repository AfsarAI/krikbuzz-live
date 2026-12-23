"""Lightweight in-process sliding-window rate limiter (zero extra infrastructure)."""

from __future__ import annotations

import math
import time
from collections import defaultdict, deque

from fastapi import status

from app.core.exceptions import AppError


class SlidingWindowRateLimiter:
    """Per-key sliding-window counter suitable for single-instance API protection.

    Notes:
    - Uses monotonic clock so wall-clock adjustments cannot break rate windows.
    - Prunes empty buckets periodically so memory stays bounded.
    - When scaling horizontally beyond 1 worker/instance, replace or back with Redis.
    """

    def __init__(self, *, max_keys: int = 10_000) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._max_keys = max_keys

    def _evict_expired_keys(self, now: float, window_seconds: int) -> None:
        cutoff = now - window_seconds
        expired = [k for k, q in self._hits.items() if not q or q[-1] <= cutoff]
        for key in expired:
            del self._hits[key]

    def check(self, key: str, *, limit: int, window_seconds: int) -> None:
        """Record one attempt for `key` or raise HTTP 429 with `Retry-After`."""
        now = time.monotonic()
        if len(self._hits) >= self._max_keys and key not in self._hits:
            self._evict_expired_keys(now, window_seconds)

        bucket = self._hits[key]
        cutoff = now - window_seconds
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()

        if len(bucket) >= limit:
            retry_after = max(1, math.ceil(window_seconds - (now - bucket[0])))
            raise AppError(
                code="RATE_LIMITED",
                message="Too many requests. Please wait before trying again.",
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                details={"retry_after_seconds": retry_after},
                headers={"Retry-After": str(retry_after)},
            )

        bucket.append(now)

    def reset(self) -> None:
        """Clear all recorded hits (useful in isolated tests)."""
        self._hits.clear()
