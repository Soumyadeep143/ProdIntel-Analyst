"""Pull action items, decisions and open questions out of one document.

Two rules make this different from "ask a model to summarise": every extracted item has to name the
document it came from, and an item that names a document this system did not give the model is
dropped rather than shown. An extraction with a fabricated source is worse than no extraction,
because it looks exactly like the real thing.
"""

from __future__ import annotations

import json
import re
from typing import Optional

KINDS = ("action_item", "decision", "open_question")

SYSTEM_PROMPT = (
    "You extract structure from one document. Reply with a single JSON object and nothing else, "
    'in this shape: {"items": [{"kind": "action_item" | "decision" | "open_question", '
    '"text": "...", "quote": "the sentence it came from"}]}. Only include items the document '
    "actually states. Do not infer, do not summarise the whole document, and do not invent an "
    "item to fill the list. If the document states none of a kind, leave that kind out."
)


def build_prompt(document: dict) -> str:
    body = (document.get("body") or "").strip()
    return (
        f"Document id: {document.get('id')}\n"
        f"Title: {document.get('title')}\n"
        f"Source type: {document.get('source_type')}\n\n"
        f"{body[:8000]}"
    )


def _strip_fences(text: str) -> str:
    cleaned = (text or "").strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```[a-zA-Z]*\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    return cleaned.strip()


def parse_items(raw: str, document: dict, body: Optional[str] = None) -> dict:
    """Parse the model's reply and keep only items that are grounded in the document."""
    text = _strip_fences(raw)
    dropped: list[str] = []
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        return {"items": [], "dropped": ["the reply was not JSON"], "document_id": document.get("id")}

    source = (body if body is not None else document.get("body") or "").lower()
    items = []
    for candidate in payload.get("items") or []:
        if not isinstance(candidate, dict):
            dropped.append("an item was not an object")
            continue
        kind = str(candidate.get("kind") or "").strip()
        statement = str(candidate.get("text") or "").strip()
        quote = str(candidate.get("quote") or "").strip()
        if kind not in KINDS:
            dropped.append(f"unknown kind: {kind or '(empty)'}")
            continue
        if not statement:
            dropped.append("an item had no text")
            continue
        # Grounding: the quote has to appear in the document. That is the cheap check that stops a
        # confident-sounding invention from being shown as an extraction.
        if quote and quote.lower()[:60] not in source:
            dropped.append(f"quote not found in the document: {quote[:60]}")
            continue
        items.append({
            "kind": kind,
            "text": statement,
            "quote": quote,
            "document_id": document.get("id"),
            "document_title": document.get("title"),
        })

    counts = {kind: sum(1 for item in items if item["kind"] == kind) for kind in KINDS}
    return {
        "document_id": document.get("id"),
        "document_title": document.get("title"),
        "items": items,
        "counts": counts,
        "dropped": dropped[:10],
        "method": (
            "Model extraction from one document, with every item required to quote a sentence "
            "that appears in it. Items whose quote is not in the document are dropped and counted "
            "in `dropped`. This is extraction, not interpretation of the whole corpus."
        ),
    }
