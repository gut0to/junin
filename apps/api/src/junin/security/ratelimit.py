"""Sliding-window rate limiter.

Uses Redis when reachable so limits are shared across API processes; falls
back to an in-process window (a single API instance per install) if Redis is
unavailable, so a broker outage never disables rate limiting.
"""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque
from typing import Any

from junin.config import get_settings

_lock = threading.Lock()
_windows: dict[str, deque[float]] = defaultdict(deque)
_redis_client = None
_redis_failed_at = 0.0


def _redis() -> Any:
    global _redis_client, _redis_failed_at
    if _redis_client is None and time.monotonic() - _redis_failed_at > 30:
        try:
            import redis

            client = redis.Redis.from_url(get_settings().redis_url, socket_timeout=0.3, socket_connect_timeout=0.3)
            client.ping()
            _redis_client = client
        except Exception:  # noqa: BLE001
            _redis_failed_at = time.monotonic()
            return None
    return _redis_client


def _memory_hit(key: str, limit: int, window_s: int) -> bool:
    now = time.monotonic()
    with _lock:
        q = _windows[key]
        while q and q[0] <= now - window_s:
            q.popleft()
        if len(q) >= limit:
            return False
        q.append(now)
        return True


def hit(bucket: str, ident: str, limit: int, window_s: int) -> bool:
    """Register one hit; return False when the limit is exceeded."""
    key = f"rl:{bucket}:{ident}"
    if get_settings().app_env == "test":
        return _memory_hit(key, limit, window_s)
    client = _redis()
    if client is not None:
        global _redis_client
        try:
            slot = int(time.time() // window_s)
            rkey = f"{key}:{slot}"
            pipe = client.pipeline()
            pipe.incr(rkey)
            pipe.expire(rkey, window_s + 1)
            count, _ = pipe.execute()
            return int(count) <= limit
        except Exception:  # noqa: BLE001
            _redis_client = None
    return _memory_hit(key, limit, window_s)


def reset() -> None:
    with _lock:
        _windows.clear()
