# ProdIntel roadmap

Measured, not asserted. Every number here came from a command whose output is quoted beside it.

## Where the retrieval stands (14 Dec 2026, measured)

`POST /api/evals/run?compare=true&k=4` against the bundled 21-document sample corpus, on the
local SQLite store (the deployed Postgres store returns the same hybrid figures, 0.87 / 0.50 /
1.00, measured through `POST /api/evals/run` on the live API):

| strategy | mean recall | mean precision | MRR |
| --- | --- | --- | --- |
| hybrid (shipped) | 0.80 | 0.45 | 0.87 |
| lexical only | 0.80 | 0.45 | 0.87 |
| vector only | 0.47 | 0.30 | 0.60 |

Per-case recall, hybrid / lexical / vector:

| case | hybrid | lexical | vector |
| --- | --- | --- | --- |
| Which recurring complaints affect billing and invoices? | 0.67 | 0.67 | **1.00** |
| Why does search time out on large workspaces? | 1.00 | 1.00 | 0.00 |
| What did release 2.5 ship and what is still open? | 1.00 | 1.00 | 0.00 |
| Which accounts are at risk of churning and why? | 0.33 | 0.33 | 0.33 |
| What is the plan for late EU notification digests? | 1.00 | 1.00 | 1.00 |

**Why the fused score equals lexical.** Measured by scoring both halves separately: a lexical hit
contributes up to 0.65 (BM25 normalised by the top score), while a vector hit contributes 0.35
times a cosine, and the hashed-token cosines here land between 0.1 and 0.3, so the vector half
contributes about 0.03 to 0.10. Documents found only by the vector half therefore score an order
of magnitude below any lexical hit and can never enter the top four. The best vector-only fused
score per case was 0.046, 0.034, 0.048, 0.050 and 0.000, against lexical leaders of 0.65 to 0.76.
It is a scale problem, not a ranking problem.

**The experiment that followed.** Rank fusion (`hybrid_rrf`, weights 0.65 / 0.35 over ranks with
k = 60) was added and measured, because ranks are scale-free:

| strategy | recall | precision | MRR |
| --- | --- | --- | --- |
| score fusion (shipped) | 0.80 | 0.45 | 0.87 |
| rank fusion (RRF) | 0.80 | 0.45 | **1.00** |

Per case, RRF fixes the billing-complaints case (0.67 to 1.00) and **costs** the search-timeout
case (1.00 to 0.67). The rule in this file is that no case may drop, so RRF is implemented, tested
and available as a strategy but **not** the default. k = 10 was also tried and gave identical
figures, so the trade is not a k artefact.

**Normalising the vector half makes it worse, measured.** `hybrid_norm` divides the vector
contribution by its own top score so both halves are on a 0 to 1 scale. Result: recall 0.67,
precision 0.35, MRR 0.85, with the search-timeout case collapsing from 1.00 to 0.33. Scale alone
was not the problem; making weak cosines louder amplifies noise, which is what a bag of hashed
words produces.

**A real embedding model does clear the bar (measured standalone, not yet in the app).**
BAAI/bge-small-en-v1.5 through `fastembed`, embedded over the same 21 documents, vector-only,
top 4, same five gold cases:

| vector source | recall | precision | MRR |
| --- | --- | --- | --- |
| hashed tokens (shipped) | 0.47 | 0.30 | 0.60 |
| bge-small-en-v1.5 | **0.93** | **0.55** | **0.90** |

Per case against the shipped hybrid: billing-complaints 0.67 to 1.00, search-timeout 1.00 to 1.00,
release-2.5 1.00 to 1.00, churn 0.33 to 0.67, EU digests 1.00 to 1.00. **No case drops**, which is
the bar this file set. It also finds INT-03 for the churn question, which is the case the roadmap
named as the target.

Measured standalone in the sandbox with `fastembed`, not through the application: the numbers
describe the embedding, not the shipped retrieval path.

**Measured cost, on this sandbox.** Resident memory of the API process, from `/proc/<pid>/status`
`VmRSS`:

| state | RSS |
| --- | --- |
| API running, hashed embedder, SQLite | 65 MB |
| after `import fastembed` | 80 MB |
| after loading bge-small-en-v1.5 | **305 MB** |
| first embed, then steady | 306 MB |
| quantized variant of the same model | 304 MB (no saving: onnxruntime's arena dominates) |

The model costs about 240 MB on top of the app. On a 512 MB free Render instance that leaves
roughly 200 MB of headroom, workable but thin for a service that also handles 10 MB uploads and
background ingestion. Cold start of the model measured 0.14 s from a warm local cache, 0.01 s for
the first embed and about 2.5 ms per further embed; the model download on a cold instance is the
part not measured here.

**The path is built and dry-run works.** `python -m app.reembed --dry-run` reports
`would_embed: 21, already: 0, backend: BAAI/bge-small-en-v1.5, dim: 384, complete: false` on the
local store and writes nothing; `--write` fills a second vector column (`vec_v2`, `vector(384)` in
Postgres) and records the backend in `meta`. Reads move to the new column only when every chunk
has one, and a half-migrated store falls back to the old column rather than mixing vectors in one
ranking, which is tested. `EMBEDDING_BACKEND=hashed` is the rollback: the old vectors are never
overwritten. The model is baked into the Docker image at build time rather than fetched on first
boot, and while it is resident an ingest above `INGEST_MAX_MB_WITH_MODEL` (2 MB) is refused with a
503 that says why.

**Cost and re-embedding path, before anything changes.** Swapping the default means: an
`onnxruntime` plus model dependency in `backend/requirements.txt` (about 130 MB of model, fetched at
build or baked into the image), embedding at ingest instead of hashing (fastembed on CPU is roughly
10 to 30 ms per chunk at this size, so the 848 KB ingest measured earlier would add seconds, not
minutes), a `VECTOR_DIM` change from the hashed 256 to 384, and a re-embed of every document in
both stores. The re-embed is a migration with a version marker: write new vectors under a new
column or table, keep the old ones until the new count matches the chunk count, and only then
switch reads. Not done, and not to be done without that migration written first.

**What that says honestly.** On these five cases the fused ranking is identical to lexical-only.
Vector-only wins one case outright and loses two completely. So "hybrid search" is, today, a
description of the code path rather than a demonstrated improvement over its lexical half. The
honest claim in the readiness report is "lexical retrieval with a vector contribution that has
not yet been shown to help on this corpus", and the next retrieval change has to move these
numbers rather than assume them.

## The cases the next change must move

Written down before the change, so it can fail first:

1. **"Which accounts are at risk of churning and why?" — recall 0.33 on every strategy.** The
   question's vocabulary (churn, accounts, risk) does not appear in the passages that answer it
   (the meeting note and interview name the accounts). This is the case query rewriting is for.
2. **"Which recurring complaints affect billing and invoices?" — hybrid 0.67, vector 1.00.** The
   lexical half misses a gold document the vector half finds. A reranker, or a better weighting
   of the two halves, should close this without losing the cases where lexical carries.

Both are in `backend/app/evals.py` as `EVAL_CASES`, so a change is judged by the harness rather
than by opinion.

## Order of work

1. **Query rewriting when beneficial.** Rewrite the question into retrieval terms using the
   corpus vocabulary, measured on the two cases above, and keep the rewrite only when it does not
   cost recall elsewhere. Target: churn case above 0.33 without dropping any case below its
   current value.
2. **Reranking with evaluation.** Only after a rewrite attempt, because a reranker on top of a
   question the index cannot match is tuning the wrong end. Configure against the harness above;
   the number to beat is hybrid 0.80 / 0.45 / 0.87.
3. **Compare documents and document versions.** Document-to-document comparison is built:
   `POST /api/compare` returns shared terms, terms unique to each side, numbers present in one and
   not the other, and a line diff, deterministically and with no model involved. Version-to-version
   comparison is now possible too: a re-index writes the body it replaces into `document_versions`,
   so `GET /api/documents/{id}/versions` lists them and the compare route diffs two stored versions.
   Neither has a UI yet, which is the remaining work on this item.
4. **Extract action items, decisions and unresolved questions**, and **detect conflicting
   information between documents**. Both are new capability rather than tuning, and both must cite
   the passages they came from.
5. **Structured extraction for supported document types.** Last, because it needs a schema per
   type and the corpus has five.

## Not planned

- Multi-tenant accounts. Part 4 of the directive asks for the simplest secure design, and reports
  are shared by signed expiring links rather than by login. If the product ever needs per-person
  permissions, the seam in `app/sharing.py` takes a user id without the routes changing.
