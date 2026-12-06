"""Small process-local rate limiting for expensive unauthenticated API work."""

from __future__ import annotations

from collections import deque
from threading import Lock
from time import monotonic


class RequestRateLimiter:
    """Thread-safe sliding-window limiter keyed by client and operation class."""

    def __init__(self, *, window_seconds: float = 60.0) -> None:
        if window_seconds <= 0:
            raise ValueError("window_seconds must be positive")
        self.window_seconds = window_seconds
        self._requests: dict[tuple[str, str], deque[float]] = {}
        self._lock = Lock()

    def allow(self, *, client_key: str, operation: str, limit: int) -> bool:
        """Record an allowed request or reject once its window is full."""
        if limit <= 0:
            raise ValueError("limit must be positive")
        now = monotonic()
        key = (client_key, operation)
        with self._lock:
            entries = self._requests.setdefault(key, deque())
            threshold = now - self.window_seconds
            while entries and entries[0] <= threshold:
                entries.popleft()
            if len(entries) >= limit:
                return False
            entries.append(now)
            return True
