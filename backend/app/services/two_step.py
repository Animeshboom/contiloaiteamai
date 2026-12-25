"""Who has to use two-step login. Reading only; changing it is in auth_service.

A person is required to use it when the studio requires it of everyone, or when their own setting is On.
Without a saved setting, admins are On where ADMIN_MFA_REQUIRED (production) and everyone else is Off.
"""
from sqlalchemy import inspect
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import RoleName, StudioSecurity, TwoStepBackupCode, TwoStepReset, User, UserTwoStep

_ready: set[str] = set()  # databases known to have migration 0020 (tables are never removed in real use)


def forget_availability() -> None:
    _ready.clear()


def available(db: Session) -> bool:
    """False until migration 0020 has been applied: then only the earlier admin rule applies."""
    key = str(db.get_bind().url)
    if key in _ready:
        return True
    tables = inspect(db.connection())
    if all(tables.has_table(m.__tablename__) for m in (UserTwoStep, StudioSecurity, TwoStepBackupCode, TwoStepReset)):
        _ready.add(key)
        return True
    return False


def studio_requires(db: Session) -> bool:
    if not available(db):
        return False
    row = db.get(StudioSecurity, 1)
    return bool(row and row.require_two_step)


def own_setting(db: Session, user: User) -> bool | None:
    """What this person chose, or None if they never did."""
    if not available(db):
        return None
    row = db.get(UserTwoStep, user.id)
    return row.enabled if row else None


def required(db: Session, user: User) -> bool:
    """May this account use the app only after a second step?"""
    if studio_requires(db):
        return True
    chosen = own_setting(db, user)
    if chosen is not None:
        return chosen
    return user.role_name == RoleName.ADMIN and get_settings().admin_mfa_required


def ask_at_login(db: Session, user: User) -> bool:
    """Should an account that has an authenticator be asked for its code when signing in? An admin who
    never chose is asked (as before), even where two-step is optional."""
    if studio_requires(db):
        return True
    chosen = own_setting(db, user)
    return user.role_name == RoleName.ADMIN if chosen is None else chosen
