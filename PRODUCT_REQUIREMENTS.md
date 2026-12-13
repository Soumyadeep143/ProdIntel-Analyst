# Product requirements — ProdIntel Analyst

## Who it is for

A product manager or support lead at a small B2B SaaS company who has to answer questions like "what are
customers actually complaining about" and "which accounts are at risk" from material that lives in five
different tools: a support desk, a GitHub issue tracker, PRDs, release notes and customer interview notes.

They are not looking for a chatbot. They are looking for an answer they can defend in a meeting, which means
the evidence has to be visible and checkable in the same screen as the claim.

## The problems this product solves

1. **Evidence is scattered.** The same complaint exists as a ticket, an issue and a line in an interview.
   Reading all three before answering is the job nobody has time for.
2. **Model answers cannot be trusted without sources.** A confident paragraph with no citation is worse than
   no answer, because it has to be re-verified before it can be repeated.
3. **Retrieval quality is invisible.** Teams cannot tell whether a bad answer came from a bad question, bad
   documents or a bad index.

## Primary workflows

| Workflow | What the user does | What the product must do |
| --- | --- | --- |
| Ask | Types a question, reads the answer | Retrieve first, answer only from retrieved evidence, cite every claim with the document id and the passage, show the retrieved passages beside the answer |
| Ingest | Drops files or re-seeds the sample corpus | Validate type/size/content, reject duplicates with the existing id, chunk and index, report per-file outcome, queue large files instead of blocking |
| Inspect | Opens a document from a citation | Show the body, the chunk boundaries with character ranges, metadata, linked documents, and its lifecycle status and version |
| Research | Asks for a brief | Run a multi-stage pipeline whose progress is read from the API, and return a brief with the sources used |
| Judge quality | Opens analytics | Show real latency, citation counts, per-model usage and a labelled retrieval evaluation with recall, precision and MRR from an actual run |
| Operate | Opens system | Show storage durability, model resolution, limits and rate limits, all read live |

## Existing capabilities (baseline, not to be broken)

Hybrid retrieval (Postgres full-text fused with pgvector term vectors), grounded answers with citations,
document ingestion with validation, research pipeline, search history, analytics, retrieval evaluation,
durable Postgres storage, per-IP rate limiting, prerendered static frame, twelve-viewport responsive layout.

## Missing capabilities (P1 and P2, not started)

- Multi-user accounts and per-user workspaces (Supabase Auth is the chosen route).
- Saved answer collections and sharing.
- Incremental sync from a support desk or issue tracker, rather than file upload.
- Answer-level feedback that feeds the evaluation set.

## API and database requirements

- REST over FastAPI, JSON only, structured errors `{error:{code,message,detail}}`.
- Postgres + pgvector in production, SQLite for local development; both stores must expose the same surface
  (enforced by `tests/test_store_parity.py`).
- Additive migrations only, with defaults, applied at startup.
- Every endpoint that spends model tokens is rate limited per IP and can require an API key.

## Security and privacy requirements

- No personal data beyond what the user uploads; no auth in the demo because there are no accounts.
- Uploads validated by extension, size and readable text before indexing; nothing is executed.
- CORS restricted to the production dashboard origin.
- Model output rendered as React elements, never as HTML, so retrieved text cannot inject markup.
- Secrets only in environment variables; none in the repository or the bundle.

## Deployment requirements

- Frontend on Vercel (static), API on Render (free), database on Supabase.
- Deploy on push, never by hand.
- Health endpoints for uptime monitoring: `/health` (fast) and `/api/health` (detailed, optional live probe).

## Acceptance criteria for the product

1. A question answered only from indexed evidence, with a citation per claim, on a phone at 320px.
2. No evidence means "no evidence found", never an invented answer.
3. Upload, re-index, archive and delete all visible and verifiable in the UI and at the database.
4. Every number on screen traceable to an API response.
5. Twelve viewports with no horizontal overflow and no console errors.
