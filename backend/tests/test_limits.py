"""Tests for the public-API request limits."""
from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.limits import RequestLimitsMiddleware, SlidingWindowLimiter


def build_client(general: int = 3, expensive: int = 2, api_key: str = "") -> TestClient:
    app = FastAPI()
    app.add_middleware(
        RequestLimitsMiddleware,
        general_limit=general,
        expensive_limit=expensive,
        api_key=api_key,
    )

    @app.get("/health")
    def health():
        return {"ok": True}

    @app.get("/api/documents")
    def documents():
        return {"ok": True}

    @app.post("/api/query")
    def query():
        return {"ok": True}

    return TestClient(app)


def test_sliding_window_allows_then_blocks():
    limiter = SlidingWindowLimiter(limit=2, window_seconds=60)
    assert limiter.check("ip", now=0)[0] is True
    assert limiter.check("ip", now=1)[0] is True
    allowed, remaining, retry_after = limiter.check("ip", now=2)
    assert allowed is False
    assert remaining == 0
    assert retry_after == 58
    # The window slides: once the first hit ages out, the client is allowed again.
    assert limiter.check("ip", now=61)[0] is True


def test_limiter_is_per_client():
    limiter = SlidingWindowLimiter(limit=1, window_seconds=60)
    assert limiter.check("a", now=0)[0] is True
    assert limiter.check("b", now=0)[0] is True
    assert limiter.check("a", now=0)[0] is False


def test_zero_limit_disables_the_window():
    limiter = SlidingWindowLimiter(limit=0)
    assert all(limiter.check("ip", now=index)[0] for index in range(50))


def test_general_window_returns_429_with_retry_after():
    client = build_client(general=2, expensive=2)
    assert client.get("/api/documents").status_code == 200
    assert client.get("/api/documents").status_code == 200
    blocked = client.get("/api/documents")
    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "rate_limited"
    assert int(blocked.headers["Retry-After"]) >= 1


def test_model_calls_have_their_own_tighter_window():
    client = build_client(general=20, expensive=1)
    assert client.post("/api/query").status_code == 200
    assert client.post("/api/query").status_code == 429
    # Reads are unaffected by the expensive window.
    assert client.get("/api/documents").status_code == 200


def test_health_is_never_limited():
    client = build_client(general=1, expensive=1)
    for _ in range(5):
        assert client.get("/health").status_code == 200


def test_api_key_gates_the_model_endpoints_only():
    client = build_client(general=50, expensive=50, api_key="s3cret")
    missing = client.post("/api/query")
    assert missing.status_code == 401
    assert missing.json()["error"]["code"] == "api_key_required"

    assert client.post("/api/query", headers={"X-API-Key": "wrong"}).status_code == 401
    assert client.post("/api/query", headers={"X-API-Key": "s3cret"}).status_code == 200
    assert client.post("/api/query", headers={"Authorization": "Bearer s3cret"}).status_code == 200
    # Reads stay open so the public dashboard keeps working.
    assert client.get("/api/documents").status_code == 200
