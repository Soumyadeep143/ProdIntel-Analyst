"""Retrieval and answer evaluation against the bundled sample corpus.

The gold labels below refer to the sample documents the app ships with, so the
harness runs on any fresh deployment without external data.
"""
from __future__ import annotations

from typing import Any, Optional

from app.retrieval import Retriever

EVAL_CASES: list[dict[str, Any]] = [
    {
        "question": "Which recurring complaints affect billing and invoices?",
        "gold": ["SUP-1055", "GH-344", "PRD-08"],
        "expected_terms": ["invoice", "usage"],
    },
    {
        "question": "Why does search time out on large workspaces?",
        "gold": ["GH-318", "SUP-1042", "PRD-07"],
        "expected_terms": ["planner", "scan"],
    },
    {
        "question": "What did release 2.5 ship and what is still open?",
        "gold": ["RN-2.5"],
        "expected_terms": ["export", "permission"],
    },
    {
        "question": "Which accounts are at risk of churning and why?",
        "gold": ["MTG-0920", "INT-03", "NPS-Q4"],
        "expected_terms": ["Meridian", "Kestrel"],
    },
    {
        "question": "What is the plan for late EU notification digests?",
        "gold": ["GH-331", "SUP-1068"],
        "expected_terms": ["queue", "digest"],
    },
]


def run_evaluation(retriever: Retriever, k: int = 4, strategy: str = "hybrid") -> dict:
    cases = []
    recall_total = 0.0
    precision_total = 0.0
    mrr_total = 0.0
    for case in EVAL_CASES:
        hits = retriever.search(case["question"], top_k=k, strategy=strategy)
        retrieved = [hit["id"] for hit in hits]
        gold = set(case["gold"])
        found = [doc_id for doc_id in retrieved if doc_id in gold]
        recall = len(found) / len(gold) if gold else 0.0
        precision = len(found) / len(retrieved) if retrieved else 0.0
        reciprocal = 0.0
        for position, doc_id in enumerate(retrieved, start=1):
            if doc_id in gold:
                reciprocal = 1.0 / position
                break
        term_hits = sum(
            1 for term in case["expected_terms"]
            if any(term.lower() in (hit["snippet"] or "").lower() for hit in hits)
        )
        cases.append({
            "question": case["question"],
            "gold": sorted(gold),
            "retrieved": retrieved,
            "recall": round(recall, 2),
            "precision": round(precision, 2),
            "mrr": round(reciprocal, 2),
            "expected_terms_found": f"{term_hits}/{len(case['expected_terms'])}",
        })
        recall_total += recall
        precision_total += precision
        mrr_total += reciprocal

    count = len(EVAL_CASES) or 1
    return {
        "k": k,
        "strategy": strategy,
        "cases": len(EVAL_CASES),
        "mean_recall": round(recall_total / count, 2),
        "mean_precision": round(precision_total / count, 2),
        "mrr": round(mrr_total / count, 2),
        "results": cases,
    }


def compare_strategies(retriever: Retriever, k: int = 4) -> dict:
    """Measure the fused ranking against each of its halves on the same cases.

    The point is not to celebrate a winner. It is that "hybrid search" is a claim, and a claim
    about retrieval quality needs a number and a case list behind it, including the cases where
    it does not win.
    """
    runs = {strategy: run_evaluation(retriever, k=k, strategy=strategy)
            for strategy in ("hybrid", "hybrid_norm", "hybrid_rrf", "lexical", "vector")}
    baseline = "hybrid_norm"
    hybrid = runs[baseline]
    deltas = {}
    for name, run in runs.items():
        if name == baseline:
            continue
        deltas[name] = {
            "recall": round(hybrid["mean_recall"] - run["mean_recall"], 2),
            "precision": round(hybrid["mean_precision"] - run["mean_precision"], 2),
            "mrr": round(hybrid["mrr"] - run["mrr"], 2),
        }

    per_case = []
    for index, case in enumerate(EVAL_CASES):
        row = {"question": case["question"]}
        for name, run in runs.items():
            row[name] = run["results"][index]["recall"]
        per_case.append(row)

    return {
        "k": k,
        "cases": len(EVAL_CASES),
        "strategies": runs,
        "hybrid_minus": deltas,
        "per_case_recall": per_case,
        "note": (
            "Recall, precision and MRR are measured against gold document ids for the bundled "
            "sample corpus. They describe retrieval on these cases only, not answer quality."
        ),
    }
