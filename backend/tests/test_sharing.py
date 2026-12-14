from datetime import datetime, timedelta, timezone

from app.sharing import (Report, Requester, ShareGrant, SharePolicy, can_read, decide,
                         hash_token, policy_from_settings)

NOW = datetime(2026, 12, 14, 2, 0, tzinfo=timezone.utc)


def _grant(**overrides):
    base = {"mode": "link", "created_at": NOW - timedelta(hours=1),
            "token_hash": hash_token("tok-abc")}
    base.update(overrides)
    return ShareGrant(**base)


def test_closed_policy_denies_everyone_but_the_owner():
    report = Report(id="rep-1", owner_session_id="sess-1", grants=(_grant(),))
    assert can_read(report, Requester(session_id="sess-1"), SharePolicy(), NOW) is True
    assert can_read(report, Requester(session_id="sess-2", presented_token="tok-abc"),
                    SharePolicy(), NOW) is False


def test_a_matching_link_token_reads_under_the_link_policy():
    report = Report(id="rep-1", owner_session_id="sess-1", grants=(_grant(),))
    policy = SharePolicy(mode="link")
    assert can_read(report, Requester(session_id="sess-2", presented_token="tok-abc"), policy, NOW) is True
    assert can_read(report, Requester(session_id="sess-2", presented_token="tok-other"), policy, NOW) is False
    assert can_read(report, Requester(session_id="sess-2"), policy, NOW) is False


def test_an_expired_or_revoked_grant_stops_reading():
    expired = _grant(expires_at=NOW - timedelta(minutes=1))
    revoked = _grant(revoked_at=NOW - timedelta(minutes=5))
    policy = SharePolicy(mode="link")
    for grant in (expired, revoked):
        report = Report(id="rep-1", owner_session_id="sess-1", grants=(grant,))
        assert can_read(report, Requester(session_id="sess-2", presented_token="tok-abc"),
                        policy, NOW) is False


def test_a_link_grant_does_not_read_under_the_account_policy():
    """The policy decides which grant shapes count, so switching the answer later cannot
    silently honour grants of the other shape."""
    report = Report(id="rep-1", owner_session_id="sess-1", grants=(_grant(),))
    assert can_read(report, Requester(user_id="u-1", presented_token="tok-abc"),
                    SharePolicy(mode="user"), NOW) is False


def test_an_account_grant_reads_only_the_named_account():
    grant = ShareGrant(mode="user", created_at=NOW, user_id="u-2")
    report = Report(id="rep-1", owner_user_id="u-1", grants=(grant,))
    policy = SharePolicy(mode="user")
    assert can_read(report, Requester(user_id="u-2"), policy, NOW) is True
    assert can_read(report, Requester(user_id="u-3"), policy, NOW) is False


def test_an_unknown_policy_mode_falls_closed():
    report = Report(id="rep-1", owner_session_id="sess-1", grants=(_grant(),))
    readable, reason = decide(report, Requester(session_id="sess-2", presented_token="tok-abc"),
                              SharePolicy(mode="something-new"), NOW)
    assert readable is False
    assert reason == "no active grant"


def test_a_report_with_no_owner_and_no_grants_is_unreadable():
    assert can_read(Report(id="rep-1"), Requester(session_id="sess-1"), SharePolicy(mode="link"), NOW) is False


def test_a_report_is_private_until_a_link_is_minted(client):
    """The owner mints a link, the holder reads it, and nobody else can. A report that does
    not exist answers exactly like one that is not yours."""
    asked = client.post("/api/query", json={"question": "Where do billing and usage numbers disagree?",
                                            "session_id": "sess-owner"})
    assert asked.status_code in (200, 502), asked.text
    history = client.get("/api/history", params={"session_id": "sess-owner"}).json()
    query_id = history["items"][0]["id"]
    owner = {"X-Session-Id": "sess-owner"}

    mine = client.get(f"/api/reports/{query_id}", headers=owner)
    assert mine.status_code == 200, mine.text
    assert mine.json()["shared"] is False

    someone_else = client.get(f"/api/reports/{query_id}", headers={"X-Session-Id": "sess-other"})
    missing = client.get("/api/reports/99999999", headers={"X-Session-Id": "sess-other"})
    assert someone_else.status_code == 403
    assert missing.status_code == 403
    assert someone_else.json() == missing.json()

    minted = client.post(f"/api/reports/{query_id}/share", headers=owner, json={})
    assert minted.status_code == 200, minted.text
    body = minted.json()
    token = body["token"]
    assert len(token) >= 32
    assert body["grant"]["scope"] == "report"
    assert body["grant"]["target_id"] == str(query_id)
    assert "token_hash" not in body["grant"]
    assert body["shared_path"] == f"/shared/report/{token}"

    opened = client.get(f"/api/shared/reports/{token}")
    assert opened.status_code == 200, opened.text
    assert opened.json()["shared"] is True
    assert opened.json()["question"].startswith("Where do billing")

    also_private = client.get(f"/api/reports/{query_id}", headers={"X-Session-Id": "sess-other"})
    assert also_private.status_code == 403
    through_header = client.get(f"/api/reports/{query_id}",
                                headers={"X-Session-Id": "sess-other", "X-Share-Token": token})
    assert through_header.status_code == 200
    assert through_header.json()["shared"] is True


