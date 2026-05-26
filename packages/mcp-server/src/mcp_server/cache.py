"""Thread-safe in-memory chart cache with TTL eviction."""
from __future__ import annotations

import threading
import time
from typing import Any


class ChartNotFoundError(Exception):
    """Raised when chart_id is not found in cache or its TTL has expired."""


class ChartCache:
    """Thread-safe in-memory cache keyed by chart_id (UUID string).

    Each entry stores:
        {
            "parashari": NatalChart,
            "kp": KPChart | None,
            "input": ChartInput,
            "computed_at": float,   # time.time() at insertion
        }
    """

    def __init__(self, ttl_seconds: int = 3600, max_entries: int = 500) -> None:
        self._ttl = ttl_seconds
        self._max = max_entries
        self._store: dict[str, dict[str, Any]] = {}
        self._timestamps: dict[str, float] = {}
        self._lock = threading.Lock()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def set(self, chart_id: str, data: dict[str, Any]) -> None:
        """Insert or overwrite a cache entry.

        Evicts all expired entries first; if still at max_entries after
        eviction, evicts the oldest entry before inserting the new one.
        """
        now = time.time()
        with self._lock:
            self._evict_expired(now)

            # If still full after expiry eviction, remove the oldest entry.
            if len(self._store) >= self._max and chart_id not in self._store:
                oldest_id = min(self._timestamps, key=lambda k: self._timestamps[k])
                self._remove(oldest_id)

            self._store[chart_id] = data
            self._timestamps[chart_id] = now

    def get(self, chart_id: str) -> dict[str, Any]:
        """Return the cached entry for chart_id.

        Raises:
            ChartNotFoundError: if chart_id is absent or its TTL has expired.
        """
        now = time.time()
        with self._lock:
            if chart_id not in self._store:
                raise ChartNotFoundError(
                    f"Chart '{chart_id}' not found in cache. Call compute_chart first."
                )
            if now - self._timestamps[chart_id] > self._ttl:
                self._remove(chart_id)
                raise ChartNotFoundError(
                    f"Chart '{chart_id}' has expired (TTL={self._ttl}s). "
                    "Call compute_chart again to refresh."
                )
            return self._store[chart_id]

    def delete(self, chart_id: str) -> None:
        """Remove an entry from the cache (no-op if absent)."""
        with self._lock:
            self._remove(chart_id)

    # ------------------------------------------------------------------
    # Internal helpers (must be called with self._lock held)
    # ------------------------------------------------------------------

    def _evict_expired(self, now: float) -> None:
        expired = [
            cid for cid, ts in self._timestamps.items()
            if now - ts > self._ttl
        ]
        for cid in expired:
            self._remove(cid)

    def _remove(self, chart_id: str) -> None:
        self._store.pop(chart_id, None)
        self._timestamps.pop(chart_id, None)
