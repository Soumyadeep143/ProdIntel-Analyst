# Test report — ProdIntel Analyst

## Frontend (this pass)

```
$ npm test
 ✓ tests/markdown.test.jsx (5 tests)
 ✓ tests/format.test.js (6 tests)
 ✓ tests/api.test.js (3 tests)
 Test Files  3 passed (3)
      Tests  14 passed (14)
```

Coverage is unit-level and deliberate: the markdown renderer (citation chips, lists, tables, and that
model output can never inject HTML), the formatters that every metric goes through, and the API client's
base-URL resolution and error shape.

```
$ npx eslint src
(no output — 0 errors, 0 warnings)
```

```
$ npm run build
dist/index.html                    3.9 kB │ gzip: 1.4 kB
dist/assets/index.css             37.2 kB │ gzip: 8.9 kB
dist/assets/index.js              32.8 kB │ gzip: 10.8 kB
dist/assets/Overview.js            9.9 kB │ gzip: 3.1 kB
dist/assets/Ask.js                11.8 kB │ gzip: 3.9 kB
dist/assets/Knowledge.js           9.0 kB │ gzip: 2.9 kB
dist/assets/Research.js            6.9 kB │ gzip: 2.5 kB
dist/assets/Analytics.js           7.9 kB │ gzip: 2.4 kB
dist/assets/System.js              6.3 kB │ gzip: 2.4 kB
dist/assets/motion.js            133.3 kB │ gzip: 43.5 kB
dist/assets/react.js             181.9 kB │ gzip: 57.2 kB
✓ built in 354ms
```

## Backend

The repository carries 27 pytest tests (`backend/tests`) covering health, ingest, retrieval, query,
research, analytics and the Postgres store. **They were not re-run in this pass**: this environment has no
Python dependencies installed and installing them was out of the time budget. No backend file was
modified, so the suite's previous state stands unchanged rather than verified. That is the honest status.

## Live integration checks (curl, 13 Dec 2026)

| Check | Result |
| --- | --- |
| `GET /health` | 200, `status ok`, 21 documents, `llm_configured true` |
| `GET /api/health` | 200, durable Postgres, pgvector 0.8.2, resolved model `openai/gpt-oss-120b` |
| `GET /api/system/info` | 200, retrieval method reported as Postgres FTS + pgvector |
| `GET /api/stats` | 200, real per-document citation counts and latency percentiles |
| `GET /api/documents` | 200, 21 documents with previews and chunk counts |
| `GET /api/documents/SUP-1042` | 200, body, chunks with char offsets, 3 linked documents |

## Browser workflow

A scripted 320×568 run that typed a question into the composer and pressed Ask did not complete inside a
90-second budget: the free Render instance cold-starts and the model call adds a few seconds. The layout
was verified at that width; the end-to-end ask flow on a phone is **not yet proven in the browser** and is
the first item to close.

## Gaps

- No Lighthouse run recorded yet (mobile or desktop).
- Backend pytest suite not re-executed in this pass.
- No automated visual diff between the previous and current design; before/after screenshots exist but the
  comparison is manual.
