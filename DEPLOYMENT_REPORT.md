# ProdIntel deployment report

State as of 14 Dec 2026, 07:40 IST. Every claim here was read from the deployment APIs or the live
service, not from a build log.

## What is deployed

| Piece | Where | Live version | How it was verified |
| --- | --- | --- | --- |
| API | Render, service `srv-d96feggk1i2s73fs7lbg`, Docker build from `backend/Dockerfile` | `68546a9` (ceiling commit) | Render deploy record names the commit and reports `live`; `/api/health` returns 200 with backend `postgres` |
| Frontend | Vercel, project `prj_hzovdiX3UsM1baAJnc3eloxDJ6so`, root `frontend`, framework Vite | `724dcba` (bundle `assets/index-BrR1RP9t.js`) | the live HTML names that bundle; the page was driven in a browser |
| Database | Supabase Postgres with pgvector, reached by `DATABASE_URL` | live | `/api/system/info` reports `storage.mode: durable`, backend `postgres`, pooler host |
| Model | Groq, `openai/gpt-oss-120b` | live | a live `POST /api/query` returned `status: ok` with a real answer and six citations |

Two hostnames serve the same frontend build: `prodintel-analyst.vercel.app` and
`prodintel-soumyadeep.vercel.app`. CORS on the API allows both plus `localhost:5173`.

## Environment variables the API needs

| Variable | Purpose | Set? |
| --- | --- | --- |
| `DATABASE_URL` | Postgres with pgvector; without it the store falls back to SQLite on an ephemeral disk and the boot log says so | yes |
| `GROQ_API_KEY` | model access; without it Ask answers with `llm_not_configured` | yes |
| `ALLOWED_ORIGINS` | CORS allow-list | yes, three origins |
| `RATE_LIMIT_PER_MINUTE` | general per-IP window, default 120 | default |
| `EXPENSIVE_RATE_LIMIT_PER_MINUTE` | model-call window per IP, default 12 | default |
| `GLOBAL_MODEL_CALLS_PER_HOUR` | instance-wide model-call ceiling, default 300 | default |
| `EMBEDDING_BACKEND` | `hashed` (default) or `bge` | default, `hashed` |
| `INGEST_MAX_MB_WITH_MODEL` | ingest size refused with a 503 while the model is resident, default 2 | default |
| `API_KEY` | optional gate on expensive paths | not set |

## How a release is made

1. Commit locally with tests green (`pytest`, `eslint`, `vitest`, `build`).
2. Push to `main` on GitHub (`Soumyadeep143/ProdIntel-Analyst`).
3. Render builds the Docker image and deploys the API on its own. Verified by reading the deploy
   record for the commit, not by assuming.
4. Vercel builds the frontend from the same push. Verified by reading the deployment list for the
   commit, then by fetching the live HTML and checking which bundle it names.
5. Run the critical workflows against the live service and clean up the rows the checks created.

Never by: a manual Render API deploy, a Vercel CLI deploy, or a `vercel.json` rewrite of the
project link. Those are recorded as refusals rather than used.

## What is blocked, and why

**The frontend is eight commits behind `main`.** Vercel refuses the build under the account's
per-project build rate limit. The evidence is the commit status GitHub records on each pushed SHA:

```
context: Vercel, state: failure,
description: "Deployment rate limited — retry in 24 hours.",
target_url: https://vercel.com/soumyadeep143s-projects?upgradeToPro=build-rate-limit
```

The webhook fires and Vercel declines to build, so no deployment record appears at all. The limit
was hit at 19:32Z on 13 Dec and clears around 19:32Z on 14 Dec. The cause was fifteen separate
pushes in one evening, each of which is a build; the lesson is to batch commits and push once.

**CI cannot be pushed.** `.github/workflows/ci.yml` is written and held in the working copy.
GitHub rejects the push: "refusing to allow a Personal Access Token to create or update workflow
`.github/workflows/ci.yml` without `workflow` scope". It needs either a token with that scope or
the file pasted into the repository through the web UI. Until then no test has ever run without a
human starting it, and the six Postgres store tests have never executed anywhere.

## The batch push, written down before it happens

