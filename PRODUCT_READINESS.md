# Product readiness — ProdIntel Analyst

Master readiness record for this project. One row per project lives in the portfolio copy; this file is the
detail behind ProdIntel's row. Every claim carries the measurement or the source that produced it.

Last updated: 14 Dec 2026, 01:10 IST.

## Status

| Area | Status | Evidence |
| --- | --- | --- |
| P0 document lifecycle | VERIFIED live | queued → indexed observed end to end on the deployed API (848 KB upload, `queued` in 2.2 s, then `indexed`, version 1, 1400 chunks); archived documents leave the listing and restore returns them; `/api/index/consistency` consistent, 21 declared / 21 indexed, difference 0 |
| P0 upload validation and limits | VERIFIED live | extension allow-list, `MAX_UPLOAD_MB` cap, 413 on oversize, limits published by `/api/system/info` |
| P0 duplicate detection | VERIFIED live | 409 naming the existing document, verified with a repeated upload of the same bytes |
| P0 re-index and versioning | VERIFIED live | version bump with `previous_version` on the deployed API |
| P0 deletion removes chunks and embeddings | VERIFIED live | chunk rows asserted gone in the store test and in the live delete |
| P0 index consistency checks | VERIFIED live | endpoint plus test, difference 0 on the live corpus |
| P0 ingestion error reporting | VERIFIED live | status, errors[], detail surfaced in the activity list; jobs now close with their document or with the process |
| P0 background ingestion | VERIFIED live | serial bounded worker; unrelated requests answered in 0.69–1.21 s during an ingest that previously blocked them for 60 s+ |
| P0 CLS | IMPLEMENTED, TESTING | fix in `bda1473`: real layout from first paint with em dashes, frame removed, notice taken out of the document flow. Local Lighthouse mobile: CLS 0.025 and 0.025, LCP 4.2/4.3 s, perf 79/81, against the deployed 0.441 / 3.3 s / 52-57. **Not deployed**, so not VERIFIED |
| P1 collections and workspaces | IMPLEMENTING | store layer and API in `78821c9` and `c4963ee`; retrieval scoping enforced inside `Retriever.search`; leak tests in place. Frontend surface not built |
| P1 saved searches, saved evidence, conversation history, exportable reports | NOT STARTED | — |
| P2 hybrid search, reranking, query rewriting, document comparison, conflict detection | PARTIAL | hybrid lexical + vector retrieval with reciprocal rank fusion is live; the rest is not started |

## Measured performance

Lighthouse mobile, simulated throttling, deployed build `6795c96`: performance 52-57, accessibility 96, best
practices 100, SEO 100, LCP 3.3 s, CLS 0.441.

LCP is JS-bound: the hero paints at 800 ms locally while the first API response lands at 1367 ms, so the API is
not on the critical path. 190,049 bytes of React is 77% of the 247,050 bytes of JavaScript, and it is already
modulepreloaded by the build. There are no webfonts in the bundle and no `@font-face` rules, so font is not a
factor. **Decision:** do not swap React for preact/compat to chase this number; that is a dependency risk taken
for a metric rather than for a user. 4.2 s on a throttled phone with a 190 KB framework is acceptable for a
data-dense internal tool.

**Decision on the prerendered frame:** it bought 0.1 s of LCP and cost 0.10 CLS, so it was the wrong trade as
built. Removed in `bda1473`. Revisiting it would need hydration rather than a discard, which requires the
served markup to match the client's first render across the whole shell.

## Baseline (before any change, main `3e610ab`)

- backend `python3 -m pytest -q`: 51 passed, 6 skipped (the 6 need a live Postgres URL; skipped, not passing)
- frontend `npx vitest run`: 17 passed in 4 files
- `npx eslint src tests scripts`: clean
- `npm run build`: clean
- live: frontend 200, `/api/health` 200 (API 2.0.0), CORS from the clean domain 200, index consistency true

## Known limitations

- The API is one process on one free instance. A large ingest now runs on a serial worker instead of blocking
  requests, but it still competes for the single vCPU.
- The six Postgres-store tests are skipped in this environment because no Postgres URL is available here. They
  are not evidence of anything when they skip.
- The deployed frontend is behind main: `6795c96` is live, the CLS fix is not, because pushes to this
  repository produce no Vercel deployment record and the API path is quota-gated.
- Ingest job history keeps failed rows from probe uploads made during the blocking fix. They are accurate and
  there is deliberately no delete endpoint for them.

## Blocked

- Frontend deployment of `bda1473` onward. Git pushes reach GitHub but produce no Vercel deployment; the
  project's link reads correctly (github, `ProdIntel-Analyst`, production branch `main`, root `frontend`), and
  other projects on the account deployed from git in the same window. Escalated; waiting on the account owner.
