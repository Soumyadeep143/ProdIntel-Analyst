"""Bundled sample corpus.

This is the dataset the app ships with so a fresh deployment is never empty.
It is written for a fictional analytics product, "Helio", and every document is
labelled `dataset=sample` in storage and as "Sample data" in the UI. It is
demo content, not customer data.
"""
from __future__ import annotations

from typing import Any

SAMPLE_VERSION = "2026-12-01"

_DOCS: list[dict[str, Any]] = [
    {
        "id": "SUP-1042",
        "source_type": "support_ticket",
        "title": "SUP-1042 Search results time out for workspaces over 500k rows",
        "author": "Priya Nair (Support)",
        "created_at": "2026-11-18T09:12:00Z",
        "tags": ["search", "performance", "enterprise"],
        "related_ids": ["GH-318", "PRD-07"],
        "body": (
            "Customer: Meridian Logistics (Enterprise, 1,400 seats). Reported 2026-11-18.\n\n"
            "Symptom: dashboard search returns a 504 after 30 seconds when the workspace holds more "
            "than roughly 500,000 rows. Reproduced twice on the customer's workspace (WS-2291).\n\n"
            "Impact: their operations team uses search as the entry point for every shift handover, so "
            "they fall back to CSV exports. Account health flagged as at-risk by CSM on 2026-11-20.\n\n"
            "Workaround given: narrow the date filter to 30 days. Customer says that is not acceptable "
            "for audit work.\n\n"
            "Related: GH-318, PRD-07. Severity: P1."
        ),
    },
    {
        "id": "SUP-1055",
        "source_type": "support_ticket",
        "title": "SUP-1055 Invoice totals disagree with usage page for 3 accounts",
        "author": "Daniel Okoye (Support)",
        "created_at": "2026-11-21T14:40:00Z",
        "tags": ["billing", "invoices", "trust"],
        "related_ids": ["SUP-1061", "MTG-0912"],
        "body": (
            "Three accounts (Northwind, Brightline Labs, Kestrel Media) reported that the November "
            "invoice total is 4-9% higher than the number shown on the in-app usage page.\n\n"
            "Root cause: the invoice includes overage for API calls that are counted at the workspace "
            "level, while the usage page counts them per seat. Finance customers notice the gap and ask "
            "for a written explanation.\n\n"
            "Nine similar tickets were merged into this one during the week of 2026-11-17, making "
            "billing clarity the second largest ticket driver this quarter after search latency.\n\n"
            "Requested: a line-item breakdown on the invoice PDF and a matching definition of "
            "'API call' on both surfaces."
        ),
    },
    {
        "id": "SUP-1061",
        "source_type": "support_ticket",
        "title": "SUP-1061 CSV export silently truncates at 10,000 rows",
        "author": "Priya Nair (Support)",
        "created_at": "2026-11-22T08:05:00Z",
        "tags": ["exports", "data-integrity"],
        "related_ids": ["SUP-1055", "GH-327"],
        "body": (
            "Exports larger than 10,000 rows are cut off without any warning in the UI or in the "
            "downloaded file. Four customers discovered the truncation after importing the file into "
            "their own warehouse and reconciling totals.\n\n"
            "This is a data-integrity complaint rather than a usability complaint: customers lose trust "
            "when a download looks complete and is not. Two of the four asked for a written incident "
            "note for their own compliance records.\n\n"
            "Suggested fix from support: block the export with a clear message and offer the async "
            "export job instead of silently trimming."
        ),
    },
    {
        "id": "SUP-1068",
        "source_type": "support_ticket",
        "title": "SUP-1068 Alert digests arrive 6-8 hours late on the EU region",
        "author": "Marco Bianchi (Support)",
        "created_at": "2026-11-25T11:20:00Z",
        "tags": ["notifications", "reliability", "eu"],
        "related_ids": ["GH-331", "RN-2.4"],
        "body": (
            "Six EU workspaces reported that the daily alert digest arrives between 04:00 and 06:00 UTC "
            "instead of the configured 22:00 UTC. The digest content itself is correct.\n\n"
            "Cause under investigation: the notification scheduler processes EU tenants in the same "
            "queue as US tenants and falls behind during the US evening peak.\n\n"
            "Customer sentiment is mild (workaround: check the dashboard directly) but three of the six "
            "are on annual plans and mentioned it in their quarterly review."
        ),
    },
    {
        "id": "SUP-1074",
        "source_type": "support_ticket",
        "title": "SUP-1074 Permission error blocks shared dashboards after role change",
        "author": "Daniel Okoye (Support)",
        "created_at": "2026-11-27T16:02:00Z",
        "tags": ["permissions", "collaboration", "blocker"],
        "related_ids": ["GH-335"],
        "body": (
            "After an admin changes a member from Editor to Viewer, previously shared dashboards fail "
            "with 'You do not have access to this resource' even though the member still has viewer "
            "rights on the workspace.\n\n"
            "The permission cache is not invalidated until the user signs out and back in. Support has "
            "a manual cache-bust step, which requires engineering to run.\n\n"
            "Eleven tickets in November, all from workspaces with more than 20 members."
        ),
    },
    {
        "id": "SUP-1081",
        "source_type": "support_ticket",
        "title": "SUP-1081 Mobile app logs users out after background refresh",
        "author": "Marco Bianchi (Support)",
        "created_at": "2026-11-29T07:45:00Z",
        "tags": ["mobile", "auth", "retention"],
        "related_ids": ["GH-340"],
        "body": (
            "iOS users on version 3.2.1 are signed out whenever the app is backgrounded for more than "
            "an hour. Session tokens appear to expire on the refresh path.\n\n"
            "Twenty-two reports in ten days, mostly from field teams who check dashboards between site "
            "visits. Two accounts downgraded their mobile seat count and cited this in the churn survey.\n\n"
            "Android is unaffected."
        ),
    },
    {
        "id": "SUP-1085",
        "source_type": "support_ticket",
        "title": "SUP-1085 Onboarding checklist cannot be dismissed",
        "author": "Priya Nair (Support)",
        "created_at": "2026-12-01T10:15:00Z",
        "tags": ["onboarding", "usability"],
        "related_ids": ["INT-03"],
        "body": (
            "The onboarding checklist card stays pinned to the dashboard after all five steps are "
            "complete, and there is no dismiss control.\n\n"
            "Low severity, but it appears in seven of the last twelve trial-to-paid calls as a small "
            "irritation. One customer described the product as 'unfinished at the edges'.\n\n"
            "Requested: dismiss button plus a 14-day auto-hide."
        ),
    },
    {
        "id": "GH-318",
        "source_type": "github_issue",
        "title": "GH-318 Search query planner ignores the row-count estimate for large workspaces",
        "author": "Anika Rao (Backend)",
        "created_at": "2026-11-18T13:00:00Z",
        "tags": ["search", "performance", "open"],
        "related_ids": ["SUP-1042", "PRD-07"],
        "body": (
            "Status: open. Priority: P1. Owner: backend-search.\n\n"
            "The query planner chooses a full scan whenever the workspace row estimate is missing, which "
            "happens for workspaces imported before the 2026-06 statistics job. For Meridian (WS-2291) "
            "the planner picks a scan over 640k rows on every search request.\n\n"
            "Proposed fix: refresh statistics during the nightly import job and add a hard timeout with "
            "a partial-result fallback so the request returns in under 5 seconds.\n\n"
            "Linked: SUP-1042. Blocked on: nothing. Estimate: 4 days."
        ),
    },
    {
        "id": "GH-327",
        "source_type": "github_issue",
        "title": "GH-327 Export endpoint returns 10k rows with no truncation flag",
        "author": "Wei Chen (Platform)",
        "created_at": "2026-11-22T09:30:00Z",
        "tags": ["exports", "data-integrity", "open"],
        "related_ids": ["SUP-1061"],
        "body": (
            "Status: open. Priority: P1. Owner: platform-api.\n\n"
            "The synchronous export endpoint hard-limits at 10,000 rows and returns HTTP 200. Clients "
            "cannot tell a complete export from a truncated one.\n\n"
            "Plan: add `truncated: true` and `row_limit` to the response envelope, and return HTTP 413 "
            "with a pointer to the async export job when the result set is larger.\n\n"
            "Linked: SUP-1061. Estimate: 2 days."
        ),
    },
    {
        "id": "GH-331",
        "source_type": "github_issue",
        "title": "GH-331 Notification scheduler shares one queue across regions",
        "author": "Anika Rao (Backend)",
        "created_at": "2026-11-25T12:10:00Z",
        "tags": ["notifications", "reliability", "open"],
        "related_ids": ["SUP-1068", "RN-2.4"],
        "body": (
            "Status: open. Priority: P2. Owner: backend-jobs.\n\n"
            "Digest jobs for all regions are enqueued in a single FIFO queue. During the US evening peak "
            "the EU digests wait behind 6-8 hours of US work.\n\n"
            "Plan: per-region queues with fair scheduling, plus a dead-letter queue for digests older "
            "than two hours so a late digest is dropped rather than sent at the wrong time.\n\n"
            "Linked: SUP-1068. Estimate: 3 days."
        ),
    },
    {
        "id": "GH-335",
        "source_type": "github_issue",
        "title": "GH-335 Permission cache is not invalidated on role change",
        "author": "Wei Chen (Platform)",
        "created_at": "2026-11-27T17:20:00Z",
        "tags": ["permissions", "collaboration", "open"],
        "related_ids": ["SUP-1074"],
        "body": (
            "Status: open. Priority: P2. Owner: platform-auth.\n\n"
            "Role changes write to the database but the 60-minute Redis permission cache keeps the old "
            "grants. Users see access errors for resources they can legitimately read.\n\n"
            "Plan: publish a cache-invalidation event on role change and reduce TTL to 5 minutes as a "
            "backstop. Linked: SUP-1074. Estimate: 2 days."
        ),
    },
    {
        "id": "GH-340",
        "source_type": "github_issue",
        "title": "GH-340 iOS refresh token expires early after background refresh",
        "author": "Sana Iqbal (Mobile)",
        "created_at": "2026-11-29T08:00:00Z",
        "tags": ["mobile", "auth", "open"],
        "related_ids": ["SUP-1081"],
        "body": (
            "Status: open. Priority: P1. Owner: mobile-ios.\n\n"
            "The iOS client refreshes tokens in a background task that does not complete before the "
            "system suspends the app, so the refresh token is spent without the new token being stored. "
            "The next launch finds no valid session.\n\n"
            "Plan: move the refresh into a silent-auth extension and persist the new token before the "
            "network call returns. Affects 3.2.1 only. Estimate: 3 days."
        ),
    },
    {
        "id": "GH-344",
        "source_type": "github_issue",
        "title": "GH-344 Add invoice line-item breakdown to the billing service",
        "author": "Wei Chen (Platform)",
        "created_at": "2026-12-02T09:00:00Z",
        "tags": ["billing", "invoices", "planned"],
        "related_ids": ["SUP-1055", "PRD-08"],
        "body": (
            "Status: open. Priority: P2. Owner: billing.\n\n"
            "Invoice PDFs show a single 'usage' total. Finance customers ask for per-metric lines "
            "(seats, API calls, storage) that reconcile with the usage page.\n\n"
            "Plan: render line items from the usage snapshot already stored for each billing period, and "
            "use the same aggregation query as the usage page so the numbers cannot drift.\n\n"
            "Linked: SUP-1055, PRD-08. Estimate: 5 days."
        ),
    },
    {
        "id": "PRD-07",
        "source_type": "prd",
        "title": "PRD-07 Search performance programme for large workspaces",
        "author": "Rhea Kapoor (Product)",
        "created_at": "2026-11-20T10:00:00Z",
        "tags": ["search", "performance", "roadmap"],
        "related_ids": ["GH-318", "SUP-1042"],
        "body": (
            "Goal: p95 search latency under 1.5 seconds for workspaces up to 2 million rows by the end of "
            "Q1 2027.\n\n"
            "Scope: query planner statistics refresh, a 5-second server-side timeout with partial "
            "results, a visible 'results may be incomplete' banner, and an index warm-up after import.\n\n"
            "Out of scope: a new search backend. The team agreed in the 2026-11-19 review that the "
            "existing store can meet the target once the planner is fixed.\n\n"
            "Success metric: fewer than 5 search-timeout tickets per month (currently 14 in November)."
        ),
    },
    {
        "id": "PRD-08",
        "source_type": "prd",
        "title": "PRD-08 Billing transparency: invoice line items and usage definitions",
        "author": "Rhea Kapoor (Product)",
        "created_at": "2026-11-24T15:30:00Z",
        "tags": ["billing", "invoices", "roadmap"],
        "related_ids": ["SUP-1055", "GH-344"],
        "body": (
            "Problem: customers cannot reconcile the invoice with the usage page, and support answers "
            "the same 'why is this higher' question every month.\n\n"
            "Scope: per-metric invoice lines, one shared definition of each billable metric, and an "
            "in-app explanation panel linked from the invoice.\n\n"
            "Non-goal: changing pricing. Success metric: billing-clarity tickets down 50% quarter over "
            "quarter, and no invoice disputes left open longer than five days."
        ),
    },
    {
        "id": "MTG-0912",
        "source_type": "meeting_note",
        "title": "MTG-0912 Weekly product review, 2026-11-19",
        "author": "Rhea Kapoor (Product)",
        "created_at": "2026-11-19T17:00:00Z",
        "tags": ["roadmap", "billing", "search"],
        "related_ids": ["PRD-07", "PRD-08", "SUP-1055"],
        "body": (
            "Attendees: Rhea Kapoor, Anika Rao, Wei Chen, Priya Nair, Daniel Okoye.\n\n"
            "Decisions:\n"
            "1. Search latency (PRD-07) is the top engineering priority for December. Backend-search has "
            "two engineers until 2026-12-19.\n"
            "2. Billing transparency (PRD-08) starts after the invoice line-item work lands; finance "
            "wants it before the January renewal wave.\n"
            "3. Export truncation (GH-327) ships as a small fix this sprint because it is a trust issue, "
            "not a feature.\n\n"
            "Open question: do we need a dedicated EU notification queue, or is fair scheduling enough? "
            "Anika to confirm by 2026-11-26. (Resolved: fair scheduling first, see GH-331.)"
        ),
    },
    {
        "id": "MTG-0920",
        "source_type": "meeting_note",
        "title": "MTG-0920 Churn review with customer success, 2026-12-02",
        "author": "Tomas Lindqvist (Customer Success)",
        "created_at": "2026-12-02T18:00:00Z",
        "tags": ["churn", "risk", "retention"],
        "related_ids": ["INT-03", "SUP-1042", "SUP-1081"],
        "body": (
            "Reviewed the five accounts at risk this quarter.\n\n"
            "Meridian Logistics: search timeouts, escalated twice. Renewal 2027-02-01, 1,400 seats. "
            "Risk: high. Mitigation: weekly engineering update to the customer.\n"
            "Fieldpoint: mobile sign-out issue affecting field teams. Risk: medium.\n"
            "Brightline Labs: invoice reconciliation gap. Risk: medium.\n"
            "Kestrel Media: same billing issue, plus a slow onboarding. Risk: medium.\n"
            "Northwind: invoice gap only. Risk: low.\n\n"
            "Common thread in the interviews: none of the five doubt the analytics, they doubt the "
            "operational polish. Two used the phrase 'rough edges'."
        ),
    },
    {
        "id": "RN-2.4",
        "source_type": "release_note",
        "title": "RN-2.4 Release 2.4, shipped 2026-11-12",
        "author": "Engineering",
        "created_at": "2026-11-12T12:00:00Z",
        "tags": ["release", "notifications", "exports"],
        "related_ids": ["GH-331"],
        "body": (
            "Highlights:\n"
            "- Alert digests can now be configured per channel (email, Slack, webhook).\n"
            "- The async export job supports resumable downloads for files over 100 MB.\n"
            "- Dashboard load time improved by 22% on workspaces over 100k rows.\n"
            "- Fixed: workspace switcher lost the selected workspace after a page reload.\n\n"
            "Known issues: EU digest delivery can lag during the US evening peak (tracked in GH-331). "
            "Synchronous exports still truncate at 10,000 rows (tracked in GH-327)."
        ),
    },
    {
        "id": "RN-2.5",
        "source_type": "release_note",
        "title": "RN-2.5 Release 2.5, shipped 2026-12-03",
        "author": "Engineering",
        "created_at": "2026-12-03T12:00:00Z",
        "tags": ["release", "permissions", "exports"],
        "related_ids": ["GH-327", "GH-335"],
        "body": (
            "Highlights:\n"
            "- Exports that would exceed 10,000 rows now return an explicit limit error and link to the "
            "async export job (GH-327).\n"
            "- Role changes invalidate the permission cache within 5 minutes instead of 60 (GH-335, "
            "partial).\n"
            "- New audit log entry for role changes.\n\n"
            "Still open: search timeouts on very large workspaces (GH-318) and EU digest lag (GH-331)."
        ),
    },
    {
        "id": "INT-03",
        "source_type": "customer_interview",
        "title": "INT-03 Interview with Kestrel Media operations lead, 2026-11-26",
        "author": "Tomas Lindqvist (Customer Success)",
        "created_at": "2026-11-26T14:00:00Z",
        "tags": ["churn", "onboarding", "billing"],
        "related_ids": ["MTG-0920", "SUP-1055"],
        "body": (
            "Q: What made you look at alternatives this quarter?\n"
            "A: 'Two things. The invoice did not match what we saw in the product, and I had to explain "
            "it to our CFO. Then the onboarding checklist sat on my dashboard for three weeks. Individually "
            "small. Together they made the product feel unfinished.'\n\n"
            "Q: What would keep you?\n"
            "A: 'A number I can defend. If the invoice and the usage page agreed, I would stop looking.'\n\n"
            "Q: How is the analytics itself?\n"
            "A: 'Better than what we had. That is why this is annoying rather than fatal.'"
        ),
    },
    {
        "id": "NPS-Q4",
        "source_type": "survey",
        "title": "NPS-Q4 Q4 2026 NPS survey summary (312 responses)",
        "author": "Research",
        "created_at": "2026-12-05T09:00:00Z",
        "tags": ["nps", "sentiment", "survey"],
        "related_ids": ["MTG-0920"],
        "body": (
            "NPS: +18 (up from +11 in Q3). 312 responses: 41% promoters, 36% passives, 23% detractors.\n\n"
            "Top themes in detractor comments:\n"
            "1. Slow search on large workspaces, 38 mentions.\n"
            "2. Invoice and usage numbers do not match, 31 mentions.\n"
            "3. Mobile app signs out, 19 mentions.\n"
            "4. Export truncation discovered late, 12 mentions.\n"
            "5. Onboarding checklist cannot be dismissed, 9 mentions.\n\n"
            "Top themes in promoter comments: dashboard speed on small workspaces, the async export job, "
            "and Slack alert digests."
        ),
    },
]


def sample_documents() -> list[dict[str, Any]]:
    """Return a deep-enough copy so callers cannot mutate the bundled corpus."""
    return [
        {
            **doc,
            "tags": list(doc.get("tags") or []),
            "related_ids": list(doc.get("related_ids") or []),
        }
        for doc in _DOCS
    ]
