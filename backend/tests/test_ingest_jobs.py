"""An ingest job must not outlive its document or its process."""
import uuid


def _upload(client, text):
    return client.post(
        "/api/documents/upload",
        files={"file": ("job-doc.txt", text.encode("utf-8"), "text/plain")},
    )


def _jobs(client):
    payload = client.get("/api/ingest/jobs", params={"limit": 50}).json()
    return payload["items"] if isinstance(payload, dict) else payload


def test_deleting_a_document_closes_its_ingest_job(client, store):
    text = f"Escalation notes for the job lifecycle {uuid.uuid4().hex}. " * 20
    created = _upload(client, text)
    assert created.status_code == 200, created.text
    doc_id = created.json()["id"]

    # Stand in for a run that is still going when the document goes away.
    job_id = store.create_ingest_job("upload:txt", document_id=doc_id)
    running = [job for job in _jobs(client) if job["id"] == job_id][0]
    assert running["status"] == "running"

    assert client.delete(f"/api/documents/{doc_id}").status_code == 200

    job = [item for item in _jobs(client) if item["id"] == job_id][0]
    assert job["status"] != "running", "the job outlived its document"
    assert job["finished_at"], "the closed job has no finished_at"
    assert "deleted" in str(job["detail"]).lower()


def test_a_restart_closes_jobs_the_previous_process_left_running(client, store):
    job_id = store.create_ingest_job("upload:txt", document_id=f"upload-txt-{uuid.uuid4().hex[:8]}")
    # Everything started before "boot" is orphaned by definition. A far-future boot
    # timestamp keeps the test free of clock-resolution ties.
    closed = store.close_orphaned_ingest_jobs("9999-01-01T00:00:00Z")
    assert closed >= 1
    job = [item for item in _jobs(client) if item["id"] == job_id][0]
    assert job["status"] == "failed"
    assert "restart" in str(job["detail"]).lower()
