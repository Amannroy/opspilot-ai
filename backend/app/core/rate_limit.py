"""Simple in-memory sliding-window rate limiter.

Good enough for the MVP's single backend instance. Limitations (documented): counters
reset on restart and are not shared between multiple instances; a multi-instance
deployment would store them in Redis instead.
"""

import time
from collections import defaultdict, deque
from collections.abc import Callable
from threading import Lock

from app.core.proxy_trust import client_ip as trusted_client_ip
from fastapi import HTTPException, Request, status


class RateLimiter:
    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()  # FastAPI runs sync endpoints in several threads

    def hit(self, key: str, limit: int, window_seconds: int) -> bool:
        """Record one attempt; return False if the key is over its limit."""
        now = time.monotonic()
        with self._lock:
            hits = self._hits[key]
            while hits and hits[0] <= now - window_seconds:
                hits.popleft()  # forget attempts that are outside the time window
            if len(hits) >= limit:
                return False
            hits.append(now)
            return True

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


limiter = RateLimiter()


def client_ip(request: Request) -> str:
    # Local: the TCP peer. Deployed: only the IP vouched for by the authenticated Next.js proxy.
    return trusted_client_ip(request)


def rate_limit(name: str, limit: int, window_seconds: int) -> Callable[[Request], None]:
    """Create a FastAPI dependency allowing `limit` requests per IP per window."""

    def dependency(request: Request) -> None:
        if not limiter.hit(f"{name}:{client_ip(request)}", limit, window_seconds):
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many attempts. Please wait a minute and try again.",
                headers={"Retry-After": str(window_seconds)},
            )

    return dependency
