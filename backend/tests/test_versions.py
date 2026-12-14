"""Version history keeps the text a re-index replaces, so versions can actually be compared."""


def test_a_reindex_keeps_the_previous_body_and_versions_can_be_compared(client):
    created = client.post("/api/ingest", json={"documents": [{
        "id": "VER-1", "title": "Versioned note", "source_type": "meeting_note",
        "body": "Invoice total is 1200 for three accounts.",
    }]})
    assert created.status_code == 200, created.text
    try:
        updated = client.post("/api/ingest", json={"documents": [{
            "id": "VER-1", "title": "Versioned note", "source_type": "meeting_note",
            "body": "Invoice total is 1450 for three accounts.",
        }]})
        assert updated.status_code == 200, updated.text

        versions = client.get("/api/documents/VER-1/versions").json()["items"]
        assert versions[0]["current"] is True and versions[0]["version"] == 2
        assert any(item["version"] == 1 for item in versions)

        compared = client.post("/api/documents/VER-1/versions/compare",
                               params={"left": 1, "right": 2}).json()
        assert compared["identical"] is False
        assert "1200" in compared["numbers_only_in_left"]
        assert "1450" in compared["numbers_only_in_right"]
        assert compared["version_from"] == 1 and compared["version_to"] == 2
    finally:
        client.delete("/api/documents/VER-1")


def test_an_unknown_document_or_version_is_refused(client):
    assert client.get("/api/documents/NOPE-7/versions").status_code == 404
    assert client.post("/api/documents/INT-03/versions/compare",
                       params={"left": 99, "right": 1}).status_code == 404
