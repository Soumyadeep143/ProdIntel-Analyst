# Roadmap — ProdIntel Analyst

Status vocabulary: NOT STARTED, AUDITING, IMPLEMENTING, TESTING, BLOCKED, VERIFIED.

## P0 — correctness and safety (implemented; deployment verification BLOCKED)

| Item | Status | Evidence |
| --- | --- | --- |
| Ingestion lifecycle states | VERIFIED on the deployed API | upload sets processing then indexed or failed; archived leaves the default listing |
| File validation and configurable limits | VERIFIED | 413 over `MAX_UPLOAD_MB`; extension and text checks; limits published in `/api/system/info` |
| Duplicate detection | VERIFIED | 409 naming the existing document id |
| Re-index and versioning | VERIFIED on the deployed API | version 1 to 2 with chunks unchanged |
| Deletion removes chunks at the database | VERIFIED on the deployed API | corpus returns to 21 documents, consistency true |
| Index consistency checks | VERIFIED on the deployed API | `/api/index/consistency` |
| Ingestion error reporting | VERIFIED | errors per run, visible in the knowledge-base log |
| Background ingestion for large files | PARTIAL | queued transition verified live on a 344 KB upload; completion verified locally by test, not observed on the live instance |

Remaining P0 work is one line: observe a queued upload complete on the deployed instance. Then the frontend
build, twelve viewports and the cold/warm Lighthouse measurement, all BLOCKED on the Vercel daily cap.

## P1 — product completeness (NOT STARTED, gated on P0 verification)

1. Accounts and workspaces on Supabase Auth, with an owner column on documents, history and research jobs and
   a scope check on every query.
2. Saved answers and a shareable answer page that keeps its citations.
3. Answer feedback that feeds the labelled evaluation set.
4. HTTP security headers and a measured `npm audit` / `pip-audit` pass.
5. Incremental sync from one support desk or issue tracker, chosen with the user.

## P2 — expansion (NOT STARTED)

1. Multi-document comparison and change-over-time views.
2. Saved research briefs with scheduled refresh.
3. Team annotations on evidence passages.

## Sequencing rules

P1 does not start until P0 is verified against a live frontend build. P2 does not start until P1 is verified.
Nothing in P1 or P2 requires a paid tier; if an item does, it stops and asks with the exact cost.
