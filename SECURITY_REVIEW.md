# Security review — ProdIntel Analyst

Scope: the deployed dashboard and API as they exist on 13 Dec 2026. This is a code and configuration
review with targeted live checks. **It is not a penetration test and no third-party audit has been done.**

## What was reviewed and what was found

| Area | Finding | Status |
| --- | --- | --- |
| Public API abuse | No authentication by design, and every answer spends model tokens. Per-IP sliding window added: 120 req/min generally, 12/min on the five endpoints that call the model or write the index, 429 with `Retry-After`. Optional `X-API-Key` (or Bearer) gate on those endpoints. | Fixed |
| Upload handling | Extension allow-list, `MAX_UPLOAD_MB` cap enforced before parsing, empty/short-text rejection, duplicate rejection by content hash. Files are parsed as text only; nothing is executed. | Reviewed, adequate |
| Injection through retrieved content | Model output and document text are rendered as React elements. `tests/markdown.test.jsx` asserts that `<script>` and `<img onerror>` in model output are escaped, not rendered. | Verified by test |
| CORS | `ALLOWED_ORIGINS` restricted to the production dashboard. A preview origin is refused, observed during local testing. | Reviewed |
| Secrets | `GROQ_API_KEY`, `DATABASE_URL`, `API_KEY` live in platform environment variables only. `grep` of the built bundle finds no key material. No secret is in the repository. | Reviewed |
| Transport | HTTPS only on both hosts; the API is reached over TLS from the dashboard. | Reviewed |
| Error disclosure | Errors return `{error:{code,message}}` without stack traces. Provider errors keep their status and message but not the key. | Reviewed |
| Rate limit bypass | The client key is the first `X-Forwarded-For` hop, which a client can spoof if it reaches the app without a proxy. Render terminates the connection and sets the header, so spoofing requires bypassing Render. Worth re-checking if the API is ever moved behind another proxy. | Known limitation |
| Data deletion | Deleting a document removes its chunks in the same transaction path; verified at the database by test and on the deployed Postgres instance. | Verified |
| Dependency surface | React, Vite, FastAPI, psycopg, pypdf. No auth library, no ORM, no session store. `npm audit` and `pip-audit` were **not** run in this pass. | Not measured |
| HTTP security headers | `frontend/vercel.json` now sets `X-Content-Type-Options: nosniff`, `Referrer-Policy: strict-origin-when-cross-origin`, `X-Frame-Options: DENY`, `Permissions-Policy`, and immutable caching for hashed assets. Deliberately **no Content-Security-Policy yet**: a CSP that is wrong breaks the page, and it cannot be verified without a deployment. | Configured, unverified until the next deployment |
| Multi-user authorization | Not applicable: there are no accounts. If accounts are added (P1), every document and history row needs an owner column and every query a scope check. | Not applicable today |

## Deliberate non-goals

No login wall on the demo, because there are no accounts and no personal data. That decision is recorded in
PRODUCT_REQUIREMENTS.md and must be revisited the moment accounts exist.
