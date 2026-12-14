# ProdIntel test report

Measured on 14 Dec 2026. Every count below is the output of the command beside it, run on the
commit named in the last section. Nothing here is an estimate.

## How to run everything

```
cd backend && python3 -m pytest -q
cd frontend && npx eslint src tests scripts && npx vitest run && npm run build
node qa/viewport-audit.mjs <baseUrl> <outDir>      # 12 viewports, needs Playwright + Chrome
```

## Backend

`cd backend && python3 -m pytest -q` → **82 passed, 7 skipped, 2 warnings in 1.45s**

| Suite | What it covers |
| --- | --- |
| `test_health.py` | health payload, store identity, system info, limits block |
| `test_ingest.py` | upload validation, duplicate detection, deletion removing chunks, archive and restore, re-index versioning, index consistency |
| `test_ingest_jobs.py` | job lifecycle, orphaned jobs closed at boot, jobs tied to documents |
| `test_ingest_queue.py` | the serial bounded worker, and that a large ingest does not block unrelated reads |
| `test_query.py` | grounded answers, no-evidence path, model error path, history, memory |
| `test_research.py` | brief job lifecycle |
| `test_analytics.py` | statistics and the activity list |
| `test_collections.py` | collections, membership, scoped retrieval leaks, saved searches with their date window, saved evidence, date and metadata filters |
| `test_coverage.py` | the coverage measure, the three retrieval strategies, the comparison endpoint |
| `test_sharing.py` | the sharing seam, deny-by-default, the report routes refusing alike |
| `test_embedding.py` | embedder selection, unknown backend refused, state visible in system info |
| `test_compare.py` | document comparison: shared and unique terms, figures that differ, identical documents, the two refusals |
| `test_conflicts.py` | pairs that share a subject and disagree on a figure, identical figures not reported, the scan reporting its scope |
| `test_extract.py` | action items, decisions and open questions; a quote that is not in the document is dropped and counted; a non-JSON reply is reported rather than guessed |
| `test_reembed.py` | dry run writes nothing, a write migrates every chunk, a half-migrated store falls back to the old column |
| `test_ingest_guard.py` | the 503 guard while the embedding model is resident |
| `test_limits.py` | per-IP windows, the API key gate, the instance-wide hourly ceiling |
| `test_migration.py` | additive column migrations on an existing database |
| `test_store_parity.py` | SQLite and Postgres stores expose the same methods |
| `test_postgres_store.py` | the Postgres store itself |

**The seven skips, named.** Six are `test_postgres_store.py`, which skips unless
`TEST_DATABASE_URL` points at a database it may write to; there is no Postgres in this sandbox, so
they have never executed here and are not evidence of anything. The seventh is new and deliberate:
"asking for bge without the dependency fails loudly" skips when `fastembed` is importable, which it
is in this sandbox, so that failure path is exercised only on a deployment without the dependency.

## Frontend

`npx vitest run` → **29 passed in 6 files**. `npx eslint src tests scripts` → clean. `npm run build` → clean.

| Suite | What it covers |
| --- | --- |
| `api.test.js` | the client never falls back to localhost in a deployed build; every endpoint the dashboard uses exists; the collection scope travels with a question |
| `first-paint.test.jsx` | the first paint renders the real tree rather than a placeholder |
| `format.test.js` | formatting helpers |
| `markdown.test.jsx` | the markdown renderer |
| `report.test.js` | the exported report carries the question, the answer, every citation and the interpretation caveat, and does not invent evidence |
| `coverage.test.js` | the coverage summary, the caveat travelling with the numbers, the no-answer wording |

## Browser checks

`qa/viewport-audit.mjs` at 320x568, 360x800, 375x812, 390x844, 430x932, 600x960, 768x1024,
1024x768, 1280x800, 1366x768, 1440x900 and 1920x1080. Each row asserts zero horizontal overflow,
32 px minimum touch targets, no console errors, no failed requests, a per-view data signal, and
that every `[data-reveal]` block becomes visible after a full scroll pass. An audit that passes on
an empty page is worthless, which is why the data-signal and reveal assertions exist.

Results, last run per view:

| View | Viewports passing | Build |
| --- | --- | --- |
| Ask | 12 of 12 | local build of `72dad42` |
| Knowledge | 12 of 12 | local build of `724dcba` |

**Stale, and stated as stale:** the Ask audit is not current for the commits after `72dad42`
(metadata select, saved-search window, visible fetch failures, coverage block). Those changes are
in the repo and locally built, but no twelve-viewport run has been made since. It is the first
verification to redo once the frontend deploy window opens.

## Workflows verified by click-through rather than by unit test

Each of these was driven in a browser against a running API, and the test data was removed
afterwards through the API so the live store was left as found:

- Collections: create, add a document, remove it, delete the collection.
- Scoped question: a two-document collection answered from those two documents only.
- Saved search: save with a date window, run it, confirm the request carried `since_days`, delete.
- Saved evidence: pin a cited passage, see it in the rail, forget it.
- Report download: press Report, receive a Markdown file, read the evidence section.
- Coverage: ask a question, read the coverage line under the answer.
- Fetch failure: stop the API, load Ask, confirm the error toasts appear rather than empty cards.
- Composer on a phone: at 390x844 confirm the composer sits above the fixed bottom nav.

