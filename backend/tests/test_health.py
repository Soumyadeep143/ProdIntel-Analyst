def test_health_ok(client):
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["database"] == "ok"
    assert body["fts_index"] == "ok"


def test_detailed_health_reports_storage_mode(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    body = response.json()
    assert body["storage"]["mode"] in {"durable", "ephemeral"}
    assert body["storage"]["note"]
    assert "counts" in body
    assert body["llm"]["configured"] is True


def test_system_info_hides_secrets(client):
    body = client.get("/api/system/info").json()
    assert "GROQ_API_KEY" not in str(body)
    assert body["retrieval"]["method"].startswith("BM25")


def test_startup_seeds_sample_corpus_without_clearing(client):
    first = client.get("/api/stats").json()
    assert first["sample_documents"] >= 20
    assert first["chunks"] >= first["sample_documents"]