def test_only_the_owner_can_mint_list_or_revoke(client):
    asked = client.post("/api/query", json={"question": "What changed in the retention policy?",
                                            "session_id": "sess-owner"})
    assert asked.status_code in (200, 502), asked.text
    query_id = client.get("/api/history", params={"session_id": "sess-owner"}).json()["items"][0]["id"]
    owner = {"X-Session-Id": "sess-owner"}
    other = {"X-Session-Id": "sess-other"}

    assert client.post(f"/api/reports/{query_id}/share", headers=other, json={}).status_code == 403
    minted = client.post(f"/api/reports/{query_id}/share", headers=owner, json={"label": "for Priya"})
    assert minted.status_code == 200
    grant_id = minted.json()["grant"]["id"]

    listed = client.get(f"/api/reports/{query_id}/shares", headers=owner)
    assert listed.status_code == 200
    assert listed.json()["count"] == 1
    assert listed.json()["items"][0]["active"] is True
    assert "token" not in listed.json()["items"][0]

    assert client.get(f"/api/reports/{query_id}/shares", headers=other).status_code == 403
    assert client.delete(f"/api/shares/{grant_id}", headers=other).status_code == 403


def test_a_revoked_link_stops_working_and_says_nothing_about_why(client):
    asked = client.post("/api/query", json={"question": "Which contract ends first?",
                                            "session_id": "sess-owner"})
    assert asked.status_code in (200, 502), asked.text
    query_id = client.get("/api/history", params={"session_id": "sess-owner"}).json()["items"][0]["id"]
    owner = {"X-Session-Id": "sess-owner"}

    token = client.post(f"/api/reports/{query_id}/share", headers=owner, json={}).json()["token"]
    grant_id = client.get(f"/api/reports/{query_id}/shares", headers=owner).json()["items"][0]["id"]
    assert client.get(f"/api/shared/reports/{token}").status_code == 200

    revoked = client.delete(f"/api/shares/{grant_id}", headers=owner)
    assert revoked.status_code == 200
    assert revoked.json()["revoked"] is True

    refused = client.get(f"/api/shared/reports/{token}")
    assert refused.status_code == 404
    # Revoking twice is a no-op, not a second success.
    assert client.delete(f"/api/shares/{grant_id}", headers=owner).json()["revoked"] is False
    assert client.get(f"/api/reports/{query_id}/shares", headers=owner).json()["items"][0]["active"] is False


def test_an_expired_link_stops_working(client):
    asked = client.post("/api/query", json={"question": "Who owns the billing service?",
                                            "session_id": "sess-owner"})
    assert asked.status_code in (200, 502), asked.text
    query_id = client.get("/api/history", params={"session_id": "sess-owner"}).json()["items"][0]["id"]
    owner = {"X-Session-Id": "sess-owner"}

    token = client.post(f"/api/reports/{query_id}/share", headers=owner, json={"ttl_hours": 1}).json()["token"]
    assert client.get(f"/api/shared/reports/{token}").status_code == 200

    from app import main as main_module
    from app.store import utc_now
    store = main_module.get_store()
    grant = store.list_share_grants(scope="report", target_id=str(query_id))[0]
    with store.conn() as c:
        c.execute("UPDATE share_grants SET expires_at = ? WHERE id = ?",
                  ("2020-01-01T00:00:00Z", grant["id"]))
    assert client.get(f"/api/shared/reports/{token}").status_code == 404
    assert client.get(f"/api/reports/{query_id}/shares", headers=owner).json()["items"][0]["active"] is False


def test_a_report_link_does_not_open_a_document_and_the_other_way_round(client):
    """One mechanism, two scopes: a token minted for one kind of thing cannot read the other."""
    owner = {"X-Session-Id": "sess-owner"}
    uploaded = client.post("/api/ingest", json={"documents": [{
        "source_type": "doc", "title": "Shareable document",
        "body": "The retention window is 90 days. " * 20,
    }]}, headers=owner)
    assert uploaded.status_code == 200, uploaded.text
    documents = client.get("/api/documents", headers=owner).json()["items"]
    doc_id = next(item["id"] for item in documents if item["title"] == "Shareable document")

    doc_link = client.post(f"/api/documents/{doc_id}/share", headers=owner, json={"ttl_hours": 2})
    assert doc_link.status_code == 200, doc_link.text
    doc_token = doc_link.json()["token"]
    assert doc_link.json()["grant"]["scope"] == "document"

    shared_doc = client.get(f"/api/shared/documents/{doc_token}")
    assert shared_doc.status_code == 200, shared_doc.text
    assert shared_doc.json()["title"] == "Shareable document"
    assert shared_doc.json()["shared"] is True
    assert "session_id" not in shared_doc.json()

    assert client.get(f"/api/shared/reports/{doc_token}").status_code == 404

    asked = client.post("/api/query", json={"question": "What is the retention window?",
                                            "session_id": "sess-owner"})
    assert asked.status_code in (200, 502), asked.text
    query_id = client.get("/api/history", params={"session_id": "sess-owner"}).json()["items"][0]["id"]
    report_token = client.post(f"/api/reports/{query_id}/share", headers=owner, json={}).json()["token"]
    assert client.get(f"/api/shared/documents/{report_token}").status_code == 404

    assert client.post(f"/api/documents/{doc_id}/share",
                       headers={"X-Session-Id": "sess-other"}, json={}).status_code == 403

    client.delete(f"/api/documents/{doc_id}", headers=owner)


def test_the_link_policy_is_the_one_the_settings_name(monkeypatch):
    """A mode this app does not know falls closed; the shipped default is link."""
    from types import SimpleNamespace
    monkeypatch.setattr("app.sharing.settings",
                        SimpleNamespace(sharing_mode="something-new", share_link_ttl_hours=168))
    assert policy_from_settings().mode == "closed"
    monkeypatch.setattr("app.sharing.settings",
                        SimpleNamespace(sharing_mode="LINK", share_link_ttl_hours=2))
    policy = policy_from_settings()
    assert policy.mode == "link"
    assert policy.default_ttl.total_seconds() == 7200
