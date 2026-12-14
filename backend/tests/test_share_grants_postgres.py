"""Expiry and revocation of share links against a real Postgres store.

The share feature's value is that a link cannot be guessed or replayed, and the parts that fail
in practice are the clock and the storage, not the cryptography. A local SQLite store can hide
both: it writes timestamps as text its own way, and it never shows whether the stored value
comes back as something the policy can compare against `now`.

These tests therefore run only when TEST_DATABASE_URL points at a database the test may write
to. When it is not set they are skipped, and the skip is visible in the suite output rather
than being counted as a pass. Every row they create is labelled `test-share-*` and deleted
afterwards.
"""
import os
from datetime import datetime, timedelta, timezone

import pytest

from app.sharing import (Report, Requester, decide, grant_from_row, hash_token, mint_token,
                         parse_stamp, policy_from_settings)

URL = os.environ.get("TEST_DATABASE_URL", "").strip()

pytestmark = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL is not set")

LABEL = "test-share-link"


@pytest.fixture(scope="module")
def pg_store():
    from app.store_pg import PostgresStore

    store = PostgresStore(URL, chunk_size=400, chunk_overlap=60)
    yield store
    with store.conn() as c, c.cursor() as cur:
        cur.execute("DELETE FROM share_grants WHERE label = %s", (LABEL,))


def _stamp(hours_from_now: float) -> str:
    moment = datetime.now(timezone.utc) + timedelta(hours=hours_from_now)
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def _decide(store, token, target="report-1"):
    rows = store.list_share_grants(scope="report", target_id=target, include_hash=True)
    report = Report(id=target, grants=tuple(grant_from_row(row) for row in rows))
    return decide(report, Requester(presented_token=token), policy_from_settings())


def test_a_minted_link_reads_here_and_only_with_its_own_token(pg_store):
    token = mint_token()
    grant = pg_store.create_share_grant(
        scope="report", target_id="report-1", token_hash=hash_token(token),
        expires_at=_stamp(2), label=LABEL, created_by_session="sess-owner",
    )
    assert grant["scope"] == "report"
    assert "token_hash" not in grant

    assert _decide(pg_store, token) == (True, "link")
    assert _decide(pg_store, mint_token())[0] is False
    assert _decide(pg_store, "")[0] is False

    # The hash is what the store keeps: the plaintext token is not in the table.
    found = pg_store.find_share_grant_by_token_hash(hash_token(token))
    assert found is not None and found["id"] == grant["id"]
    assert pg_store.find_share_grant_by_token_hash(token) is None

    pg_store.touch_share_grant(grant["id"])
    assert pg_store.get_share_grant(grant["id"])["use_count"] == 1
    assert parse_stamp(pg_store.get_share_grant(grant["id"])["last_used_at"]) is not None


def test_revocation_in_postgres_stops_the_link_and_is_idempotent(pg_store):
    token = mint_token()
    grant = pg_store.create_share_grant(
        scope="report", target_id="report-1", token_hash=hash_token(token),
        expires_at=_stamp(4), label=LABEL, created_by_session="sess-owner",
    )
    assert _decide(pg_store, token)[0] is True

    assert pg_store.revoke_share_grant(grant["id"]) is True
    assert _decide(pg_store, token) == (False, "no active grant")
    # A second revocation changes nothing and says so.
    assert pg_store.revoke_share_grant(grant["id"]) is False

    stored = pg_store.get_share_grant(grant["id"])
    assert parse_stamp(stored["revoked_at"]) is not None


def test_expiry_is_decided_by_the_timestamp_the_store_returns(pg_store):
    token = mint_token()
    grant = pg_store.create_share_grant(
        scope="report", target_id="report-1", token_hash=hash_token(token),
        expires_at=_stamp(-1), label=LABEL, created_by_session="sess-owner",
    )
    # Minted already expired: the timestamp survives the round trip in a form the policy can
    # compare, so this is refused rather than read as "no expiry".
    assert parse_stamp(pg_store.get_share_grant(grant["id"])["expires_at"]) is not None
    assert _decide(pg_store, token) == (False, "no active grant")

    live_token = mint_token()
    live = pg_store.create_share_grant(
        scope="report", target_id="report-1", token_hash=hash_token(live_token),
        expires_at=_stamp(1), label=LABEL, created_by_session="sess-owner",
    )
    assert _decide(pg_store, live_token)[0] is True

    # Move the stored expiry into the past behind the store's back: the decision must follow
    # the stored value, not anything cached in the process.
    with pg_store.conn() as c, c.cursor() as cur:
        cur.execute("UPDATE share_grants SET expires_at = %s WHERE id = %s",
                    ("2020-01-01T00:00:00Z", live["id"]))
    assert _decide(pg_store, live_token) == (False, "no active grant")


def test_a_document_link_and_a_report_link_do_not_cross_in_postgres(pg_store):
    doc_token = mint_token()
    pg_store.create_share_grant(
        scope="document", target_id="doc-1", token_hash=hash_token(doc_token),
        expires_at=_stamp(2), label=LABEL, created_by_session="sess-owner",
    )
    assert pg_store.find_share_grant_by_token_hash(hash_token(doc_token))["scope"] == "document"
    # The report reader only ever loads report grants, so a document token cannot read one.
    assert _decide(pg_store, doc_token)[0] is False
