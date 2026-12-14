"""Hybrid lexical retrieval.

Two independent rankings over the same chunks are fused with reciprocal rank
fusion:

* BM25 from SQLite FTS5, which is what makes exact terms like "SUP-1042" or
  "invoice" land.
* A hashed bag-of-words vector, which catches paraphrases that share terms
  without matching the same words in the same order.

Results are aggregated to one best chunk per document so citations point at a
document, with the matched passage attached for the source preview.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from app.store import Store, tokenize

# Fusion weights: lexical precision is the stronger signal for support and
# engineering text, the term vector softens ranking when wording differs.
STRATEGIES = ("hybrid", "hybrid_norm", "hybrid_rrf", "lexical", "vector")
RRF_K = 60
BM25_WEIGHT = 0.65
VECTOR_WEIGHT = 0.35
# A vector-only match below this cosine is noise (unrelated documents score
# around 0.10), so a question with no lexical hit at all returns no evidence.
VECTOR_ONLY_FLOOR = 0.30


def _parse_stamp(stamp: Optional[str]) -> Optional[datetime]:
    if not stamp:
        return None
    try:
        parsed = datetime.fromisoformat(str(stamp).replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _within_days(stamp: Optional[str], days: int) -> bool:
    """True when a document's created_at is inside the last `days` days. A document with no
    usable stamp is kept and flagged by the caller instead of dropped: hiding evidence is
    worse than showing it, and flagging it stops the filter from making a promise it did not
    keep."""
    created = _parse_stamp(stamp)
    if created is None:
        return True
    return created >= datetime.now(timezone.utc) - timedelta(days=days)


def _snippet(text: str, terms: list[str], width: int = 520) -> str:
    text = " ".join((text or "").split())
    if len(text) <= width:
        return text
    lowered = text.lower()
    position = -1
    for term in terms:
        position = lowered.find(term.lower())
        if position >= 0:
            break
    if position < 0:
        return text[:width].rstrip() + "..."
    start = max(0, position - width // 3)
    end = min(len(text), start + width)
    prefix = "..." if start > 0 else ""
    suffix = "..." if end < len(text) else ""
    return f"{prefix}{text[start:end].strip()}{suffix}"


class Retriever:
    def __init__(self, store: Store, top_k: int = 6):
        self.store = store
        self.top_k = top_k

    def search(
        self,
        question: str,
        top_k: Optional[int] = None,
        uploaded_only: bool = False,
        source_type: Optional[str] = None,
        session_id: Optional[str] = None,
        allowed_document_ids: Optional[set[str]] = None,
        since_days: Optional[int] = None,
        author: Optional[str] = None,
        tag: Optional[str] = None,
        strategy: str = "hybrid",
    ) -> list[dict]:
        top_k = top_k or self.top_k
        terms = tokenize(question)
        if not terms and not question.strip():
            return []

        if strategy not in STRATEGIES:
            raise ValueError(f"Unknown retrieval strategy: {strategy}")

        bm25 = self.store.bm25_search(terms, limit=max(40, top_k * 8))
        vector = self.store.vector_search(question, limit=max(40, top_k * 8))

        # Lexical-only and vector-only runs exist so the fused ranking can be measured against
        # each of its halves instead of being asserted to be better.
        if strategy == "lexical":
            if not bm25:
                return []
        elif strategy == "vector":
            if not vector or vector[0]["score"] < VECTOR_ONLY_FLOOR:
                return []
        elif not bm25 and (not vector or vector[0]["score"] < VECTOR_ONLY_FLOOR):
            # Nothing in the corpus is lexically or semantically close enough.
            return []

        top_bm25 = max((hit["score"] for hit in bm25), default=0.0) or 1.0
        scores: dict[str, float] = {}
        payload: dict[str, dict] = {}
        if strategy == "hybrid_norm":
            # The same weighted sum as "hybrid", with the vector half normalised by its own top
            # score so both halves are on a 0 to 1 scale before the weights apply. This is the
            # direct fix for the measured scale problem: unnormalised cosines of 0.1 to 0.3 gave
            # the vector half a ceiling of about 0.10 against lexical's 0.65.
            top_vector = max((hit["score"] for hit in vector), default=0.0) or 1.0
            for hit in bm25:
                scores[hit["chunk_id"]] = BM25_WEIGHT * (hit["score"] / top_bm25)
                payload[hit["chunk_id"]] = hit
            for hit in vector:
                contribution = VECTOR_WEIGHT * max(hit["score"], 0.0) / top_vector
                scores[hit["chunk_id"]] = scores.get(hit["chunk_id"], 0.0) + contribution
                payload.setdefault(hit["chunk_id"], hit)
        elif strategy == "hybrid_rrf":
            # Rank fusion instead of score fusion. The measured problem with the weighted sum is
            # scale: a BM25 hit contributes up to 0.65 while a vector hit contributes 0.35 times a
            # cosine that is typically 0.1 to 0.3, so a document found only by the vector half
            # lands an order of magnitude below any lexical hit and can never enter the top k.
            # Ranks are scale-free, so both halves can actually compete.
            for rank, hit in enumerate(bm25, start=1):
                scores[hit["chunk_id"]] = BM25_WEIGHT / (RRF_K + rank)
                payload[hit["chunk_id"]] = hit
            for rank, hit in enumerate(vector, start=1):
                if hit["score"] <= 0:
                    continue
                scores[hit["chunk_id"]] = scores.get(hit["chunk_id"], 0.0) + VECTOR_WEIGHT / (RRF_K + rank)
                payload.setdefault(hit["chunk_id"], hit)
        elif strategy in ("hybrid", "lexical"):
            for hit in bm25:
                scores[hit["chunk_id"]] = BM25_WEIGHT * (hit["score"] / top_bm25)
                payload[hit["chunk_id"]] = hit
        if strategy in ("hybrid", "vector"):
            for hit in vector:
                contribution = VECTOR_WEIGHT * max(hit["score"], 0.0)
                scores[hit["chunk_id"]] = scores.get(hit["chunk_id"], 0.0) + contribution
                payload.setdefault(hit["chunk_id"], hit)

        # An explicit document id in the question should always surface that document.
        mentioned = {token.upper() for token in terms if any(ch.isdigit() for ch in token)}
        if mentioned:
            for chunk_id, hit in payload.items():
                if hit["doc_id"].upper() in mentioned:
                    scores[chunk_id] = scores.get(chunk_id, 0.0) + 5.0

        if not scores:
            return []

        ordered = sorted(scores.items(), key=lambda item: item[1], reverse=True)
        doc_ids = [payload[chunk_id]["doc_id"] for chunk_id, _ in ordered]
        documents = self.store.documents_by_ids(doc_ids)

        results: list[dict] = []
        seen: set[str] = set()
        for chunk_id, score in ordered:
            hit = payload[chunk_id]
            doc = documents.get(hit["doc_id"])
            if not doc or doc["id"] in seen:
                continue
            # Workspace scoping is enforced here, in the retrieval path, not in the
            # interface: a document outside the requested collections can never reach
            # an answer, however the question is phrased.
            if allowed_document_ids is not None and doc["id"] not in allowed_document_ids:
                continue
            if source_type and doc["source_type"] != source_type:
                continue
            # Metadata filters are enforced here for the same reason as the scope: a caller
            # that forgets to pass them through cannot get an unfiltered answer instead.
            if author and (doc.get("author") or "").strip().lower() != author.strip().lower():
                continue
            if tag and tag.strip().lower() not in {
                str(item).strip().lower() for item in (doc.get("tags") or [])
            }:
                continue
            if uploaded_only and doc["dataset"] != "upload":
                continue
            if uploaded_only and session_id and doc.get("session_id") not in (None, "", session_id):
                continue
            # A date filter is applied here for the same reason as the scope: an older
            # document must not reach an answer just because the question was phrased to suit it.
            if since_days is not None and not _within_days(doc.get("created_at"), since_days):
                continue
            seen.add(doc["id"])
            # A windowed question that still returns an undated document has to say so, or the
            # reader believes the window applied to everything on the page.
            undated = since_days is not None and _parse_stamp(doc.get("created_at")) is None
            results.append({
                "undated": undated,
                "id": doc["id"],
                "title": doc["title"],
                "source_type": doc["source_type"],
                "dataset": doc["dataset"],
                "author": doc.get("author") or "",
                "created_at": doc.get("created_at"),
                "score": round(score, 6),
                "snippet": _snippet(hit["text"], terms),
                "chunk_index": hit["idx"],
                "matched_terms": [term for term in terms if term in (hit["text"] or "").lower()][:8],
            })
            if len(results) >= top_k:
                break
        return results

    def expand_with_links(self, citations: list[dict], limit: int = 2) -> list[dict]:
        """Add a couple of explicitly related documents, marked as such."""
        if not citations:
            return citations
        existing = {citation["id"] for citation in citations}
        additions: list[dict] = []
        for citation in citations:
            for related in self.store.related_documents(citation["id"], limit=2):
                if related["id"] in existing:
                    continue
                document = self.store.get_document(related["id"])
                if not document:
                    continue
                existing.add(related["id"])
                additions.append({
                    "id": document["id"],
                    "title": document["title"],
                    "source_type": document["source_type"],
                    "dataset": document["dataset"],
                    "author": document.get("author") or "",
                    "created_at": document.get("created_at"),
                    "score": 0.0,
                    "snippet": _snippet(document["body"], [], 420),
                    "chunk_index": 0,
                    "matched_terms": [],
                    "linked_from": citation["id"],
                })
                if len(additions) >= limit:
                    return citations + additions
        return citations + additions


def context_block(citations: list[dict]) -> str:
    """Render evidence so the bracket itself is the citable document id.

    Numbered brackets invite "[3]" citations that mean nothing to a reader, so the
    label the model copies is the id it should quote.
    """
    lines = []
    for citation in citations:
        lines.append(
            f"[{citation['id']}] ({citation['source_type']}) {citation['title']}\n"
            f"{citation['snippet']}"
        )
    return "\n\n".join(lines)
