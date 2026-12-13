#!/usr/bin/env python3
"""Post-deploy smoke test for a running ProdIntel API.

Usage:
    python scripts/smoke_test.py https://prodintel-analyst.onrender.com

Checks liveness, the storage backend, the model, then asks one real question and
verifies the answer carries citations. Exits non-zero on the first failure, so it can
run in CI or after a deploy.
"""
from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request


def get(base: str, path: str, timeout: int = 90) -> dict:
    with urllib.request.urlopen(f"{base}{path}", timeout=timeout) as response:
        return json.loads(response.read().decode())


def post(base: str, path: str, payload: dict, timeout: int = 120) -> dict:
    request = urllib.request.Request(
        f"{base}{path}",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode())


def main() -> int:
    if len(sys.argv) < 2:
        print("usage: smoke_test.py <base-url>")
        return 2
    base = sys.argv[1].rstrip("/")

    health = get(base, "/health")
    assert health["status"] == "ok", health
    print(f"health ok · {health['documents']} documents · v{health['version']}")

    detail = get(base, "/api/health")
    storage = detail["storage"]
    print(f"storage {storage['mode']} ({storage.get('backend', 'sqlite')}) · model {detail['llm'].get('resolved_model')}")
    assert detail["llm"]["status"] == "ok", detail["llm"]

    answer = post(base, "/api/query", {"question": "What are the top recurring complaints?", "session_id": "smoke"})
    assert answer["status"] == "ok", answer
    assert answer["citations"], "an answer must cite at least one document"
    print(f"answer ok · {answer['model']} · {answer['latency_ms']} ms · cites "
          f"{', '.join(c['id'] for c in answer['citations'])}")
    print("SMOKE PASSED")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (AssertionError, urllib.error.URLError) as exc:
        print(f"SMOKE FAILED: {exc}")
        raise SystemExit(1)
