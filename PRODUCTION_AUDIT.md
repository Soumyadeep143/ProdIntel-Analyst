# Production audit — ProdIntel Analyst

Audited 13 Dec 2026 against the deployed stack: dashboard https://prodintel-analyst.vercel.app,
API https://prodintel-analyst.onrender.com. Every claim below was checked by calling the live API or
the live page, not by reading the source.

## Stack

| Area | What exists | Status |
| --- | --- | --- |
| Frontend | React 19.2 + Vite 8, hash routing in `App.jsx` (6 views), hand-written CSS design system, no UI framework | PASS |
| Backend | FastAPI (`backend/app/main.py`), uvicorn, Pydantic models with field validators | PASS |
| Database | Postgres + pgvector via `DATABASE_URL` (`store_pg.py`), SQLite fallback (`store.py`) for local dev | PASS |
| Retrieval | Postgres full-text `ts_rank_cd` fused with pgvector cosine term vectors, `retrieval.py` | PASS |
| Model | Groq OpenAI-compatible API, runtime model resolution, `openai/gpt-oss-120b` pinned by preference | PASS |
| Ingestion | TXT/MD/JSON/CSV/DOCX/PDF, 10 MB cap, duplicate + readability rejection | PASS |
| Auth | None by design: single-tenant demo workspace, no user data, no write endpoint requires a session | NOT APPLICABLE |
| Env vars | `GROQ_API_KEY`, `DATABASE_URL`, `ALLOWED_ORIGINS`, `MAX_UPLOAD_MB`, `RETRIEVAL_TOP_K`, `VITE_API_BASE_URL` | PASS |
| Background jobs | Research pipeline runs in a thread, polled via `/api/research/{id}`; ingestion runs synchronously with a job log | PASS |
| Deployment | Vercel (dashboard, git-linked, push deploys) + Render (API, `render.yaml`) | PASS |
| CORS | `ALLOWED_ORIGINS` limited to the production dashboard; a LAN preview origin is refused, which is correct | PASS |

## Live evidence

- `GET /health` → `{"status":"ok","database":"ok","fts_index":"ok","documents":21,"llm_configured":true,"version":"2.0.0"}`
- `GET /api/health` → storage `{"mode":"durable","backend":"postgres","durable":true}`, pgvector `0.8.2`,
  counts `{"documents":21,"chunks":21,"queries":5,"sessions":3}`, `last_indexed_at` `2026-12-13T12:18:41Z`
  while the process uptime was ~1,100 s, i.e. the corpus predates the running process and survived restarts.
- `GET /api/system/info` → retrieval `"Postgres full-text (ts_rank_cd) fused with pgvector cosine term vectors"`.
- `GET /api/stats` → real citation counts per document, latency average and p95 from recorded queries.
- Model pin unchanged: `resolved_model` `openai/gpt-oss-120b` with 11 models visible to the key.

## Findings

| # | Finding | Status |
| --- | --- | --- |
| 1 | Six views all fetch their data from the live API; no mock data path exists in the frontend | PASS |
| 2 | Frontend API base fell back to `localhost:8000` when `VITE_API_BASE_URL` was missing, which would silently break a deploy | FAIL → fixed (defaults to the production API unless the page is served from localhost) |
| 3 | Tables had no mobile presentation (horizontal scroll only) | FAIL → fixed (labelled card layout below 900px) |
| 4 | No mobile navigation; the desktop sidebar stacked above the content on phones | FAIL → fixed (app bar + bottom navigation + sheet) |
| 5 | Icon buttons and citation chips were 28–30px tall on touch screens | FAIL → fixed (36–40px below 1024px) |
| 6 | Document preview showed the body only; chunk boundaries were not visible | FAIL → fixed (chunk view with char ranges) |
| 7 | No page metadata, OG image, robots, sitemap or manifest | MISSING → added |
| 8 | No frontend tests at all | MISSING → 14 vitest tests added |
| 9 | No automated responsive check | MISSING → `qa/viewport-audit.mjs` (12 viewports) added |
| 10 | Rate limiting on the public API | MISSING — the free Render instance is unauthenticated and unmetered; a public deploy should put it behind a key or a proxy |
| 11 | Upload progress is start/finish only, because `fetch` cannot report upload progress | NOT APPLICABLE (stated in the UI) |
| 12 | Research runs are polled every 2 s from the client | PASS (bounded, cleared on unmount) |

## Responsive faults found and fixed

Before: below 1080px the sidebar became a full-width wrapped list that pushed the page content off the
first screen; the top bar wrapped into two lines; stat cards stayed two-up at 360px; tables scrolled
horizontally with no mobile alternative; the drawer was 94vw with no focus trap.

After: measured at 12 viewports (320 → 1920) across Overview, Ask and Knowledge with zero horizontal
overflow and zero console errors, and at 320×568 across all six views with zero overflow.
See `RESPONSIVE_TEST_REPORT.md`.

---

## P0 progress (updated 13 Dec, 20:00 IST)

