"""Simple in-memory TTL cache used by service layer."""

from __future__ import annotations

import time
from threading import Lock
from typing import Any, Dict, Optional, Tuple


class TTLCache:
    """Thread-safe TTL cache with lightweight eviction."""

    def __init__(self, ttl_seconds: int = 600, max_items: int = 512):
        self.ttl_seconds = max(1, ttl_seconds)
        self.max_items = max(1, max_items)
        self._store: Dict[str, Tuple[float, Any]] = {}
        self._lock = Lock()

    def get(self, key: str) -> Optional[Any]:
        """Get cached value or None when missing/expired."""
        now = time.monotonic()
        with self._lock:
            item = self._store.get(key)
            if item is None:
                return None

            expires_at, value = item
            if expires_at <= now:
                self._store.pop(key, None)
                return None
            return value

    def set(self, key: str, value: Any) -> None:
        """Set cache value and evict one stale/old item when full."""
        with self._lock:
            if len(self._store) >= self.max_items:
                self._evict_one()
            self._store[key] = (time.monotonic() + self.ttl_seconds, value)

    def _evict_one(self) -> None:
        """Evict item with earliest expiration."""
        if not self._store:
            return
        oldest_key = min(self._store, key=lambda k: self._store[k][0])
        self._store.pop(oldest_key, None)
