import os
import sys
import tempfile
from pathlib import Path

TEST_DATA_DIR = tempfile.mkdtemp(prefix="prodintel-test-")
os.environ["DATA_DIR"] = TEST_DATA_DIR
os.environ["SEED_ON_STARTUP"] = "1"
os.environ.setdefault("GROQ_API_KEY", "test-key-not-used")
os.environ["GROQ_MODEL"] = ""
# The request limiter has its own tests in test_limits.py. Here the windows are
# switched off so a suite that posts many questions is not throttled.
os.environ["RATE_LIMIT_PER_MINUTE"] = "0"
os.environ["EXPENSIVE_RATE_LIMIT_PER_MINUTE"] = "0"

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture()
def store(client):
    return client.app.state.store


@pytest.fixture()
def fake_llm(monkeypatch):
    """Replace the network call with a deterministic stand-in."""

    calls = {}

    def fake_complete(messages, max_tokens=900, temperature=0.0, model=None, timeout=None,
                      retry_with_fallback=True):
        calls["count"] = calls.get("count", 0) + 1
        calls["last"] = messages[-1]["content"]
        return {
            "text": "Search timeouts dominate: [SUP-1042] reports a 504 over 500k rows and "
                    "[GH-318] blames the query planner.",
            "model": "test-model",
            "usage": {"prompt_tokens": 10, "completion_tokens": 20, "total_tokens": 30},
        }

    monkeypatch.setattr("app.llm.llm.complete", fake_complete)
    return calls


@pytest.fixture()
def failing_llm(monkeypatch):
    from app.llm import LLMError

    def boom(*args, **kwargs):
        raise LLMError("model_unavailable", "Groq returned 404 for model 'gone'.", 502,
                       "model_not_found")

    monkeypatch.setattr("app.llm.llm.complete", boom)
