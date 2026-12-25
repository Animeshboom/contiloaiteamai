import time

import jwt
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.deps import code_is_fresh
from app.core.errors import Forbidden, Locked, Unauthorized, ValidationFailed
from app.core.rate_limit import login_throttle
from app.core.security import create_access_token, create_mfa_token, decode_mfa_token, hash_password, verify_password
from app.core.timeutils import utcnow
from app.models import RoleName, StudioSecurity, User, UserTwoStep
from app.services import audit, identity, security_service, trusted_devices, two_step, two_step_recovery

# Constant-time-ish: verify against a dummy hash when the user doesn't exist,
# so response timing doesn't reveal which emails are registered.
_DUMMY_HASH = hash_password("not-a-real-password")


def authenticate(db: Session, email: str, password: str, ip: str | None,
                 user_agent: str | None = None,
                 device_token: str | None = None) -> tuple[User, str | None, str | None, bool]:
    """Local sign-in. ``email`` may also be an Employee ID (e.g. EMP001).

    Returns (user, access_token, mfa_token, drop_device_cookie): someone with two-step login turned on gets
    only an ``mfa_token`` and must finish with ``complete_mfa``, unless this is a device they trusted. 5 wrong passwords lock the account for 15 minutes."""
    if get_settings().uses_supabase:
        raise ValidationFailed("Sign-in is handled by Supabase Auth")
    identifier = email.strip()
    email = identity.login_email(identifier)
    login_throttle.check(email)  # per-account backstop (in memory); the DB lockout below is the main one
    user = db.scalar(select(User).where(func.lower(User.email) == email))
    if user is None and "@" not in identifier:  # an Employee ID
        user = db.scalar(select(User).where(func.upper(User.employee_code) == identifier.upper()))
    if user is None:
        verify_password(password, _DUMMY_HASH)
        login_throttle.record_failure(email)
        raise Unauthorized("Invalid email or password")
    locked = security_service.lock_message(user)
    if locked:
        raise Locked(locked)
    if not verify_password(password, user.password_hash):
        login_throttle.record_failure(email)
        audit.record(db, actor_id=user.id, action="auth.login_failed", entity_type="user", entity_id=user.id, ip=ip)
        security_service.record_failed_login(db, user)
        db.commit()
        locked = security_service.lock_message(user)
        if locked:
            raise Locked(locked)
        raise Unauthorized("Invalid email or password")
    login_throttle.reset(email)
    if not user.is_active or user.deleted_at is not None:
        raise Unauthorized("Account is inactive. Contact your administrator.")

    drop_cookie = False
    if user.totp_enabled and two_step.ask_at_login(db, user):
        outcome = trusted_devices.sign_in(db, user, device_token, ip)
        if outcome == "trusted":
            security_service.record_successful_login(user)
            return user, _finish_login(db, user, ip, user_agent, aal="aal1"), None, False
        # Not a successful sign-in yet: the failure counter is cleared only after the code, otherwise
        # entering the password again would give unlimited guesses at the code.
        db.commit()
        return user, None, create_mfa_token(user.id, user.token_version), outcome == "dead"
    security_service.record_successful_login(user)
    return user, _finish_login(db, user, ip, user_agent, aal="aal1"), None, drop_cookie


def _finish_login(db: Session, user: User, ip: str | None, user_agent: str | None, aal: str,
                  mfa_at: int | None = None) -> str:
    user.last_login_at = utcnow()
    # Not while the second step is still to be set up: a password alone must not end anyone's session.
    if user.role_name == RoleName.ARTIST and (aal == "aal2" or not two_step.required(db, user)):
        user.token_version += 1  # one device: signing in here signs the artist out everywhere else
    security_service.check_device(db, user, ip, user_agent)
    audit.record(db, actor_id=user.id, action="auth.login", entity_type="user", entity_id=user.id, ip=ip)
    db.commit()
    return create_access_token(user.id, user.role_name.value, user.token_version, aal=aal, mfa_at=mfa_at)


