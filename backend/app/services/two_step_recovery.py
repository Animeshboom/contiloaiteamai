"""Getting back in without the authenticator: backup codes, and removing an authenticator.

Removing one in Supabase mode takes three steps, because deleting a factor leaves every session signed in
(a signed-in session could even add a new authenticator):
  1. record the time, so this API refuses sign-ins made up to now (their access tokens last up to an hour);
  2. delete the factors with the Admin API;
  3. set the password through the Admin API, which makes Supabase end all the person's sessions.
"""
import hashlib
import secrets
import time

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import ValidationFailed
from app.core.security import hash_password, verify_password
from app.core.timeutils import utcnow
from app.models import TwoStepBackupCode, TwoStepReset, User
from app.services import audit, identity, trusted_devices, two_step

CODE_COUNT = 10
_ALPHABET = "ABCDEFGHJKMNPQRSTVWXYZ23456789"  # no 0/O, 1/I/L, U


def _hash(code: str) -> str:
    return hashlib.sha256("".join(c for c in code.upper() if c.isalnum()).encode()).hexdigest()


def new_codes(db: Session, user: User) -> list[str]:
    """Replace the person's codes. The only time they exist in readable form."""
    delete_codes(db, user)
    codes = []
    for _ in range(CODE_COUNT):
        raw = "".join(secrets.choice(_ALPHABET) for _ in range(16))
        codes.append("-".join(raw[i:i + 4] for i in range(0, 16, 4)))
        db.add(TwoStepBackupCode(user_id=user.id, code_hash=_hash(raw)))
    return codes


def remaining(db: Session, user: User) -> int:
    return db.scalar(select(func.count()).select_from(TwoStepBackupCode).where(
        TwoStepBackupCode.user_id == user.id, TwoStepBackupCode.used_at.is_(None)))


def delete_codes(db: Session, user: User) -> None:
    db.execute(delete(TwoStepBackupCode).where(TwoStepBackupCode.user_id == user.id))


def claim_code(db: Session, user: User, code: str) -> bool:
    """Use a code up. One UPDATE, so two requests cannot both use it."""
    done = db.execute(update(TwoStepBackupCode).where(
        TwoStepBackupCode.user_id == user.id, TwoStepBackupCode.code_hash == _hash(code),
        TwoStepBackupCode.used_at.is_(None)).values(used_at=utcnow()))
    db.commit()
    return done.rowcount == 1


def release_code(db: Session, user: User, code: str) -> None:
    """The recovery did not happen (Supabase refused), so the code was not spent."""
    db.execute(update(TwoStepBackupCode).where(
        TwoStepBackupCode.user_id == user.id, TwoStepBackupCode.code_hash == _hash(code)).values(used_at=None))
    db.commit()


def reset_since(db: Session, user: User) -> int | None:
    if not two_step.available(db):
        return None
    row = db.get(TwoStepReset, user.id)
    return row.valid_from if row else None


def remove_authenticator(db: Session, user: User, password: str, *, actor_id: int, ip: str | None,
                         action: str) -> None:
    """Remove the authenticator and end every session. ``password`` is what the account has afterwards.
    The person's two-step setting is kept, so someone who had it on must set up a new authenticator."""
    supabase = get_settings().uses_supabase
    if supabase and not user.auth_user_id:
        raise ValidationFailed("This account is not linked to Supabase Auth")
    if supabase:  # first, and saved: even if Supabase fails below, old sign-ins are already refused here
        if two_step.available(db):
            row = db.get(TwoStepReset, user.id)
            if row is None:
                db.add(TwoStepReset(user_id=user.id, valid_from=int(time.time())))
            else:
                row.valid_from = int(time.time())
        trusted_devices.revoke_all(db, user, actor_id=actor_id, ip=ip, reason="authenticator removed")
        db.commit()
        try:
            for factor in identity.list_factors(user.auth_user_id):
                identity.delete_factor(user.auth_user_id, factor["id"])
        except identity.IdentityError as e:
            raise ValidationFailed(f"Supabase could not remove the authenticator. Try again. ({e})") from e
        identity.set_password(user, password)
        trusted_devices.forget_factor_cache()
    else:
        user.totp_secret, user.totp_enabled = None, False
        user.token_version += 1
        if not verify_password(password, user.password_hash):
            user.password_hash = hash_password(password)
        trusted_devices.revoke_all(db, user, actor_id=actor_id, ip=ip, reason="authenticator removed")
    if two_step.available(db):
        delete_codes(db, user)
    audit.record(db, actor_id=actor_id, action=action, entity_type="user", entity_id=user.id, ip=ip)
    db.commit()
