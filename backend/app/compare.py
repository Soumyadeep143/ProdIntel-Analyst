"""Compare two documents deterministically.

The question this answers is "what is different between these two documents", not "which one is
right". No model is involved, so the output is reproducible and checkable: the terms each document
has that the other does not, the numbers that appear in one and not the other, and the lines that
differ. Where two documents contradict each other, this shows the contradiction rather than
resolving it.
"""

from __future__ import annotations

import difflib
import re
from typing import Optional

from app.store import tokenize

_NUMBER = re.compile(r"\b\d[\d,]*(?:\.\d+)?\b")
_NOISE = frozenset({
    "the", "and", "for", "with", "that", "this", "from", "was", "were", "are", "has", "have",
    "not", "but", "they", "their", "which", "when", "what", "who", "how", "why", "our", "you",
    "its", "into", "than", "then", "them", "there", "these", "those", "will", "would", "can",
})


def _terms(body: str) -> set[str]:
    return {term for term in tokenize(body or "") if len(term) > 2 and term not in _NOISE}


def _numbers(body: str) -> set[str]:
    return {match.group(0).replace(",", "") for match in _NUMBER.finditer(body or "")}


def _lines(body: str) -> list[str]:
    return [line.strip() for line in (body or "").splitlines() if line.strip()]


def compare_documents(left: dict, right: dict, max_lines: int = 12) -> dict:
    """Return what differs between two documents. Pure: no store, no model."""
    left_terms = _terms(left.get("body"))
    right_terms = _terms(right.get("body"))
    left_numbers = _numbers(left.get("body"))
    right_numbers = _numbers(right.get("body"))

    diff = list(difflib.unified_diff(
        _lines(left.get("body")), _lines(right.get("body")),
        fromfile=str(left.get("id")), tofile=str(right.get("id")), lineterm="", n=0,
    ))
    added = [line[1:] for line in diff if line.startswith("+") and not line.startswith("+++")]
    removed = [line[1:] for line in diff if line.startswith("-") and not line.startswith("---")]

    shared = sorted(left_terms & right_terms)
    only_left = sorted(left_terms - right_terms)
    only_right = sorted(right_terms - left_terms)
    numbers_left_only = sorted(left_numbers - right_numbers)
    numbers_right_only = sorted(right_numbers - left_numbers)

    return {
        "left": {"id": left.get("id"), "title": left.get("title"),
                 "characters": len(left.get("body") or ""), "chunks": left.get("chunk_count"),
                 "version": left.get("version")},
        "right": {"id": right.get("id"), "title": right.get("title"),
                  "characters": len(right.get("body") or ""), "chunks": right.get("chunk_count"),
                  "version": right.get("version")},
        "identical": (left.get("body") or "") == (right.get("body") or ""),
        "shared_terms": shared[:40],
        "only_in_left": only_left[:40],
        "only_in_right": only_right[:40],
        "numbers_only_in_left": numbers_left_only[:20],
        "numbers_only_in_right": numbers_right_only[:20],
        "lines_added": len(added),
        "lines_removed": len(removed),
        "added_sample": added[:max_lines],
        "removed_sample": removed[:max_lines],
        "method": (
            "Deterministic text comparison: shared and unique terms, numbers present in one "
            "document and not the other, and a line diff. No model is involved, and nothing here "
            "says which document is correct."
        ),
    }


def compare_versions(older: Optional[dict], newer: Optional[dict]) -> dict:
    """Compare two versions of the same document, when both bodies are available."""
    if not older or not newer:
        raise ValueError("Both versions need a stored body to compare.")
    result = compare_documents(older, newer)
    result["version_from"] = older.get("version")
    result["version_to"] = newer.get("version")
    return result
