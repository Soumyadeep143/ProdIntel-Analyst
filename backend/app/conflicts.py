"""Find documents that talk about the same thing and disagree on a figure.

This is deliberately not a model. A conflict here means a checkable thing: two documents that share
enough significant terms to be about the same subject, and a number that appears in one and not the
other. That is a lead for a person to read, not a verdict, and the payload says so. A model asked to
find contradictions would produce plausible ones that nobody could verify, which is the failure mode
this product exists to avoid.
"""

from __future__ import annotations

import itertools
from typing import Iterable

from app.compare import _numbers, _terms

MIN_SHARED_TERMS = 3
MAX_DOCUMENTS = 60


def find_conflicts(documents: Iterable[dict], min_shared: int = MIN_SHARED_TERMS,
                   limit: int = 20) -> dict:
    """Pair documents by shared terms and report figures that differ between them."""
    docs = [doc for doc in documents if (doc.get("body") or "").strip()][:MAX_DOCUMENTS]
    terms = {doc["id"]: _terms(doc.get("body")) for doc in docs}
    numbers = {doc["id"]: _numbers(doc.get("body")) for doc in docs}
    titles = {doc["id"]: doc.get("title") for doc in docs}

    pairs = []
    for left, right in itertools.combinations(docs, 2):
        shared = terms[left["id"]] & terms[right["id"]]
        if len(shared) < min_shared:
            continue
        only_left = numbers[left["id"]] - numbers[right["id"]]
        only_right = numbers[right["id"]] - numbers[left["id"]]
        if not only_left and not only_right:
            continue
        pairs.append({
            "left": {"id": left["id"], "title": titles[left["id"]]},
            "right": {"id": right["id"], "title": titles[right["id"]]},
            "shared_terms": sorted(shared)[:12],
            "shared_term_count": len(shared),
            "numbers_only_in_left": sorted(only_left)[:8],
            "numbers_only_in_right": sorted(only_right)[:8],
        })

    pairs.sort(key=lambda item: (-item["shared_term_count"], item["left"]["id"]))
    return {
        "documents_scanned": len(docs),
        "pairs_considered": len(docs) * (len(docs) - 1) // 2,
        "conflicts": pairs[:limit],
        "method": (
            "Deterministic: two documents are paired when they share at least "
            f"{min_shared} significant terms, and a figure is reported when it appears in one and "
            "not the other. This finds leads, not verdicts: a figure can differ for a good reason, "
            "and no model is involved in the comparison."
        ),
    }