## Failures found and fixed during this work

Recorded because a test report that only shows green is not a test report:

- A coverage test asserted the wrong token set; the assertion was corrected to the measured
  behaviour, not the other way round.
- The date-filter test left two documents in the shared store and broke `test_ingest`'s document
  count; the test now cleans up in a `finally`.
- The instance-ceiling test hit a 404 on `/health` because that route was not registered in its
  mini app; the test app gained the route.
- The compare endpoint's delta baseline was keyed by name and skipped the wrong strategy; the
  baseline is now named explicitly.

## Which green ticks depend on a real provider

- **Tested against a stub, not a live model:** `/api/extract` (action items, decisions, open
  questions) is exercised with a replaced `llm.complete`, so what is verified is the parsing, the
  grounding rule that drops an unquotable item, and the endpoint's error handling. Whether the real
  model produces good items is not verified by any test here.
- **Tested against the live provider:** `/api/query` was exercised end to end against Groq on the
  deployed backend (status ok, six citations, a real answer), and `/api/research` by its job
  lifecycle. Those are the only model paths with live evidence.
- Everything else in this report is deterministic: store, retrieval, filters, coverage, comparison,
  conflicts, limits, sharing.

## Not covered, honestly

- No end-to-end suite runs in CI, because the workflow cannot be pushed with the current token
  scope (see DEPLOYMENT_REPORT.md).
- No load test. The per-IP and instance-wide ceilings are tested for behaviour, not for capacity.
- No Postgres test has executed anywhere yet; that is the first thing the CI workflow would fix.
- Accessibility is checked by the 32 px target assertion and manual reading, not by an automated
  audit tool.

## The Postgres tests ran for the first time (14 Dec 2026, 07:54 IST)

Until now the six Postgres tests and the four new share-link tests had never executed anywhere:
they skip without `TEST_DATABASE_URL`, and the deployed instance is the only Postgres this
project has. That is the difference between a green suite and a verified one, so a throwaway
database was created on the same server the app uses (`test_prodintel_sharelinks`, pgvector 0.8.2)
and the tests were run against it.

**Result: 10 passed in 24.5 s**, covering the store round-trip, lexical and vector retrieval,
ingest jobs and the new share-link expiry and revocation. Then the ordinary suite without a
database: 107 passed, 11 skipped.

**What the first run found.** `test_document_roundtrip_and_retrieval` failed immediately with
`AttributeError: 'NoneType' object has no attribute 'embed'`. Neither store sets an embedder in
its constructor; the API sets one at startup (`main.py` calls `set_embedder(build_embedder(...))`).
The SQLite fixture happens to run inside the app, which sets it; the Postgres fixture builds a
store directly and never did. So the test had been written, never executed, and would have
failed on its first run for a reason that had nothing to do with Postgres.

Two changes came out of it:

1. `vector_search` on both stores now raises a named `RuntimeError` saying no embedder is set and
   that the API sets one at startup, instead of an `AttributeError` from inside the method.
2. The Postgres fixture sets the hashed embedder, as the app does.

**Share links, specifically.** Expiry and revocation are now tested against real Postgres, which
is where the two behaviours that a local store can hide would fail: the stored timestamp coming
back in a form the policy can compare against `now`, and revocation being visible to the next
decision rather than cached. The tests cover a link minted already expired, a live link whose
stored expiry is moved into the past behind the store's back, revocation and a second revocation
that reports nothing changed, the token never being findable by its plaintext, and a document
token not reading a report.

**To re-run them.** `TEST_DATABASE_URL` must point at a database the tests may write to; the
tests create only rows labelled `test-share-*` and delete them afterwards. The throwaway database
is `test_prodintel_sharelinks` on the app's own server, created with `CREATE DATABASE` plus
`CREATE EXTENSION vector`. It is named `test_` so nobody mistakes it for a production resource, holds nothing but
test rows, and should not be dropped while the Postgres tests depend on it for somewhere to run.

## Fresh-environment checks (14 Dec 2026, 08:43 IST)

Three failure modes a dev environment hides, checked once rather than inferred:

1. **Health path.** `/health` exists in the app (route at `app/main.py`) and answers 200 on the
   deployed instance: `curl https://prodintel-analyst.onrender.com/health` → 200. Render's
   `healthCheckPath` is unset for this service, and the image's own `HEALTHCHECK` probes
   `http://127.0.0.1:8000/health`, so the path the host would probe is the one that exists.
2. **Undeclared dependencies.** A fresh virtualenv with only the declared requirements installed
   imports the app and serves `/health` (`/tmp/venvcheck`, install 6.2 s, `IMPORT OK`, health 200).
   One nuance worth keeping: `app/store_pg.py` imports `psycopg_pool`, which is satisfied by the
   `pool` extra on `psycopg` and by nothing else. Dropping that extra would break the app at import
   on the Postgres path, so the extra is load-bearing rather than decorative.
3. **Package discovery.** Not applicable here and checked rather than assumed: the image installs
   `requirements.txt`, copies `app/`, and runs `uvicorn app.main:app`. Nothing does `pip install .`,
   so there is no package discovery to configure.
