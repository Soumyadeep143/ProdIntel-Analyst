"""Collections scope retrieval: a document outside a collection never reaches an answer."""
import uuid


def _upload(client, text):
    response = client.post(
        "/api/documents/upload",
        files={"file": ("scoped.txt", text.encode("utf-8"), "text/plain")},
    )
    assert response.status_code == 200, response.text
    return response.json()["id"]


def test_collection_crud_and_membership(client):
    created = client.post("/api/collections", json={"name": "Launch evidence", "description": "Q1 launch"})
    assert created.status_code == 200, created.text
    collection = created.json()
    assert collection["name"] == "Launch evidence"
    assert collection["document_count"] == 0

    doc_id = _upload(client, f"Launch readiness notes {uuid.uuid4().hex}. Rollback plan is documented.")
    added = client.post(f"/api/collections/{collection['id']}/documents/{doc_id}")
    assert added.status_code == 200
    assert added.json()["added"] is True

    detail = client.get(f"/api/collections/{collection['id']}").json()
    assert [item["id"] for item in detail["documents"]] == [doc_id]
    assert detail["document_count"] == 1

    listed = client.get("/api/collections").json()["items"]
    assert any(item["id"] == collection["id"] and item["document_count"] == 1 for item in listed)

    removed = client.delete(f"/api/collections/{collection['id']}/documents/{doc_id}")
    assert removed.json()["removed"] is True
    assert client.get(f"/api/collections/{collection['id']}").json()["document_count"] == 0

    assert client.delete(f"/api/collections/{collection['id']}").status_code == 200
    assert client.get(f"/api/collections/{collection['id']}").status_code == 404


def test_adding_an_unknown_document_is_a_404(client):
    collection = client.post("/api/collections", json={"name": f"Empty {uuid.uuid4().hex[:6]}"}).json()
    response = client.post(f"/api/collections/{collection['id']}/documents/does-not-exist")
    assert response.status_code == 404


def test_scoped_question_never_sees_a_document_outside_the_collection(client, fake_llm):
    token = uuid.uuid4().hex[:8]
    inside = _upload(client, f"Scoped evidence {token}: the rollout gate requires two approvals.")
    outside = _upload(client, f"Unrelated evidence {token}: catering invoice for the offsite.")

    collection = client.post("/api/collections", json={"name": f"Scoped {token}"}).json()
    client.post(f"/api/collections/{collection['id']}/documents/{inside}")

    scoped = client.post("/api/query", json={
        "question": f"What does the rollout gate require for {token}?",
        "collection_ids": [collection["id"]],
    })
    assert scoped.status_code == 200, scoped.text
    cited = {item["id"] for item in scoped.json().get("citations", [])}
    assert inside in cited, "the document inside the collection should be cited"
    assert outside not in cited, "a document outside the collection leaked into the answer"

    # Without the scope both documents are candidates, which is what makes the assertion above meaningful.
    unscoped = client.post("/api/query", json={"question": f"What does the rollout gate require for {token}?"})
    assert unscoped.status_code == 200


def test_scoped_question_with_an_empty_collection_returns_no_evidence(client):
    token = uuid.uuid4().hex[:8]
    _upload(client, f"Visible to everyone {token}: the index rebuild runs nightly.")
    collection = client.post("/api/collections", json={"name": f"Empty scope {token}"}).json()

    response = client.post("/api/query", json={
        "question": f"What runs nightly for {token}?",
        "collection_ids": [collection["id"]],
    })
    assert response.status_code == 200
    assert response.json()["status"] == "no_evidence"
    assert response.json().get("citations", []) == []


def test_saved_searches_round_trip(client):
    token = uuid.uuid4().hex[:6]
    created = client.post("/api/saved-searches", json={
        "name": f"Weekly churn review {token}",
        "question": "Which accounts are at risk of churning?",
        "uploaded_only": True,
        "collection_ids": ["col-abc"],
    })
    assert created.status_code == 200, created.text
    search = created.json()
    assert search["name"].startswith("Weekly churn review")
    assert search["uploaded_only"] is True
    assert search["collection_ids"] == ["col-abc"]

    listed = client.get("/api/saved-searches").json()["items"]
    assert any(item["id"] == search["id"] for item in listed)

    assert client.delete(f"/api/saved-searches/{search['id']}").status_code == 200
    assert not any(item["id"] == search["id"] for item in client.get("/api/saved-searches").json()["items"])
    assert client.delete(f"/api/saved-searches/{search['id']}").status_code == 404


def test_saved_evidence_pins_a_passage_and_forgets_it(client):
    created = client.post("/api/saved-evidence", json={
        "document_id": "INT-03",
        "document_title": "Interview 03",
        "quote": "Billing and usage numbers disagree on the invoice preview.",
        "question": "Where do billing and usage numbers disagree?",
    })
    assert created.status_code == 200, created.text
    evidence = created.json()
    assert evidence["id"].startswith("ev-")
    assert evidence["document_id"] == "INT-03"

    listed = client.get("/api/saved-evidence")
    assert listed.status_code == 200
    assert [item["id"] for item in listed.json()["items"]] == [evidence["id"]]

    forgotten = client.delete(f"/api/saved-evidence/{evidence['id']}")
    assert forgotten.status_code == 200
    assert client.get("/api/saved-evidence").json()["items"] == []