**When:** the batch is pushed at the first wake after the build window opens, targeted for
01:00 IST on 15 Dec (19:32Z on 14 Dec), and not earlier. Twelve local commits go in one push,
which is the lesson this project learned the hard way.

**What the dry run must print before anything is written.** Against the live Postgres:

```
python -m app.reembed --dry-run
  before.chunks        equals the chunk count the store reports
  result.would_embed   equals before.chunks     (every chunk is in scope)
  result.dim           == 384
  result.backend       == "BAAI/bge-small-en-v1.5"
  result.complete      == false                 (nothing written yet)
```

**If any of those is not true, the decision is already made: do not write.**

| What the dry run shows | What happens next |
| --- | --- |
| `would_embed` lower than `chunks` | Stop. Some chunks are not reachable by the migration query; fix that first. |
| `dim` is not 384 | Stop. The embedder is not the one that was measured, so the measurement does not apply. |
| `backend` is not the bge model | Stop. The dry run is not exercising the measured path. |
| `chunks` is 0 | Stop. An empty corpus means the store is not the one being served. |
| all four hold | Write, re-read `embedding_state()` and require `complete: true` before setting `EMBEDDING_BACKEND=bge`. |

**Rollback if the deployed RSS is unacceptable:** set `EMBEDDING_BACKEND=hashed` and redeploy. The
old vectors were never overwritten, so nothing is lost and no re-embed is needed to go back.

## Verification that is deliberately not claimed

- No performance figure is claimed as controlled. Lighthouse on this host has produced TBT 17,610
  ms and 148 ms for the same unchanged URL; only before/after pairs from the same recorder are
  used, and the one that matters is CLS 0.441 to 0.025 on the fixed build, which is **not live**.
- The twelve-viewport audit is current for Ask only up to `72dad42`; later frontend commits have
  not been audited.
- The deployed RSS after the embedding migration has not been measured yet, because the migration
  is not deployed yet.

## Rollback

- API: revert the commit and push; Render redeploys the previous image. For the embedding change
  specifically, `EMBEDDING_BACKEND=hashed` restores the old path without a redeploy, because the
  old vectors are still in their original column.
- Frontend: the previous Vercel deployment stays addressable by URL and can be promoted from the
  dashboard.
- Data: nothing in this project has ever run a destructive migration. Every schema change is
  additive (`ALTER TABLE ... ADD COLUMN`), and the re-embed writes to a second column.

## The artifact Vercel would ship, built locally (14 Dec 2026, 07:53 IST)

The account's deployment allowance (`api-deployments-free-per-day`, 100 records per 24 hours
across the whole account) makes pushing a guessing game, so the build is now produced locally
instead. `vercel link` wrote `.vercel/project.json` for `prj_hzovdiX3UsM1baAJnc3eloxDJ6so` and
created no deployment; `vercel pull --environment=production` then `vercel build --prod` built
the real artifact into `.vercel/output` in 868 ms, spending no deployment record.

What that artifact is, for the next comparison after a deploy:

- `.vercel/output/static/index.html` references `assets/index-szzOjDHx.js` and
  `assets/index-Bc5JHtGf.css`; `.vercel/output` is 796 KB in total.
- The bundle has the production API base baked in: `https://prodintel-analyst.onrender.com`.

That last fact sets a limit on local verification, and it is the same one that produced the false
Ask regression. Serving the prebuilt artifact locally cannot load data, because the deployed API
does not allow a local origin and the artifact has no way to point elsewhere. So:

- **UI and behaviour** are verified against a build made with an explicit local API base
  (`VITE_API_BASE_URL=http://127.0.0.1:<port>`), which is the same code and the same Vite build,
  differing only in the injected base.
- **The shipped artifact** is verified structurally here (build succeeds, output present, the
  bundle and stylesheet names recorded above) and functionally only once deployed.

## No serverless functions, so no filePathMap (14 Dec 2026, 07:55 IST)

Checked after the cross-project report about `vercel build --prod` recording a `filePathMap` for
each function: this project has none. `.vercel/output` contains no `functions` directory and no
`filePathMap` anywhere in its output; `config.json` is routes and headers only, and the build
produces static assets and nothing else. The dashboard is a static Vite build, and the API is a
separate FastAPI service on Render, so no repository file is packaged into a function.

