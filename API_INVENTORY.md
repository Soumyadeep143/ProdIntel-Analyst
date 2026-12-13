# API inventory — ProdIntel Analyst

One row per user-facing feature. "Backend" is the handler that answers; "verified" means a live call was
made against https://prodintel-analyst.onrender.com on 13 Dec 2026.

| Feature | Endpoint / provider | Backend implementation | Frontend integration | Status |
| --- | --- | --- | --- | --- |
| Service liveness | `GET /health` | `main.py:health` | System view, App status pill | PASS |
| Detailed health | `GET /api/health?probe=` | `main.py:api_health` | System view, App status pill | PASS |
| Build/config facts | `GET /api/system/info` | `main.py:system_info` | System view | PASS |
| Model catalogue | `GET /api/models?refresh=` | `main.py:models` + `llm.py` | System view | PASS |
| Analytics | `GET /api/stats?days=` | `main.py:stats` | Overview, Analytics | PASS |
| Document list | `GET /api/documents?q=&source_type=&dataset=&limit=&offset=` | `main.py:documents` | Knowledge, Overview corpus map | PASS |
| Document detail | `GET /api/documents/{id}` | `main.py:document` | Document panel, Ask source preview | PASS |
| Document delete | `DELETE /api/documents/{id}` | `main.py:delete_document` | Document panel | PASS |
| Upload + ingest | `POST /api/documents/upload` | `main.py:upload` | Knowledge dropzone | PASS |
| Batch / sample ingest | `POST /api/ingest` | `main.py:ingest` | Knowledge re-seed | PASS |
| Ingestion log | `GET /api/ingest/jobs?limit=` | `main.py:ingest_jobs` | Knowledge log | PASS |
| Grounded answer | `POST /api/query` | `main.py:query` → `retrieval.py` → `llm.py` | Ask | PASS |
| Search history | `GET /api/history`, `DELETE /api/history`, `DELETE /api/history/{id}` | `main.py:history*` | Ask, Analytics | PASS |
| Research brief | `POST /api/research`, `GET /api/research/{id}`, `GET /api/research` | `main.py:research*` → `agents.py` | Research | PASS |
| Retrieval evaluation | `POST /api/evals/run?k=` | `main.py:evals_run` → `evals.py` | Analytics | PASS |
| Session notes | `POST /api/memory`, `GET /api/memory/{session_id}` | `main.py:memory*` | Not surfaced in the UI | PARTIAL |
| External model provider | Groq chat completions | `llm.py` | via `/api/query` | PASS |

## Validation, schemas, states

- **Request validation:** every POST body is a Pydantic model; `RequestValidationError` is mapped to a
  structured `{error:{code,message}}` payload the client renders.
- **Response handling:** the client parses JSON defensively and keeps the server's error code and payload.
- **Loading / empty / error states:** every view has all three; empty states name the next action.
- **Timeouts:** 30 s health, 60 s reads, 90 s query/upload, enforced with `AbortController`.
- **Retries:** none automatic. Failures surface with a retry control and the API's own message. Automatic
  retries were deliberately not added: a query costs a model call, and a silent retry would double it.
- **Unused surface:** `/api/memory` is implemented and tested server-side but has no UI. Recorded as
  PARTIAL rather than presented as a feature.
