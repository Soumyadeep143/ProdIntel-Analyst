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
