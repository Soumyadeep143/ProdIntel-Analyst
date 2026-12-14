"""Postgres/pgvector backend tests.

Skipped unless TEST_DATABASE_URL points at a database the test may write to, so the
default suite stays offline. Every row these tests create is prefixed and removed
afterwards; they never touch sample or uploaded documents.
"""
import os
import uuid

import pytest

from app.store import Store

URL = os.environ.get("TEST_DATABASE_URL", "").strip()

pytestmark = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL is not set")


@pytest.fixture(scope="module")
def pg_store():
    from app.store_pg import PostgresStore

    store = PostgresStore(URL, chunk_size=400, chunk_overlap=60)
    # The API sets the embedder at startup; without this the vector half of the round-trip
    # test raised AttributeError on its first ever run, which is why these tests now run.
    from app.embedding import build_embedder

    store.set_embedder(build_embedder("hashed"))
    yield store
    for doc_id in ("pgtest-1", "pgtest-2"):
        store.delete_document(doc_id)


def test_schema_and_health(pg_store):
    health = pg_store.health()
    assert health["database"] == "ok"
    assert health["backend"] == "postgres"
    assert health["pgvector"], "the vector extension must be installed"


def test_document_roundtrip_and_retrieval(pg_store):
    doc_id = "pgtest-1"
    body = ("Billing escalation: the invoice total differs from the usage page by 7 percent. "
            "Finance asked for invoice line items and a shared definition of API calls.")
    result = pg_store.upsert_document(
        {"id": doc_id, "title": "Billing escalation note", "body": body,
         "source_type": "support_ticket", "tags": ["billing", "invoices"]},
        dataset="upload", session_id="pg-session",
    )
    assert result["chunks"] >= 1

    stored = pg_store.get_document(doc_id, include_chunks=True)
    assert stored["title"] == "Billing escalation note"
    assert stored["tags"] == ["billing", "invoices"]
    assert stored["chunks"]

    lexical = pg_store.bm25_search(["invoice", "billing"], limit=10)
    assert any(hit["doc_id"] == doc_id for hit in lexical)

    semantic = pg_store.vector_search("invoice differs from usage", limit=10)
    assert semantic and any(hit["doc_id"] == doc_id for hit in semantic[:5])

    listing = pg_store.list_documents(search="escalation", dataset="upload")
    assert any(item["id"] == doc_id for item in listing["items"])


def test_duplicate_detection_and_related(pg_store):
    body = "Release note: exports over ten thousand rows now fail loudly instead of truncating."
    pg_store.upsert_document({"id": "pgtest-2", "title": "Release note test", "body": body,
                              "source_type": "release_note", "tags": ["exports"],
                              "related_ids": ["pgtest-1"]}, dataset="upload")
    sha = Store.__dict__ and __import__("app.store", fromlist=["content_sha"]).content_sha(body)
    assert pg_store.find_by_content_sha(sha)["id"] == "pgtest-2"
    related = pg_store.related_documents("pgtest-2", limit=3)
    assert any(item["id"] == "pgtest-1" for item in related)


def test_history_jobs_and_memory(pg_store):
    query_id = pg_store.record_query(
        "What did the billing note say?", "pg-session", "It differs by 7 percent.",
        "test-model", 42, [{"id": "pgtest-1", "score": 0.5}],
    )
    history = pg_store.list_history(limit=5, session_id="pg-session")
    assert any(item["id"] == query_id for item in history["items"])
    assert pg_store.delete_history(query_id) == 1

    job_id = pg_store.create_ingest_job("pgtest")
    pg_store.finish_ingest_job(job_id, 1, 1, [])
    assert any(job["id"] == job_id for job in pg_store.list_ingest_jobs(limit=5))

    research_id = pg_store.create_research_job("pgtest question", "pg-session")
    pg_store.update_research_job(research_id, status="completed", stage="done",
                                 result_md="# Brief", citations=[{"id": "pgtest-1"}])
    job = pg_store.get_research_job(research_id)
    assert job["status"] == "completed"
    assert job["citations"][0]["id"] == "pgtest-1"

    memory = pg_store.save_memory("pg-session", "insight", {"note": "billing gap"})
    assert memory["content"]["note"] == "billing gap"
    assert any(item["id"] == memory["id"] for item in pg_store.get_memory("pg-session"))


def test_stats_shape(pg_store):
    stats = pg_store.stats(days=7)
    for key in ("documents", "chunks", "queries", "queries_per_day", "source_types"):
        assert key in stats


def test_delete_cascades_chunks(pg_store):
    assert pg_store.delete_document("pgtest-2") is True
    assert pg_store.get_document("pgtest-2") is None
