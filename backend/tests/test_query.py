def test_query_returns_answer_with_citations(client, fake_llm):
    response = client.post("/api/query", json={"question": "Why do searches time out on large workspaces?"})
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["answer"]
    assert body["citations"]
    assert all({"id", "title", "source_type", "snippet"} <= set(c) for c in body["citations"])
    assert fake_llm["count"] == 1


def test_query_records_history(client, fake_llm):
    client.post("/api/query", json={"question": "What shipped in release 2.5?", "session_id": "sess-history"})
    history = client.get("/api/history", params={"session_id": "sess-history"}).json()
    assert history["total"] >= 1
    entry = history["items"][0]
    assert entry["status"] == "ok"
    assert entry["citation_count"] >= 1


def test_query_without_evidence_is_reported_not_invented(client, fake_llm):
    response = client.post("/api/query", json={"question": "zqxwv plorbnak flimshaw"})
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "no_evidence"
    assert body["answer"] is None
    assert body["citations"] == []
    assert fake_llm.get("count", 0) == 0


def test_query_reports_llm_failure_with_evidence(client, failing_llm):
    response = client.post("/api/query", json={"question": "Which accounts are at risk of churning?"})
    assert response.status_code == 502
    body = response.json()
    assert body["status"] == "llm_error"
    assert body["error"]["code"] == "model_unavailable"
    assert body["citations"]


def test_query_validation(client):
    assert client.post("/api/query", json={"question": "ab"}).status_code == 422
    assert client.post("/api/query", json={}).status_code == 422


def test_history_delete(client, fake_llm):
    client.post("/api/query", json={"question": "What is the plan for EU digest delays?"})
    entry = client.get("/api/history").json()["items"][0]
    deleted = client.delete(f"/api/history/{entry['id']}")
    assert deleted.status_code == 200
    assert client.delete("/api/history/999999").status_code == 404
