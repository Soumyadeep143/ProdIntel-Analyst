"""Conflicts are leads with evidence, not verdicts."""


def _make(client, doc_id, title, body):
    response = client.post("/api/ingest", json={"documents": [{
        "id": doc_id, "title": title, "source_type": "support_ticket", "body": body,
    }]})
    assert response.status_code == 200, response.text


def test_two_documents_on_the_same_subject_with_different_figures_are_paired(client):
    _make(client, "CFL-A", "Invoice totals for Kestrel",
          "Invoice totals for Kestrel show 1200 while the usage page shows 1180 for the same month.")
    _make(client, "CFL-B", "Kestrel invoice follow-up",
          "Kestrel invoice totals now show 1450 after the plan change, usage page unchanged.")
    try:
        result = client.get("/api/conflicts", params={"limit": 100}).json()
        pair = next((item for item in result["conflicts"]
                     if {item["left"]["id"], item["right"]["id"]} == {"CFL-A", "CFL-B"}), None)
        assert pair is not None, result["conflicts"][:3]
        figures = set(pair["numbers_only_in_left"]) | set(pair["numbers_only_in_right"])
        assert "1200" in figures or "1450" in figures
        assert pair["shared_term_count"] >= 3
        assert "leads, not verdicts" in result["method"]
    finally:
        for doc_id in ("CFL-A", "CFL-B"):
            client.delete(f"/api/documents/{doc_id}")


def test_documents_with_the_same_figures_are_not_reported(client):
    body = "Quarterly billing review covering invoices for three accounts with no figure change."
    _make(client, "CFL-S1", "Billing review one", body)
    _make(client, "CFL-S2", "Billing review two", body)
    try:
        result = client.get("/api/conflicts").json()
        assert not any({item["left"]["id"], item["right"]["id"]} == {"CFL-S1", "CFL-S2"}
                       for item in result["conflicts"])
    finally:
        for doc_id in ("CFL-S1", "CFL-S2"):
            client.delete(f"/api/documents/{doc_id}")


def test_the_scan_reports_what_it_looked_at(client):
    result = client.get("/api/conflicts", params={"min_shared": 4, "limit": 3}).json()
    assert result["documents_scanned"] >= 5
    assert result["pairs_considered"] >= 10
    assert len(result["conflicts"]) <= 3
