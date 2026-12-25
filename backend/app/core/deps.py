"""FastAPI dependencies: DB session, current user, role guards.

Authorization is always evaluated against the database record, never the JWT's
role claim, so role changes and deactivations take effect immediately.
"""
import time
from collections.abc import Callable

import jwt
from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session, object_session

from app.core.config import get_settings
from app.core.database import get_db
from app.core.errors import Forbidden, Unauthorized
from app.core.security import decode_access_token
from app.models import RoleName, User
from app.services import identity, trusted_devices, two_step, two_step_recovery

FRESH_CODE_MINUTES = 15  # sensitive admin work needs a code entered this recently

bearer = HTTPBearer(auto_error=False)


def signed_in_at(claims: dict) -> int:
    """When this Supabase session was created by a sign-in (the ``amr`` timestamps survive refreshes)."""
    stamps = [a.get("timestamp", 0) for a in claims.get("amr") or [] if isinstance(a, dict)]
    return int(max(stamps, default=0))


def claim_artist_session(db: Session, user: User, claims: dict) -> None:
    """One device per artist: the most recent sign-in owns the session; older ones are refused."""
    sid, at = claims.get("session_id"), signed_in_at(claims)
    if not sid:
        return
    if user.active_session_id is None or (sid != user.active_session_id and at >= (user.active_session_at or 0)):
        user.active_session_id, user.active_session_at = sid, at
        db.commit()


def _user_from_token(token: str, db: Session) -> User:
    if get_settings().uses_supabase:
        try:
            claims = identity.verify_supabase_token(token)
        except jwt.PyJWTError:
            raise Unauthorized("Invalid or expired token")
        user = db.scalar(select(User).where(User.auth_user_id == claims["sub"]))
        if user is None:
            raise Unauthorized("No StudioTrack account is linked to this sign-in. Ask your administrator.")
        aal = claims.get("aal", "aal1")
        methods = {a.get("method"): a.get("timestamp", 0) for a in claims.get("amr") or [] if isinstance(a, dict)}
        password_sign_in, mfa_at = "password" in methods, methods.get("totp")
        reset_at = two_step_recovery.reset_since(db, user)
        started = min((a.get("timestamp", 0) for a in claims.get("amr") or [] if isinstance(a, dict)), default=0)
        if reset_at is not None and started <= reset_at:  # refreshing keeps the sign-in's time
            raise Unauthorized("Two-step login was reset. Sign in again.")
        # A password-only sign-in still waiting for its second step takes nothing over and ends nothing: it can
        # only reach the sign-in and setup routes (get_current_user refuses the rest).
        waiting = aal != "aal2" and user.is_active and two_step.required(db, user)
        if user.role_name == RoleName.ARTIST and user.is_active and not waiting:
            claim_artist_session(db, user, claims)  # a newer sign-in always takes over
            if claims.get("session_id") and claims.get("session_id") != user.active_session_id:
                raise Unauthorized("You signed in on another device. Sign in again to use this one.")
    else:
        try:
            payload = decode_access_token(token)
            user_id = int(payload["sub"])
        except (jwt.PyJWTError, KeyError, ValueError):
            raise Unauthorized("Invalid or expired token")
        user = db.get(User, user_id)
        if user is not None and payload.get("tv") != user.token_version:
            raise Unauthorized("Session has been revoked; please sign in again")
        aal = payload.get("aal", "aal1")
        password_sign_in, mfa_at = True, payload.get("mfa_at")
    if not user or not user.is_active or user.deleted_at is not None:
        raise Unauthorized("Account is inactive")
    user.token_aal = aal  # not columns: how this request's token was obtained
    user.token_mfa_at, user.token_password = mfa_at, password_sign_in
    return user


def get_any_user(
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
) -> User:
    """Any signed-in, active account."""
    if creds is None or creds.scheme.lower() != "bearer":
        raise Unauthorized("Not authenticated")
    return _user_from_token(creds.credentials, db)


def get_user_claiming_session(
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
) -> User:
    """Explicit hand-over after a Supabase sign-in (every request already lets the newest sign-in win)."""
    if creds is None or creds.scheme.lower() != "bearer":
        raise Unauthorized("Not authenticated")
    return _user_from_token(creds.credentials, db)


def get_current_user(request: Request, user: User = Depends(get_any_user), db: Session = Depends(get_db)) -> User:
    """Every normal route. Someone required to use two-step login (their own setting, or the studio's) must have
    signed in with their code, or (admins) with their password on a device they trusted. Only /auth/me, the
    two-step setup, verification and settings routes, notifications and /meta/config work without either."""
    if (getattr(user, "token_aal", "aal1") != "aal2"
            and not (getattr(user, "token_password", False)
                     and trusted_devices.is_trusted(db, user, request.cookies.get(trusted_devices.COOKIE)))
            and two_step.required(db, user)):
        raise Forbidden("Two-step login is required for this account", code="mfa_required")
    return user


def code_is_fresh(user: User, minutes: int = FRESH_CODE_MINUTES) -> bool:
    at = getattr(user, "token_mfa_at", None)
    return getattr(user, "token_aal", "aal1") == "aal2" and bool(at) and time.time() - at <= minutes * 60


def ensure_fresh_code(user: User) -> None:
    """For sensitive admin work: a trusted device, or a code entered hours ago, is not enough.

    Applies to admins required to use two-step, and to any admin with an authenticator set up (even one who
    turned the sign-in step off). If we can't find out whether there is one, we ask."""
    if (user.role_name == RoleName.ADMIN and not code_is_fresh(user)
            and (two_step.required(object_session(user), user)
                 or not trusted_devices.certainly_has_no_authenticator(user))):
        raise Forbidden("Enter your authenticator code to continue", code="step_up_required")


def ensure_fresh_code_for_account(db: Session, actor: User, user_id: int, new_role: RoleName | None = None) -> None:
    """Changing an admin account, or making someone an admin, is sensitive; other accounts are ordinary work."""
    target = db.get(User, user_id)
    if new_role == RoleName.ADMIN or (target is not None and target.role_name == RoleName.ADMIN):
        ensure_fresh_code(actor)


def require_roles(*roles: RoleName) -> Callable[..., User]:
    def _guard(user: User = Depends(get_current_user)) -> User:
        if user.role_name not in roles:
            raise Forbidden("You do not have permission to perform this action")
        return user

    return _guard


require_admin = require_roles(RoleName.ADMIN)


def require_fresh_admin(user: User = Depends(require_admin)) -> User:
    ensure_fresh_code(user)
    return user


def require_admin_any_aal(user: User = Depends(get_any_user)) -> User:
    """Admin routes that must work before two-step login is set up (the setup itself)."""
    if user.role_name != RoleName.ADMIN:
        raise Forbidden("You do not have permission to perform this action")
    return user
require_lead_or_admin = require_roles(RoleName.ADMIN, RoleName.TEAM_LEAD)
require_artist = require_roles(RoleName.ARTIST)


def client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


