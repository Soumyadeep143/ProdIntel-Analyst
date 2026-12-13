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

Command: `cd backend && python3 -m pytest -q` on 13 Dec 2026.

```
46 passed, 6 skipped
```

The six skips are the Postgres-store tests: they need a live Postgres URL, so they stay skipped rather than
being reported as passing. The suite covers health, ingest, retrieval, query, research, analytics, the
lifecycle and versioning rules, the store parity guard, the limits middleware and the upload cap.

## Lighthouse on the deployed build, 13 Dec 21:06 IST

Commit `f4649bb`, served as `assets/index-D4oj_MCB.js`. Mobile profile, simulated throttling, headless Chrome,
run against the production URL.

| Run | Perf | A11y | Best practices | SEO | LCP | FCP | TBT | CLS |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Cold (first run after deploy) | 75 | 96 | 100 | 100 | 3.3 s | 0.9 s | 630 ms | 0.068 |
| Warm (clean re-run) | 78 | 96 | 100 | 100 | 3.3 s | 0.9 s | 530 ms | 0.068 |

A run in between these two scored 59 with a TBT of 1490 ms. That one is not a property of the site: I had a
second headless Chrome doing the 320px ask flow at the same time on the same machine, so the two runs
competed for CPU. It is reported here rather than deleted because a number I measured should not vanish
just because it was my own fault.

For comparison, the same profile on the pre-rebuild bundle measured performance 65–69 with an LCP of 10–18 s.
The improvement comes from the prerendered frame plus the lighter bundle.

**Bundle hash note.** My local build of `f4649bb` produces `assets/index-DFHlpWPB.js`; Vercel served
`assets/index-D4oj_MCB.js` (33,928 bytes against 34,018 locally). The prerendered frame in the served HTML is
byte-identical to my local build's frame, and the served bundle contains the lifecycle strings added in
`ad7fbaf` ("Re-index", "Archive"), so the deployed code is this source. The byte difference comes from
Vercel's build environment, which I have not pinned down, and the hash difference means the asset name alone
cannot be used as proof of a commit; the frame comparison and the string check are what prove it here.

## Live integration checks (curl, 13 Dec 2026)

| Check | Result |
| --- | --- |
| `GET /health` | 200, `status ok`, 21 documents, `llm_configured true` |
| `GET /api/health` | 200, durable Postgres, pgvector 0.8.2, resolved model `openai/gpt-oss-120b` |
| `GET /api/system/info` | 200, retrieval method reported as Postgres FTS + pgvector |
| `GET /api/stats` | 200, real per-document citation counts and latency percentiles |
| `GET /api/documents` | 200, 21 documents with previews and chunk counts |
| `GET /api/documents/SUP-1042` | 200, body, chunks with char offsets, 3 linked documents |
| `POST /api/documents/SUP-1042/archive` then `?archived=false` | `status: archived` (listing 21 to 20), then `indexed` (back to 21) |
| `POST /api/documents/upload` (848 KB) then `GET` | `queued, version 1` in 2.2 s, then `indexed, version 1, 1400 chunks` |
| Same bytes uploaded again | 409, duplicate rejected |
| `DELETE` of both probe documents | 200 each, corpus back to 21 documents |
| `GET /api/index/consistency` | `consistent: true`, 21 declared / 21 indexed, difference 0 |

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

- The twelve-viewport production audit and the cold/warm Lighthouse pair are not recorded yet: they are
  waiting on a frontend deployment of the current commit. Lighthouse numbers in this report come from the
  earlier deployed bundle and from a local build, both labelled as such.
- No automated visual diff between the previous and current design; before/after screenshots exist but the
  comparison is manual.
- Ingestion used to stall unrelated requests during a large upload (60 s+ listing calls, two timeouts).
  Fixed in `1ed192e` and measured on the deployed instance: listing calls now answer in 0.69–1.21 s while a
  848 KB or 2.5 MB file is indexing. Backend suite after the change: `48 passed, 6 skipped`.
