import io


def test_upload_txt_and_query_roundtrip(client, fake_llm):
    payload = b"Billing escalation notes. Customers report the invoice total differs from usage by 7 percent."
    response = client.post(
        "/api/documents/upload",
        files={"file": ("escalation.txt", io.BytesIO(payload), "text/plain")},
        params={"session_id": "sess-upload"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["chunks"] >= 1
    assert body["duplicate_of"] is None
    doc_id = body["id"]

    listing = client.get("/api/documents", params={"dataset": "upload"}).json()
    assert any(item["id"] == doc_id for item in listing["items"])

    answer = client.post("/api/query", json={"question": "invoice total differs from usage", "session_id": "sess-upload"})
    assert answer.status_code == 200
    assert answer.json()["citations"]


def test_upload_rejects_unsupported_type(client):
    response = client.post(
        "/api/documents/upload",
        files={"file": ("malware.exe", io.BytesIO(b"MZ binary"), "application/octet-stream")},
    )
    assert response.status_code == 415
    assert "Unsupported file type" in response.json()["detail"]


def test_upload_rejects_empty_and_short_text(client):
    response = client.post(
        "/api/documents/upload",
        files={"file": ("blank.txt", io.BytesIO(b"   \n  "), "text/plain")},
    )
    assert response.status_code == 422


def test_upload_rejects_duplicate_content(client):
    payload = b"Duplicate detection sample. The same export truncated twice at ten thousand rows."
    first = client.post("/api/documents/upload", files={"file": ("dup.txt", io.BytesIO(payload), "text/plain")})
    assert first.status_code == 200
    second = client.post("/api/documents/upload", files={"file": ("dup2.txt", io.BytesIO(payload), "text/plain")})
    assert second.status_code == 409
    assert "already in the knowledge base" in second.json()["detail"]


def test_batch_ingest_validates_and_reports(client):
    response = client.post("/api/ingest", json={"mode": "documents", "documents": []})
    assert response.status_code == 422

    response = client.post("/api/ingest", json={
        "mode": "documents",
        "documents": [{"title": "Release note", "body": "Exports now warn before truncating.", "source_type": "release_note"}],
    })
    assert response.status_code == 200
    body = response.json()
    assert body["documents"] == 1
    assert body["errors"] == []


def test_sample_reseed_is_idempotent(client):
    first = client.post("/api/ingest", json={"mode": "sample"}).json()
    second = client.post("/api/ingest", json={"mode": "sample"}).json()
    assert first["documents"] == second["documents"]
    jobs = client.get("/api/ingest/jobs").json()["items"]
    assert jobs and jobs[0]["status"] == "completed"
