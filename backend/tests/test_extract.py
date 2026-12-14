"""Extraction has to be grounded: an item that cannot be quoted is dropped, not shown."""

import json

from app import main
from app.extract import parse_items

DOC = {"id": "EXT-1", "title": "Extraction fixture", "source_type": "meeting_note",
       "body": "Decision: move billing to per-metric lines.\nAction: Priya to draft the schema by Friday.\nOpen question: do we backfill November?"}


class _FakeLLM:
    def __init__(self, text):
        self.text = text
        self.calls = []

    def complete(self, messages, **kwargs):
        self.calls.append(messages)
        return {"text": self.text, "model": "fake", "usage": {}}


def test_a_grounded_extraction_keeps_every_item_and_counts_the_kinds():
    raw = json.dumps({"items": [
        {"kind": "decision", "text": "Billing moves to per-metric lines.",
         "quote": "Decision: move billing to per-metric lines."},
        {"kind": "action_item", "text": "Priya drafts the schema by Friday.",
         "quote": "Action: Priya to draft the schema by Friday."},
        {"kind": "open_question", "text": "Whether to backfill November.",
         "quote": "Open question: do we backfill November?"},
    ]})
    result = parse_items(raw, DOC)
    assert result["counts"] == {"action_item": 1, "decision": 1, "open_question": 1}
    assert result["dropped"] == []
    assert all(item["document_id"] == "EXT-1" for item in result["items"])


def test_an_item_whose_quote_is_not_in_the_document_is_dropped_and_counted():
    raw = json.dumps({"items": [
        {"kind": "decision", "text": "Billing moves to per-metric lines.",
         "quote": "Decision: move billing to per-metric lines."},
        {"kind": "action_item", "text": "Someone rewrites the ledger.",
         "quote": "Action: rewrite the entire ledger by Monday."},
    ]})
    result = parse_items(raw, DOC)
    assert len(result["items"]) == 1
    assert result["dropped"] and "quote not found" in result["dropped"][0]


def test_a_reply_that_is_not_json_is_reported_rather_than_guessed():
    result = parse_items("Sure! Here are the action items I found:", DOC)
    assert result["items"] == []
    assert result["dropped"] == ["the reply was not JSON"]


def test_fenced_json_is_accepted():
    raw = '```json\n{"items": [{"kind": "decision", "text": "Per-metric lines.", "quote": "move billing to per-metric lines"}]}\n```'
    result = parse_items(raw, DOC)
    assert len(result["items"]) == 1


def test_the_endpoint_refuses_an_unknown_document_and_uses_the_model_when_it_exists(client, monkeypatch):
    assert client.post("/api/extract", json={"document_id": "NOPE-9"}).status_code == 404
    fake = _FakeLLM(json.dumps({"items": [
        {"kind": "open_question", "text": "Backfill November?",
         "quote": "Open question: do we backfill November?"},
    ]}))
    monkeypatch.setattr(main.llm, "complete", fake.complete)
    response = client.post("/api/extract", json={"document_id": "INT-03"})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["document_id"] == "INT-03"
    assert isinstance(body["items"], list)
    assert fake.calls and "INT-03" in fake.calls[0][1]["content"]
