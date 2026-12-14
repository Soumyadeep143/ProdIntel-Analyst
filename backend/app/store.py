"""Storage layer: one SQLite file holds documents, chunks, the full-text index,
term vectors, query history, ingestion/research jobs and session memory.

Design notes
------------
* Nothing is deleted at startup. Schema creation is additive and idempotent.
* The whole layer is one class behind a small API so a different backend
  (for example Postgres) can replace it without touching the routes.
* Retrieval is lexical: SQLite FTS5 BM25 for ranking plus a hashed
  bag-of-words vector for a second, independent ranking signal. No embedding
  model has to be downloaded or held in memory, which is what keeps the app
  inside a 512 MB instance.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import sqlite3
import threading
import uuid
from array import array
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from typing import Any, Iterable, Iterator, Optional

VECTOR_DIM = 256
SCHEMA_VERSION = "2"

STOPWORDS = {
    "a", "about", "above", "after", "again", "all", "am", "an", "and", "any", "are", "as",
    "at", "be", "been", "before", "being", "below", "between", "both", "but", "by", "can",
    "did", "do", "does", "doing", "down", "during", "each", "few", "for", "from", "further",
    "had", "has", "have", "having", "he", "her", "here", "hers", "herself", "him", "himself",
    "his", "how", "i", "if", "in", "into", "is", "it", "its", "itself", "me", "more", "most",
    "my", "myself", "no", "nor", "not", "of", "off", "on", "once", "only", "or", "other",
    "our", "ours", "ourselves", "out", "over", "own", "same", "she", "should", "so", "some",
    "such", "than", "that", "the", "their", "theirs", "them", "themselves", "then", "there",
    "these", "they", "this", "those", "through", "to", "too", "under", "until", "up", "very",
    "was", "we", "were", "what", "when", "where", "which", "while", "who", "whom", "why",
    "will", "with", "you", "your", "yours", "yourself", "yourselves",
}

_WORD_RE = re.compile(r"[a-z0-9][a-z0-9\-_']*")


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def tokenize(text: str) -> list[str]:
    return [t for t in _WORD_RE.findall((text or "").lower()) if len(t) > 1 and t not in STOPWORDS]


def embed(text: str) -> array:
    """Signed hashing of tokens into a fixed-size, L2-normalised vector."""
    vec = [0.0] * VECTOR_DIM
    for token in tokenize(text):
        digest = hashlib.blake2b(token.encode("utf-8"), digest_size=8).digest()
        index = int.from_bytes(digest[:4], "big") % VECTOR_DIM
        sign = 1.0 if digest[4] & 1 else -1.0
        weight = 1.0 + math.log(1.0 + len(token) / 4.0)
        vec[index] += sign * weight
    norm = math.sqrt(sum(v * v for v in vec))
    if norm == 0:
        return array("f", [0.0] * VECTOR_DIM)
    return array("f", [v / norm for v in vec])


def cosine(a: array, b: array) -> float:
    if not a or not b:
        return 0.0
    return sum(x * y for x, y in zip(a, b))


def content_sha(text: str) -> str:
    return hashlib.sha256((text or "").strip().encode("utf-8")).hexdigest()


def chunk_text(text: str, size: int, overlap: int) -> list[tuple[str, int, int]]:
    """Split on paragraph boundaries where possible, never mid-word."""
    text = (text or "").strip()
    if not text:
        return []
    size = max(200, size)
    overlap = max(0, min(overlap, size // 2))
    chunks: list[tuple[str, int, int]] = []
    start = 0
    length = len(text)
    while start < length:
        end = min(start + size, length)
        if end < length:
            window = text[start:end]
            for sep in ("\n\n", ". ", "\n", " "):
                cut = window.rfind(sep)
                if cut > size * 0.5:
                    end = start + cut + len(sep)
                    break
        piece = text[start:end].strip()
        if piece:
            chunks.append((piece, start, end))
        if end >= length:
            break
        start = max(end - overlap, start + 1)
    return chunks


class Store:
    """SQLite-backed storage for documents, retrieval index and activity."""

    def __init__(self, data_dir: str | os.PathLike, chunk_size: int = 900, chunk_overlap: int = 150):
        self.data_dir = os.path.abspath(str(data_dir))
        os.makedirs(self.data_dir, exist_ok=True)
        self.db_path = os.path.join(self.data_dir, "prodintel.sqlite3")
        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap
        self._lock = threading.RLock()
        self._embedder = None
        self._init_schema()

    # ------------------------------------------------------------------ infra
    @contextmanager
    def conn(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            connection = sqlite3.connect(self.db_path, timeout=30.0, check_same_thread=False)
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA journal_mode=WAL")
            connection.execute("PRAGMA synchronous=NORMAL")
            connection.execute("PRAGMA busy_timeout=15000")
            connection.execute("PRAGMA foreign_keys=ON")
            try:
                yield connection
                connection.commit()
            except Exception:
                connection.rollback()
                raise
            finally:
                connection.close()

    def _init_schema(self) -> None:
        with self.conn() as c:
            c.executescript(
                """
                CREATE TABLE IF NOT EXISTS documents (
                    id           TEXT PRIMARY KEY,
                    source_type  TEXT NOT NULL,
                    title        TEXT NOT NULL,
                    body         TEXT NOT NULL,
                    author       TEXT,
                    created_at   TEXT,
                    tags         TEXT DEFAULT '[]',
                    related_ids  TEXT DEFAULT '[]',
                    dataset      TEXT NOT NULL DEFAULT 'sample',
                    session_id   TEXT,
                    content_sha  TEXT,
                    char_count   INTEGER DEFAULT 0,
                    chunk_count  INTEGER DEFAULT 0,
                    ingested_at  TEXT NOT NULL,
                    status       TEXT NOT NULL DEFAULT 'indexed',
                    version      INTEGER NOT NULL DEFAULT 1,
                    updated_at   TEXT
                );
                CREATE INDEX IF NOT EXISTS idx_documents_dataset ON documents(dataset);
                CREATE INDEX IF NOT EXISTS idx_documents_source ON documents(source_type);
                CREATE INDEX IF NOT EXISTS idx_documents_sha ON documents(content_sha);

                CREATE TABLE IF NOT EXISTS chunks (
                    id          TEXT PRIMARY KEY,
                    doc_id      TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
                    idx         INTEGER NOT NULL,
                    text        TEXT NOT NULL,
                    char_start  INTEGER,
                    char_end    INTEGER,
                    vec         BLOB
                );
                CREATE INDEX IF NOT EXISTS idx_chunks_doc ON chunks(doc_id);

                CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
                    chunk_id UNINDEXED,
                    doc_id UNINDEXED,
                    text,
                    tokenize = 'porter unicode61'
                );

                CREATE TABLE IF NOT EXISTS queries (
                    id             INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts             TEXT NOT NULL,
                    session_id     TEXT,
                    question       TEXT NOT NULL,
                    answer         TEXT,
                    model          TEXT,
                    latency_ms     INTEGER,
                    citation_count INTEGER DEFAULT 0,
                    status         TEXT NOT NULL DEFAULT 'ok',
                    error          TEXT,
                    tokens_in      INTEGER,
                    tokens_out     INTEGER
                );
                CREATE INDEX IF NOT EXISTS idx_queries_ts ON queries(ts);

                CREATE TABLE IF NOT EXISTS query_citations (
                    query_id INTEGER NOT NULL REFERENCES queries(id) ON DELETE CASCADE,
                    doc_id   TEXT NOT NULL,
                    rank     INTEGER,
                    score    REAL
                );

                CREATE TABLE IF NOT EXISTS document_versions (
                    document_id TEXT NOT NULL,
                    version     INTEGER NOT NULL,
                    title       TEXT,
                    body        TEXT,
                    created_at  TEXT NOT NULL,
                    PRIMARY KEY (document_id, version)
                );

                CREATE TABLE IF NOT EXISTS saved_searches (
                    id             TEXT PRIMARY KEY,
                    name           TEXT NOT NULL,
                    question       TEXT NOT NULL,
                    source_type    TEXT,
                    uploaded_only  INTEGER DEFAULT 0,
                    collection_ids TEXT DEFAULT '[]',
                    created_at     TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS saved_evidence (
                    id             TEXT PRIMARY KEY,
                    document_id    TEXT NOT NULL,
                    document_title TEXT,
                    quote          TEXT NOT NULL,
                    question       TEXT,
                    created_at     TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS collections (
                    id          TEXT PRIMARY KEY,
                    name        TEXT NOT NULL,
                    description TEXT,
                    created_at  TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS collection_documents (
                    collection_id TEXT NOT NULL,
                    document_id   TEXT NOT NULL,
                    added_at      TEXT NOT NULL,
                    PRIMARY KEY (collection_id, document_id)
                );
                CREATE INDEX IF NOT EXISTS idx_collection_docs_doc ON collection_documents(document_id);

                CREATE TABLE IF NOT EXISTS ingest_jobs (
                    id          TEXT PRIMARY KEY,
                    kind        TEXT NOT NULL,
                    status      TEXT NOT NULL,
                    started_at  TEXT NOT NULL,
                    finished_at TEXT,
                    documents   INTEGER DEFAULT 0,
                    chunks      INTEGER DEFAULT 0,
                    errors      TEXT DEFAULT '[]',
                    detail      TEXT
                );

                CREATE TABLE IF NOT EXISTS research_jobs (
                    id           TEXT PRIMARY KEY,
                    question     TEXT NOT NULL,
                    session_id   TEXT,
                    status       TEXT NOT NULL,
                    stage        TEXT NOT NULL,
                    stage_detail TEXT,
                    started_at   TEXT NOT NULL,
                    updated_at   TEXT NOT NULL,
                    finished_at  TEXT,
                    model        TEXT,
                    result_md    TEXT,
                    citations    TEXT DEFAULT '[]',
                    error        TEXT
                );

                CREATE TABLE IF NOT EXISTS memories (
                    id         INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    type       TEXT NOT NULL,
                    content    TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_memories_session ON memories(session_id);

                CREATE TABLE IF NOT EXISTS meta (
                    key   TEXT PRIMARY KEY,
                    value TEXT
                );

                -- Share links. Only the hash of a token is stored: the token itself is shown
                -- once, when it is minted, and cannot be recovered from this table.
                CREATE TABLE IF NOT EXISTS share_grants (
                    id                 TEXT PRIMARY KEY,
                    scope              TEXT NOT NULL,
                    target_id          TEXT NOT NULL,
                    token_hash         TEXT NOT NULL UNIQUE,
                    label              TEXT,
                    created_at         TEXT NOT NULL,
                    created_by_session TEXT,
                    expires_at         TEXT NOT NULL,
                    revoked_at         TEXT,
                    use_count          INTEGER NOT NULL DEFAULT 0,
                    last_used_at       TEXT
                );
                CREATE INDEX IF NOT EXISTS idx_share_grants_target ON share_grants(scope, target_id);
                """
            )
            c.execute(
                "INSERT OR IGNORE INTO meta(key, value) VALUES ('schema_version', ?)", (SCHEMA_VERSION,)
            )
            self._migrate_lifecycle_columns(c)
            self._migrate_saved_search_columns(c)
            self._migrate_embedding_columns(c)

    # ------------------------------------------------------------- documents
    def _migrate_lifecycle_columns(self, c) -> None:
        """Additive migration for document lifecycle tracking.

        Databases created before these columns existed keep working: the columns
        are added with defaults, so every existing row reads as an indexed
        document at version 1.
        """
        job_columns = {row["name"] for row in c.execute("PRAGMA table_info(ingest_jobs)").fetchall()}
        if "document_id" not in job_columns:
            c.execute("ALTER TABLE ingest_jobs ADD COLUMN document_id TEXT")
        columns = {row["name"] for row in c.execute("PRAGMA table_info(documents)").fetchall()}
        if "status" not in columns:
            c.execute("ALTER TABLE documents ADD COLUMN status TEXT NOT NULL DEFAULT 'indexed'")
        if "version" not in columns:
            c.execute("ALTER TABLE documents ADD COLUMN version INTEGER NOT NULL DEFAULT 1")
        if "updated_at" not in columns:
            c.execute("ALTER TABLE documents ADD COLUMN updated_at TEXT")

    def _migrate_embedding_columns(self, c) -> None:
        """A second vector column, so a re-embed never overwrites the vectors a running
        deployment is still reading. Reads switch only when the new column is complete."""
        columns = {row["name"] for row in c.execute("PRAGMA table_info(chunks)").fetchall()}
        if "vec_v2" not in columns:
            c.execute("ALTER TABLE chunks ADD COLUMN vec_v2 BLOB")

    def _migrate_saved_search_columns(self, c) -> None:
        """A saved search keeps the date window it was saved with.

        Added after saved searches shipped, so existing databases get the column here.
        A saved search that silently forgot its window would re-run wider than the
        question it was saved from, which is the one thing a saved search must not do.
        """
        columns = {row["name"] for row in c.execute("PRAGMA table_info(saved_searches)").fetchall()}
        if "since_days" not in columns:
            c.execute("ALTER TABLE saved_searches ADD COLUMN since_days INTEGER")

    def list_document_versions(self, doc_id: str) -> list[dict]:
        with self.conn() as c:
            rows = c.execute(
                """SELECT document_id, version, title, length(body) AS characters, created_at
                   FROM document_versions WHERE document_id = ? ORDER BY version DESC""",
                (doc_id,),
            ).fetchall()
            current = c.execute(
                "SELECT version, title, length(body) AS characters FROM documents WHERE id = ?",
                (doc_id,),
            ).fetchone()
        items = [dict(row) for row in rows]
        if current:
            items.insert(0, {"document_id": doc_id, "version": current["version"],
                             "title": current["title"], "characters": current["characters"],
                             "created_at": None, "current": True})
        return items

    def get_document_version(self, doc_id: str, version: int) -> Optional[dict]:
        with self.conn() as c:
            current = c.execute(
                "SELECT id, title, body, version, chunk_count FROM documents WHERE id = ?", (doc_id,)
            ).fetchone()
            if current and current["version"] == version:
                return {**dict(current), "id": doc_id}
            row = c.execute(
                """SELECT document_id AS id, title, body, version FROM document_versions
                   WHERE document_id = ? AND version = ?""",
                (doc_id, version),
            ).fetchone()
        return dict(row) if row else None

    def set_document_status(self, doc_id: str, status: str) -> bool:
        """Move a document through the ingestion lifecycle.

        States: queued -> processing -> indexed | failed, plus archived.
        """
        with self.conn() as c:
            cursor = c.execute(
                "UPDATE documents SET status = ?, updated_at = ? WHERE id = ?",
                (status, utc_now(), doc_id),
            )
        return cursor.rowcount > 0

    def upsert_document(self, doc: dict, dataset: str, session_id: Optional[str] = None,
                        bump_version: bool = True) -> dict:
        doc_id = str(doc["id"]).strip()
        body = str(doc.get("body") or "")
        chunks = chunk_text(body, self.chunk_size, self.chunk_overlap)
        # Embeddings are computed before the connection is taken: they are CPU work, and
        # holding the database connection while they ran kept other requests waiting.
        title_for_index = str(doc.get("title") or doc_id)
        tag_text_for_index = " ".join(str(tag) for tag in (doc.get("tags") or [])
                                     if isinstance(tag, str))
        chunk_rows = [
            (f"{doc_id}#{index}", doc_id, index, text, start, end,
             embed(f"{title_for_index} {tag_text_for_index} {text}").tobytes(),
             f"{title_for_index}\n{tag_text_for_index}\n{text}")
            for index, (text, start, end) in enumerate(chunks)
        ]
        with self.conn() as c:
            c.execute("DELETE FROM chunks_fts WHERE doc_id = ?", (doc_id,))
            c.execute("DELETE FROM chunks WHERE doc_id = ?", (doc_id,))
            if bump_version:
                previous = c.execute(
                    "SELECT version, title, body FROM documents WHERE id = ?", (doc_id,)
                ).fetchone()
                if previous and previous["body"] != body:
                    # Keep the text that is about to be replaced. Without this a re-index destroys
                    # the only copy, which is why version comparison had nothing to diff.
                    c.execute(
                        """INSERT OR REPLACE INTO document_versions
                           (document_id, version, title, body, created_at) VALUES (?, ?, ?, ?, ?)""",
                        (doc_id, previous["version"], previous["title"], previous["body"], utc_now()),
                    )
            c.execute(
                """
                INSERT INTO documents (id, source_type, title, body, author, created_at, tags,
                                       related_ids, dataset, session_id, content_sha, char_count,
                                       chunk_count, ingested_at, status, version, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'indexed', 1, ?)
                ON CONFLICT(id) DO UPDATE SET
                    source_type=excluded.source_type, title=excluded.title, body=excluded.body,
                    author=excluded.author, created_at=excluded.created_at, tags=excluded.tags,
                    related_ids=excluded.related_ids, dataset=excluded.dataset,
                    session_id=excluded.session_id, content_sha=excluded.content_sha,
                    char_count=excluded.char_count, chunk_count=excluded.chunk_count,
                    ingested_at=excluded.ingested_at, status='indexed',
                    version=CASE WHEN ? THEN documents.version + 1 ELSE documents.version END,
                    updated_at=excluded.updated_at
                """,
                (
                    doc_id,
                    str(doc.get("source_type") or "document"),
                    str(doc.get("title") or doc_id),
                    body,
                    doc.get("author") or "",
                    doc.get("created_at") or utc_now(),
                    json.dumps(doc.get("tags") or []),
                    json.dumps(doc.get("related_ids") or []),
                    dataset,
                    session_id,
                    content_sha(body),
                    len(body),
                    len(chunks),
                    utc_now(),
                    utc_now(),
                    1 if bump_version else 0,
                ),
            )
            # The title is indexed with every chunk: a question about "search timeouts"
            # should reach the document whose title says exactly that.
            c.executemany(
                "INSERT INTO chunks (id, doc_id, idx, text, char_start, char_end, vec) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                [row[:7] for row in chunk_rows],
            )
            c.executemany(
                "INSERT INTO chunks_fts (chunk_id, doc_id, text) VALUES (?, ?, ?)",
                [(row[0], row[1], row[7]) for row in chunk_rows],
            )
        return {"id": doc_id, "chunks": len(chunks), "chars": len(body)}

    def find_by_content_sha(self, sha: str) -> Optional[dict]:
        with self.conn() as c:
            row = c.execute(
                "SELECT id, title, source_type FROM documents WHERE content_sha = ? LIMIT 1", (sha,)
            ).fetchone()
        return dict(row) if row else None

    def delete_document(self, doc_id: str) -> bool:
        deleted = self._delete_document_rows(doc_id)
        if deleted:
            self.close_ingest_jobs_for_document(doc_id, "Document was deleted")
        return deleted

    def _delete_document_rows(self, doc_id: str) -> bool:
        with self.conn() as c:
            existing = c.execute("SELECT id FROM documents WHERE id = ?", (doc_id,)).fetchone()
            if not existing:
                return False
            c.execute("DELETE FROM chunks_fts WHERE doc_id = ?", (doc_id,))
            c.execute("DELETE FROM chunks WHERE doc_id = ?", (doc_id,))
            c.execute("DELETE FROM documents WHERE id = ?", (doc_id,))
        return True

    def get_document(self, doc_id: str, include_chunks: bool = False) -> Optional[dict]:
        with self.conn() as c:
            row = c.execute("SELECT * FROM documents WHERE id = ?", (doc_id,)).fetchone()
            if not row:
                return None
            document = self._document_row(row)
            if include_chunks:
                chunks = c.execute(
                    "SELECT idx, text, char_start, char_end FROM chunks WHERE doc_id = ? ORDER BY idx",
                    (doc_id,),
                ).fetchall()
                document["chunks"] = [dict(chunk) for chunk in chunks]
        return document

    def list_documents(
        self,
        limit: int = 25,
        offset: int = 0,
        search: Optional[str] = None,
        source_type: Optional[str] = None,
        dataset: Optional[str] = None,
        session_id: Optional[str] = None,
        include_archived: bool = False,
    ) -> dict:
        where = ["1=1"]
        if not include_archived:
            where.append("status != 'archived'")
        params: list[Any] = []
        if search:
            where.append("(title LIKE ? OR body LIKE ?)")
            params.extend([f"%{search}%", f"%{search}%"])
        if source_type:
            where.append("source_type = ?")
            params.append(source_type)
        if dataset:
            where.append("dataset = ?")
            params.append(dataset)
        if session_id:
            where.append("session_id = ?")
            params.append(session_id)
        clause = " AND ".join(where)
        with self.conn() as c:
            total = c.execute(f"SELECT COUNT(*) AS n FROM documents WHERE {clause}", params).fetchone()["n"]
            rows = c.execute(
                f"""SELECT id, source_type, title, author, created_at, dataset, session_id,
                           char_count, chunk_count, ingested_at, status, version,
                           substr(body, 1, 240) AS preview
                    FROM documents WHERE {clause}
                    ORDER BY ingested_at DESC, title ASC LIMIT ? OFFSET ?""",
                [*params, limit, offset],
            ).fetchall()
        return {"total": total, "items": [dict(row) for row in rows]}

    def source_types(self) -> list[dict]:
        with self.conn() as c:
            rows = c.execute(
                "SELECT source_type, COUNT(*) AS count FROM documents GROUP BY source_type ORDER BY count DESC"
            ).fetchall()
        return [dict(row) for row in rows]

    @staticmethod
    def _document_row(row: sqlite3.Row) -> dict:
        data = dict(row)
        for key in ("tags", "related_ids"):
            if isinstance(data.get(key), str):
                try:
                    data[key] = json.loads(data[key])
                except json.JSONDecodeError:
                    data[key] = []
        return data

    # ------------------------------------------------------------- retrieval
    def bm25_search(self, terms: list[str], limit: int = 40) -> list[dict]:
        if not terms:
            return []
        match = " OR ".join(f'"{term}"' for term in terms[:24])
        with self.conn() as c:
            try:
                rows = c.execute(
                    """
                    SELECT f.chunk_id AS chunk_id, f.doc_id AS doc_id,
                           bm25(chunks_fts) AS rank, ch.text AS text, ch.idx AS idx
                    FROM chunks_fts f
                    JOIN chunks ch ON ch.id = f.chunk_id
                    WHERE chunks_fts MATCH ?
                    ORDER BY rank
                    LIMIT ?
                    """,
                    (match, limit),
                ).fetchall()
            except sqlite3.OperationalError:
                return []
        results = []
        for row in rows:
            # bm25() returns a negative score where more negative is better.
            results.append({"chunk_id": row["chunk_id"], "doc_id": row["doc_id"],
                            "score": -float(row["rank"]), "text": row["text"], "idx": row["idx"]})
        return results

    def set_embedder(self, embedder) -> None:
        self._embedder = embedder

    def embedding_state(self) -> dict:
        with self.conn() as c:
            total = c.execute("SELECT COUNT(*) AS n FROM chunks").fetchone()["n"]
            migrated = c.execute(
                "SELECT COUNT(*) AS n FROM chunks WHERE vec_v2 IS NOT NULL"
            ).fetchone()["n"]
            marker = c.execute("SELECT value FROM meta WHERE key = 'embedding_backend'").fetchone()
        backend = (marker["value"] if marker else "") or getattr(self._embedder, "name", "hashed-tokens")
        return {
            "backend": backend,
            "dim": getattr(self._embedder, "dim", 256),
            "chunks": total,
            "migrated": migrated,
            "complete": bool(total) and migrated == total,
        }

    def reembed_chunks(self, embedder, dry_run: bool = True) -> dict:
        """Recompute every chunk vector with a different embedder.

        Writes to vec_v2 only. With dry_run it reports the counts and writes nothing, so the
        decision to migrate is made on numbers rather than on hope.
        """
        state = self.embedding_state()
        if dry_run:
            return {"dry_run": True, "would_embed": state["chunks"], "already": state["migrated"],
                    "backend": getattr(embedder, "name", "unknown"),
                    "dim": getattr(embedder, "dim", 0), "complete": state["complete"]}
        with self.conn() as c:
            rows = c.execute("SELECT id, text FROM chunks").fetchall()
            for row in rows:
                vector = embedder.embed(row["text"])
                c.execute("UPDATE chunks SET vec_v2 = ? WHERE id = ?",
                          (array("f", vector).tobytes(), row["id"]))
            c.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('embedding_backend', ?)",
                      (getattr(embedder, "name", "unknown"),))
        return {"dry_run": False, "embedded": len(rows), **self.embedding_state()}

    def vector_search(self, query: str, limit: int = 40) -> list[dict]:
        if self._embedder is None:
            raise RuntimeError(
                "No embedder is set on this store. Call set_embedder() before searching by "
                "vector; the API does this at startup."
            )
        state = self.embedding_state()
        column = "vec_v2" if state["complete"] else "vec"
        query_vec = self._embedder.embed(query)
        if not any(query_vec):
            return []
        scored: list[tuple[float, sqlite3.Row]] = []
        with self.conn() as c:
            rows = c.execute(
                f"SELECT id AS chunk_id, doc_id, idx, text, {column} AS vec FROM chunks"
            ).fetchall()
        for row in rows:
            stored = array("f")
            stored.frombytes(row["vec"] or b"")
            score = cosine(query_vec, stored)
            if score > 0.05:
                scored.append((score, row))
        scored.sort(key=lambda item: item[0], reverse=True)
        return [
            {"chunk_id": row["chunk_id"], "doc_id": row["doc_id"], "score": score,
             "text": row["text"], "idx": row["idx"]}
            for score, row in scored[:limit]
        ]

    def documents_by_ids(self, ids: Iterable[str]) -> dict[str, dict]:
        ids = [i for i in dict.fromkeys(ids) if i]
        if not ids:
            return {}
        placeholders = ",".join("?" for _ in ids)
        with self.conn() as c:
            rows = c.execute(f"SELECT * FROM documents WHERE id IN ({placeholders})", ids).fetchall()
        return {row["id"]: self._document_row(row) for row in rows}

    def related_documents(self, doc_id: str, limit: int = 3) -> list[dict]:
        document = self.get_document(doc_id)
        if not document:
            return []
        tags = [tag for tag in document.get("tags") or [] if isinstance(tag, str)]
        found: dict[str, dict] = {}
        with self.conn() as c:
            for tag in tags:
                rows = c.execute(
                    "SELECT id, title, source_type, dataset FROM documents "
                    "WHERE id != ? AND tags LIKE ? LIMIT ?",
                    (doc_id, f'%"{tag}"%', limit),
                ).fetchall()
                for row in rows:
                    found.setdefault(row["id"], dict(row))
        for related_id in document.get("related_ids") or []:
            extra = self.get_document(str(related_id))
            if extra:
                found.setdefault(extra["id"], {
                    "id": extra["id"], "title": extra["title"],
                    "source_type": extra["source_type"], "dataset": extra["dataset"],
                })
        return list(found.values())[:limit]

    # --------------------------------------------------------------- history
    def record_query(
        self,
        question: str,
        session_id: Optional[str],
        answer: Optional[str],
        model: Optional[str],
        latency_ms: int,
        citations: list[dict],
        status: str = "ok",
        error: Optional[str] = None,
        tokens_in: Optional[int] = None,
        tokens_out: Optional[int] = None,
    ) -> int:
        with self.conn() as c:
            cursor = c.execute(
                """INSERT INTO queries (ts, session_id, question, answer, model, latency_ms,
                                        citation_count, status, error, tokens_in, tokens_out)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (utc_now(), session_id, question, answer, model, latency_ms, len(citations),
                 status, error, tokens_in, tokens_out),
            )
            query_id = int(cursor.lastrowid)
            for rank, citation in enumerate(citations):
                c.execute(
                    "INSERT INTO query_citations (query_id, doc_id, rank, score) VALUES (?, ?, ?, ?)",
                    (query_id, citation.get("id"), rank, float(citation.get("score") or 0.0)),
                )
        return query_id

    def get_query(self, query_id: int) -> Optional[dict]:
        with self.conn() as c:
            row = c.execute(
                """SELECT id, ts, session_id, question, answer, model, latency_ms,
                          citation_count, status, error
                   FROM queries WHERE id = ?""",
                (query_id,),
            ).fetchone()
        return dict(row) if row else None

    def list_history(self, limit: int = 25, offset: int = 0, session_id: Optional[str] = None,
                     search: Optional[str] = None) -> dict:
        where = ["1=1"]
        params: list[Any] = []
        if session_id:
            where.append("session_id = ?")
            params.append(session_id)
        if search:
            where.append("(question LIKE ? OR answer LIKE ?)")
            params.extend([f"%{search}%", f"%{search}%"])
        clause = " AND ".join(where)
        with self.conn() as c:
            total = c.execute(f"SELECT COUNT(*) AS n FROM queries WHERE {clause}", params).fetchone()["n"]
            rows = c.execute(
                f"""SELECT id, ts, session_id, question, answer, model, latency_ms,
                           citation_count, status, error
                    FROM queries WHERE {clause} ORDER BY id DESC LIMIT ? OFFSET ?""",
                [*params, limit, offset],
            ).fetchall()
        return {"total": total, "items": [dict(row) for row in rows]}

    def delete_history(self, query_id: Optional[int] = None) -> int:
        with self.conn() as c:
            if query_id is None:
                cursor = c.execute("DELETE FROM queries")
            else:
                cursor = c.execute("DELETE FROM queries WHERE id = ?", (query_id,))
            return cursor.rowcount

    # ------------------------------------------------------------------ jobs


    # ------------------------------------------------------- saved searches
    def create_saved_search(self, name: str, question: str, source_type: Optional[str] = None,
                            uploaded_only: bool = False,
                            collection_ids: Optional[list[str]] = None,
                            since_days: Optional[int] = None) -> dict:
        search_id = f"ss-{uuid.uuid4().hex[:10]}"
        stamp = utc_now()
        ids = collection_ids or []
        with self.conn() as c:
            c.execute(
                """INSERT INTO saved_searches
                   (id, name, question, source_type, uploaded_only, collection_ids, since_days, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (search_id, name, question, source_type, 1 if uploaded_only else 0,
                 json.dumps(ids), since_days, stamp),
            )
        return {"id": search_id, "name": name, "question": question, "source_type": source_type,
                "uploaded_only": bool(uploaded_only), "collection_ids": ids,
                "since_days": since_days, "created_at": stamp}

    def list_saved_searches(self) -> list[dict]:
        with self.conn() as c:
            rows = c.execute("SELECT * FROM saved_searches ORDER BY created_at DESC").fetchall()
        items = []
        for row in rows:
            item = dict(row)
            item["collection_ids"] = json.loads(item.get("collection_ids") or "[]")
            item["uploaded_only"] = bool(item.get("uploaded_only"))
            items.append(item)
        return items

    def delete_saved_search(self, search_id: str) -> bool:
        with self.conn() as c:
            cursor = c.execute("DELETE FROM saved_searches WHERE id = ?", (search_id,))
        return cursor.rowcount > 0

    # ------------------------------------------------------- saved evidence
    def create_saved_evidence(self, document_id: str, quote: str,
                              document_title: Optional[str] = None,
                              question: Optional[str] = None) -> dict:
        evidence_id = f"ev-{uuid.uuid4().hex[:10]}"
        stamp = utc_now()
        with self.conn() as c:
            c.execute(
                """INSERT INTO saved_evidence
                   (id, document_id, document_title, quote, question, created_at)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (evidence_id, document_id, document_title, quote, question, stamp),
            )
        return {"id": evidence_id, "document_id": document_id,
                "document_title": document_title, "quote": quote,
                "question": question, "created_at": stamp}

    def list_saved_evidence(self) -> list[dict]:
        with self.conn() as c:
            rows = c.execute(
                "SELECT * FROM saved_evidence ORDER BY created_at DESC"
            ).fetchall()
        return [dict(row) for row in rows]

    def delete_saved_evidence(self, evidence_id: str) -> bool:
        with self.conn() as c:
            cursor = c.execute("DELETE FROM saved_evidence WHERE id = ?", (evidence_id,))
        return cursor.rowcount > 0

    # ---------------------------------------------------------- share grants
    # One mechanism for every shareable thing: `scope` says what the grant points at
    # ("report" or "document") and `target_id` is its id. The token is never stored.
    SHARE_PUBLIC_COLUMNS = (
        "id, scope, target_id, label, created_at, created_by_session, "
        "expires_at, revoked_at, use_count, last_used_at"
    )

    def create_share_grant(self, scope: str, target_id: str, token_hash: str,
                           expires_at: str, label: Optional[str] = None,
                           created_by_session: Optional[str] = None) -> dict:
        grant_id = f"shg-{uuid.uuid4().hex[:12]}"
        stamp = utc_now()
        with self.conn() as c:
            c.execute(
                """INSERT INTO share_grants
                   (id, scope, target_id, token_hash, label, created_at,
                    created_by_session, expires_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (grant_id, scope, target_id, token_hash, label, stamp,
                 created_by_session, expires_at),
            )
        return self.get_share_grant(grant_id)

    def get_share_grant(self, grant_id: str, include_hash: bool = False) -> Optional[dict]:
        columns = "*" if include_hash else self.SHARE_PUBLIC_COLUMNS
        with self.conn() as c:
            row = c.execute(
                f"SELECT {columns} FROM share_grants WHERE id = ?", (grant_id,)
            ).fetchone()
        return dict(row) if row else None

    def find_share_grant_by_token_hash(self, token_hash: str) -> Optional[dict]:
        with self.conn() as c:
            row = c.execute(
                f"SELECT {self.SHARE_PUBLIC_COLUMNS} FROM share_grants WHERE token_hash = ?",
                (token_hash,),
            ).fetchone()
        return dict(row) if row else None

    def list_share_grants(self, scope: Optional[str] = None,
                          target_id: Optional[str] = None,
                          include_hash: bool = False) -> list[dict]:
        columns = "*" if include_hash else self.SHARE_PUBLIC_COLUMNS
        sql = f"SELECT {columns} FROM share_grants"
        clauses, params = [], []
        if scope:
            clauses.append("scope = ?")
            params.append(scope)
        if target_id:
            clauses.append("target_id = ?")
            params.append(target_id)
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY created_at DESC"
        with self.conn() as c:
            return [dict(row) for row in c.execute(sql, tuple(params)).fetchall()]

    def touch_share_grant(self, grant_id: str) -> None:
        with self.conn() as c:
            c.execute(
                "UPDATE share_grants SET use_count = use_count + 1, last_used_at = ? WHERE id = ?",
                (utc_now(), grant_id),
            )

    def revoke_share_grant(self, grant_id: str) -> bool:
        with self.conn() as c:
            cursor = c.execute(
                "UPDATE share_grants SET revoked_at = ? WHERE id = ? AND revoked_at IS NULL",
                (utc_now(), grant_id),
            )
        return cursor.rowcount > 0

    # ----------------------------------------------------------- collections
    def create_collection(self, name: str, description: Optional[str] = None) -> dict:
        collection_id = f"col-{uuid.uuid4().hex[:10]}"
        stamp = utc_now()
        with self.conn() as c:
            c.execute(
                "INSERT INTO collections (id, name, description, created_at) VALUES (?, ?, ?, ?)",
                (collection_id, name, description, stamp),
            )
        return {"id": collection_id, "name": name, "description": description,
                "created_at": stamp, "document_count": 0}

    def list_collections(self) -> list[dict]:
        with self.conn() as c:
            rows = c.execute(
                """SELECT c.*, (SELECT count(*) FROM collection_documents cd
                                 WHERE cd.collection_id = c.id) AS document_count
                   FROM collections c ORDER BY c.created_at DESC"""
            ).fetchall()
        return [dict(row) for row in rows]

    def get_collection(self, collection_id: str) -> Optional[dict]:
        with self.conn() as c:
            row = c.execute("SELECT * FROM collections WHERE id = ?", (collection_id,)).fetchone()
            if not row:
                return None
            collection = dict(row)
            items = c.execute(
                """SELECT d.id, d.title, d.source_type, d.status, cd.added_at
                   FROM collection_documents cd JOIN documents d ON d.id = cd.document_id
                   WHERE cd.collection_id = ? ORDER BY cd.added_at""",
                (collection_id,),
            ).fetchall()
        collection["documents"] = [dict(item) for item in items]
        collection["document_count"] = len(collection["documents"])
        return collection

    def delete_collection(self, collection_id: str) -> bool:
        with self.conn() as c:
            c.execute("DELETE FROM collection_documents WHERE collection_id = ?", (collection_id,))
            cursor = c.execute("DELETE FROM collections WHERE id = ?", (collection_id,))
        return cursor.rowcount > 0

    def add_document_to_collection(self, collection_id: str, document_id: str) -> bool:
        with self.conn() as c:
            if not c.execute("SELECT 1 FROM collections WHERE id = ?", (collection_id,)).fetchone():
                return False
            if not c.execute("SELECT 1 FROM documents WHERE id = ?", (document_id,)).fetchone():
                return False
            c.execute(
                """INSERT INTO collection_documents (collection_id, document_id, added_at)
                   VALUES (?, ?, ?) ON CONFLICT DO NOTHING""",
                (collection_id, document_id, utc_now()),
            )
        return True

    def remove_document_from_collection(self, collection_id: str, document_id: str) -> bool:
        with self.conn() as c:
            cursor = c.execute(
                "DELETE FROM collection_documents WHERE collection_id = ? AND document_id = ?",
                (collection_id, document_id),
            )
        return cursor.rowcount > 0

    def collection_document_ids(self, collection_ids: list[str]) -> set[str]:
        """The documents a caller is allowed to see for the given collections."""
        if not collection_ids:
            return set()
        placeholders = ",".join("?" for _ in collection_ids)
        with self.conn() as c:
            rows = c.execute(
                f"SELECT DISTINCT document_id FROM collection_documents "
                f"WHERE collection_id IN ({placeholders})",
                tuple(collection_ids),
            ).fetchall()
        return {row["document_id"] for row in rows}

    def create_ingest_job(self, kind: str, document_id: Optional[str] = None) -> str:
        job_id = f"ing-{uuid.uuid4().hex[:12]}"
        with self.conn() as c:
            c.execute(
                "INSERT INTO ingest_jobs (id, kind, status, started_at, document_id) "
                "VALUES (?, ?, 'running', ?, ?)",
                (job_id, kind, utc_now(), document_id),
            )
        return job_id

    def finish_ingest_job(self, job_id: str, documents: int, chunks: int,
                          errors: list[str], detail: Optional[str] = None,
                          status: str = "completed") -> None:
        with self.conn() as c:
            c.execute(
                """UPDATE ingest_jobs SET status = ?, finished_at = ?, documents = ?,
                          chunks = ?, errors = ?, detail = ? WHERE id = ?""",
                (status, utc_now(), documents, chunks, json.dumps(errors), detail, job_id),
            )

    def close_ingest_jobs_for_document(self, document_id: str, reason: str) -> int:
        """A job must not outlive its document: deleting one closes the run."""
        with self.conn() as c:
            cursor = c.execute(
                """UPDATE ingest_jobs SET status = 'failed', finished_at = ?, errors = ?,
                          detail = ? WHERE document_id = ? AND status = 'running'""",
                (utc_now(), json.dumps([reason]), reason, document_id),
            )
        return cursor.rowcount

    def close_orphaned_ingest_jobs(self, started_before: str) -> int:
        """Close runs left 'running' by an earlier process."""
        with self.conn() as c:
            cursor = c.execute(
                """UPDATE ingest_jobs SET status = 'failed', finished_at = ?, errors = ?,
                          detail = 'Interrupted when the service restarted'
                   WHERE status = 'running' AND started_at < ?""",
                (utc_now(), json.dumps(['interrupted']), started_before),
            )
        return cursor.rowcount

    def list_ingest_jobs(self, limit: int = 10) -> list[dict]:
        with self.conn() as c:
            rows = c.execute(
                "SELECT * FROM ingest_jobs ORDER BY started_at DESC LIMIT ?", (limit,)
            ).fetchall()
        jobs = []
        for row in rows:
            job = dict(row)
            job["errors"] = json.loads(job.get("errors") or "[]")
            jobs.append(job)
        return jobs

    def create_research_job(self, question: str, session_id: Optional[str]) -> str:
        job_id = f"res-{uuid.uuid4().hex[:12]}"
        stamp = utc_now()
        with self.conn() as c:
            c.execute(
                """INSERT INTO research_jobs (id, question, session_id, status, stage, stage_detail,
                                              started_at, updated_at)
                   VALUES (?, ?, ?, 'running', 'planning', 'Decomposing the question', ?, ?)""",
                (job_id, question, session_id, stamp, stamp),
            )
        return job_id

    def update_research_job(self, job_id: str, **fields: Any) -> None:
        allowed = {"status", "stage", "stage_detail", "model", "result_md", "citations", "error", "finished_at"}
        updates = {key: value for key, value in fields.items() if key in allowed}
        if not updates:
            return
        if "citations" in updates and not isinstance(updates["citations"], str):
            updates["citations"] = json.dumps(updates["citations"])
        updates["updated_at"] = utc_now()
        assignments = ", ".join(f"{key} = ?" for key in updates)
        with self.conn() as c:
            c.execute(
                f"UPDATE research_jobs SET {assignments} WHERE id = ?",
                [*updates.values(), job_id],
            )

    def get_research_job(self, job_id: str) -> Optional[dict]:
        with self.conn() as c:
            row = c.execute("SELECT * FROM research_jobs WHERE id = ?", (job_id,)).fetchone()
        if not row:
            return None
        job = dict(row)
        job["citations"] = json.loads(job.get("citations") or "[]")
        return job

    def list_research_jobs(self, limit: int = 10) -> list[dict]:
        with self.conn() as c:
            rows = c.execute(
                "SELECT id, question, status, stage, started_at, finished_at, model, error "
                "FROM research_jobs ORDER BY started_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [dict(row) for row in rows]

    # --------------------------------------------------------------- memory
    def save_memory(self, session_id: str, memory_type: str, content: Any) -> dict:
        with self.conn() as c:
            cursor = c.execute(
                "INSERT INTO memories (session_id, type, content, created_at) VALUES (?, ?, ?, ?)",
                (session_id, memory_type, json.dumps(content), utc_now()),
            )
            memory_id = int(cursor.lastrowid)
        return {"id": memory_id, "session_id": session_id, "type": memory_type,
                "content": content, "created_at": utc_now()}

    def get_memory(self, session_id: str) -> list[dict]:
        with self.conn() as c:
            rows = c.execute(
                "SELECT * FROM memories WHERE session_id = ? ORDER BY id ASC", (session_id,)
            ).fetchall()
        memories = []
        for row in rows:
            memory = dict(row)
            try:
                memory["content"] = json.loads(memory["content"])
            except (json.JSONDecodeError, TypeError):
                pass
            memories.append(memory)
        return memories

    # ------------------------------------------------------------------ meta
    def get_meta(self, key: str) -> Optional[str]:
        with self.conn() as c:
            row = c.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else None

    def set_meta(self, key: str, value: str) -> None:
        with self.conn() as c:
            c.execute(
                "INSERT INTO meta(key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )

    # ----------------------------------------------------------------- stats
    def counts(self) -> dict:
        with self.conn() as c:
            documents = c.execute("SELECT COUNT(*) AS n FROM documents").fetchone()["n"]
            uploads = c.execute("SELECT COUNT(*) AS n FROM documents WHERE dataset = 'upload'").fetchone()["n"]
            sample = c.execute("SELECT COUNT(*) AS n FROM documents WHERE dataset = 'sample'").fetchone()["n"]
            chunks = c.execute("SELECT COUNT(*) AS n FROM chunks").fetchone()["n"]
            queries = c.execute("SELECT COUNT(*) AS n FROM queries").fetchone()["n"]
            sessions = c.execute(
                "SELECT COUNT(DISTINCT session_id) AS n FROM queries WHERE session_id IS NOT NULL AND session_id != ''"
            ).fetchone()["n"]
            indexed_at = c.execute("SELECT MAX(ingested_at) AS ts FROM documents").fetchone()["ts"]
        return {
            "documents": documents,
            "uploads": uploads,
            "sample_documents": sample,
            "chunks": chunks,
            "queries": queries,
            "sessions": sessions,
            "last_indexed_at": indexed_at,
        }

    def stats(self, days: int = 14) -> dict:
        counts = self.counts()
        since = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT00:00:00Z")
        with self.conn() as c:
            per_day = c.execute(
                """SELECT substr(ts, 1, 10) AS day, COUNT(*) AS count,
                          SUM(CASE WHEN status = 'ok' THEN 1 ELSE 0 END) AS ok
                   FROM queries WHERE ts >= ? GROUP BY day ORDER BY day""",
                (since,),
            ).fetchall()
            latencies = [
                row["latency_ms"] for row in c.execute(
                    "SELECT latency_ms FROM queries WHERE status = 'ok' AND latency_ms IS NOT NULL "
                    "ORDER BY id DESC LIMIT 500"
                ).fetchall()
            ]
            models = c.execute(
                "SELECT model, COUNT(*) AS count FROM queries WHERE model IS NOT NULL "
                "GROUP BY model ORDER BY count DESC"
            ).fetchall()
            top_cited = c.execute(
                """SELECT d.id AS id, d.title AS title, d.source_type AS source_type,
                          COUNT(*) AS citations
                   FROM query_citations qc JOIN documents d ON d.id = qc.doc_id
                   GROUP BY d.id ORDER BY citations DESC LIMIT 6"""
            ).fetchall()
            recent = c.execute(
                "SELECT id, ts, question, status, citation_count, latency_ms FROM queries "
                "ORDER BY id DESC LIMIT 6"
            ).fetchall()
        latencies.sort()
        average = round(sum(latencies) / len(latencies)) if latencies else 0
        p95 = latencies[int(len(latencies) * 0.95) - 1] if len(latencies) >= 20 else (latencies[-1] if latencies else 0)
        return {
            **counts,
            "window_days": days,
            "queries_per_day": [dict(row) for row in per_day],
            "average_latency_ms": average,
            "p95_latency_ms": p95,
            "models": [dict(row) for row in models],
            "top_cited_documents": [dict(row) for row in top_cited],
            "recent_queries": [dict(row) for row in recent],
            "source_types": self.source_types(),
            "ingest_jobs": self.list_ingest_jobs(limit=5),
        }

    # ---------------------------------------------------------------- checks
    def health(self) -> dict:
        try:
            with self.conn() as c:
                c.execute("SELECT 1").fetchone()
                fts = c.execute("SELECT count(*) AS n FROM chunks_fts").fetchone()["n"]
            writable = os.access(self.data_dir, os.W_OK)
            return {"database": "ok", "fts_index": "ok", "fts_rows": fts,
                    "writable": writable, "path": self.db_path}
        except Exception as exc:  # pragma: no cover - reported, not raised
            return {"database": "error", "detail": str(exc), "path": self.db_path}