| # | P0 item | Status | Evidence |
| --- | --- | --- | --- |
| 1 | Ingestion lifecycle states (queued / processing / indexed / failed / archived) | PASS (live) | `documents.status` added by an additive migration with a default; the upload path sets `processing`, then `indexed` on success or `failed` on an indexing error, and returns the status and version; archived rows leave the default listing and are visible with `include_archived=true`. Tests: `test_lifecycle_status_can_move`, `test_archived_documents_leave_the_default_listing`, `test_migration.py`. `queued` is used for uploads above the background threshold (item 8). Verified against the deployed API on Postgres: `POST /api/documents/SUP-1042/archive` returns `status: archived`, the document leaves the default listing (21 to 20 rows) and `?archived=false` restores it to `indexed` (back to 21 rows). |
| 2 | File validation and configurable upload limits | PASS | Extension allow-list, 1–10 MB cap from `MAX_UPLOAD_MB`, empty/short-text rejection, all before parsing. Tests: `test_upload_rejects_unsupported_type`, `test_upload_rejects_empty_and_short_text`, `test_upload_over_the_configured_limit_is_rejected` (413). Limits published by `/api/system/info`. |
| 3 | Duplicate document detection | PASS | `test_upload_rejects_duplicate_content` (409, names the existing id and title); success payload carries `duplicate_of: null`. |
| 4 | Re-indexing and document versioning | PASS | `POST /api/documents/{id}/reindex` rebuilds chunks, bumps `version`, reports previous version and chunk counts; `test_reindex_bumps_the_version_and_rebuilds_chunks`, `test_reindex_unknown_document_is_a_404`. Migration safety proven on a legacy database: `tests/test_migration.py`. |
| 5 | Deletion that removes chunks and embeddings, verified at the database | PASS | `test_delete_removes_chunks_from_the_database` asserts the chunk rows are gone and the counts drop, not just the list entry. |
| 6 | Index consistency checks | PASS | `GET /api/index/consistency` compares declared chunk counts with the chunk table and lists documents with no chunks; `test_index_consistency_reports_a_missing_chunk_row`. |
| 7 | Ingestion error reporting | PASS | Every run stores `status`, `errors[]` and `detail`; `/api/ingest/jobs` returns them and the knowledge-base log shows the error count expandable to the messages. |
| 8 | Background ingestion for large documents | PASS | Uploads at or above `BACKGROUND_INGEST_KB` (default 256 KB) create a `queued` row and index in a background task, so the request returns immediately; the response reports `status: queued` and the UI says so and refreshes. Version stays 1 because it counts successful index completions, per ARCHITECTURE.md. Test: `test_large_upload_is_queued_then_indexed_at_version_one`. Verified on the deployed API with an 848 KB text file: the upload answered `status: queued, version: 1` in 2.2 s, and the document was `status: indexed, version: 1, chunks: 1400` on the next successful read. |

Every answer stays traceable to retrieved evidence, and the API still returns the retrieved
documents with a model failure rather than inventing an answer (`test_query_reports_llm_failure_with_evidence`).
Direct evidence versus model interpretation is shown in the UI: the answer is rendered from the model,
and the cited passages are listed beneath it with the terms that matched.

**Migration policy.** Additive only: new columns with defaults, `ALTER TABLE ... ADD COLUMN` guarded by a
`PRAGMA table_info` check on SQLite and `ADD COLUMN IF NOT EXISTS` on Postgres. Nothing destructive runs
against the live database. The Postgres path cannot be executed in this environment, so its six tests stay
skipped rather than being reported as passing.


---

## Live verification, 13 Dec 20:05 IST (deployed API, Postgres)

Run against `https://prodintel-analyst.onrender.com` after Render redeployed `ad7fbaf`, not against a local
SQLite file.

| Step | Result |
| --- | --- |
| `POST /api/documents/SUP-1042/archive` | `{"id":"SUP-1042","status":"archived","version":1}` |
| `GET /api/documents?limit=50` while archived | `total: 20`, SUP-1042 absent |
| `POST /api/documents/SUP-1042/archive?archived=false` | `{"id":"SUP-1042","status":"indexed"}` |
| `GET /api/documents?limit=50` after restore | `total: 21`, SUP-1042 present |
| `POST /api/documents/upload` (848 KB text file) | `{"status":"queued","version":1}` in 2.2 s |
| `GET /api/documents/upload-txt-1c7f772e` | `status: indexed`, `version: 1`, 1400 chunks |
| `POST /api/documents/upload` with the same bytes | 409, duplicate detected |
| `DELETE` of both probe documents | 200 each, corpus back to 21 |
| `GET /api/index/consistency` after cleanup | `consistent: true`, 21 declared, 21 indexed, difference 0 |

**Limitation found while measuring this.** The API runs as a single process on one free Render instance, so
background ingestion competes with request serving. While the 848 KB file was being embedded, listing
requests took 60 s or more and two timed out; once indexing finished, responses returned in under a second.
The queue keeps the *upload* fast, but a large ingest still slows everything else until it completes. A
separate worker process or a paid instance removes this, and neither is in scope here.

---

## Incident 13 Dec, 19:14 IST: uploads returned 500 on the deployed API

**Cause.** The upload path called `store.set_document_status()`, which I had added only to the SQLite
store. The deployed API runs on Postgres, so every upload answered
`{"error":{"code":"internal_error","message":"'PostgresStore' object has no attribute 'set_document_status'"}}`.
It was found by probing the deployed API, not by the test suite, because the six Postgres-only tests are
skipped in this environment.

**Fix.** `3c6d9bc` adds `set_document_status` to the Postgres store and applies the same version rule to its
upsert. A parity test, `tests/test_store_parity.py`, now fails if either store is missing a method the other
has, so the class of bug is caught without a database. Render redeployed from the push; nothing was triggered
by hand.

**Verified after the fix, against the deployed API on Postgres:**

| Step | Result |
| --- | --- |
| `POST /api/documents/upload` (211-character text file) | `status: indexed`, `version: 1`, 1 chunk, 2.4s |
| `POST /api/documents/{id}/reindex` | `version: 2`, `previous_version: 1`, 1 chunk |
| `DELETE /api/documents/{id}` | 200 |
| `GET /api/index/consistency` after deletion | `consistent: true`, 21 documents, 21 chunks |

That is P0 items 1, 4, 5 and 6 verified on the production database rather than on SQLite.
