# ProdIntel Analyst

Grounded product intelligence for a SaaS product team. Ingest support tickets, GitHub
issues, PRDs, release notes, meeting notes and customer research, then ask questions
that are answered **only** from those documents, with a citation on every claim.

- **Dashboard:** https://prodintel-analyst.vercel.app
- **API:** https://prodintel-analyst.onrender.com · [OpenAPI docs](https://prodintel-analyst.onrender.com/docs) · [health](https://prodintel-analyst.onrender.com/health)

![Python](https://img.shields.io/badge/python-3.10+-3670A0?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-005571?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-20232A?logo=react&logoColor=61DAFB)
![SQLite](https://img.shields.io/badge/SQLite-FTS5-07405e?logo=sqlite&logoColor=white)
![Groq](https://img.shields.io/badge/Groq-gpt--oss--120b-f55036)

---

## What it does

| Capability | How it works |
| --- | --- |
| **Grounded answers** | Hybrid retrieval over indexed chunks, then one model call constrained to the retrieved evidence. Answers cite document ids like `[SUP-1042]` and link to the exact passage. |
| **Document ingestion** | Upload TXT, Markdown, JSON, CSV, DOCX or text-based PDF (10 MB cap). Every file is validated: type, size, readable text, duplicate content. Rejections explain why. |
| **Knowledge base management** | Browse, filter, search, inspect and delete documents. Full text, chunk boundaries, tags and linked documents are visible per document. |
| **Research briefs** | A five-stage pipeline (plan → analyse → validate → write) whose progress is read from the API, not animated in the browser. |
| **Search history** | Every question is stored with its outcome (`ok`, `no_evidence`, `llm_error`), latency, model and citations. Filter, inspect and delete entries. |
| **Analytics** | Question volume, latency (average and p95), model usage, most cited documents, source mix, ingestion runs. |
| **System health** | Database and FTS status, storage durability, model resolution against the live Groq key, configuration limits. |
| **Retrieval evaluation** | A labelled five-case harness reports recall@k, precision@k and MRR against the bundled corpus. |

Nothing is mocked. If retrieval finds no evidence, the API says so instead of
inventing an answer. If the model call fails, the API returns the model's own error
code and still hands back the evidence it found.

## Stack

- **Backend:** FastAPI, SQLite (FTS5 for BM25 plus stored term vectors) or Postgres + pgvector, httpx to Groq's OpenAI-compatible API, pypdf for PDFs.
- **Model:** resolved at runtime from the models the supplied Groq key can actually list. `openai/gpt-oss-120b` is preferred; `GROQ_MODEL` pins a specific model.
- **Frontend:** React 19 + Vite, hand-written CSS design system, inline SVG charts, no UI framework.
- **Hosting:** Render (API, free plan) and Vercel (dashboard).

## Repository layout

```
backend/
  app/
    config.py      environment-driven settings and the storage report
    store.py       SQLite storage: documents, chunks, FTS index, vectors, history, jobs
    retrieval.py   hybrid retrieval (BM25 + term vectors) and citation building
    llm.py         Groq client: model discovery, selection, error mapping
    agents.py      five-stage research pipeline
    evals.py       labelled retrieval evaluation
    sample_data.py bundled sample corpus (21 documents, labelled sample data)
    main.py        FastAPI app and routes
  tests/           27 pytest tests, no network required
frontend/
  src/             React dashboard (views, components, design system)
render.yaml        Render blueprint for the API
```

## Local development

```bash
# backend
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env          # add GROQ_API_KEY
uvicorn app.main:app --reload  # http://localhost:8000/docs

# frontend
cd frontend
npm install
VITE_API_BASE_URL=http://localhost:8000 npm run dev   # http://localhost:5173
```

The API seeds the bundled sample corpus on first start when the database is empty,
so a fresh clone answers questions immediately.

## Environment variables

| Name | Required | Default | Purpose |
| --- | --- | --- | --- |
| `GROQ_API_KEY` | yes | – | Groq API key used for answers and research. |
| `GROQ_MODEL` | no | auto | Pin a model. Otherwise the first available model from `GROQ_MODEL_PREFERENCE` is used. |
| `GROQ_MODEL_PREFERENCE` | no | `openai/gpt-oss-120b,openai/gpt-oss-20b,qwen/qwen3.8-27b,llama-3.1-8b-instant` | Ordered fallback list. |
| `DATABASE_URL` | no | – | Postgres connection string. When set, documents, vectors and history live in Postgres (pgvector) and survive restarts. SQLite is used when it is absent. |
| `DATA_DIR` | no | `backend/data` | Directory holding `prodintel.sqlite3` when no `DATABASE_URL` is set. Point at a mounted volume for durable SQLite storage. |
| `DURABLE_STORAGE` | no | `0` | Set to `1` when `DATA_DIR` is on persistent storage; `/api/health` reports it. |
| `SEED_ON_STARTUP` | no | `1` | Seed the sample corpus when the database has no documents. Existing documents are never cleared. |
| `ALLOWED_ORIGINS` | no | `*` | Comma-separated CORS origins. |
| `MAX_UPLOAD_MB` | no | `10` | Per-file upload cap. |
| `RETRIEVAL_TOP_K` | no | `6` | Citations per answer. |
| `VITE_API_BASE_URL` | frontend | `http://localhost:8000` | API base URL baked into the dashboard build. |

## API

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/health` | Fast liveness check (no model call). |
| GET | `/api/health` | Detailed health; `?probe=true` forces a live Groq check. |
| GET | `/api/system/info` | Build, retrieval and limit configuration. |
| GET | `/api/models` | Models the key can use, and the resolved one. |
| GET | `/api/stats` | Analytics for the dashboard. |
| GET | `/api/documents` | Paginated, filterable document list. |
| GET | `/api/documents/{id}` | One document with chunks and linked documents. |
| DELETE | `/api/documents/{id}` | Remove a document and its index entries. |
| POST | `/api/documents/upload` | Upload and index one file (multipart). |
| POST | `/api/ingest` | Batch JSON ingest, or `{"mode":"sample"}` to re-seed. |
| GET | `/api/ingest/jobs` | Recent ingestion runs. |
| POST | `/api/query` | Ask a question; returns answer, citations, model, latency. |
| GET/DELETE | `/api/history` | Search history. |
| POST | `/api/research` | Start a research brief. |
| GET | `/api/research/{id}` | Poll a brief's stage and result. |
| POST/GET | `/api/memory` | Session notes that are fed back into answers. |
| POST | `/api/evals/run` | Retrieval evaluation (recall, precision, MRR). |

## Tests

```bash
cd backend && python -m pytest -q      # 27 passed
cd frontend && npm run build           # production build
```

The suite covers ingestion validation (type, size, empty text, duplicates), query
success, the no-evidence path, model failure mapping, history persistence, retrieval
filters, research job lifecycle and the evaluation baseline. The LLM is stubbed in
tests, so they run offline.

## Storage backends

`DATABASE_URL` selects the backend; everything else stays the same.

| | SQLite (default) | Postgres (`DATABASE_URL`) |
| --- | --- | --- |
| Documents, chunks, history, jobs, memory | one file, WAL mode | tables |
| Lexical ranking | FTS5 `bm25()` | `ts_rank_cd` over a GIN `tsvector` index |
| Term vectors | BLOB column, cosine in Python | `vector(256)` column, pgvector cosine, HNSW index |
| Durability | the file's filesystem | the database server |

The Postgres schema is created on connect (`CREATE EXTENSION IF NOT EXISTS vector`
plus the tables), so a fresh database needs no migration step. Point
`TEST_DATABASE_URL` at a scratch database to run the backend tests for it.

## Deployment

**Render (API).** `render.yaml` describes a Python web service with root directory
`backend`, build `pip install -r requirements.txt`, start
`uvicorn app.main:app --host 0.0.0.0 --port $PORT`, and health check `/health`.
Set `GROQ_API_KEY` (secret) and `ALLOWED_ORIGINS=https://prodintel-analyst.vercel.app`
in the dashboard. Free instances sleep after 15 minutes; the first request after a
sleep takes roughly 30-60 seconds while the service boots and re-seeds the corpus.

**Supabase Postgres (durable storage).** Set `DATABASE_URL` to the project's
connection string. Two gotchas, both hit during setup:

* Supabase's direct host (`db.<ref>.supabase.co`) resolves to IPv6 only, which a
  Render instance cannot reach. Use the **session pooler** host instead:
  `aws-<n>-<region>.pooler.supabase.com:5432` with the user `postgres.<ref>`.
* Keep the password percent-encoded in the URI. The app never logs it;
  `/api/health` reports only the host, port and database.

The schema is created on first connect, so nothing has to be run by hand.

**Vercel (dashboard).** Project root `frontend`, framework Vite, environment variable
`VITE_API_BASE_URL=https://prodintel-analyst.onrender.com`. Pushing to `main` deploys
both services.

## Known limitations

- **Durability depends on the backend.** With `DATABASE_URL` set, everything lives in
  Postgres and survives restarts and redeploys; `/api/health` reports `durable`. Without
  it, Render's free web service wipes its filesystem on every spin-down, so uploads are
  lost and the service re-seeds the sample corpus on boot (`ephemeral`). The UI shows
  which mode is live rather than implying durability.
- **Retrieval is lexical, not embedding-based.** BM25 over SQLite FTS5 fused with
  hashed term vectors. This is deliberate: an embedding model does not fit in a 512 MB
  free instance. Paraphrase-heavy questions rely on the term-vector signal, which is
  weaker than a real semantic index.
- **Single instance.** SQLite in WAL mode serves one process; horizontal scaling needs
  the external-database swap above.
- **No authentication.** The deployment is a public demo. Add auth before putting
  customer documents in it.

## Changelog

See [CHANGELOG.md](CHANGELOG.md).

---

## Dashboard UI

The dashboard is a hand-built React 19 + Vite application with no UI framework and no CSS
framework: a token-driven design system, route-level code splitting, and motion that respects
`prefers-reduced-motion`.

**Visual identity.** Deep navy ink surfaces, cobalt as the signal colour, amber for evidence
highlights, Inter for UI text, Instrument Serif for the display headline and JetBrains Mono for
document ids and metrics. Tokens live at the top of `frontend/src/styles/base.css`; nothing in the
views hard-codes a colour.

**Responsive behaviour.** Mobile-first CSS with breakpoints at 560, 768, 1024, 1440 and 1800px.

| Width | Navigation | Layout |
| --- | --- | --- |
| < 560px | app bar + 5-item bottom navigation | single column, tables become labelled cards |
| 560–1023px | app bar + bottom navigation | two-column grids, KPI row of four |
| 1024–1439px | persistent left rail + top bar | two-pane Ask view, side sheet for documents |
| ≥ 1440px | rail + top bar | wide hero with inline metrics, 1720px content cap |

**Accessibility.** Skip link, semantic landmarks, `aria-current` on navigation, focus trap and
focus restore in every sheet, `aria-live` toasts, labelled form controls, visible focus rings,
AA-contrast text, and a global reduced-motion branch that disables animation and smooth scrolling.

**Performance.** Views are lazy-loaded (`React.lazy`) so the first paint only ships the shell,
the hero image is preloaded with a `srcset`, the API origin is preconnected, fonts use
`display=swap`, and charts are inline SVG with no charting library.

**Quality assurance.** `frontend/qa/viewport-audit.mjs` drives Playwright over the eight required
viewports (360×800, 390×844, 430×932, 768×1024, 1024×768, 1366×768, 1440×900, 1920×1080) for every
view, saves a full-page screenshot, and fails the run on horizontal overflow, console errors or
undersized touch targets.

```bash
cd frontend
npm install
npm test                 # 14 vitest tests: formatters, markdown renderer, API client
npm run build
npm run preview &        # http://localhost:4173
npm i -D playwright && npx playwright install chromium
node qa/viewport-audit.mjs http://localhost:4173 qa/screenshots
```
