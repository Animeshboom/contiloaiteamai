"""Remember this device for 7 days: an admin may skip the authenticator code on a device they approved.

The browser holds a random token in an HttpOnly cookie; the database holds only its SHA-256. The cookie is
never a sign-in by itself (the password is still required) and never counts as a fresh code.

A record stops working when it expires or is revoked, when the account's ``token_version`` changes (password,
role, activation, two-step), or when the authenticator it was approved with is no longer the account's.
"""
import hashlib
import logging
import secrets
import time
from datetime import timedelta

from fastapi import Response
from sqlalchemy import inspect, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import ValidationFailed
from app.core.timeutils import ensure_utc, utcnow
from app.models import RoleName, TrustedDevice, User
from app.services import audit, identity, notification_service

log = logging.getLogger("studiotrack.trusted_devices")

TRUST_DAYS = 7  # fixed from approval; using the device never extends it
COOKIE = "st_trusted_device"
COOKIE_PATH = "/api/v1"
FACTOR_CACHE_SECONDS = 60
_factor_cache: dict[str, tuple[float, str | None]] = {}


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def available(db: Session) -> bool:
    """False until migration 0018 has been applied. The feature is then off: every sign-in needs the code and
    there is no device to revoke. Asked each time, so applying the migration needs no restart."""
    return inspect(db.connection()).has_table(TrustedDevice.__tablename__)


# ---------------- which authenticator the account has now ----------------

def forget_factor_cache() -> None:
    _factor_cache.clear()


def authenticator_ref(user: User) -> str | None:
    """A fingerprint of the account's current authenticator, or None when it has none (or we can't tell)."""
    if not get_settings().uses_supabase:
        return _hash(user.totp_secret) if user.totp_enabled and user.totp_secret else None
    if not user.auth_user_id:
        return None
    cached = _factor_cache.get(user.auth_user_id)
    if cached and time.monotonic() - cached[0] < FACTOR_CACHE_SECONDS:
        return cached[1]
    try:
        factors = identity.list_factors(user.auth_user_id)
    except identity.IdentityError:
        log.warning("could not read two-step factors; asking for the code instead")
        return None  # fail closed, and don't remember the failure
    ids = sorted(f["id"] for f in factors if f.get("status") == "verified" and f.get("factor_type") == "totp")
    ref = _hash(",".join(ids)) if ids else None
    _factor_cache[user.auth_user_id] = (time.monotonic(), ref)
    return ref


def certainly_has_no_authenticator(user: User) -> bool:
    """False when the account has one, and also when we cannot find out (fail closed)."""
    if not get_settings().uses_supabase:
        return not user.totp_enabled
    if not user.auth_user_id:
        return True
    try:
        factors = identity.list_factors(user.auth_user_id)
    except identity.IdentityError:
        return False
    return not any(f.get("status") == "verified" for f in factors)


# ---------------- checking ----------------

def _check(db: Session, user: User, raw: str | None) -> tuple[TrustedDevice | None, str]:
    """(record, state): "trusted", "none" (no cookie), "other" (another account's), "expired" or "rejected"."""
    if not raw or user.role_name != RoleName.ADMIN:
        return None, "none"
    if not available(db):
        return None, "none"
    row = db.scalar(select(TrustedDevice).where(TrustedDevice.token_hash == _hash(raw)))
    if row is None:
        return None, "rejected"
    if row.user_id != user.id:
        return None, "other"
    if row.revoked_at is not None or row.token_version != user.token_version or not user.is_active:
        return row, "rejected"
    if ensure_utc(row.expires_at) <= utcnow():
        return row, "expired"
    if row.authenticator_ref != authenticator_ref(user):
        return row, "rejected"
    return row, "trusted"


def is_trusted(db: Session, user: User, raw: str | None) -> bool:
    """For every request of a password-only admin session: read-only."""
    return _check(db, user, raw)[1] == "trusted"


def current_id(db: Session, user: User, raw: str | None) -> int | None:
    row, state = _check(db, user, raw)
    return row.id if state == "trusted" else None


def sign_in(db: Session, user: User, raw: str | None, ip: str | None) -> str:
    """At sign-in: record the outcome. Returns "trusted", "dead" (remove the cookie) or "none". No commit."""
    row, state = _check(db, user, raw)
    if state in ("none", "other"):  # another admin's cookie stays: it is still theirs on a shared computer
        if state == "other":
            _log(db, user.id, "auth.trusted_device_rejected", None, ip)
        return "none"
    if state == "trusted":
        row.last_used_at = utcnow()
        _log(db, user.id, "auth.trusted_device_used", row.id, ip)
        return "trusted"
    _log(db, user.id, f"auth.trusted_device_{state}", row.id if row else None, ip)
    return "dead"


