"""Request limits for the public API.

The dashboard is public and unauthenticated by design, and every answer costs a
model call on someone else's quota. This module adds two guards that cost nothing
to run and cannot break a healthy client:

* a per-IP sliding window, with a much tighter window on the endpoints that call
  the model or write to the index;
* an optional shared key in front of those same endpoints, for the case where the
  API is used by a script rather than by the browser.

Both are configured from the environment and both are off the moment their limit
is zero, so a local run or the test suite behaves exactly as before.
"""
from __future__ import annotations

import threading
import time
from collections import deque
from typing import Iterable

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

# Endpoints that spend model tokens or mutate the index.
EXPENSIVE_PATHS: frozenset[str] = frozenset({
    "/api/query",
    "/api/research",
    "/api/evals/run",
    "/api/ingest",
    "/api/documents/upload",
})

# Health and the docs are what uptime monitors and cold-start probes hit.
EXEMPT_PATHS: frozenset[str] = frozenset({"/health", "/docs", "/redoc", "/openapi.json"})


class SlidingWindowLimiter:
    """Counts requests per key over a rolling window.

    Bounded in memory: at most ``max_keys`` keys are tracked and each key keeps at
    most ``limit`` timestamps, so a flood of unique addresses cannot grow the map
    without bound. Eviction is oldest-first, which is the right thing to drop.
    """

    def __init__(self, limit: int, window_seconds: float = 60.0, max_keys: int = 4096) -> None:
        self.limit = max(0, int(limit))
        self.window = float(window_seconds)
        self.max_keys = max_keys
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def check(self, key: str, now: float | None = None) -> tuple[bool, int, float]:
        """Return (allowed, remaining, retry_after_seconds)."""
        if self.limit <= 0:
            return True, self.limit, 0.0
        moment = time.monotonic() if now is None else now
        with self._lock:
            bucket = self._hits.get(key)
            if bucket is None:
                if len(self._hits) >= self.max_keys:
                    self._hits.pop(next(iter(self._hits)))
                bucket = deque()
                self._hits[key] = bucket
            cutoff = moment - self.window
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= self.limit:
                retry_after = max(0.0, bucket[0] + self.window - moment)
                return False, 0, retry_after
            bucket.append(moment)
            return True, self.limit - len(bucket), 0.0

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


def client_key(request: Request) -> str:
    """Best-effort client identity behind Render's proxy."""
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        first = forwarded.split(",")[0].strip()
        if first:
            return first
    real_ip = request.headers.get("x-real-ip", "").strip()
    if real_ip:
        return real_ip
    return request.client.host if request.client else "unknown"


def _presented_key(request: Request) -> str:
    header = request.headers.get("x-api-key", "").strip()
    if header:
        return header
    authorization = request.headers.get("authorization", "")
    if authorization.lower().startswith("bearer "):
        return authorization[7:].strip()
    return ""


class RequestLimitsMiddleware(BaseHTTPMiddleware):
    """Applies the API key gate and the per-IP windows to every request."""

    def __init__(self, app, *, general_limit: int, expensive_limit: int, api_key: str = "") -> None:
        super().__init__(app)
        self.general = SlidingWindowLimiter(general_limit)
        self.expensive = SlidingWindowLimiter(expensive_limit)
        self.api_key = api_key

    async def dispatch(self, request: Request, call_next):
        path = request.url.path.rstrip("/") or "/"
        if request.method == "OPTIONS" or path in EXEMPT_PATHS:
            return await call_next(request)

        is_expensive = path in EXPENSIVE_PATHS

        if is_expensive and self.api_key and _presented_key(request) != self.api_key:
            return JSONResponse(
                status_code=401,
                content={"error": {
                    "code": "api_key_required",
                    "message": "This endpoint needs an API key. Send it as the X-API-Key header.",
                }},
            )

        allowed, remaining, retry_after = self.general.check(client_key(request))
        limiter = self.general
        if allowed and is_expensive:
            allowed, remaining, retry_after = self.expensive.check(client_key(request))
            limiter = self.expensive

        if not allowed:
            return JSONResponse(
                status_code=429,
                headers={"Retry-After": str(int(retry_after) + 1), "X-RateLimit-Remaining": "0"},
                content={"error": {
                    "code": "rate_limited",
                    "message": (
                        f"Too many requests: the limit is {limiter.limit} per minute. "
                        f"Try again in {int(retry_after) + 1}s."
                    ),
                    "detail": {"retry_after_seconds": round(retry_after, 1), "limit": limiter.limit},
                }},
            )

        response = await call_next(request)
        response.headers["X-RateLimit-Remaining"] = str(remaining)
        return response


def describe_limits(general_limit: int, expensive_limit: int, api_key_required: bool) -> dict:
    """The limits block reported by /api/system/info."""
    return {
        "requests_per_minute_per_ip": general_limit,
        "model_calls_per_minute_per_ip": expensive_limit,
        "api_key_required": api_key_required,
        "api_key_header": "X-API-Key" if api_key_required else None,
        "rate_limited_paths": sorted(EXPENSIVE_PATHS),
    }


def parse_paths(raw: Iterable[str]) -> frozenset[str]:  # pragma: no cover - helper for callers
    return frozenset(item.strip() for item in raw if item.strip())
