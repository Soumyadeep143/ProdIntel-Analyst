"""One place that decides whether a report may be read by a request.

The share feature is not built yet, and the decision the product owner still has to make is
whether sharing means accounts or signed expiring links. This module exists so that decision
does not leak into the rest of the app: whatever the answer is, it changes `SharePolicy` and
`decide`, and every caller keeps asking the same question through `can_read`.

The default is closed. A report that nobody has shared is readable by nobody but the request
that created it, and a policy this module does not recognise denies rather than falls open.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Optional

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
    token: Optional[str] = None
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
    """How sharing behaves. `mode` is the open decision; everything else is mechanical."""

    mode: str = "closed"  # "closed" | "link" | "user"
    default_ttl: timedelta = timedelta(days=7)
    allow_owner_always: bool = True


DEFAULT_POLICY = SharePolicy()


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
            if grant.token and requester.presented_token and grant.token == requester.presented_token:
                return True, "link"
        if policy.mode == "user" and grant.mode == "user":
            if _same(grant.user_id, requester.user_id):
                return True, "user"
    return False, "no active grant"


def can_read(report: Report, requester: Requester, policy: SharePolicy = DEFAULT_POLICY,
             now: Optional[datetime] = None) -> bool:
    return decide(report, requester, policy, now)[0]
