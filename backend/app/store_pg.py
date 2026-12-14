"""Postgres + pgvector storage backend.

Same public surface as :class:`app.store.Store`, so the routes do not change when
`DATABASE_URL` is set. Documents, chunks, history, jobs and session memory live in
Postgres; term vectors sit in a `vector(256)` column ranked by pgvector cosine
distance, and lexical ranking uses Postgres full-text search (`ts_rank_cd`) in
place of SQLite's FTS5 BM25.
"""
from __future__ import annotations

import json
import logging
import threading
import uuid
from array import array
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from typing import Any, Iterable, Iterator, Optional

import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from app.store import chunk_text, content_sha, embed, utc_now

logger = logging.getLogger("prodintel.store")

SCHEMA_VERSION = "2"
VECTOR_DIM = 256

SCHEMA_SQL = """
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS documents (
    id           text PRIMARY KEY,
    source_type  text NOT NULL,
    title        text NOT NULL,
    body         text NOT NULL,
    author       text,
    created_at   text,
    tags         jsonb DEFAULT '[]'::jsonb,
    related_ids  jsonb DEFAULT '[]'::jsonb,
    dataset      text NOT NULL DEFAULT 'sample',
    session_id   text,
    content_sha  text,
    char_count   integer DEFAULT 0,
    chunk_count  integer DEFAULT 0,
    ingested_at  text NOT NULL,
    status       text NOT NULL DEFAULT 'indexed',
    version      integer NOT NULL DEFAULT 1,
    updated_at   text
);
ALTER TABLE documents ADD COLUMN IF NOT EXISTS status text NOT NULL DEFAULT 'indexed';
ALTER TABLE documents ADD COLUMN IF NOT EXISTS version integer NOT NULL DEFAULT 1;
ALTER TABLE documents ADD COLUMN IF NOT EXISTS updated_at text;
CREATE INDEX IF NOT EXISTS idx_documents_dataset ON documents(dataset);
CREATE INDEX IF NOT EXISTS idx_documents_source ON documents(source_type);
CREATE INDEX IF NOT EXISTS idx_documents_sha ON documents(content_sha);

CREATE TABLE IF NOT EXISTS chunks (
    id          text PRIMARY KEY,
    doc_id      text NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    idx         integer NOT NULL,
    text        text NOT NULL,
    search_text text NOT NULL DEFAULT '',
    char_start  integer,
    char_end    integer,
    vec         vector(%(dim)s)
);
CREATE INDEX IF NOT EXISTS idx_chunks_doc ON chunks(doc_id);
-- The second vector column, added beside the first so a re-embed never overwrites the vectors a
-- running deployment is still reading. Reads switch only when this column is complete.
ALTER TABLE chunks ADD COLUMN IF NOT EXISTS vec_v2 vector(384);
CREATE INDEX IF NOT EXISTS idx_chunks_fts ON chunks USING gin (to_tsvector('english', search_text));

CREATE TABLE IF NOT EXISTS queries (
    id             bigserial PRIMARY KEY,
    ts             text NOT NULL,
    session_id     text,
    question       text NOT NULL,
    answer         text,
    model          text,
    latency_ms     integer,
    citation_count integer DEFAULT 0,
    status         text NOT NULL DEFAULT 'ok',
    error          text,
    tokens_in      integer,
    tokens_out     integer
);
CREATE INDEX IF NOT EXISTS idx_queries_ts ON queries(ts);

CREATE TABLE IF NOT EXISTS query_citations (
    query_id bigint NOT NULL REFERENCES queries(id) ON DELETE CASCADE,
    doc_id   text NOT NULL,
    rank     integer,
    score    double precision
);

CREATE TABLE IF NOT EXISTS ingest_jobs (
    id          text PRIMARY KEY,
    kind        text NOT NULL,
    status      text NOT NULL,
    started_at  text NOT NULL,
    finished_at text,
    documents   integer DEFAULT 0,
    chunks      integer DEFAULT 0,
    errors      jsonb DEFAULT '[]'::jsonb,
    detail      text
);

CREATE TABLE IF NOT EXISTS research_jobs (
    id           text PRIMARY KEY,
    question     text NOT NULL,
    session_id   text,
    status       text NOT NULL,
    stage        text NOT NULL,
    stage_detail text,
    started_at   text NOT NULL,
    updated_at   text NOT NULL,
    finished_at  text,
    model        text,
    result_md    text,
    citations    jsonb DEFAULT '[]'::jsonb,
    error        text
);

CREATE TABLE IF NOT EXISTS memories (
    id         bigserial PRIMARY KEY,
    session_id text NOT NULL,
    type       text NOT NULL,
    content    jsonb NOT NULL,
    created_at text NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_memories_session ON memories(session_id);

CREATE TABLE IF NOT EXISTS saved_evidence (
    id             text PRIMARY KEY,
    document_id    text NOT NULL,
    document_title text,
    quote          text NOT NULL,
    question       text,
    created_at     text NOT NULL
);

CREATE TABLE IF NOT EXISTS collections (
    id          text PRIMARY KEY,
    name        text NOT NULL,
    description text,
    created_at  text NOT NULL
);

CREATE TABLE IF NOT EXISTS collection_documents (
    collection_id text NOT NULL,
    document_id   text NOT NULL,
    added_at      text NOT NULL,
    PRIMARY KEY (collection_id, document_id)
);
CREATE INDEX IF NOT EXISTS idx_collection_docs_doc ON collection_documents(document_id);

CREATE TABLE IF NOT EXISTS document_versions (
    document_id text NOT NULL,
    version     integer NOT NULL,
    title       text,
    body        text,
    created_at  text NOT NULL,
    PRIMARY KEY (document_id, version)
);

CREATE TABLE IF NOT EXISTS saved_searches (
    id             text PRIMARY KEY,
    name           text NOT NULL,
    question       text NOT NULL,
    source_type    text,
    uploaded_only  boolean DEFAULT false,
    collection_ids jsonb DEFAULT '[]'::jsonb,
    created_at     text NOT NULL
);

-- Added after saved searches shipped, so existing databases get it here too.
ALTER TABLE saved_searches ADD COLUMN IF NOT EXISTS since_days integer;

-- Share links. Only the hash of a token is stored: the token itself is shown once, when
-- it is minted, and cannot be recovered from this table.
CREATE TABLE IF NOT EXISTS share_grants (
    id                 text PRIMARY KEY,
    scope              text NOT NULL,
    target_id          text NOT NULL,
    token_hash         text NOT NULL UNIQUE,
    label              text,
    created_at         text NOT NULL,
    created_by_session text,
    expires_at         text NOT NULL,
    revoked_at         text,
    use_count          integer NOT NULL DEFAULT 0,
    last_used_at       text
);
CREATE INDEX IF NOT EXISTS idx_share_grants_target ON share_grants(scope, target_id);

CREATE TABLE IF NOT EXISTS meta (
    key   text PRIMARY KEY,
    value text
);
"""


