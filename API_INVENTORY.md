# ProdIntel API inventory

Generated from the application itself on 14 Dec 2026, not from memory: the route list below is
the output of enumerating `app.routes` in `backend/app/main.py`, 42 endpoints across 10 groups.

**Global behaviour that applies to every row unless stated otherwise**

- Authentication: none. The API is public by design for a portfolio deployment; the model-calling
  and index-writing endpoints are the ones that are guarded (see the limits column).
- Rate limits, from `/api/system/info` on the live API: 120 requests per minute per IP generally,
  12 model calls per minute per IP on the expensive paths (`/api/query`, `/api/research`,
  `/api/evals/run`, `/api/ingest`, `/api/documents/upload`), and one instance-wide ceiling of 300
  model calls per hour that returns 429 with code `instance_model_budget_exhausted` when reached.
  `API_KEY` can additionally gate the expensive paths; it is not set on this deployment.
- Errors: `{error: {code, message, detail}}` for middleware refusals, `{detail: ...}` for
  FastAPI validation and 4xx from handlers, and `status: "llm_error"` in the body when evidence was
  retrieved but the model could not answer.
- CORS is restricted to the two deployed frontend origins plus localhost.

| Feature | Endpoint | Method | Auth | Persistence | Error handling | Tests | Status |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Health and store identity | `/api/health` | GET | none | none | reports `database.backend`, degraded state on store failure | `test_health.py` | VERIFIED live |
| Version, limits, model and store facts | `/api/system/info` | GET | none | none | n/a (read of settings) | `test_health.py` | VERIFIED live |
| Model catalogue and pin | `/api/models` | GET | none | none | falls back to the configured preference list | `test_query.py` | VERIFIED live |
| Corpus statistics | `/api/stats` | GET | none | read | n/a | `test_analytics.py` | VERIFIED live |
| List documents | `/api/documents` | GET | none | read, `limit` capped at 200 | 422 on out-of-range limit | `test_ingest.py` | VERIFIED live |
| Read one document | `/api/documents/{doc_id}` | GET | none | read | 404 for unknown id | `test_ingest.py` | VERIFIED live |
| Upload and ingest | `/api/documents/upload` | POST | key if `API_KEY` set | write, background for large files | 413 oversize, 415 extension, 409 duplicate, job errors recorded | `test_ingest.py`, `test_ingest_jobs.py` | VERIFIED live |
| Batch ingest | `/api/ingest` | POST | key if `API_KEY` set | write | 413 above `MAX_BATCH_DOCUMENTS`, per-document errors returned | `test_ingest.py` | VERIFIED live |
| Ingest job history | `/api/ingest/jobs` | GET | none | read | n/a | `test_ingest_jobs.py` | VERIFIED live |
| Delete document and its chunks | `/api/documents/{doc_id}` | DELETE | none | write, removes chunks and embeddings | 404 unknown | `test_ingest.py` | VERIFIED live |
| Archive and restore | `/api/documents/{doc_id}/archive` | POST | none | write | 404 unknown | `test_ingest.py` | VERIFIED live |
| Re-index with version bump | `/api/documents/{doc_id}/reindex` | POST | none | write | 404 unknown, 409 while a job runs | `test_ingest.py` | VERIFIED live |
| Index consistency | `/api/index/consistency` | GET | none | read | n/a | `test_ingest.py` | VERIFIED live |
| Ask a grounded question | `/api/query` | POST | key if set; 12/min/IP; global hourly ceiling | writes the query, its citations and its coverage | 502 `llm_error` with citations preserved, `no_evidence` body when nothing matches | `test_query.py`, `test_coverage.py` | VERIFIED live (coverage block not yet deployed) |
| Session memory | `/api/memory` | POST | none | write | 422 validation | `test_query.py` | VERIFIED live |
| Read session memory | `/api/memory/{session_id}` | GET | none | read | n/a | `test_query.py` | VERIFIED live |
| History | `/api/history` | GET | none | read, session filter and search | n/a | `test_query.py` | VERIFIED live |
| Clear history | `/api/history` | DELETE | none | write | n/a | `test_query.py` | VERIFIED live |
| Delete one history item | `/api/history/{query_id}` | DELETE | none | write | n/a | `test_query.py` | VERIFIED live |
| Research brief | `/api/research` | POST | key if set | background job, writes a brief | job failure recorded on the job | `test_research.py` | VERIFIED live |
| Poll a brief | `/api/research/{job_id}` | GET | none | read | 404 unknown | `test_research.py` | VERIFIED live |
| Recent briefs | `/api/research` | GET | none | read | n/a | `test_research.py` | VERIFIED live |
| Retrieval evaluation | `/api/evals/run` | POST | key if set | none | 422 on unknown strategy | `test_coverage.py` | IMPLEMENTED, local (compare mode not deployed) |
| Collections | `/api/collections` | GET/POST | none | write | 422 validation | `test_collections.py` | VERIFIED live |
| One collection | `/api/collections/{id}` | GET/DELETE | none | write | 404 unknown | `test_collections.py` | VERIFIED live |
| Collection membership | `/api/collections/{id}/documents/{doc_id}` | POST/DELETE | none | write | 404 for unknown collection or document | `test_collections.py` | VERIFIED live |
| Saved searches | `/api/saved-searches` | GET/POST | none | write, keeps the date window | 422 validation | `test_collections.py` | VERIFIED live (window column deployed with the backend) |
| Delete a saved search | `/api/saved-searches/{id}` | DELETE | none | write | 404 unknown | `test_collections.py` | VERIFIED live |
| Saved evidence | `/api/saved-evidence` | GET/POST | none | write | 404 when the document id is not in the corpus | `test_collections.py` | VERIFIED live |
| Forget saved evidence | `/api/saved-evidence/{id}` | DELETE | none | write | 404 unknown | `test_collections.py` | VERIFIED live |
| Version history | `/api/documents/{doc_id}/versions` | GET | none | read of `document_versions` | 404 unknown document | `test_versions.py` | IMPLEMENTED, local |
| Compare two versions | `/api/documents/{doc_id}/versions/compare` | POST | none | read | 404 for an unknown version | `test_versions.py` | IMPLEMENTED, local |
| Compare two documents | `/api/compare` | POST | none | read | 404 for an unknown id, 422 for the same document twice | `test_compare.py` | IMPLEMENTED, local |
| Extract action items, decisions and open questions | `/api/extract` | POST | key if set; 12/min/IP | read | 404 unknown document; the model's failure code is passed through | `test_extract.py` (stubbed model) | IMPLEMENTED, local |
| Documents that disagree on a figure | `/api/conflicts` | GET | none | read of up to 200 documents | n/a (deterministic scan) | `test_conflicts.py` | IMPLEMENTED, local |
| Read a report | `/api/reports/{query_id}` | GET | session header; closed share policy | read | 403 with one body for missing and forbidden alike | `test_sharing.py` | VERIFIED live |
| Share a report | `/api/reports/{query_id}/share` | POST | session header; closed policy | none yet | 403 "sharing is not enabled" | `test_sharing.py` | BLOCKED on the sharing decision |

## Integrations

| Integration | Where | Authentication | Verified how | Status |
| --- | --- | --- | --- | --- |
| Groq chat completions, `openai/gpt-oss-120b` | `app/llm.py` | `GROQ_API_KEY` on the Render service | live `POST /api/query` returned `status: ok` with a real answer and six citations; `/api/system/info` reports `configured: true` | VERIFIED live |
| Supabase Postgres with pgvector | `app/store_pg.py` | `DATABASE_URL` | `/api/health` reports backend `postgres`; `/api/system/info` reports mode `durable` with the pooler host; the saved-search migration ran against it | VERIFIED live |
| Render deployment | service `srv-d96feggk1i2s73fs7lbg` | push-triggered | every push tonight produced a live deploy; the deploy record names the commit | VERIFIED live |
| Vercel frontend deployment | project `prj_hzovdiX3UsM1baAJnc3eloxDJ6so` | push-triggered | deployment `dpl_9xkBcLJARiRjJnWZJUJT1225ZMBT` is live at `724dcba`; later pushes refused by the build rate limit | BLOCKED (build rate limit) |
| GitHub Actions | `.github/workflows/ci.yml` | repository token | not deployed: the token in use lacks the `workflow` scope to create workflow files | BLOCKED (token scope) |