def complete_mfa(db: Session, mfa_token: str, code: str, ip: str | None, user_agent: str | None) -> tuple[User, str]:
    """Second step of a sign-in: the 6-digit code from the authenticator app."""
    user = user_from_mfa_ticket(db, mfa_token)
    locked = security_service.lock_message(user)
    if locked:
        raise Locked(locked)
    if not security_service.verify_totp(security_service.decrypt_secret(user.totp_secret), code):
        security_service.record_failed_login(db, user)
        audit.record(db, actor_id=user.id, action="auth.mfa_failed", entity_type="user", entity_id=user.id, ip=ip)
        db.commit()
        raise Unauthorized("Wrong code. Check the time on your phone and try again.")
    security_service.record_successful_login(user)
    return user, _finish_login(db, user, ip, user_agent, aal="aal2", mfa_at=int(time.time()))


def user_from_mfa_ticket(db: Session, mfa_token: str) -> User:
    """Whoever just gave the right password and has yet to give the code."""
    try:
        payload = decode_mfa_token(mfa_token)
    except jwt.PyJWTError:
        raise Unauthorized("The sign-in took too long. Start again.")
    user = db.get(User, int(payload["sub"]))
    if not user or not user.is_active or payload.get("tv") != user.token_version or not user.totp_enabled:
        raise Unauthorized("Start the sign-in again")
    return user


def verify_code(db: Session, user: User, code: str, ip: str | None) -> str:
    """A signed-in person enters the code again (step-up). Wrong codes count towards the same lockout."""
    if get_settings().uses_supabase or not user.totp_enabled:
        raise ValidationFailed("Set up two-step login first")
    locked = security_service.lock_message(user)
    if locked:
        raise Locked(locked)
    if not security_service.verify_totp(security_service.decrypt_secret(user.totp_secret), code):
        security_service.record_failed_login(db, user)
        audit.record(db, actor_id=user.id, action="auth.mfa_failed", entity_type="user", entity_id=user.id, ip=ip)
        db.commit()
        locked = security_service.lock_message(user)
        if locked:
            raise Locked(locked)
        raise ValidationFailed("Wrong code. Check the time on your phone and try again.")
    security_service.record_successful_login(user)
    audit.record(db, actor_id=user.id, action="auth.mfa_verified", entity_type="user", entity_id=user.id, ip=ip)
    db.commit()
    return create_access_token(user.id, user.role_name.value, user.token_version, aal="aal2", mfa_at=int(time.time()))


def start_mfa_setup(db: Session, user: User) -> dict:
    """Create a new secret (not active until confirmed with a code)."""
    if get_settings().uses_supabase:
        raise ValidationFailed("With Supabase Auth, set up two-step login in the app's Supabase flow")
    if user.role_name != RoleName.ADMIN and not two_step.available(db):
        raise ValidationFailed(_NOT_READY)
    if user.totp_enabled:
        if not code_is_fresh(user):
            raise Forbidden("Enter your authenticator code to continue", code="step_up_required")
        trusted_devices.revoke_all(db, user, actor_id=user.id, ip=None, reason="two-step setup restarted")
    secret = security_service.new_totp_secret()
    user.totp_secret = security_service.encrypt_secret(secret)
    user.totp_enabled = False
    db.commit()
    return {"secret": secret, "otpauth_uri": security_service.otpauth_uri(user, secret)}


def confirm_mfa_setup(db: Session, user: User, code: str, ip: str | None) -> str:
    """Confirm with the first code; returns a fresh token that counts as two-step (aal2)."""
    if not user.totp_secret:
        raise ValidationFailed("Start the setup first")
    if user.totp_enabled:  # otherwise this would be a second, uncounted way to turn a code into a session
        raise ValidationFailed("Two-step login is already on")
    if not security_service.verify_totp(security_service.decrypt_secret(user.totp_secret), code):
        raise ValidationFailed("That code didn't match. Check the time on your phone and try again.")
    user.totp_enabled = True
    user.token_version += 1  # older (password-only) sessions end
    trusted_devices.revoke_all(db, user, actor_id=user.id, ip=ip, reason="two-step set up")
    if two_step.available(db):
        _save_setting(db, user, True)
    audit.record(db, actor_id=user.id, action="auth.mfa_enabled", entity_type="user", entity_id=user.id, ip=ip)
    db.commit()
    return create_access_token(user.id, user.role_name.value, user.token_version, aal="aal2", mfa_at=int(time.time()))


