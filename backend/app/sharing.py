"""One place that decides whether a report or a document may be read by a request.

Sharing is signed expiring links, no accounts: a grant is a row holding the SHA-256 of a
random token, an expiry and a revocation stamp. Every caller keeps asking the same question
through `can_read`, so the storage, the routes and the UI cannot drift apart on the rule.

The default is closed. A report that nobody has shared is readable by nobody but the request
that created it, and a policy this module does not recognise denies rather than falls open.
"""

from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Optional

from app.config import settings

# A token is 32 random bytes. It is shown once, at mint time; only its hash is stored, so a
# copy of the database does not let anyone read a shared report.
TOKEN_BYTES = 32

# Who is asking. The app has no accounts today, so a request is identified by the session it
# came from; when accounts arrive this gains a user id and nothing else has to move.
@dataclass(frozen=True)
class Requester:
    session_id: Optional[str] = None
    user_id: Optional[str] = None
    presented_token: Optional[str] = None


@dataclass(frozen=True)
class ShareGrant:
    """A report handed to somebody. `mode` says how, and is the only thing the open question
    changes: "link" for an unguessable expiring token, "user" for a named account."""

    mode: str
    created_at: datetime
    expires_at: Optional[datetime] = None
    revoked_at: Optional[datetime] = None
    token_hash: Optional[str] = None
    user_id: Optional[str] = None

    def active(self, now: datetime) -> bool:
        if self.revoked_at is not None:
            return False
        if self.expires_at is not None and now >= self.expires_at:
            return False
        return True


@dataclass(frozen=True)
class Report:
    id: str
    owner_session_id: Optional[str] = None
    owner_user_id: Optional[str] = None
    grants: tuple[ShareGrant, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class SharePolicy:
    """How sharing behaves. `mode` is the product decision; everything else is mechanical."""

    mode: str = "closed"  # "closed" | "link" | "user"
    default_ttl: timedelta = timedelta(days=7)
    allow_owner_always: bool = True


def mint_token() -> str:
    return secrets.token_urlsafe(TOKEN_BYTES)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.strip().encode("utf-8")).hexdigest()


def policy_from_settings() -> SharePolicy:
    """The deployment's policy. A mode this app does not know falls closed, not open."""
    mode = (settings.sharing_mode or "closed").strip().lower()
    if mode not in {"closed", "link", "user"}:
        mode = "closed"
    hours = settings.share_link_ttl_hours
    if hours <= 0:
        hours = 168
    return SharePolicy(mode=mode, default_ttl=timedelta(hours=hours))


DEFAULT_POLICY = policy_from_settings()


def parse_stamp(value: Optional[str]) -> Optional[datetime]:
    """Grants are stored as UTC strings ("2026-12-14T02:00:00Z")."""
    if not value:
        return None
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        moment = datetime.fromisoformat(text)
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment


def grant_from_row(row: dict) -> ShareGrant:
    """A stored grant row as the policy sees it. The hash stays inside this function."""
    return ShareGrant(
        mode="link",
        created_at=parse_stamp(row.get("created_at")) or datetime.now(timezone.utc),
        expires_at=parse_stamp(row.get("expires_at")),
        revoked_at=parse_stamp(row.get("revoked_at")),
        token_hash=row.get("token_hash"),
    )


def _same(left: Optional[str], right: Optional[str]) -> bool:
    return bool(left) and bool(right) and left == right


def decide(report: Report, requester: Requester, policy: SharePolicy = DEFAULT_POLICY,
           now: Optional[datetime] = None) -> tuple[bool, str]:
    """Return (readable, reason). The reason is for logs and tests, never for the caller: an
    endpoint should answer 404 for both "no such report" and "not yours" so a wrong guess
    cannot be told apart from a missing report."""
    moment = now or datetime.now(timezone.utc)

    if policy.allow_owner_always and (
        _same(report.owner_user_id, requester.user_id)
        or _same(report.owner_session_id, requester.session_id)
    ):
        return True, "owner"

    for grant in report.grants:
        if not grant.active(moment):
            continue
        if policy.mode == "link" and grant.mode == "link":
            if grant.token_hash and requester.presented_token:
                if secrets.compare_digest(grant.token_hash, hash_token(requester.presented_token)):
                    return True, "link"
        if policy.mode == "user" and grant.mode == "user":
            if _same(grant.user_id, requester.user_id):
                return True, "user"
    return False, "no active grant"


def can_read(report: Report, requester: Requester, policy: SharePolicy = DEFAULT_POLICY,
             now: Optional[datetime] = None) -> bool:
    return decide(report, requester, policy, now)[0]