def _log(db: Session, actor_id: int, action: str, entity_id: int | None, ip: str | None,
         after: dict | None = None) -> None:
    audit.record(db, actor_id=actor_id, action=action, entity_type="trusted_device", entity_id=entity_id,
                 after=after, ip=ip)


# ---------------- creating, listing, revoking ----------------

def describe(user_agent: str | None) -> str:
    """"Chrome on Windows" - enough to recognise a device without storing the full user agent."""
    agent = user_agent or ""
    browser = next((name for mark, name in (("Edg", "Edge"), ("OPR", "Opera"), ("Firefox", "Firefox"),
                                            ("Chrome", "Chrome"), ("Safari", "Safari")) if mark in agent), "Browser")
    system = next((name for mark, name in (("Android", "Android"), ("iPhone", "iPhone"), ("iPad", "iPad"),
                                           ("Windows", "Windows"), ("Mac OS", "Mac"), ("Linux", "Linux"))
                   if mark in agent), "unknown system")
    return f"{browser} on {system}"


def create(db: Session, user: User, ref: str, raw_existing: str | None, user_agent: str | None,
           ip: str | None) -> str:
    """Trust this browser. Returns the token for the cookie; only its hash is stored. Commits."""
    if not available(db):
        raise ValidationFailed("Remembering devices is not available yet. You will be asked for your code each time.")
    old, _ = _check(db, user, raw_existing)
    if old is not None and old.revoked_at is None:
        old.revoked_at = utcnow()
    raw = secrets.token_urlsafe(32)
    row = TrustedDevice(user_id=user.id, token_hash=_hash(raw), token_version=user.token_version,
                        authenticator_ref=ref, description=describe(user_agent),
                        expires_at=utcnow() + timedelta(days=TRUST_DAYS))
    db.add(row)
    db.flush()
    _log(db, user.id, "auth.trusted_device_created", row.id, ip, {"description": row.description})
    notification_service.notify(
        db, user_id=user.id, event_type="security_alert", title="New trusted device on your account",
        message=f"{row.description} can skip the two-step code for {TRUST_DAYS} days. "
                "If this wasn't you, remove it in Settings and change your password.",
        link="/admin/settings", dedupe_key=f"trusted-device:{row.id}:{int(time.time())}")
    db.commit()
    return raw


def list_active(db: Session, user: User) -> list[TrustedDevice]:
    if not available(db):
        return []
    return list(db.scalars(select(TrustedDevice).where(
        TrustedDevice.user_id == user.id, TrustedDevice.revoked_at.is_(None),
        TrustedDevice.token_version == user.token_version, TrustedDevice.expires_at > utcnow(),
    ).order_by(TrustedDevice.created_at.desc(), TrustedDevice.id.desc())))


def revoke(db: Session, user: User, device_id: int, ip: str | None) -> bool:
    if not available(db):
        return False
    row = db.get(TrustedDevice, device_id)
    if row is None or row.user_id != user.id or row.revoked_at is not None:
        return False
    row.revoked_at = utcnow()
    _log(db, user.id, "auth.trusted_device_revoked", row.id, ip)
    db.commit()
    return True


def revoke_all(db: Session, user: User, *, actor_id: int, ip: str | None, reason: str) -> None:
    """Forget every device of this account. The caller commits."""
    if not available(db):
        return
    rows = list(db.scalars(select(TrustedDevice).where(TrustedDevice.user_id == user.id,
                                                       TrustedDevice.revoked_at.is_(None))))
    for row in rows:
        row.revoked_at = utcnow()
    if rows:
        _log(db, actor_id, "auth.trusted_devices_revoked_all", None, ip,
             {"user_id": user.id, "count": len(rows), "reason": reason})


# ---------------- cookie ----------------

def set_cookie(response: Response, raw: str) -> None:
    response.set_cookie(COOKIE, raw, max_age=TRUST_DAYS * 86400, path=COOKIE_PATH, httponly=True,
                        samesite="strict", secure=get_settings().is_production)


def clear_cookie(response: Response) -> None:
    response.delete_cookie(COOKIE, path=COOKIE_PATH, httponly=True, samesite="strict",
                           secure=get_settings().is_production)
