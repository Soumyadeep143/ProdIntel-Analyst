"""Comparing two documents shows what differs; it never decides which one is right."""


def _make(client, doc_id, title, body):
    response = client.post("/api/ingest", json={"documents": [{
        "id": doc_id, "title": title, "source_type": "support_ticket", "body": body,
    }]})
    assert response.status_code == 200, response.text


def test_it_reports_shared_terms_unique_terms_and_numbers_that_differ(client):
    _make(client, "CMP-A", "Invoice totals",
          "Invoice total is 1,200 for three accounts.\nBilling team owns the fix.")
    _make(client, "CMP-B", "Invoice totals revised",
          "Invoice total is 1,450 for three accounts.\nBilling team owns the fix and the retest.")
    try:
        result = client.post("/api/compare", json={"left_id": "CMP-A", "right_id": "CMP-B"}).json()
        assert result["identical"] is False
        assert "invoice" in result["shared_terms"]
        assert "1200" in result["numbers_only_in_left"]
        assert "1450" in result["numbers_only_in_right"]
        assert result["lines_added"] >= 1 and result["lines_removed"] >= 1
        assert result["left"]["id"] == "CMP-A" and result["right"]["id"] == "CMP-B"
        assert "nothing here" in result["method"]
    finally:
        for doc_id in ("CMP-A", "CMP-B"):
            client.delete(f"/api/documents/{doc_id}")


def test_identical_documents_report_no_difference(client):
    body = "One short body with no numbers at all."
    _make(client, "CMP-SAME-1", "Same one", body)
    _make(client, "CMP-SAME-2", "Same two", body)
    try:
        result = client.post("/api/compare", json={"left_id": "CMP-SAME-1", "right_id": "CMP-SAME-2"}).json()
        assert result["identical"] is True
        assert result["lines_added"] == 0 and result["lines_removed"] == 0
    finally:
        for doc_id in ("CMP-SAME-1", "CMP-SAME-2"):
            client.delete(f"/api/documents/{doc_id}")


def test_it_refuses_a_missing_document_and_the_same_document_twice(client):
    missing = client.post("/api/compare", json={"left_id": "INT-03", "right_id": "NOPE-1"})
    assert missing.status_code == 404
    same = client.post("/api/compare", json={"left_id": "INT-03", "right_id": "INT-03"})
    assert same.status_code == 422
