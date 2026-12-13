"""The lifecycle columns must be added to an existing database, not require a rebuild."""
import sqlite3

from app.store import Store


def test_existing_database_gains_lifecycle_columns(tmp_path):
    db = tmp_path / "prodintel.sqlite3"
    legacy = sqlite3.connect(db)
    legacy.execute(
        """
        CREATE TABLE documents (
            id TEXT PRIMARY KEY, source_type TEXT NOT NULL, title TEXT NOT NULL, body TEXT NOT NULL,
            author TEXT, created_at TEXT, tags TEXT DEFAULT '[]', related_ids TEXT DEFAULT '[]',
            dataset TEXT NOT NULL DEFAULT 'sample', session_id TEXT, content_sha TEXT,
            char_count INTEGER DEFAULT 0, chunk_count INTEGER DEFAULT 0, ingested_at TEXT NOT NULL
        )
        """
    )
    legacy.execute(
        "INSERT INTO documents (id, source_type, title, body, ingested_at) "
        "VALUES ('OLD-1', 'support_ticket', 'Legacy row', 'body text', '2026-12-01T00:00:00Z')"
    )
    legacy.commit()
    legacy.close()

    store = Store(tmp_path)
    row = store.get_document("OLD-1")
    assert row is not None
    assert row["status"] == "indexed"
    assert int(row["version"]) == 1

    # Re-opening the same directory must not fail on the now-present columns.
    Store(tmp_path)
    assert store.set_document_status("OLD-1", "archived") is True
    assert store.get_document("OLD-1")["status"] == "archived"
