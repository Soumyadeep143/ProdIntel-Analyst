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

## Cold start: handled in the interface, not warmed from behind

The API runs on a free Render instance that spins down after 15 minutes idle and takes about a minute to
come back. The whole workspace shares 750 free instance-hours a month, and one service held warm around the
clock would use about 720 of them, so **no keep-warm mechanism exists here on purpose**: no cron ping, no
self-ping loop, no external uptime checker. Nothing in this project keeps the API awake.

What the interface does instead:
- the dashboard's own first requests (health and stats) wake the instance, because they are part of the
  normal page load;
- the pending answer shows elapsed seconds and, after 6 seconds, says plainly that the API runs on a free
  instance that sleeps and that the first answer after a quiet spell can take up to a minute;
- the timeout error names the same cause rather than blaming the network.

Measured, for context rather than as an A/B: a cold `/health` timed out twice at 60s before answering in
6.1s on the third attempt, and a warm 320x568 ask flow took 13.1s end to end with 5.9s of that in the model.
The before/after effect of waking earlier has not been measured and is no longer a goal.

## Build-time prerender

`frontend/scripts/shell.mjs` renders the frame (brand, navigation, hero copy, metric cards, chart
placeholder) with `renderToStaticMarkup`; `scripts/prerender.mjs` injects it into `dist/index.html` after
`vite build`. No API calls at build time, no SSR runtime. Measured locally against `python -m http.server`, which serves no compression and sits behind no CDN:
LCP 4.8s, FCP 3.2s, TBT 170ms, performance 69, against LCP 15.0s for the same build without the frame.

**That local number is a floor, not a Vercel forecast.** It is a plain static server on this machine; the
production score must be measured against the deployed build and is reported separately when it exists.
What the comparison does establish is structural: LCP now tracks FCP instead of waiting on the artwork, and
the remaining gap is the JavaScript and font chain rather than the image.

## What the prerender swap looks like to a visitor

The static frame is visible before the app hydrates, and it differs from the live app in exactly one way:
the four metric cards and the hero metrics show "—" with "Loading…" beneath, and the question-volume chart
is a flat placeholder block. Layout, copy, colour and typography are identical, and the frame reserves the
same heights, so the page does not reflow around the values when they arrive. The fill-in is still visible,
and it is what the measured **CLS of 0.081** is. A screenshot taken in that window will show dashes where
the live app shows numbers; that is the prerender working, not a fault.

The frame never invents a value. That is deliberate and is the portfolio standard for prerendered frames.

## P0 items already covered by existing tests

- **Duplicate document detection** (P0 item 3): `tests/test_ingest.py::test_upload_rejects_duplicate_content`
  uploads the same bytes twice and asserts 409; the rejection message names the existing document id and
  title. The success payload also carries `duplicate_of: null`, so a caller can tell the two paths apart.
- **File validation and upload limits** (P0 item 2): extension allow-list, 10 MB cap (`MAX_UPLOAD_MB`),
  empty/unreadable rejection, all enforced before indexing and reported with a specific reason.

## Gaps

- No Lighthouse run recorded yet (mobile or desktop).
- Backend pytest suite not re-executed in this pass.
- No automated visual diff between the previous and current design; before/after screenshots exist but the
  comparison is manual.
