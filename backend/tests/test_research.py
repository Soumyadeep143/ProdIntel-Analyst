def test_research_job_runs_to_completion(client, fake_llm):
    started = client.post("/api/research", json={"question": "What are the top complaint drivers?"})
    assert started.status_code == 200
    job_id = started.json()["job_id"]

    job = client.get(f"/api/research/{job_id}").json()
    assert job["status"] == "completed"
    assert job["stage"] == "done"
    assert job["result_md"]
    assert job["citations"]


def test_research_reports_llm_failure(client, failing_llm):
    started = client.post("/api/research", json={"question": "Which accounts are at risk?"})
    job_id = started.json()["job_id"]
    job = client.get(f"/api/research/{job_id}").json()
    assert job["status"] == "failed"
    assert "model_unavailable" in (job["error"] or "")


def test_research_unknown_job(client):
    assert client.get("/api/research/res-missing").status_code == 404
