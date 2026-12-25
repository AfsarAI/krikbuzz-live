"""Lightweight in-process sliding-window rate limiter (zero extra infrastructure)."""

from __future__ import annotations

import math
import time
from collections import OrderedDict, deque

from fastapi import status

from app.core.exceptions import AppError


class SlidingWindowRateLimiter:
    """Per-key sliding-window counter suitable for single-instance API protection.

    Notes:
    - Uses monotonic clock so wall-clock adjustments cannot break rate windows.
    - Tracks each key's window length so mixed limits (e.g., 60s auth and 10s chat)
      share one instance safely without premature eviction.
    - Strictly bounds key count to `max_keys` by evicting expired entries first,
      then dropping the least-recently-seen entry under saturation.
    - When scaling horizontally beyond 1 worker/instance, replace or back with Redis.
    """

    def __init__(self, *, max_keys: int = 10_000) -> None:
        self._hits: OrderedDict[str, tuple[deque[float], int]] = OrderedDict()
        self._max_keys = max_keys

    def _evict_expired_keys(self, now: float) -> None:
        expired = [k for k, (q, win) in self._hits.items() if not q or q[-1] <= now - win]
        for key in expired:
            del self._hits[key]

    def check(self, key: str, *, limit: int, window_seconds: int) -> None:
        """Record one attempt for `key` or raise HTTP 429 with `Retry-After`."""
        now = time.monotonic()
        if len(self._hits) >= self._max_keys and key not in self._hits:
            self._evict_expired_keys(now)
            while len(self._hits) >= self._max_keys:
                self._hits.popitem(last=False)

        entry = self._hits.get(key)
        if entry is None:
            bucket: deque[float] = deque()
            self._hits[key] = (bucket, window_seconds)
        else:
            bucket, _ = entry
            self._hits[key] = (bucket, window_seconds)
            self._hits.move_to_end(key)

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