def disable_mfa(db: Session, user: User, code: str, ip: str | None) -> str:
    """Admin: remove their authenticator, only where it is optional (the Settings toggle, set_own_two_step, keeps
    it). Needs the current code, so a password or a trusted device alone cannot remove it."""
    if two_step.studio_requires(db):
        raise Forbidden("Two-step login is required by studio policy")
    if get_settings().admin_mfa_required:
        raise Forbidden("Two-step login is required for admin accounts and cannot be turned off")
    verify_code(db, user, code, ip)  # wrong codes count towards the lockout
    user.totp_secret, user.totp_enabled = None, False
    user.token_version += 1  # other sessions end
    trusted_devices.revoke_all(db, user, actor_id=user.id, ip=ip, reason="two-step turned off")
    if two_step.available(db):
        _save_setting(db, user, False)
        two_step_recovery.delete_codes(db, user)
    audit.record(db, actor_id=user.id, action="auth.mfa_disabled", entity_type="user", entity_id=user.id, ip=ip)
    db.commit()
    return create_access_token(user.id, user.role_name.value, user.token_version)


# ---------------- the On/Off settings ----------------

_NOT_READY = "This setting is not available yet: the database update it needs has not been applied."


def _save_setting(db: Session, user: User, enabled: bool) -> None:
    row = db.get(UserTwoStep, user.id)
    if row is None:
        db.add(UserTwoStep(user_id=user.id, enabled=enabled))
    else:
        row.enabled = enabled


def two_step_status(db: Session, user: User) -> dict:
    enrolled = not trusted_devices.certainly_has_no_authenticator(user)
    required = two_step.required(db, user)
    ask = two_step.ask_at_login(db, user)
    return {"available": two_step.available(db), "enabled": required or (ask and enrolled), "enrolled": enrolled,
            "studio_required": two_step.studio_requires(db), "ask_at_login": ask}


def set_own_two_step(db: Session, user: User, enabled: bool, password: str | None, ip: str | None) -> None:
    """A person's own setting. There is deliberately no user id: nobody can change somebody else's."""
    if not two_step.available(db):
        raise ValidationFailed(_NOT_READY)
    if enabled:
        trusted_devices.forget_factor_cache()  # it may have been set up a moment ago
        if trusted_devices.authenticator_ref(user) is None:
            raise ValidationFailed("Set up your authenticator app first")
        if not code_is_fresh(user):  # proves the app works before sign-in starts depending on it
            raise Forbidden("Enter your authenticator code to continue", code="step_up_required")
    else:
        if two_step.studio_requires(db):
            raise Forbidden("Two-step login is required by studio policy and cannot be turned off")
        _check_password(db, user, password, ip)
        if not trusted_devices.certainly_has_no_authenticator(user) and not code_is_fresh(user):
            raise Forbidden("Enter your authenticator code to continue", code="step_up_required")
        trusted_devices.revoke_all(db, user, actor_id=user.id, ip=ip, reason="two-step turned off")
    _save_setting(db, user, enabled)
    audit.record(db, actor_id=user.id, action="auth.two_step_on" if enabled else "auth.two_step_off",
                 entity_type="user", entity_id=user.id, ip=ip)
    db.commit()


def _check_password(db: Session, user: User, password: str | None, ip: str | None) -> None:
    """Wrong passwords count towards the same lockout as at sign-in."""
    locked = security_service.lock_message(user)
    if locked:
        raise Locked(locked)
    if not password:
        raise ValidationFailed("Enter your password to turn two-step login off")
    correct = (identity.password_is_correct(user.email, password) if get_settings().uses_supabase
               else verify_password(password, user.password_hash))
    if correct:
        return
    security_service.record_failed_login(db, user)
    audit.record(db, actor_id=user.id, action="auth.login_failed", entity_type="user", entity_id=user.id, ip=ip)
    db.commit()
    locked = security_service.lock_message(user)
    if locked:
        raise Locked(locked)
    raise ValidationFailed("Password is incorrect")


def set_studio_two_step(db: Session, admin: User, required: bool, ip: str | None) -> None:
    """Admin only (the route checks). Needs the admin's own authenticator and a fresh code, so turning the
    requirement on can never lock out the person doing it."""
    if not two_step.available(db):
        raise ValidationFailed(_NOT_READY)
    if trusted_devices.certainly_has_no_authenticator(admin):
        raise ValidationFailed("Turn on two-step login for your own account first")
    if not code_is_fresh(admin):
        raise Forbidden("Enter your authenticator code to continue", code="step_up_required")
    row = db.get(StudioSecurity, 1)
    if row is None:
        row = StudioSecurity(id=1)
        db.add(row)
    row.require_two_step, row.updated_by_id = required, admin.id
    audit.record(db, actor_id=admin.id, action="studio.two_step_required" if required else "studio.two_step_optional",
                 entity_type="studio", entity_id=1, ip=ip)
    db.commit()


