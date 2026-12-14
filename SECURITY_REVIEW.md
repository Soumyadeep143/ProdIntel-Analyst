# ProdIntel security review

Reviewed 14 Dec 2026 against the deployed service, not against intentions. Each row says what is
enforced, where it is enforced, and how it was checked.

## What is enforced today

| Control | Where it lives | Checked how | Status |
| --- | --- | --- | --- |
| Workspace isolation for questions | `Retriever.search`, inside the retrieval path | a two-document collection answered only from those documents, with leak tests in `test_collections.py` | VERIFIED live |
| Date and metadata filters cannot be bypassed by the interface | same place as the scope | unit tests call the API directly, not the UI | VERIFIED local |
| Per-IP request limits | `RequestLimitsMiddleware` | 429 with `rate_limited` and a retry-after; 120/min general, 12/min on model-calling paths | VERIFIED live (`/api/system/info`) |
| Instance-wide model-call ceiling | same middleware, one key for the whole instance | five requests from five different addresses against a ceiling of three: 200, 200, 200, 429, 429, and `/health` still answers | VERIFIED local, live after deploy |
| Optional API key gate on expensive paths | same middleware | 401 `api_key_required` when `API_KEY` is set; not set on this deployment | IMPLEMENTED, not enabled |
| Upload validation | `/api/documents/upload` | extension allow-list, `MAX_UPLOAD_MB` 10, 413 on oversize, 415 on extension, 409 on duplicate bytes | VERIFIED live |
| Deletion removes chunks and vectors | store delete path | chunk rows asserted gone in the store test and in a live delete | VERIFIED live |
| Report access refusal | `app/sharing.py` + report routes | owner reads own report; a different session gets 403; an unknown id gets a byte-identical 403 | VERIFIED live |
| CORS restricted | `ALLOWED_ORIGINS` on Render | two deployed origins plus localhost; a third origin is refused by the browser | VERIFIED live |
| No secrets in the frontend bundle | build | the bundle contains only `VITE_API_BASE_URL`; the model key and `DATABASE_URL` are server-side environment variables | reviewed |
| Secrets never in the repository | repository | `.env` is not tracked; tokens are held in the user's vault and fetched per use | reviewed |
| No private data behind a public URL | reports | a report is readable only by the session that asked, and sharing is closed by default | VERIFIED live |
| Storage durability is visible | `/api/health`, `/api/system/info`, boot log | `database.backend` on every health call; a startup warning when the store is a non-durable local disk | VERIFIED live |

## What is absent, and the risk it carries

1. **No authentication anywhere.** Every read endpoint is public. For a portfolio deployment of a
   sample corpus that is a deliberate choice, and it is only defensible because the corpus is
   sample data. If real business documents were ever ingested here, this would be the first thing
   to fix, and the sharing seam already takes a user id so the routes would not change.
2. **Model spend is capped but not free.** The instance ceiling is 300 model calls per hour; at
   the time of writing that is the only thing standing between a stranger and the owner's Groq
   bill. A global ceiling is a blunt instrument: one determined caller can exhaust an hour of
   capacity for everyone. The alternative, an API key, would break the public demo.
3. **No dependency vulnerability scanning and no secret scanning in CI.** Both are one workflow
   step away, but the workflow itself is blocked on token scope, so neither runs.
4. **No CSRF concern exists yet** because there are no cookies and no sessions; the day sessions
   arrive, this becomes a real control to add rather than a checkbox.
5. **No audit log for sensitive operations.** Deletion and re-index are recorded in the ingest job
   history, but there is no append-only record of who did what, because there is no "who".
6. **No encryption at rest under our control.** Data lives in Supabase Postgres, which encrypts at
   rest at the platform level; the application does not add field-level encryption.
7. **Logs can contain question text.** The application logs route names and errors, and query text
   is stored in the `queries` table by design. If the corpus ever held customer documents, the
   question text would be as sensitive as the documents.

## Prompt-injection surface

The corpus is data, not instruction. The answer prompt places retrieved passages in a user
message under an "Evidence:" heading, and the system prompt tells the model to answer only from
those passages and to cite ids. That reduces but does not remove the risk: a document containing
instructions could still steer an answer. There is no instruction-following guard beyond the
system prompt, and no test that injects a hostile document. This is a known gap rather than a
mitigation.

## Controls that were checked by breaking them

- With the API stopped, the Ask view shows error toasts naming the reason rather than empty cards,
  so a failure is visible instead of looking like an empty corpus.
- With a report id that does not exist, the route answers exactly like one the caller may not
  read, so the endpoint cannot be used to enumerate reports.
- With a question scoped to a two-document collection, the answer cited only those two documents.

## Recommendations, in order

1. Add the CI workflow (tests, lint, build) and then a dependency audit step, once the token scope
   allows workflow files.
2. If the corpus ever holds real documents: add the signed-link sharing as the only access path,
   add an audit log, and move question text out of the primary database or add a retention job.
3. Add a hostile-document injection test to the answer path before claiming the prompt is safe.

## Share links (14 Dec 2026)

Sharing is signed expiring links, no accounts. What the implementation does, and what it does
not do yet:

- The token is 32 random bytes from `secrets.token_urlsafe`, returned once at mint time. Only
  its SHA-256 is stored in `share_grants.token_hash`, so a copy of the database cannot be
  replayed as a live link. Comparisons use `secrets.compare_digest`.
- A link carries an expiry (`SHARE_LINK_TTL_HOURS`, default 168, 1 to 720 accepted per mint) and
  can be revoked; revocation is idempotent and the second attempt reports nothing changed.
- A wrong, expired or revoked token answers 404 with one body, so the answer never distinguishes
  "no such link" from "not this link".
- Minting and listing are owner-only: the session that asked the question owns the report, and
  the session that ingested a document owns the document. A document indexed without a session
  refuses to share with a reason rather than falling open.
- A link is a bearer credential in a URL, so it is readable by anyone who sees the URL, and it
  will appear in browser history and in any proxy log that records the path. That is the
  accepted cost of links without accounts; the short default lifetime and revocation are the
  mitigations. `use_count` and `last_used_at` record that a link was opened, not by whom.
- Not rate limited yet beyond the app's general public-API limits, and the share routes are not
  behind `API_KEY`. Worth adding when the UI ships, because a mint loop is cheap for the caller.
