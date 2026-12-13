import uuid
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

def test_delete_removes_chunks_from_the_database(client, store):
    """Deletion must remove the document and every chunk row behind it."""
    listing = client.get("/api/documents", params={"dataset": "sample", "limit": 1}).json()
    doc_id = listing["items"][0]["id"]
    detail = client.get(f"/api/documents/{doc_id}").json()
    declared_chunks = detail["chunk_count"]

    before = store.counts()
    assert client.delete(f"/api/documents/{doc_id}").status_code in (200, 204)
    after = store.counts()

    assert store.get_document(doc_id) is None
    assert after["documents"] == before["documents"] - 1
    assert after["chunks"] == before["chunks"] - declared_chunks
    with store.conn() as conn:
        rows = conn.execute("SELECT COUNT(*) AS n FROM chunks WHERE doc_id = ?", (doc_id,)).fetchone()
    assert rows["n"] == 0

    # Restore the shared corpus so later tests see the same workspace.
    client.post("/api/ingest", json={"mode": "sample"})
    assert store.counts()["documents"] == before["documents"]


def test_index_consistency_reports_a_missing_chunk_row(client, store):
    """The integrity check must notice a chunk row that disappeared."""
    healthy = client.get("/api/index/consistency").json()
    assert healthy["consistent"] is True
    assert healthy["difference"] == 0

    listing = client.get("/api/documents", params={"limit": 1}).json()
    doc_id = listing["items"][0]["id"]
    with store.conn() as conn:
        conn.execute("DELETE FROM chunks WHERE doc_id = ? AND idx = 0", (doc_id,))

    broken = client.get("/api/index/consistency").json()
    assert broken["consistent"] is False
    assert broken["difference"] < 0

    # Put the corpus back for the tests that follow.
    client.post("/api/ingest", json={"mode": "sample"})


def test_documents_carry_a_lifecycle_status_and_version(client):
    listing = client.get("/api/documents", params={"limit": 1}).json()
    doc = client.get(f"/api/documents/{listing['items'][0]['id']}").json()
    assert doc["status"] == "indexed"
    assert int(doc["version"]) >= 1


def test_reindex_bumps_the_version_and_rebuilds_chunks(client, store):
    listing = client.get("/api/documents", params={"limit": 1}).json()
    doc_id = listing["items"][0]["id"]
    before = client.get(f"/api/documents/{doc_id}").json()

    response = client.post(f"/api/documents/{doc_id}/reindex")
    assert response.status_code == 200
    body = response.json()
    assert body["version"] == before["version"] + 1
    assert body["previous_version"] == before["version"]
    assert body["chunks"] == before["chunk_count"]

    after = client.get(f"/api/documents/{doc_id}").json()
    assert after["status"] == "indexed"
    assert after["chunk_count"] == before["chunk_count"]
    assert client.get("/api/index/consistency").json()["consistent"] is True


def test_reindex_unknown_document_is_a_404(client):
    assert client.post("/api/documents/nope-not-here/reindex").status_code == 404


def test_lifecycle_status_can_move(client, store):
    listing = client.get("/api/documents", params={"limit": 1}).json()
    doc_id = listing["items"][0]["id"]
    assert store.set_document_status(doc_id, "archived") is True
    assert client.get(f"/api/documents/{doc_id}").json()["status"] == "archived"
    store.set_document_status(doc_id, "indexed")


def test_upload_over_the_configured_limit_is_rejected(client, monkeypatch):
    """The upload cap comes from configuration and is enforced before parsing."""
    from dataclasses import replace

    import app.main as main

    monkeypatch.setattr(main, "settings", replace(main.settings, max_upload_mb=1))
    payload = b"x" * (1_200_000)
    response = client.post("/api/documents/upload", files={"file": ("big.txt", payload, "text/plain")})
    assert response.status_code == 413
    assert "MB limit" in response.json()["detail"]


def test_archived_documents_leave_the_default_listing(client, store):
    listing = client.get("/api/documents", params={"limit": 1}).json()
    doc_id = listing["items"][0]["id"]
    before = listing["total"]

    store.set_document_status(doc_id, "archived")
    default = client.get("/api/documents", params={"limit": 50}).json()
    assert default["total"] == before - 1
    assert doc_id not in [item["id"] for item in default["items"]]

    with_archived = client.get("/api/documents", params={"limit": 50, "include_archived": "true"}).json()
    assert doc_id in [item["id"] for item in with_archived["items"]]

    store.set_document_status(doc_id, "indexed")
    assert client.get("/api/documents", params={"limit": 50}).json()["total"] == before


def test_large_upload_is_queued_then_indexed_at_version_one(client, monkeypatch):
    """Background ingestion: the row appears queued, then completes without bumping the version."""
    from dataclasses import replace

    import app.main as main

    monkeypatch.setattr(main, "settings", replace(main.settings, background_ingest_kb=1))
    text = "A long support ticket body about export limits. " * 60
    response = client.post(
        "/api/documents/upload",
        files={"file": ("big-doc.txt", text.encode("utf-8"), "text/plain")},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "queued"
    assert body["version"] == 1
    assert body["chunks"] == 0

    # Ingestion runs on the queue's single worker, off the request path.
    assert main.ingest_queue.wait_idle(30), "background ingestion did not finish"
    document = client.get(f"/api/documents/{body['id']}").json()
    assert document["status"] == "indexed"
    assert int(document["version"]) == 1, "the first successful index completes version 1"
    assert document["chunk_count"] >= 1


def test_archive_and_restore_through_the_api(client):
    listing = client.get("/api/documents", params={"limit": 1}).json()
    doc_id = listing["items"][0]["id"]

    archived = client.post(f"/api/documents/{doc_id}/archive")
    assert archived.status_code == 200
    assert archived.json()["status"] == "archived"
    assert doc_id not in [item["id"] for item in client.get("/api/documents", params={"limit": 50}).json()["items"]]

    restored = client.post(f"/api/documents/{doc_id}/archive", params={"archived": "false"})
    assert restored.status_code == 200
    assert restored.json()["status"] == "indexed"
    assert doc_id in [item["id"] for item in client.get("/api/documents", params={"limit": 50}).json()["items"]]

    assert client.post("/api/documents/not-a-doc/archive").status_code == 404


def test_background_ingest_closes_its_job(client, monkeypatch):
    """A background ingest must finish its job row: a job left 'running' for ever shows
    up in the activity list as an upload that never completed."""
    from dataclasses import replace

    import app.main as main

    monkeypatch.setattr(main, "settings", replace(main.settings, background_ingest_kb=1))
    # Unique body: the suite shares one database, and duplicate content is a 409.
    text = f"A long support ticket body about export limits {uuid.uuid4().hex}. " * 60
    response = client.post(
        "/api/documents/upload",
        files={"file": ("big-doc.txt", text.encode("utf-8"), "text/plain")},
    )
    assert response.status_code == 200
    assert main.ingest_queue.wait_idle(30), "background ingestion did not finish"

    jobs = client.get("/api/ingest/jobs", params={"limit": 50}).json()
    items = jobs["items"] if isinstance(jobs, dict) else jobs
    mine = [job for job in items if "big-doc.txt" in str(job.get("detail") or "")]
    assert mine, "no ingest job recorded the uploaded file"
    for job in mine:
        assert job["status"] == "completed", f"job left as {job['status']}"
        assert int(job["chunks"]) >= 1
        assert job.get("finished_at"), "the job has no finished_at"