def test_saved_evidence_rejects_an_unknown_document(client):
    response = client.post("/api/saved-evidence", json={
        "document_id": "NO-SUCH-DOC",
        "quote": "A passage from nowhere.",
    })
    assert response.status_code == 404
    assert client.get("/api/saved-evidence").json()["items"] == []


def test_a_date_filter_keeps_only_recent_documents(client):
    """The filter has to hold in the retrieval path, not in the interface."""
    from datetime import datetime, timedelta, timezone

    store = client.app.state.store
    old = store.upsert_document({"id": "DATE-OLD", "title": "Ancient note", "source_type": "interview",
                                 "body": "billing usage disagreement from long ago"}, dataset="sample")
    store.upsert_document({"id": "DATE-NEW", "title": "Fresh note", "source_type": "interview",
                           "body": "billing usage disagreement from today"}, dataset="sample")
    with store.conn() as c:
        c.execute("UPDATE documents SET created_at = ? WHERE id = ?",
                  ((datetime.now(timezone.utc) - timedelta(days=365)).isoformat(), old["id"]))

    store.upsert_document({"id": "DATE-NONE", "title": "Undated note", "source_type": "interview",
                           "body": "billing usage disagreement with no date"}, dataset="sample")
    with store.conn() as c:
        c.execute("UPDATE documents SET created_at = NULL WHERE id = ?", ("DATE-NONE",))
    try:
        recent = client.post("/api/query", json={"question": "billing usage disagreement", "since_days": 7})
        # Without a model key the answer step fails, but the citations are still returned,
        # and the citation list is what this test is about.
        citations = {citation["id"]: citation for citation in recent.json().get("citations", [])}
        assert "DATE-NEW" in citations
        assert old["id"] not in citations
        # An undated document is kept, because hiding evidence is worse than showing it,
        # and it is flagged so the reader knows the window did not apply to it.
        assert "DATE-NONE" in citations
        assert citations["DATE-NONE"]["undated"] is True
        assert citations["DATE-NEW"]["undated"] is False

        unwindowed = client.post("/api/query", json={"question": "billing usage disagreement"})
        unfiltered = {citation["id"]: citation for citation in unwindowed.json().get("citations", [])}
        assert all(citation["undated"] is False for citation in unfiltered.values())
    finally:
        for doc_id in ("DATE-OLD", "DATE-NEW", "DATE-NONE"):
            store.delete_document(doc_id)


def test_metadata_filters_are_enforced_in_retrieval(client):
    store = client.app.state.store
    store.upsert_document({"id": "META-A", "title": "Kestrel billing note", "source_type": "interview",
                           "author": "Dana Rao", "tags": ["billing", "kestrel"],
                           "body": "kestrel billing usage disagreement from Dana"}, dataset="sample")
    store.upsert_document({"id": "META-B", "title": "Other billing note", "source_type": "interview",
                           "author": "Sam Okafor", "tags": ["billing"],
                           "body": "kestrel billing usage disagreement from Sam"}, dataset="sample")
    try:
        by_author = client.post("/api/query", json={"question": "kestrel billing usage disagreement",
                                                    "author": "dana rao"})
        ids = [citation["id"] for citation in by_author.json().get("citations", [])]
        assert "META-A" in ids
        assert "META-B" not in ids

        by_tag = client.post("/api/query", json={"question": "kestrel billing usage disagreement",
                                                 "tag": "kestrel"})
        tagged = [citation["id"] for citation in by_tag.json().get("citations", [])]
        assert "META-A" in tagged
        assert "META-B" not in tagged

        unfiltered = client.post("/api/query", json={"question": "kestrel billing usage disagreement"})
        both = [citation["id"] for citation in unfiltered.json().get("citations", [])]
        assert {"META-A", "META-B"} <= set(both)
    finally:
        for doc_id in ("META-A", "META-B"):
            store.delete_document(doc_id)


def test_a_saved_search_keeps_its_date_window(client):
    created = client.post("/api/saved-searches", json={
        "name": "Recent billing disagreements",
        "question": "Where do billing and usage numbers disagree?",
        "since_days": 30,
    })
    assert created.status_code == 200, created.text
    search_id = created.json()["id"]
    assert created.json()["since_days"] == 30
    try:
        listed = client.get("/api/saved-searches").json()["items"]
        kept = next(item for item in listed if item["id"] == search_id)
        assert kept["since_days"] == 30
        without = client.post("/api/saved-searches", json={"name": "No window", "question": "anything at all"})
        assert without.json()["since_days"] is None
        client.delete(f"/api/saved-searches/{without.json()['id']}")
    finally:
        client.delete(f"/api/saved-searches/{search_id}")