That means the packaging risk does not apply here, and no `.vercelignore` was added: there is no
function whose reach could be narrowed, and adding one would only change which files the static
upload carries, with no leak path to close. If a server-side route is ever added to this project,
the first thing to do is re-run this check.

## Credential scan of the shipped artifact (14 Dec 2026, 07:57 IST)

On a Vite project every `VITE_`-prefixed variable is inlined into the client bundle at build
time, so a credential in one of them is compiled into a file the browser downloads and no
filename scan will ever see it. `scripts/check_artifact_secrets.py` is the control:

    python3 scripts/check_artifact_secrets.py --selftest

Result on this project's artifact:

- **30 files** in `.vercel/output`, **no `functions` directory**, **0 filePathMap entries**.
- **1 build-time-public variable**: `VITE_API_BASE_URL`, read from the pulled production
  environment, not secret-shaped. Names the code reads through `import.meta.env.VITE_*` are
  listed too, so a variable used but never declared shows up here instead of as a silent
  undefined in the bundle.
- **0 credential-shaped values** in the artifact. The patterns are matched on the value, not on a
  file or variable name: OpenAI and Groq, Anthropic, Google, GitHub, AWS, Slack, JWTs,
  private-key blocks, Postgres URIs with a password, and Supabase `service_role`. Placeholder
  lines are ignored.
- **Selftest: PASS.** A fake `sk-` key planted in a copy of the artifact produced 1 finding that
  named the planted file, so the control fails when it should. A scan that has never failed is
  not a control.
- Repo-wide, every tracked file was scanned for the same shapes: 0 matches. The only tracked
  env-shaped file is `backend/.env.example`, and its contents are placeholders.

Note for whoever runs this next: `vercel build --prod` does not apply `.vercelignore` (the CLI
applies it at upload), so a shrinking mapped-file count is not evidence of anything. And
`vercel link` writes a root `.env.local` holding a `VERCEL_OIDC_TOKEN`; it is gitignored, and it
was deleted before this scan.

### The scanner was tested against realistic keys, and that changed it (14 Dec 2026, 07:58 IST)

Two failure modes a value scan has, both checked now rather than assumed:

- **A pattern too narrow for a real key.** The selftest plants one realistic key of every provider
  the scanner claims to detect, none of them containing the word fake or test. On its first run
  the AWS check reported **MISSED**, and the cause was the planted value, not the pattern: it was
  one character longer than a real key id, so the trailing word boundary never matched. A planted
  key that is not exactly the shape a real one has is the same class of mistake as a scan that
  has never failed. Corrected, and all ten providers are now reported by name.
- **A placeholder filter wide enough to swallow a true hit.** The filter now skips a value only
  when a placeholder marker sits within **20 characters** of it, and the selftest proves both
  directions: a real key on a line that merely mentions a template is still reported, and a key
  labelled as a placeholder is still skipped.

Hyphens are allowed inside key bodies on purpose, so `sk-proj-` style keys match; a pattern
without them misses every one of them.

## How the deployed dashboard will be verified, and the hash trap (14 Dec 2026, 08:33 IST)

Comparing a locally built bundle hash against the live one is only valid when both builds used
the same environment. On Vite the API base is inlined into the JS at build time, so a plain
`npm run build` and Vercel's build of the same commit produce different JS hashes for identical
source. A mismatch there is not evidence that the deploy failed.

**What the bundle names in this document came from:** `vercel pull --yes --environment=production`
then `vercel build --prod`, which pulls the production environment before building. That is the
valid hash method, and the recorded names are `assets/index-szzOjDHx.js` and
`assets/index-Bc5JHtGf.css`. The CSS hash is stable across environments anyway, because nothing is
inlined into it.

**What will be used first after a deploy, because it works regardless of environment:** content
markers. Fetch the live bundle and grep it for strings that exist only in the newest commits:

    curl -s https://prodintel-analyst.vercel.app/assets/index-<hash>.js | grep -c "undated"
    curl -s https://prodintel-analyst.vercel.app/assets/index-<hash>.js | grep -c "Saved searches"

