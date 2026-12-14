"""Both storage backends must expose the same surface.

The Postgres store cannot be exercised here, and a missing method on it shipped a
500 to the deployed upload path. This test is the cheap guard against repeating it.
"""
from app.store import Store
from app.store_pg import PostgresStore

REQUIRED = [
    "upsert_document",
    "set_document_status",
    "get_document",
    "delete_document",
    "list_documents",
    "find_by_content_sha",
    "source_types",
    "bm25_search",
    "vector_search",
    "documents_by_ids",
    "related_documents",
    "record_query",
    "list_history",
    "delete_history",
    "create_ingest_job",
    "finish_ingest_job",
    "list_ingest_jobs",
    "create_research_job",
    "update_research_job",
    "get_research_job",
    "list_research_jobs",
    "create_share_grant",
    "get_share_grant",
    "find_share_grant_by_token_hash",
    "list_share_grants",
    "touch_share_grant",
    "revoke_share_grant",
    "save_memory",
    "get_memory",
    "get_meta",
    "set_meta",
    "counts",
    "stats",
    "health",
]


def test_both_stores_expose_the_same_methods():
    missing_sqlite = [name for name in REQUIRED if not hasattr(Store, name)]
    missing_postgres = [name for name in REQUIRED if not hasattr(PostgresStore, name)]
    assert missing_sqlite == [], f"SQLite store is missing {missing_sqlite}"
    assert missing_postgres == [], f"Postgres store is missing {missing_postgres}"
