"""How much of the question the retrieved evidence actually covers.

This exists because a grounded answer invites a reader to believe two different things at
once: that the passages support the answer, and that the answer is right. Only the first is
something this system can measure. Coverage describes the retrieval, in numbers a reader can
check: how many passages came back, how many of them the answer actually used, how much of the
question's own vocabulary appears in them, and how strong the best match was.

Nothing here is a correctness score, and the payload says so in words rather than leaving a
number to be read as one.
"""

from __future__ import annotations

import statistics
from typing import Optional

from app.store import tokenize

# A short list of words that carry no retrieval signal on their own. Kept deliberately small:
# the point is to measure the question's own terms, not to build a stopword list.
_NOISE = frozenset({
    "the", "a", "an", "and", "or", "of", "to", "in", "on", "for", "is", "are", "was", "were",
    "do", "does", "did", "what", "which", "who", "how", "why", "when", "where", "that", "this",
    "with", "from", "by", "as", "at", "it", "its", "be", "been", "we", "our", "you", "your",
})


def _question_terms(question: str) -> list[str]:
    seen: list[str] = []
    for term in tokenize(question):
        lowered = term.lower()
        if len(lowered) < 3 or lowered in _NOISE or lowered in seen:
            continue
        seen.append(lowered)
    return seen


def _band(citation_rate: Optional[float], term_rate: float, retrieved: int) -> str:
    """A coarse label a person can act on. Deliberately conservative: the top band needs most
    of the passages used and most of the question's terms present."""
    if retrieved == 0:
        return "none"
    if citation_rate is None:
        # No answer was written, so there is no citation behaviour to measure. Judge the
        # retrieval on the question's own terms and say only that much.
        return "partial" if term_rate >= 0.6 else "thin"
    if citation_rate >= 0.6 and term_rate >= 0.6:
        return "broad"
    if citation_rate >= 0.3 or term_rate >= 0.4:
        return "partial"
    return "thin"


def coverage_report(question: str, citations: list[dict], answer: Optional[str],
                    corpus_documents: int = 0) -> dict:
    """Measure the retrieval behind one answer. Pure: no store, no model, no clock."""
    retrieved = len(citations)
    scores = [float(item.get("score") or 0.0) for item in citations]
    texts = " ".join(
        f"{item.get('title') or ''} {item.get('snippet') or ''}".lower() for item in citations
    )
    terms = _question_terms(question)
    matched_terms = [term for term in terms if term in texts]
    term_rate = round(len(matched_terms) / len(terms), 3) if terms else 0.0

    answer_available = answer is not None
    cited_ids: list[str] = []
    if answer:
        lowered = answer.lower()
        for item in citations:
            doc_id = str(item.get("id") or "").lower()
            if doc_id and doc_id in lowered:
                cited_ids.append(str(item.get("id")))
    citation_rate = round(len(cited_ids) / retrieved, 3) if (retrieved and answer_available) else None

    top_score = round(max(scores), 4) if scores else 0.0
    median_score = round(statistics.median(scores), 4) if scores else 0.0
    retrieved_share = round(retrieved / corpus_documents, 4) if corpus_documents else 0.0

    return {
        "retrieved": retrieved,
        "answer_available": answer_available,
        "cited": len(cited_ids) if answer_available else None,
        "uncited_ids": [str(item.get("id")) for item in citations
                        if answer_available and str(item.get("id")) not in cited_ids],
        "citation_rate": citation_rate,
        "question_terms": terms,
        "matched_terms": matched_terms,
        "term_rate": term_rate,
        "top_score": top_score,
        "median_score": median_score,
        "corpus_documents": corpus_documents,
        "retrieved_share": retrieved_share,
        "band": _band(citation_rate, term_rate, retrieved),
        "measures": [
            {"key": "passages", "label": "Passages retrieved", "value": retrieved},
            {"key": "cited", "label": "Passages the answer cites",
             "value": len(cited_ids) if answer_available else "not measured: no answer"},
            {"key": "question_terms", "label": "Question terms present in the passages",
             "value": f"{len(matched_terms)} of {len(terms)}" if terms else "none"},
            {"key": "top_score", "label": "Strongest match score", "value": top_score},
        ],
        "statement": (
            "Coverage describes the retrieval: how many passages came back, how many of them the "
            "answer used, and how much of the question's own wording they contain. It is not a "
            "correctness score and it cannot tell you the answer is right. Read the passages."
        ),
    }
