# ProdIntel architecture

## What it is

Document intelligence over a private corpus. A team uploads its support tickets, product specs,
meeting notes and release notes, then asks questions and gets answers that cite the exact passages
they came from, with the retrieval measured and the interpretation labelled as interpretation.

The product's whole claim is traceability: every answer points at passages, every passage points at
a document, and nothing is generated from outside the corpus.

## Runtime shape

```
browser (React + Vite, six lazy views)
   │  fetch, JSON, CORS allow-list
   ▼
FastAPI (Render, Docker)  ── middleware: CORS, per-IP windows, instance model ceiling, optional key
   │
   ├─ Retriever  ── lexical BM25 (SQLite FTS5 or Postgres ts_rank_cd)
   │            └─ vector cosine (hashed tokens now; bge-small-en-v1.5 behind a setting)
   │
   ├─ LLM client (Groq, openai/gpt-oss-120b)  ── answers only from the supplied passages
   │
   └─ Store (one interface, two implementations)
        ├─ SQLite   local runs, tests, the sandbox rig
        └─ Postgres Supabase with pgvector, durable, the deployment
```

## The store interface

`app/store.py` (SQLite) and `app/store_pg.py` (Postgres) implement the same methods, and
`tests/test_store_parity.py` fails if they drift. That parity test exists because a SQLite-only
method once shipped and produced a live 500.

Tables: `documents`, `chunks` (with `vec`, and `vec_v2` for the embedding migration), `chunks_fts`,
`queries`, `query_citations`, `memory`, `ingest_jobs`, `collections`, `collection_documents`,
`saved_searches`, `saved_evidence`, `meta`. Every schema change is additive (`ALTER TABLE ... ADD
COLUMN`), applied at boot by guarded migrations, and no migration in this project has ever dropped
or rewritten a column.

## The retrieval path, and why the filters live in it

`Retriever.search(question, …)` takes the collection scope, the date window, the author and tag
filters, and the strategy. Every one of those is applied inside the retrieval loop, not in the
interface, because a filter that lives in the UI is a filter any other caller bypasses. The tests
call the API directly to prove it.

Strategies: `hybrid` (score fusion, shipped), `hybrid_rrf` (rank fusion), `hybrid_norm`
(normalised score fusion), `lexical`, `vector`. All five are measured against the same gold cases
by `POST /api/evals/run?compare=true`, and ROADMAP.md carries the numbers, including the ones that
say the shipped fusion does not beat its lexical half on this corpus.

## The answer path

1. Retrieve up to `top_k` passages (default 6).
2. If nothing matches, return `no_evidence` with an empty citation list and a coverage block that
   says so, rather than asking the model to answer from nothing.
3. Otherwise call the model with the passages as the only evidence, a system prompt that requires
   citing document ids exactly, and a temperature of 0.
4. Normalise the citation shapes models actually produce into `[DOC-ID]`.
5. Record the query, its citations and its coverage.
6. Return the answer with `coverage`: passages retrieved, passages the answer cites, the question's
   own terms present in the passages, the strongest match, and a band. The payload states in words
   that this is not a correctness score, and a test asserts that sentence stays.

## Sharing

`app/sharing.py` holds one function that decides whether a report may be read by a request.
`SharePolicy.mode` is closed by default; the open product decision is whether sharing means signed
expiring links or accounts. The seam takes a session id, a user id and a presented token, so either
answer drops in without touching the routes. The report routes refuse missing and forbidden alike
with one 403 body, so the endpoint cannot enumerate what exists.

## Deployment

Frontend on Vercel from `frontend/`, API on Render from `backend/Dockerfile` (the image bakes the
embedding model so a cold instance never fetches it at boot), Postgres on Supabase, model on Groq.
Push-triggered only. Details, environment variables and rollback are in DEPLOYMENT_REPORT.md.

## Where the seams are

| Seam | File | Why it exists |
| --- | --- | --- |
| Store | `store.py` / `store_pg.py` | two backends, one interface, parity-tested |
| Embedder | `embedding.py` | the shipped hashing and a real model behind one setting |
| Retrieval strategy | `retrieval.py` | so "hybrid" can be measured against its halves |
| Sharing policy | `sharing.py` | the access decision is one function, not scattered checks |
| Limits | `limits.py` | per-IP windows and the instance ceiling in one middleware |
| Coverage | `coverage.py` | the retrieval measure is pure and testable without a model |

## What this architecture deliberately does not do

- No multi-tenant accounts. Part 4 of the directive asks for the simplest secure design; a public
  demo of a sample corpus does not need tenancy, and adding it would put a login in front of every
  visitor.
- No queue service. Ingestion runs on a serial bounded worker inside the process, which is enough
  for one instance and honest about its limits.
- No reranker. There is an evaluation to configure one against, but the measurement says the
  embedding is the weaker term, so the reranker waits.
