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
