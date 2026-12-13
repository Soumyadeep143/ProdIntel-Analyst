from datetime import datetime, timedelta, timezone

from app.sharing import Report, Requester, ShareGrant, SharePolicy, can_read, decide

NOW = datetime(2026, 12, 14, 2, 0, tzinfo=timezone.utc)


def _grant(**overrides):
    base = {"mode": "link", "created_at": NOW - timedelta(hours=1), "token": "tok-abc"}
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


def test_the_report_route_refuses_by_default_and_cannot_be_told_apart(client):
    """Closed policy: the asking session can read its own report, nobody else can, and a
    report that does not exist answers exactly like one that is not yours."""
    asked = client.post("/api/query", json={"question": "Where do billing and usage numbers disagree?",
                                            "session_id": "sess-owner"})
    assert asked.status_code in (200, 502), asked.text
    history = client.get("/api/history", params={"session_id": "sess-owner"}).json()
    query_id = history["items"][0]["id"]

    mine = client.get(f"/api/reports/{query_id}", headers={"X-Session-Id": "sess-owner"})
    assert mine.status_code == 200, mine.text
    assert mine.json()["question"].startswith("Where do billing")
    assert mine.json()["shared"] is False

    someone_else = client.get(f"/api/reports/{query_id}", headers={"X-Session-Id": "sess-other"})
    missing = client.get("/api/reports/99999999", headers={"X-Session-Id": "sess-other"})
    assert someone_else.status_code == 403
    assert missing.status_code == 403
    assert someone_else.json() == missing.json()

    share = client.post(f"/api/reports/{query_id}/share", headers={"X-Session-Id": "sess-owner"})
    assert share.status_code == 403
    assert "not enabled" in share.json()["detail"]
    still_private = client.get(f"/api/reports/{query_id}", headers={"X-Session-Id": "sess-other"})
    assert still_private.status_code == 403