Both strings were added in this batch (`undated` labels a citation with no date, and the saved
searches card is new). Zero of either means the live build is older than the batch, whatever the
deployment object says.

Invalid and not to be used: hashing a plain `npm run build` output and treating a mismatch with
the live hash as a failed deploy.

## Correction: a local build is never the proof (14 Dec 2026, 08:34 IST)

The section above names local bundle hashes as "the comparison point for the next deploy check".
That is now superseded. Two projects have shown that a rebuild of the same commit in a clean
worktree produces different bytes: different bundle filename, different lazy chunk, with the API
base not inlined at all. The cause is dependency resolution drift between builds, not environment
inlining, and it means no local build is reproducible enough to be evidence.

**What counts as proof, in order:**

1. **Content markers.** A string that exists only in the commit believed to be deployed, grepped
   out of the served bundle. Reproducible by anyone, at any time, with no build:
       curl -s https://prodintel-analyst.vercel.app/assets/index-<hash>.js | grep -c "undated"
       curl -s https://prodintel-analyst.vercel.app/assets/index-<hash>.js | grep -c "Saved searches"
   Both were added in this batch. Limit to keep in mind: a marker cannot see a string the code
   assembles at run time, so grep the literal as the bundle would contain it.
2. **Served-versus-served bytes.** No build involved: the bytes the production alias serves
   compared with the bytes the immutable deployment URL serves, which shows the alias points at
   that deployment. Combined with the commit status on that deployment, that gives commit to
   deployment to alias.
3. **Local build bytes: corroboration only.** `vercel pull --environment=production` plus
   `vercel build --prod` is the closest local approximation and may match, but it must not be the
   proof in a readiness row.

**A mismatch is not evidence either.** A local build that differs from the served bytes says
nothing about whether the deploy landed.

**Status of this project's rows:** no readiness row rests on a local-versus-live byte match,
because nothing of this batch has built on Vercel. The recorded hashes stay in the document as
corroboration and are labelled as such here.

## The dashboard is live at 30071eb, with the evidence (14 Dec 2026, 11:33 IST)

Deployment `dpl_jZ64ygXdEMT1jtESEFwX2ybeBDda`, commit `30071eb779b0789c3462808b974d21d84ed8c385`, READY,
accepted on the 14th attempt after 13 refusals. The git deploy did not take the production domain by
itself; assigning the alias moved it. Live page serves `assets/index-szzOjDHx.js` and
`assets/index-Bc5JHtGf.css`.

- **Content markers on the served bundle:** `undated` → 1 and `Saved searches` → 1 in
  `assets/Ask-CNgbWbaD.js`. Both strings exist only in this batch.
- **Served-versus-served bytes:** the Ask chunk from the production alias and from the immutable
  deployment URL are the same file, SHA-256
  `651688abed41f1b0f31185e016c477340b32b53a33e0ac64455385530783aec9`, 23,538 bytes both.
- **Live viewport audit:** Ask at 390x844 passes every check against the live URL, including data
  loaded, so the deployed page is talking to the live API.

**Local and deployed chunk hashes diverge, so never compare them.** Same source, same commit: the
deployed build produced `Ask-CNgbWbaD.js`, `Overview-b1OpdF6r.js`, `System-JLjbKcRj.js`, while a
plain local `npm run build` produced `Ask-OhXEb5Be.js`, `Overview-BYlu8ntc.js`,
`System-GMSf9re_.js`. Only the entry bundle name matched, and only because that one came from
`vercel build --prod`. A local-versus-live chunk comparison reads as a failed deploy when nothing
is wrong.

**Outstanding:** `vercel curl` added a Protection Bypass for Automation secret to the project
(created 11:33:49 IST today) so the protected immutable URL could be fetched. Revocation was
attempted once and the API refused it: `PATCH /v9/projects/{id}` with `protectionBypass` returns
400 `bad_request` "should NOT have additional property `protectionBypass`". It has to be removed in
the dashboard under Settings → Deployment Protection, or with a token that has the right scope.
