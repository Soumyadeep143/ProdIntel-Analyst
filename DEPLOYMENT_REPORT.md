# Deployment report — ProdIntel Analyst

| Component | Platform | URL | Deploy path |
| --- | --- | --- | --- |
| Dashboard | Vercel | https://prodintel-analyst.vercel.app | git push to `Soumyadeep143/ProdIntel-Analyst@main`, git-linked |
| API | Render (free) | https://prodintel-analyst.onrender.com | `render.yaml`, autoDeploy on push |
| Database | Supabase Postgres + pgvector | pooler host in `DATABASE_URL` | managed |

## This deployment

- Commit `8732d73` — the UI rebuild. Push triggered the Vercel build automatically; the live document
  switched from `assets/index-BQs9DNiC.js` to `assets/index-Be3KC5JX.js` within ~90 s. No manual deploy.
- Commit `docs: describe the dashboard design system…` — documentation only.
- Render was not redeployed by hand at any point. The API serves the same code as before this pass; no
  backend file changed.

## Persistence evidence

`/api/health` reports `storage.mode = durable`, `backend = postgres`, and `counts.last_indexed_at`
`2026-12-13T12:18:41Z` while the process uptime was about 18 minutes at the time of the call. The corpus
therefore predates the running process: it survived the restarts that happened earlier in the day,
including the suspend/wake and redeploy recorded in the project history. `DATABASE_URL` points at the
Supabase pooler, so documents, chunks, vectors and history are not on the instance disk.

## Configuration

- `ALLOWED_ORIGINS` allows the production dashboard only. A preview served from a LAN address is refused
  by CORS, which is the intended behaviour and was observed during local testing.
- `VITE_API_BASE_URL` is set in Vercel. The client also defaults to the production API when the variable is
  missing, so a forgotten setting can no longer ship a build pointed at `localhost`.

## Known deployment risks

1. **Free instance cold start.** The first request after idle takes tens of seconds; the UI shows its
   loading state and a timeout message rather than hanging, but a first-time visitor waits.
2. **Render GitHub app coverage is a selected list, not all repositories.** Pushes to this repo did produce
   Vercel deploys; the Render webhook for this service is not proven by this pass.
3. **No rate limiting.** The public API is unauthenticated and unmetered.
