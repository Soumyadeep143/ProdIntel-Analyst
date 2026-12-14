# ProdIntel product requirements

Written against the master directive's Part 3 (product architecture) and Part 2 Project 1. Every
requirement below has a status and, where it is done, the evidence that says so. Where it is not
done, it says that plainly.

## Target users

1. **Product and engineering leads** who need to answer "what do customers actually say about X"
   without reading forty tickets.
2. **Support operations** who need the evidence behind a claim before they repeat it.
3. **Researchers and analysts** working over a private document set who need traceability more than
   they need fluency.

## Problems being solved

- Answers over documents are untrustworthy when you cannot see the passage behind them.
- A corpus of tickets, specs and notes is unreadable at the size where it starts to matter.
- "Confident" summaries hide whether the evidence was thin. The reader cannot tell a well-covered
  answer from a lucky one.

## Primary workflows

1. **Ask** a question, read the answer, open the passages it cites, pin the one that matters.
2. **Narrow** the question to a collection, a source type, a date window, an author or a tag, and
   see that the filters applied to the retrieval rather than to the display.
3. **Keep** a question as a saved search with its filters, and keep a passage as saved evidence
   with the question it answered.
4. **Export** an answer as a report that carries its evidence and labels the answer as
   interpretation.
5. **Manage** the corpus: upload, watch ingestion, re-index, archive, delete, and check index
   consistency.

## Requirements and status

| # | Requirement | Priority | Status | Evidence |
| --- | --- | --- | --- | --- |
| 1 | Document ingestion lifecycle with queued, processing, indexed, failed, archived | P0 | VERIFIED live | status transitions observed end to end on the deployed API |
| 2 | Upload validation and configurable limits | P0 | VERIFIED live | extension allow-list, 10 MB cap, 413 and 415 responses |
| 3 | Duplicate detection | P0 | VERIFIED live | 409 naming the existing document |
| 4 | Re-indexing and version management | P0 | VERIFIED live | version bump with `previous_version` |
| 5 | Deletion removes chunks and embeddings | P0 | VERIFIED live | chunk rows asserted gone, store test and live delete |
| 6 | Index consistency checks | P0 | VERIFIED live | `/api/index/consistency` difference 0 |
| 7 | Ingestion error reporting | P0 | VERIFIED live | errors surfaced in job history and the activity list |
| 8 | Background ingestion that does not block reads | P0 | VERIFIED live | unrelated requests answered in 0.69 to 1.21 s during an ingest that previously blocked them for 60 s |
| 9 | Every answer traceable to retrieved evidence | P0 | VERIFIED live | citations with document ids, passage numbers and matched terms; no-evidence path returns nothing rather than inventing |
| 10 | Distinguish direct evidence from model interpretation | P0 | VERIFIED live | the exported report says so in words; a test asserts the wording |
| 11 | No fabricated citations | P0 | VERIFIED live | ids are copied from retrieved documents; an uncited passage is listed as uncited rather than hidden |
| 12 | No document leaks between workspaces | P0 | VERIFIED live | scope enforced inside `Retriever.search`, leak tests, and a scoped answer that cited only its two documents |
| 13 | Permission changes enforced at the backend | P0 | VERIFIED live | the same enforcement point; the interface cannot widen it |
| 14 | Collections and workspaces | P1 | IMPLEMENTED, TESTING | create, add, remove, delete, verified by click-through against the live API |
| 15 | Search across selected collections | P1 | IMPLEMENTED, TESTING | scope travels with the question and is enforced in retrieval |
| 16 | Filters by source, document, date and metadata | P1 | IMPLEMENTED, TESTING | all four enforced in retrieval; date and metadata are newer than the deployed frontend |
| 17 | Saved searches | P1 | IMPLEMENTED, TESTING | both stores, API, UI; keeps source type, uploaded-only, collection scope and date window |
| 18 | Saved evidence and citations | P1 | IMPLEMENTED, TESTING | pin a passage with the question it answered; refuses an unknown document id |
| 19 | Conversation history with source references | P1 | VERIFIED live | `/api/history` scoped by session, rendered in the rail |
| 20 | Exportable evidence-backed reports | P1 | IMPLEMENTED, TESTING | Markdown download with every citation and the interpretation caveat |
| 21 | Shareable reports with access controls | P1 | BLOCKED | seam and routes exist and refuse by default; the sharing shape is the user's decision |
| 22 | Document-level access permissions | P1 | NOT STARTED | depends on the same decision; the enforcement point exists |
| 23 | Evidence coverage shown without claiming correctness | P2 | IMPLEMENTED, TESTING | coverage block with a stated limitation; tests pin the wording |
| 24 | Hybrid search | P2 | IMPLEMENTING | measured against its halves; the fusion does not yet beat lexical alone on this corpus |
| 25 | Configurable reranking with evaluation | P2 | NOT STARTED | the harness exists; the measurement says the embedding is the weaker term |
| 26 | Query rewriting | P2 | NOT STARTED | target case re-scoped after the embedding measurement |
| 27 | Compare documents and versions | P2 | NOT STARTED | version history stored and returned; no diff surface |
| 28 | Extract action items, decisions, open questions | P2 | NOT STARTED | |
| 29 | Identify conflicting information | P2 | NOT STARTED | |
| 30 | Structured extraction per document type | P2 | NOT STARTED | |

## Acceptance criteria for calling this product done

1. Every P0 row VERIFIED on the deployed service, not locally.
2. Every P1 row either VERIFIED or explicitly BLOCKED with the decision named.
3. The twelve-viewport audit current on the deployed build for every view.
4. CI green on push, with the Postgres store tests executing rather than skipping.
5. The live frontend serving the same commit as `main`.
6. The readiness report's claims each traceable to a command, a screenshot or a recorded
   measurement, with no absolute performance figure presented as controlled.

Items 1 and 2 are close. Items 3 to 5 are blocked by the deploy limits and the token scope rather
than by code, which is why they are written here as criteria rather than as promises.