def two_step_users(db: Session) -> list[dict]:
    """Every active account's status, for admins. With Supabase the factors live there and asking for each
    account is slow, so ``enrolled`` is unknown (None)."""
    local = not get_settings().uses_supabase
    users = db.scalars(select(User).where(User.is_active.is_(True), User.deleted_at.is_(None)).order_by(User.full_name))
    out = []
    for u in users:
        enrolled = u.totp_enabled if local else None
        on = (two_step.required(db, u) or two_step.own_setting(db, u) is True
              or bool(enrolled and two_step.ask_at_login(db, u)))
        out.append({"id": u.id, "email": u.email, "full_name": u.full_name, "role": u.role_name.value,
                    "enabled": on, "enrolled": enrolled})
    return out


def backup_codes_left(db: Session, user: User) -> int:
    return two_step_recovery.remaining(db, user) if two_step.available(db) else 0


def create_backup_codes(db: Session, user: User, ip: str | None) -> list[str]:
    if not two_step.available(db):
        raise ValidationFailed(_NOT_READY)
    if trusted_devices.certainly_has_no_authenticator(user):
        raise ValidationFailed("Set up your authenticator app first")
    if not code_is_fresh(user):  # a password or a trusted device alone must not mint a way past the code
        raise Forbidden("Enter your authenticator code to continue", code="step_up_required")
    codes = two_step_recovery.new_codes(db, user)
    audit.record(db, actor_id=user.id, action="auth.backup_codes_created", entity_type="user", entity_id=user.id, ip=ip)
    db.commit()
    return codes


def recover_with_backup_code(db: Session, user: User, password: str, code: str, ip: str | None) -> None:
    """Lost phone: password plus a backup code removes the authenticator. It does not sign anyone in."""
    if not two_step.available(db):
        raise ValidationFailed(_NOT_READY)
    _check_password(db, user, password, ip)
    if not two_step_recovery.claim_code(db, user, code):
        security_service.record_failed_login(db, user)
        audit.record(db, actor_id=user.id, action="auth.mfa_failed", entity_type="user", entity_id=user.id, ip=ip)
        db.commit()
        locked = security_service.lock_message(user)
        if locked:
            raise Locked(locked)
        raise ValidationFailed("That backup code is not valid or has already been used")
    try:
        two_step_recovery.remove_authenticator(db, user, password, actor_id=user.id, ip=ip,
                                               action="auth.two_step_recovered")
    except Exception:
        db.rollback()
        two_step_recovery.release_code(db, user, code)
        raise
    security_service.record_successful_login(user)
    db.commit()


def change_password(db: Session, user: User, current: str, new: str, ip: str | None) -> str | None:
    """Returns a fresh local token, or None with Supabase (the existing Supabase session stays valid)."""
    if user.role_name == RoleName.ARTIST:
        raise Forbidden("Ask your team lead or administrator to reset your password")
    if get_settings().uses_supabase:
        if not identity.password_is_correct(user.email, current):
            raise ValidationFailed("Current password is incorrect")
        identity.set_password(user, new)
        trusted_devices.revoke_all(db, user, actor_id=user.id, ip=ip, reason="password changed")
        audit.record(db, actor_id=user.id, action="auth.password_changed", entity_type="user", entity_id=user.id,
                     ip=ip)
        db.commit()
        return None
    if not verify_password(current, user.password_hash):
        raise ValidationFailed("Current password is incorrect")
    user.password_hash = hash_password(new)
    user.token_version += 1  # revoke other sessions
    trusted_devices.revoke_all(db, user, actor_id=user.id, ip=ip, reason="password changed")
    audit.record(db, actor_id=user.id, action="auth.password_changed", entity_type="user", entity_id=user.id, ip=ip)
    db.commit()
    # Keep the level this session signed in with, so an admin who used a code is not asked for it again.
    return create_access_token(user.id, user.role_name.value, user.token_version,
                               aal=getattr(user, "token_aal", "aal1"), mfa_at=getattr(user, "token_mfa_at", None))