def _vector_literal(vec: array) -> str:
    return "[" + ",".join(f"{value:.6f}" for value in vec) + "]"


class PostgresStore:
    """Durable storage for documents, retrieval index and activity."""

    backend = "postgres"

    def __init__(self, database_url: str, chunk_size: int = 900, chunk_overlap: int = 150):
        if not database_url:
            raise ValueError("DATABASE_URL is empty")
        self.database_url = database_url
        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap
        self._lock = threading.RLock()
        self._embedder = None
        self.pool = ConnectionPool(
            conninfo=database_url,
            min_size=1,
            max_size=4,
            timeout=20,
            kwargs={"row_factory": dict_row, "prepare_threshold": None, "autocommit": False},
            open=True,
        )
        self._init_schema()

    @contextmanager
    def conn(self) -> Iterator[psycopg.Connection]:
        # No process-wide lock here. The pool hands each caller its own connection and
        # Postgres serialises the transactions that actually conflict. Holding one global
        # lock across a whole transaction meant a single ingestion stalled every other
        # request in the process for as long as it ran.
        with self.pool.connection() as connection:
            try:
                yield connection
                connection.commit()
            except Exception:
                connection.rollback()
                raise

    def _init_schema(self) -> None:
        with self._lock, self.conn() as c, c.cursor() as cur:
            cur.execute(SCHEMA_SQL % {"dim": VECTOR_DIM})
            try:
                cur.execute(
                    "CREATE INDEX IF NOT EXISTS idx_chunks_vec ON chunks "
                    "USING hnsw (vec vector_cosine_ops)"
                )
            except Exception as exc:  # index is an optimisation, not a requirement
                logger.warning("pgvector HNSW index not created: %s", exc)
            cur.execute(
                "INSERT INTO meta(key, value) VALUES ('schema_version', %s) "
                "ON CONFLICT (key) DO NOTHING",
                (SCHEMA_VERSION,),
            )
            # Additive: jobs gained a document link so a job can be closed with its
            # document instead of running for ever in the activity list.
            cur.execute("ALTER TABLE ingest_jobs ADD COLUMN IF NOT EXISTS document_id text")

    # ------------------------------------------------------------- documents
    def upsert_document(self, doc: dict, dataset: str, session_id: Optional[str] = None,
                        bump_version: bool = True) -> dict:
        doc_id = str(doc["id"]).strip()
        body = str(doc.get("body") or "")
        title = str(doc.get("title") or doc_id)
        tags = [str(tag) for tag in (doc.get("tags") or []) if isinstance(tag, str)]
        chunks = chunk_text(body, self.chunk_size, self.chunk_overlap)
        # Embeddings are pure CPU work, so they are computed before the transaction
        # opens. Doing them inside it kept a database connection busy for the whole
        # run, which is what made an ingest block unrelated requests.
        chunk_rows = []
        for index, (text, start, end) in enumerate(chunks):
            search_text = f"{title}\n{' '.join(tags)}\n{text}"
            chunk_rows.append(
                (f"{doc_id}#{index}", doc_id, index, text, search_text, start, end,
                 _vector_literal(embed(f"{title} {' '.join(tags)} {text}")))
            )
        with self.conn() as c, c.cursor() as cur:
            if bump_version:
                cur.execute("SELECT version, title, body FROM documents WHERE id = %s", (doc_id,))
                previous = cur.fetchone()
                if previous and previous["body"] != body:
                    cur.execute(
                        """INSERT INTO document_versions
                           (document_id, version, title, body, created_at) VALUES (%s, %s, %s, %s, %s)
                           ON CONFLICT (document_id, version) DO UPDATE SET
                             title = EXCLUDED.title, body = EXCLUDED.body,
                             created_at = EXCLUDED.created_at""",
                        (doc_id, previous["version"], previous["title"], previous["body"], utc_now()),
                    )
            cur.execute("DELETE FROM chunks WHERE doc_id = %s", (doc_id,))
            cur.execute(
                """
                INSERT INTO documents (id, source_type, title, body, author, created_at, tags,
                                       related_ids, dataset, session_id, content_sha, char_count,
                                       chunk_count, ingested_at, status, version, updated_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s::jsonb, %s::jsonb, %s, %s, %s, %s, %s, %s,
                        'indexed', 1, %s)
                ON CONFLICT (id) DO UPDATE SET
                    source_type = EXCLUDED.source_type, title = EXCLUDED.title,
                    body = EXCLUDED.body, author = EXCLUDED.author,
                    created_at = EXCLUDED.created_at, tags = EXCLUDED.tags,
                    related_ids = EXCLUDED.related_ids, dataset = EXCLUDED.dataset,
                    session_id = EXCLUDED.session_id, content_sha = EXCLUDED.content_sha,
                    char_count = EXCLUDED.char_count, chunk_count = EXCLUDED.chunk_count,
                    ingested_at = EXCLUDED.ingested_at, status = 'indexed',
                    version = CASE WHEN %s THEN documents.version + 1 ELSE documents.version END,
                    updated_at = EXCLUDED.updated_at
                """,
                (
                    doc_id, str(doc.get("source_type") or "document"), title, body,
                    doc.get("author") or "", doc.get("created_at") or utc_now(),
                    json.dumps(tags), json.dumps(doc.get("related_ids") or []), dataset,
                    session_id, content_sha(body), len(body), len(chunks), utc_now(), utc_now(),
                    bool(bump_version),
                ),
            )
            if chunk_rows:
                cur.executemany(
                    "INSERT INTO chunks (id, doc_id, idx, text, search_text, char_start, "
                    "char_end, vec) VALUES (%s, %s, %s, %s, %s, %s, %s, %s::vector)",
                    chunk_rows,
                )
        return {"id": doc_id, "chunks": len(chunks), "chars": len(body)}

    def find_by_content_sha(self, sha: str) -> Optional[dict]:
        with self.conn() as c, c.cursor() as cur:
            cur.execute(
                "SELECT id, title, source_type FROM documents WHERE content_sha = %s LIMIT 1", (sha,)
            )
            row = cur.fetchone()
        return dict(row) if row else None

    def delete_document(self, doc_id: str) -> bool:
        with self.conn() as c, c.cursor() as cur:
            cur.execute("DELETE FROM documents WHERE id = %s RETURNING id", (doc_id,))
            deleted = cur.fetchone() is not None
        if deleted:
            self.close_ingest_jobs_for_document(doc_id, "Document was deleted")
        return deleted

    def list_document_versions(self, doc_id: str) -> list[dict]:
        with self.conn() as c, c.cursor() as cur:
            cur.execute(
                """SELECT document_id, version, title, length(body) AS characters, created_at
                   FROM document_versions WHERE document_id = %s ORDER BY version DESC""",
                (doc_id,),
            )
            rows = cur.fetchall()
            cur.execute(
                "SELECT version, title, length(body) AS characters FROM documents WHERE id = %s",
                (doc_id,),
            )
            current = cur.fetchone()
        items = [dict(row) for row in rows]
        if current:
            items.insert(0, {"document_id": doc_id, "version": current["version"],
                             "title": current["title"], "characters": current["characters"],
                             "created_at": None, "current": True})
        return items

    def get_document_version(self, doc_id: str, version: int) -> Optional[dict]:
        with self.conn() as c, c.cursor() as cur:
            cur.execute(
                "SELECT id, title, body, version, chunk_count FROM documents WHERE id = %s", (doc_id,)
            )
            current = cur.fetchone()
            if current and current["version"] == version:
                return dict(current)
            cur.execute(
                """SELECT document_id AS id, title, body, version FROM document_versions
                   WHERE document_id = %s AND version = %s""",
                (doc_id, version),
            )
            row = cur.fetchone()
        return dict(row) if row else None

    def set_document_status(self, doc_id: str, status: str) -> bool:
        """Move a document through the ingestion lifecycle.

        States: queued -> processing -> indexed | failed, plus archived.
        """
        with self.conn() as c, c.cursor() as cur:
            cur.execute(
                "UPDATE documents SET status = %s, updated_at = %s WHERE id = %s",
                (status, utc_now(), doc_id),
            )
            return cur.rowcount > 0

    def get_document(self, doc_id: str, include_chunks: bool = False) -> Optional[dict]:
        with self.conn() as c, c.cursor() as cur:
            cur.execute("SELECT * FROM documents WHERE id = %s", (doc_id,))
            row = cur.fetchone()
            if not row:
                return None
            document = dict(row)
            if include_chunks:
                cur.execute(
                    "SELECT idx, text, char_start, char_end FROM chunks WHERE doc_id = %s ORDER BY idx",
                    (doc_id,),
                )
                document["chunks"] = [dict(chunk) for chunk in cur.fetchall()]
        return document

    def list_documents(self, limit: int = 25, offset: int = 0, search: Optional[str] = None,
                       source_type: Optional[str] = None, dataset: Optional[str] = None,
                       session_id: Optional[str] = None, include_archived: bool = False) -> dict:
        where = ["1=1"]
        if not include_archived:
            where.append("status != 'archived'")
        params: list[Any] = []
        if search:
            where.append("(title ILIKE %s OR body ILIKE %s)")
            params.extend([f"%{search}%", f"%{search}%"])
        if source_type:
            where.append("source_type = %s")
            params.append(source_type)
        if dataset:
            where.append("dataset = %s")
            params.append(dataset)
        if session_id:
            where.append("session_id = %s")
            params.append(session_id)
        clause = " AND ".join(where)
        with self.conn() as c, c.cursor() as cur:
            cur.execute(f"SELECT COUNT(*) AS n FROM documents WHERE {clause}", params)
            total = cur.fetchone()["n"]
            cur.execute(
                f"""SELECT id, source_type, title, author, created_at, dataset, session_id,
                           char_count, chunk_count, ingested_at, status, version,
                           substr(body, 1, 240) AS preview
                    FROM documents WHERE {clause}
                    ORDER BY ingested_at DESC, title ASC LIMIT %s OFFSET %s""",
                [*params, limit, offset],
            )
            items = [dict(row) for row in cur.fetchall()]
        return {"total": total, "items": items}

    def source_types(self) -> list[dict]:
        with self.conn() as c, c.cursor() as cur:
            cur.execute(
                "SELECT source_type, COUNT(*) AS count FROM documents GROUP BY source_type "
                "ORDER BY count DESC"
            )
            return [dict(row) for row in cur.fetchall()]

    # ------------------------------------------------------------- retrieval
    def bm25_search(self, terms: list[str], limit: int = 40) -> list[dict]:
        lexemes = [term for term in terms if term.isalnum()][:24]
        if not lexemes:
            return []
        query = " | ".join(lexemes)
        with self.conn() as c, c.cursor() as cur:
            try:
                cur.execute(
                    """
                    SELECT chunk_id, doc_id, score, text, idx FROM (
                        SELECT ch.id AS chunk_id, ch.doc_id AS doc_id, ch.idx AS idx,
                               ch.text AS text,
                               ts_rank_cd(to_tsvector('english', ch.search_text),
                                          to_tsquery('english', %s)) AS score
                        FROM chunks ch
                        WHERE to_tsvector('english', ch.search_text) @@ to_tsquery('english', %s)
                    ) ranked
                    WHERE score > 0
                    ORDER BY score DESC
                    LIMIT %s
                    """,
                    (query, query, limit),
                )
            except Exception as exc:
                logger.warning("full-text query failed: %s", exc)
                return []
            return [dict(row) for row in cur.fetchall()]

    def set_embedder(self, embedder) -> None:
        self._embedder = embedder

    def embedding_state(self) -> dict:
        with self.conn() as c, c.cursor() as cur:
            cur.execute("SELECT COUNT(*) AS n FROM chunks")
            total = cur.fetchone()["n"]
            cur.execute("SELECT COUNT(*) AS n FROM chunks WHERE vec_v2 IS NOT NULL")
            migrated = cur.fetchone()["n"]
            cur.execute("SELECT value FROM meta WHERE key = 'embedding_backend'")
            row = cur.fetchone()
        backend = (row["value"] if row else "") or getattr(self._embedder, "name", "hashed-tokens")
        return {
            "backend": backend,
            "dim": getattr(self._embedder, "dim", 256),
            "chunks": total,
            "migrated": migrated,
            "complete": bool(total) and migrated == total,
        }

    def reembed_chunks(self, embedder, dry_run: bool = True) -> dict:
        state = self.embedding_state()
        if dry_run:
            return {"dry_run": True, "would_embed": state["chunks"], "already": state["migrated"],
                    "backend": getattr(embedder, "name", "unknown"),
                    "dim": getattr(embedder, "dim", 0), "complete": state["complete"]}
        with self.conn() as c, c.cursor() as cur:
            cur.execute("SELECT id, text FROM chunks")
            rows = cur.fetchall()
            for row in rows:
                vector = embedder.embed(row["text"])
                cur.execute("UPDATE chunks SET vec_v2 = %s::vector WHERE id = %s",
                            (_vector_literal(vector), row["id"]))
            cur.execute("INSERT INTO meta(key, value) VALUES ('embedding_backend', %s) "
                        "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value",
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
        literal = _vector_literal(query_vec)
        with self.conn() as c, c.cursor() as cur:
            cur.execute(
                """
                SELECT id AS chunk_id, doc_id, idx, text,
                       1 - ({column} <=> %s::vector) AS score
                FROM chunks WHERE {column} IS NOT NULL
                ORDER BY {column} <=> %s::vector LIMIT %s
                """.format(column=column),
                (literal, literal, limit),
            )
            rows = [dict(row) for row in cur.fetchall()]
        return [row for row in rows if (row["score"] or 0) > 0.05]

    def documents_by_ids(self, ids: Iterable[str]) -> dict[str, dict]:
        ids = [i for i in dict.fromkeys(ids) if i]
        if not ids:
            return {}
        with self.conn() as c, c.cursor() as cur:
            cur.execute("SELECT * FROM documents WHERE id = ANY(%s)", (ids,))
            return {row["id"]: dict(row) for row in cur.fetchall()}

    def related_documents(self, doc_id: str, limit: int = 3) -> list[dict]:
        document = self.get_document(doc_id)
        if not document:
            return []
        found: dict[str, dict] = {}
        tags = [tag for tag in (document.get("tags") or []) if isinstance(tag, str)]
        with self.conn() as c, c.cursor() as cur:
            for tag in tags:
                cur.execute(
                    "SELECT id, title, source_type, dataset FROM documents "
                    "WHERE id <> %s AND tags @> %s::jsonb LIMIT %s",
                    (doc_id, json.dumps([tag]), limit),
                )
                for row in cur.fetchall():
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
    def record_query(self, question: str, session_id: Optional[str], answer: Optional[str],
                     model: Optional[str], latency_ms: int, citations: list[dict],
                     status: str = "ok", error: Optional[str] = None,
                     tokens_in: Optional[int] = None, tokens_out: Optional[int] = None) -> int:
        with self.conn() as c, c.cursor() as cur:
            cur.execute(
                """INSERT INTO queries (ts, session_id, question, answer, model, latency_ms,
                                        citation_count, status, error, tokens_in, tokens_out)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
                (utc_now(), session_id, question, answer, model, latency_ms, len(citations),
                 status, error, tokens_in, tokens_out),
            )
            query_id = cur.fetchone()["id"]
            for rank, citation in enumerate(citations):
                cur.execute(
                    "INSERT INTO query_citations (query_id, doc_id, rank, score) "
                    "VALUES (%s, %s, %s, %s)",
                    (query_id, citation.get("id"), rank, float(citation.get("score") or 0.0)),
                )
        return int(query_id)

    def get_query(self, query_id: int) -> Optional[dict]:
        with self.conn() as c, c.cursor() as cur:
            cur.execute(
                """SELECT id, ts, session_id, question, answer, model, latency_ms,
                          citation_count, status, error
                   FROM queries WHERE id = %s""",
                (query_id,),
            )
            row = cur.fetchone()
        return dict(row) if row else None

    def list_history(self, limit: int = 25, offset: int = 0, session_id: Optional[str] = None,
                     search: Optional[str] = None) -> dict:
        where = ["1=1"]
        params: list[Any] = []
        if session_id:
            where.append("session_id = %s")
            params.append(session_id)
        if search:
            where.append("(question ILIKE %s OR answer ILIKE %s)")
            params.extend([f"%{search}%", f"%{search}%"])
        clause = " AND ".join(where)
        with self.conn() as c, c.cursor() as cur:
            cur.execute(f"SELECT COUNT(*) AS n FROM queries WHERE {clause}", params)
            total = cur.fetchone()["n"]
            cur.execute(
                f"""SELECT id, ts, session_id, question, answer, model, latency_ms,
                           citation_count, status, error
                    FROM queries WHERE {clause} ORDER BY id DESC LIMIT %s OFFSET %s""",
                [*params, limit, offset],
            )
            items = [dict(row) for row in cur.fetchall()]
        return {"total": total, "items": items}

    def delete_history(self, query_id: Optional[int] = None) -> int:
        with self.conn() as c, c.cursor() as cur:
            if query_id is None:
                cur.execute("DELETE FROM queries")
            else:
                cur.execute("DELETE FROM queries WHERE id = %s", (query_id,))
            return cur.rowcount

    # ------------------------------------------------------------------ jobs


    # ------------------------------------------------------- saved searches
    def create_saved_search(self, name: str, question: str, source_type: Optional[str] = None,
                            uploaded_only: bool = False,
                            collection_ids: Optional[list[str]] = None,
                            since_days: Optional[int] = None) -> dict:
        search_id = f"ss-{uuid.uuid4().hex[:10]}"
        stamp = utc_now()
        ids = collection_ids or []
        with self.conn() as c, c.cursor() as cur:
            cur.execute(
                """INSERT INTO saved_searches
                   (id, name, question, source_type, uploaded_only, collection_ids, since_days, created_at)
                   VALUES (%s, %s, %s, %s, %s, %s::jsonb, %s, %s)""",
                (search_id, name, question, source_type, bool(uploaded_only),
                 json.dumps(ids), since_days, stamp),
            )
        return {"id": search_id, "name": name, "question": question, "source_type": source_type,
                "uploaded_only": bool(uploaded_only), "collection_ids": ids,
                "since_days": since_days, "created_at": stamp}

    def list_saved_searches(self) -> list[dict]:
        with self.conn() as c, c.cursor() as cur:
            cur.execute("SELECT * FROM saved_searches ORDER BY created_at DESC")
            return [dict(row) for row in cur.fetchall()]

    def delete_saved_search(self, search_id: str) -> bool:
        with self.conn() as c, c.cursor() as cur:
            cur.execute("DELETE FROM saved_searches WHERE id = %s RETURNING id", (search_id,))
            return cur.fetchone() is not None

    # ------------------------------------------------------- saved evidence
    def create_saved_evidence(self, document_id: str, quote: str,
                              document_title: Optional[str] = None,
                              question: Optional[str] = None) -> dict:
        evidence_id = f"ev-{uuid.uuid4().hex[:10]}"
        stamp = utc_now()
        with self.conn() as c, c.cursor() as cur:
            cur.execute(
                """INSERT INTO saved_evidence
                   (id, document_id, document_title, quote, question, created_at)
                   VALUES (%s, %s, %s, %s, %s, %s)""",
                (evidence_id, document_id, document_title, quote, question, stamp),
            )
        return {"id": evidence_id, "document_id": document_id,
                "document_title": document_title, "quote": quote,
                "question": question, "created_at": stamp}

    def list_saved_evidence(self) -> list[dict]:
        with self.conn() as c, c.cursor() as cur:
            cur.execute("SELECT * FROM saved_evidence ORDER BY created_at DESC")
            return [dict(row) for row in cur.fetchall()]

    # ---------------------------------------------------------- share grants
    SHARE_PUBLIC_COLUMNS = (
        "id, scope, target_id, label, created_at, created_by_session, "
        "expires_at, revoked_at, use_count, last_used_at"
    )

    def create_share_grant(self, scope: str, target_id: str, token_hash: str,
                           expires_at: str, label: Optional[str] = None,
                           created_by_session: Optional[str] = None) -> dict:
        grant_id = f"shg-{uuid.uuid4().hex[:12]}"
        stamp = utc_now()
        with self.conn() as c, c.cursor() as cur:
            cur.execute(
                """INSERT INTO share_grants
                   (id, scope, target_id, token_hash, label, created_at,
                    created_by_session, expires_at)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s)""",
                (grant_id, scope, target_id, token_hash, label, stamp,
                 created_by_session, expires_at),
            )
        return self.get_share_grant(grant_id)

    def get_share_grant(self, grant_id: str, include_hash: bool = False) -> Optional[dict]:
        columns = "*" if include_hash else self.SHARE_PUBLIC_COLUMNS
        with self.conn() as c, c.cursor() as cur:
            cur.execute(f"SELECT {columns} FROM share_grants WHERE id = %s", (grant_id,))
            row = cur.fetchone()
        return dict(row) if row else None

    def find_share_grant_by_token_hash(self, token_hash: str) -> Optional[dict]:
        with self.conn() as c, c.cursor() as cur:
            cur.execute(
                f"SELECT {self.SHARE_PUBLIC_COLUMNS} FROM share_grants WHERE token_hash = %s",
                (token_hash,),
            )
            row = cur.fetchone()
        return dict(row) if row else None

    def list_share_grants(self, scope: Optional[str] = None,
                          target_id: Optional[str] = None,
                          include_hash: bool = False) -> list[dict]:
        columns = "*" if include_hash else self.SHARE_PUBLIC_COLUMNS
        sql = f"SELECT {columns} FROM share_grants"
        clauses, params = [], []
        if scope:
            clauses.append("scope = %s")
            params.append(scope)
        if target_id:
            clauses.append("target_id = %s")
            params.append(target_id)
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY created_at DESC"
        with self.conn() as c, c.cursor() as cur:
            cur.execute(sql, tuple(params))
            return [dict(row) for row in cur.fetchall()]

    def touch_share_grant(self, grant_id: str) -> None:
        with self.conn() as c, c.cursor() as cur:
            cur.execute(
                "UPDATE share_grants SET use_count = use_count + 1, last_used_at = %s WHERE id = %s",
                (utc_now(), grant_id),
            )

    def revoke_share_grant(self, grant_id: str) -> bool:
        with self.conn() as c, c.cursor() as cur:
            cur.execute(
                "UPDATE share_grants SET revoked_at = %s WHERE id = %s AND revoked_at IS NULL",
                (utc_now(), grant_id),
            )
            return cur.rowcount > 0

    def delete_saved_evidence(self, evidence_id: str) -> bool:
        with self.conn() as c, c.cursor() as cur:
            cur.execute("DELETE FROM saved_evidence WHERE id = %s RETURNING id", (evidence_id,))
            return cur.fetchone() is not None

    # ----------------------------------------------------------- collections
    def create_collection(self, name: str, description: Optional[str] = None) -> dict:
        collection_id = f"col-{uuid.uuid4().hex[:10]}"
        stamp = utc_now()
        with self.conn() as c, c.cursor() as cur:
            cur.execute(
                "INSERT INTO collections (id, name, description, created_at) VALUES (%s, %s, %s, %s)",
                (collection_id, name, description, stamp),
            )
        return {"id": collection_id, "name": name, "description": description,
                "created_at": stamp, "document_count": 0}

    def list_collections(self) -> list[dict]:
        with self.conn() as c, c.cursor() as cur:
            cur.execute(
                """SELECT c.*, (SELECT count(*) FROM collection_documents cd
                                 WHERE cd.collection_id = c.id) AS document_count
                   FROM collections c ORDER BY c.created_at DESC"""
            )
            return [dict(row) for row in cur.fetchall()]

    def get_collection(self, collection_id: str) -> Optional[dict]:
        with self.conn() as c, c.cursor() as cur:
            cur.execute("SELECT * FROM collections WHERE id = %s", (collection_id,))
            row = cur.fetchone()
            if not row:
                return None
            collection = dict(row)
            cur.execute(
                """SELECT d.id, d.title, d.source_type, d.status, cd.added_at
                   FROM collection_documents cd JOIN documents d ON d.id = cd.document_id
                   WHERE cd.collection_id = %s ORDER BY cd.added_at""",
                (collection_id,),
            )
            collection["documents"] = [dict(item) for item in cur.fetchall()]
            collection["document_count"] = len(collection["documents"])
            return collection

    def delete_collection(self, collection_id: str) -> bool:
        with self.conn() as c, c.cursor() as cur:
            cur.execute("DELETE FROM collection_documents WHERE collection_id = %s", (collection_id,))
            cur.execute("DELETE FROM collections WHERE id = %s RETURNING id", (collection_id,))
            return cur.fetchone() is not None

    def add_document_to_collection(self, collection_id: str, document_id: str) -> bool:
        with self.conn() as c, c.cursor() as cur:
            cur.execute("SELECT 1 FROM collections WHERE id = %s", (collection_id,))
            if not cur.fetchone():
                return False
            cur.execute("SELECT 1 FROM documents WHERE id = %s", (document_id,))
            if not cur.fetchone():
                return False
            cur.execute(
                """INSERT INTO collection_documents (collection_id, document_id, added_at)
                   VALUES (%s, %s, %s) ON CONFLICT DO NOTHING""",
                (collection_id, document_id, utc_now()),
            )
            return True

    def remove_document_from_collection(self, collection_id: str, document_id: str) -> bool:
        with self.conn() as c, c.cursor() as cur:
            cur.execute(
                "DELETE FROM collection_documents WHERE collection_id = %s AND document_id = %s",
                (collection_id, document_id),
            )
            return cur.rowcount > 0

    def collection_document_ids(self, collection_ids: list[str]) -> set[str]:
        """The documents a caller is allowed to see for the given collections."""
        if not collection_ids:
            return set()
        with self.conn() as c, c.cursor() as cur:
            cur.execute(
                "SELECT DISTINCT document_id FROM collection_documents WHERE collection_id = ANY(%s)",
                (collection_ids,),
            )
            return {row["document_id"] for row in cur.fetchall()}

    def create_ingest_job(self, kind: str, document_id: Optional[str] = None) -> str:
        job_id = f"ing-{uuid.uuid4().hex[:12]}"
        with self.conn() as c, c.cursor() as cur:
            cur.execute(
                "INSERT INTO ingest_jobs (id, kind, status, started_at, document_id) "
                "VALUES (%s, %s, 'running', %s, %s)",
                (job_id, kind, utc_now(), document_id),
            )
        return job_id

    def close_ingest_jobs_for_document(self, document_id: str, reason: str) -> int:
        """A job must not outlive its document: deleting one closes the run."""
        with self.conn() as c, c.cursor() as cur:
            cur.execute(
                """UPDATE ingest_jobs SET status = 'failed', finished_at = %s,
                          errors = %s::jsonb, detail = %s
                   WHERE document_id = %s AND status = 'running'""",
                (utc_now(), json.dumps([reason]), reason, document_id),
            )
            return cur.rowcount

    def close_orphaned_ingest_jobs(self, started_before: str) -> int:
        """Close runs left 'running' by an earlier process. Nothing in a fresh process
        can be running a job that started before it booted."""
        with self.conn() as c, c.cursor() as cur:
            cur.execute(
                """UPDATE ingest_jobs SET status = 'failed', finished_at = %s,
                          errors = %s::jsonb, detail = 'Interrupted when the service restarted'
                   WHERE status = 'running' AND started_at < %s""",
                (utc_now(), json.dumps(['interrupted']), started_before),
            )
            return cur.rowcount

    def finish_ingest_job(self, job_id: str, documents: int, chunks: int, errors: list[str],
                          detail: Optional[str] = None, status: str = "completed") -> None:
        with self.conn() as c, c.cursor() as cur:
            cur.execute(
                """UPDATE ingest_jobs SET status = %s, finished_at = %s, documents = %s,
                          chunks = %s, errors = %s::jsonb, detail = %s WHERE id = %s""",
                (status, utc_now(), documents, chunks, json.dumps(errors), detail, job_id),
            )

    def list_ingest_jobs(self, limit: int = 10) -> list[dict]:
        with self.conn() as c, c.cursor() as cur:
            cur.execute("SELECT * FROM ingest_jobs ORDER BY started_at DESC LIMIT %s", (limit,))
            return [dict(row) for row in cur.fetchall()]

    def create_research_job(self, question: str, session_id: Optional[str]) -> str:
        job_id = f"res-{uuid.uuid4().hex[:12]}"
        stamp = utc_now()
        with self.conn() as c, c.cursor() as cur:
            cur.execute(
                """INSERT INTO research_jobs (id, question, session_id, status, stage,
                                              stage_detail, started_at, updated_at)
                   VALUES (%s, %s, %s, 'running', 'planning', 'Decomposing the question', %s, %s)""",
                (job_id, question, session_id, stamp, stamp),
            )
        return job_id

    def update_research_job(self, job_id: str, **fields: Any) -> None:
        allowed = {"status", "stage", "stage_detail", "model", "result_md", "citations", "error",
                   "finished_at"}
        updates = {key: value for key, value in fields.items() if key in allowed}
        if not updates:
            return
        if "citations" in updates and not isinstance(updates["citations"], str):
            updates["citations"] = json.dumps(updates["citations"])
        updates["updated_at"] = utc_now()
        assignments = ", ".join(
            f"{key} = %s::jsonb" if key == "citations" else f"{key} = %s" for key in updates
        )
        with self.conn() as c, c.cursor() as cur:
            cur.execute(f"UPDATE research_jobs SET {assignments} WHERE id = %s",
                        [*updates.values(), job_id])

    def get_research_job(self, job_id: str) -> Optional[dict]:
        with self.conn() as c, c.cursor() as cur:
            cur.execute("SELECT * FROM research_jobs WHERE id = %s", (job_id,))
            row = cur.fetchone()
        return dict(row) if row else None

    def list_research_jobs(self, limit: int = 10) -> list[dict]:
        with self.conn() as c, c.cursor() as cur:
            cur.execute(
                "SELECT id, question, status, stage, started_at, finished_at, model, error "
                "FROM research_jobs ORDER BY started_at DESC LIMIT %s",
                (limit,),
            )
            return [dict(row) for row in cur.fetchall()]

    # --------------------------------------------------------------- memory
    def save_memory(self, session_id: str, memory_type: str, content: Any) -> dict:
        with self.conn() as c, c.cursor() as cur:
            cur.execute(
                "INSERT INTO memories (session_id, type, content, created_at) "
                "VALUES (%s, %s, %s::jsonb, %s) RETURNING id, created_at",
                (session_id, memory_type, json.dumps(content), utc_now()),
            )
            row = cur.fetchone()
        return {"id": row["id"], "session_id": session_id, "type": memory_type,
                "content": content, "created_at": row["created_at"]}

    def get_memory(self, session_id: str) -> list[dict]:
        with self.conn() as c, c.cursor() as cur:
            cur.execute("SELECT * FROM memories WHERE session_id = %s ORDER BY id ASC",
                        (session_id,))
            return [dict(row) for row in cur.fetchall()]

    # ------------------------------------------------------------------ meta
    def get_meta(self, key: str) -> Optional[str]:
        with self.conn() as c, c.cursor() as cur:
            cur.execute("SELECT value FROM meta WHERE key = %s", (key,))
            row = cur.fetchone()
        return row["value"] if row else None

    def set_meta(self, key: str, value: str) -> None:
        with self.conn() as c, c.cursor() as cur:
            cur.execute(
                "INSERT INTO meta(key, value) VALUES (%s, %s) "
                "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value",
                (key, value),
            )

    # ----------------------------------------------------------------- stats
    def counts(self) -> dict:
        with self.conn() as c, c.cursor() as cur:
            cur.execute(
                """SELECT COUNT(*) AS documents,
                          COUNT(*) FILTER (WHERE dataset = 'upload') AS uploads,
                          COUNT(*) FILTER (WHERE dataset = 'sample') AS sample_documents,
                          MAX(ingested_at) AS last_indexed_at
                   FROM documents"""
            )
            row = dict(cur.fetchone())
            cur.execute("SELECT COUNT(*) AS n FROM chunks")
            row["chunks"] = cur.fetchone()["n"]
            cur.execute("SELECT COUNT(*) AS n FROM queries")
            row["queries"] = cur.fetchone()["n"]
            cur.execute(
                "SELECT COUNT(DISTINCT session_id) AS n FROM queries "
                "WHERE session_id IS NOT NULL AND session_id <> ''"
            )
            row["sessions"] = cur.fetchone()["n"]
        return row

    def stats(self, days: int = 14) -> dict:
        counts = self.counts()
        since = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT00:00:00Z")
        with self.conn() as c, c.cursor() as cur:
            cur.execute(
                """SELECT substr(ts, 1, 10) AS day, COUNT(*) AS count,
                          COUNT(*) FILTER (WHERE status = 'ok') AS ok
                   FROM queries WHERE ts >= %s GROUP BY day ORDER BY day""",
                (since,),
            )
            per_day = [dict(row) for row in cur.fetchall()]
            cur.execute(
                "SELECT latency_ms FROM queries WHERE status = 'ok' AND latency_ms IS NOT NULL "
                "ORDER BY id DESC LIMIT 500"
            )
            latencies = sorted(row["latency_ms"] for row in cur.fetchall())
            cur.execute(
                "SELECT model, COUNT(*) AS count FROM queries WHERE model IS NOT NULL "
                "GROUP BY model ORDER BY count DESC"
            )
            models = [dict(row) for row in cur.fetchall()]
            cur.execute(
                """SELECT d.id AS id, d.title AS title, d.source_type AS source_type,
                          COUNT(*) AS citations
                   FROM query_citations qc JOIN documents d ON d.id = qc.doc_id
                   GROUP BY d.id, d.title, d.source_type ORDER BY citations DESC LIMIT 6"""
            )
            top_cited = [dict(row) for row in cur.fetchall()]
            cur.execute(
                "SELECT id, ts, question, status, citation_count, latency_ms FROM queries "
                "ORDER BY id DESC LIMIT 6"
            )
            recent = [dict(row) for row in cur.fetchall()]
        average = round(sum(latencies) / len(latencies)) if latencies else 0
        p95 = (latencies[int(len(latencies) * 0.95) - 1] if len(latencies) >= 20
               else (latencies[-1] if latencies else 0))
        return {
            **counts, "window_days": days, "queries_per_day": per_day,
            "average_latency_ms": average, "p95_latency_ms": p95, "models": models,
            "top_cited_documents": top_cited, "recent_queries": recent,
            "source_types": self.source_types(), "ingest_jobs": self.list_ingest_jobs(limit=5),
        }

    # ---------------------------------------------------------------- checks
    def health(self) -> dict:
        try:
            with self.conn() as c, c.cursor() as cur:
                cur.execute("SELECT COUNT(*) AS n FROM chunks")
                chunks = cur.fetchone()["n"]
                cur.execute("SELECT extversion FROM pg_extension WHERE extname = 'vector'")
                row = cur.fetchone()
            return {"database": "ok", "fts_index": "ok", "fts_rows": chunks, "writable": True,
                    "backend": "postgres", "pgvector": row["extversion"] if row else None}
        except Exception as exc:
            return {"database": "error", "detail": str(exc), "backend": "postgres"}


def build_store(settings):
    """Pick the backend the environment asks for."""
    if settings.database_url:
        return PostgresStore(settings.database_url, settings.chunk_size, settings.chunk_overlap)
    from app.store import Store
    return Store(settings.data_dir, settings.chunk_size, settings.chunk_overlap)
