from __future__ import annotations

import hmac
from dataclasses import dataclass
from ipaddress import ip_address, ip_network
from secrets import randbelow
from time import time

from fastapi import Request
from sqlalchemy import text
from sqlalchemy.orm import Session

from appgenesis.config.settings import settings


_LIMITS = {
    "login": ((90, 300), (10, 900)),
    "password_reset": ((40, 900), (3, 900)),
}

_RESERVE = text("""
    INSERT INTO auth_attempt_buckets (bucket_key, attempts, expires_at)
    VALUES (:key, 1, :expires_at)
    ON CONFLICT (bucket_key) DO UPDATE SET
        attempts = CASE WHEN auth_attempt_buckets.expires_at <= :now
                        THEN 1 ELSE auth_attempt_buckets.attempts + 1 END,
        expires_at = CASE WHEN auth_attempt_buckets.expires_at <= :now
                         THEN excluded.expires_at ELSE auth_attempt_buckets.expires_at END
    WHERE auth_attempt_buckets.expires_at <= :now OR auth_attempt_buckets.attempts < :limit
    RETURNING expires_at
""")

_EXPIRY = text("SELECT expires_at FROM auth_attempt_buckets WHERE bucket_key = :key")
_RELEASE = text("""
    UPDATE auth_attempt_buckets SET attempts = attempts - 1
    WHERE bucket_key = :key AND expires_at = :expires_at AND attempts > 0
""")
_CLEANUP = text("""
    DELETE FROM auth_attempt_buckets
    WHERE expires_at <= :now AND bucket_key IN (
        SELECT bucket_key FROM auth_attempt_buckets
        WHERE expires_at <= :now ORDER BY expires_at, bucket_key LIMIT 1000
    )
""")


def _client_bucket(request: Request) -> str:
    host = request.client.host if request.client else "unknown"
    try:
        address = ip_address(host)
    except ValueError:
        return host
    if address.version == 6 and address.ipv4_mapped is not None:
        return str(address.ipv4_mapped)
    if address.version == 6:
        return str(ip_network(f"{address}/64", strict=False))
    return str(address)


@dataclass(frozen=True)
class AttemptReservation:
    retry_after: int | None = None
    account_bucket: str | None = None
    expires_at: int | None = None

    def release_account(self, session: Session) -> None:
        if self.account_bucket is not None:
            session.execute(_RELEASE, {"key": self.account_bucket, "expires_at": self.expires_at})
            session.commit()


def reserve_auth_attempt(session: Session, request: Request, action: str, email: str) -> AttemptReservation:
    """Reserve capacity before auth work. Keep the account reservation for successful logins."""
    now = int(time())
    if randbelow(128) == 0:
        # Release cleanup locks before reserving quota rows.
        session.execute(_CLEANUP, {"now": now})
        session.commit()

    identifiers = (("ip", _client_bucket(request)), ("account", email.strip().lower()))
    reservation = AttemptReservation()
    for (kind, identifier), (limit, seconds) in zip(identifiers, _LIMITS[action], strict=True):
        key = hmac.digest(
            settings.APP_SECRET_KEY.encode(), f"auth-attempt-v1:{action}:{kind}:{identifier}".encode(), "sha256"
        ).hex()
        expiry = session.execute(
            _RESERVE, {"key": key, "now": now, "expires_at": now + seconds, "limit": limit}
        ).scalar_one_or_none()
        if expiry is None:
            expires_at = session.execute(_EXPIRY, {"key": key}).scalar_one()
            reservation = AttemptReservation(retry_after=max(1, expires_at - now))
            break
        if kind == "account" and action == "login":
            reservation = AttemptReservation(account_bucket=key, expires_at=expiry)

    session.commit()
    return reservation
