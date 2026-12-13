# Architecture

## Request path

```
browser (React)  ──fetch──▶  FastAPI  ──▶  Store (SQLite)          ──▶  Groq chat completions
                              │            ├ documents / chunks
                              │            ├ chunks_fts  (FTS5, BM25)
                              │            ├ chunks.vec  (hashed term vectors)
                              │            └ queries, jobs, memories
                              └──▶ Retriever (BM25 + vectors, weighted fusion)
```

A question goes through four steps:

1. **Tokenise** the question, dropping stopwords.
2. **Retrieve** twice: BM25 over `chunks_fts`, and cosine similarity over stored
   term vectors. Scores are normalised and fused (`0.65` lexical, `0.35` vector).
   A question that mentions a document id always surfaces that document.
3. **Gate.** If there is no lexical hit and the best vector score is below `0.30`,
   the request returns `status: "no_evidence"` and no model call is made.
4. **Answer.** One Groq call with the retrieved passages as the only context. The
   response carries the model name, token usage, latency and citations.

## Storage

Two interchangeable backends, chosen by `DATABASE_URL`:

* **SQLite** (default, local development): one file (`DATA_DIR/prodintel.sqlite3`, WAL
  mode) holds documents, chunks, the FTS5 index, vectors, history, jobs and memory.
* **Postgres + pgvector** (`app/store_pg.py`): the same tables in Postgres, lexical
  ranking through `ts_rank_cd` over a GIN-indexed `tsvector`, and term vectors in a
  `vector(256)` column ranked by cosine distance. The schema is created on connect.

There is no separate vector service to keep in sync in either case.

Startup is additive: `CREATE TABLE IF NOT EXISTS` plus an `INSERT OR IGNORE` schema
version row. Nothing is deleted on boot. When the database holds no documents and
`SEED_ON_STARTUP` is on, the bundled sample corpus is indexed so the app is never
empty.

`app/store.py` and `app/store_pg.py` are the only modules that touch SQL. Both expose
the same methods, and `build_store()` picks one, so the routes never know which backend
is live.

## Model selection

`app/llm.py` asks Groq which models the key can list, filters out audio, TTS and
guardrail models, then picks the first entry from `GROQ_MODEL_PREFERENCE` that is
present. A pinned `GROQ_MODEL` wins when it is available. A `404 model_not_found`
response invalidates the cache and retries once with a re-resolved model. Errors map
to explicit API responses (`invalid_api_key`, `rate_limited`, `llm_timeout`,
`model_unavailable`), and a failed answer still returns the evidence that was found.

## Jobs

Ingestion is synchronous and writes an `ingest_jobs` row with real counts and timings.
Research runs in a background thread: `POST /api/research` returns a job id, the
pipeline writes `stage` and `stage_detail` as each of the five stages starts, and the
dashboard polls `GET /api/research/{id}`. Progress in the UI is the API's state.

## Frontend

A single-page React app with hash routing (`#/ask`, `#/knowledge`, …). State lives in
the view that owns it; there is no global store. The design system is plain CSS with
custom properties in `src/styles/app.css`. Charts are inline SVG built from the API's
numbers, so an empty window renders an empty state rather than a placeholder shape.
Every fetch surfaces loading skeletons, an error state with the API's message and
error code, and a retry action.

## Document lifecycle and versioning

`documents.status` moves through `queued` (row created, chunks not written yet), `processing`, `indexed`
and `failed`, plus `archived`, which removes a document from the default listing while keeping its row and
chunks for audit. Uploads at or above `BACKGROUND_INGEST_KB` (default 256 KB) are queued and indexed by a
background task so a large file does not hold the request open; smaller uploads are indexed inline.

`documents.version` counts successful index completions, not row writes: a document is version 1 when it is
first indexed, stays at 1 when a queued placeholder completes, and increments only when an already-indexed
document is explicitly re-indexed through `POST /api/documents/{id}/reindex`. That rule exists so the number
in the UI means "how many times has this evidence been re-indexed", not "how many rows have been written".
