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

One SQLite file (`DATA_DIR/prodintel.sqlite3`, WAL mode) holds everything: documents,
chunks, the FTS index, vectors, query history, ingestion and research jobs, session
memory. There is no separate vector service to keep in sync.

Startup is additive: `CREATE TABLE IF NOT EXISTS` plus an `INSERT OR IGNORE` schema
version row. Nothing is deleted on boot. When the database holds no documents and
`SEED_ON_STARTUP` is on, the bundled sample corpus is indexed so the app is never
empty.

`Store` is the only module that touches SQL, so replacing SQLite with another engine
means reimplementing that class, not the routes.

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
