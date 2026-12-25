from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.core.deps import (
    client_ip, code_is_fresh, ensure_fresh_code, get_any_user, get_user_claiming_session, require_admin,
    require_admin_any_aal,
)
from app.core.errors import Forbidden, NotFound, ValidationFailed
from app.core.rate_limit import limiter
from app.models import User
from app.schemas.auth import (
    ChangePasswordRequest, LoginRequest, MfaCode, MfaLogin, TokenResponse, TrustedDeviceOut, UserOut,
)
from app.services import auth_service, trusted_devices, two_step

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", response_model=TokenResponse)
@limiter.limit(get_settings().login_rate_limit)
def login(request: Request, response: Response, body: LoginRequest, db: Session = Depends(get_db)):
    user, token, mfa_token, drop_cookie = auth_service.authenticate(
        db, body.email, body.password, client_ip(request), request.headers.get("user-agent"),
        request.cookies.get(trusted_devices.COOKIE))
    if drop_cookie:
        trusted_devices.clear_cookie(response)
    return TokenResponse(
        access_token=token, mfa_required=mfa_token is not None, mfa_token=mfa_token,
        expires_in=get_settings().access_token_expire_minutes * 60,
        user=UserOut.model_validate(user),
    )


@router.post("/login/mfa", response_model=TokenResponse)
@limiter.limit(get_settings().login_rate_limit)
def login_mfa(request: Request, body: MfaLogin, db: Session = Depends(get_db)):
    """Second step for accounts with two-step login: the 6-digit code from the authenticator app."""
    user, token = auth_service.complete_mfa(db, body.mfa_token, body.code, client_ip(request),
                                            request.headers.get("user-agent"))
    return TokenResponse(access_token=token, expires_in=get_settings().access_token_expire_minutes * 60,
                         user=UserOut.model_validate(user))


@router.post("/mfa/setup")
def mfa_setup(user: User = Depends(get_any_user), db: Session = Depends(get_db)):
    """Your own account: start two-step login setup. Scan the otpauth link (as a QR code) in an authenticator app."""
    return auth_service.start_mfa_setup(db, user)


@router.post("/mfa/enable", response_model=TokenResponse)
def mfa_enable(request: Request, body: MfaCode, user: User = Depends(get_any_user),
               db: Session = Depends(get_db)):
    """Your own account: confirm setup with the first code. Returns a new token (older sessions end)."""
    token = auth_service.confirm_mfa_setup(db, user, body.code, client_ip(request))
    return TokenResponse(access_token=token, expires_in=get_settings().access_token_expire_minutes * 60,
                         user=UserOut.model_validate(user))


@router.post("/mfa/verify", response_model=TokenResponse)
@limiter.limit(get_settings().login_rate_limit)
def mfa_verify(request: Request, body: MfaCode, user: User = Depends(get_any_user),
               db: Session = Depends(get_db)):
    """Enter the code again before sensitive work (local sign-in; Supabase sessions verify with Supabase)."""
    token = auth_service.verify_code(db, user, body.code, client_ip(request))
    return TokenResponse(access_token=token, expires_in=get_settings().access_token_expire_minutes * 60,
                         user=UserOut.model_validate(user))


@router.post("/mfa/disable", response_model=TokenResponse)
@limiter.limit(get_settings().login_rate_limit)
def mfa_disable(request: Request, response: Response, body: MfaCode, user: User = Depends(require_admin_any_aal),
                db: Session = Depends(get_db)):
    """Turn two-step login off (refused where ADMIN_MFA_REQUIRED, which includes production)."""
    token = auth_service.disable_mfa(db, user, body.code, client_ip(request))
    trusted_devices.clear_cookie(response)
    return TokenResponse(access_token=token, expires_in=get_settings().access_token_expire_minutes * 60,
                         user=UserOut.model_validate(user))


# ---------------- trusted devices (admins) ----------------

@router.get("/trusted-devices", response_model=list[TrustedDeviceOut])
def trusted_device_list(request: Request, user: User = Depends(require_admin), db: Session = Depends(get_db)):
    current = trusted_devices.current_id(db, user, request.cookies.get(trusted_devices.COOKIE))
    return [TrustedDeviceOut.model_validate(d).model_copy(update={"current": d.id == current})
            for d in trusted_devices.list_active(db, user)]


@router.post("/trusted-devices", response_model=TrustedDeviceOut, status_code=status.HTTP_201_CREATED)
@limiter.limit("10/minute")
def trust_this_device(request: Request, response: Response, user: User = Depends(require_admin),
                      db: Session = Depends(get_db)):
    """Remember this browser for 7 days. Only straight after entering the code."""
    if not code_is_fresh(user, minutes=5):
        raise Forbidden("Enter your authenticator code first", code="step_up_required")
    ref = trusted_devices.authenticator_ref(user)
    if ref is None:
        raise ValidationFailed("Set up two-step login first")
    raw = trusted_devices.create(db, user, ref, request.cookies.get(trusted_devices.COOKIE),
                                 request.headers.get("user-agent"), client_ip(request))
    trusted_devices.set_cookie(response, raw)
    device = trusted_devices.list_active(db, user)[0]
    return TrustedDeviceOut.model_validate(device).model_copy(update={"current": True})


@router.post("/trusted-devices/resume")
def resume_trusted_device(request: Request, response: Response, user: User = Depends(require_admin_any_aal),
                          db: Session = Depends(get_db)):
    """Right after the password (Supabase sign-in): may this browser skip the code?"""
    raw = request.cookies.get(trusted_devices.COOKIE)
    outcome = trusted_devices.sign_in(db, user, raw, client_ip(request)) if user.token_password else "none"
    db.commit()
    if outcome == "dead":
        trusted_devices.clear_cookie(response)
    return {"trusted": outcome == "trusted"}


@router.post("/trusted-devices/revoke-all", status_code=status.HTTP_204_NO_CONTENT)
def revoke_all_trusted_devices(request: Request, response: Response, user: User = Depends(require_admin),
                               db: Session = Depends(get_db)):
    trusted_devices.revoke_all(db, user, actor_id=user.id, ip=client_ip(request), reason="requested")
    db.commit()
    trusted_devices.clear_cookie(response)


@router.delete("/trusted-devices/{device_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_trusted_device(device_id: int, request: Request, response: Response, user: User = Depends(require_admin),
                          db: Session = Depends(get_db)):
    current = trusted_devices.current_id(db, user, request.cookies.get(trusted_devices.COOKIE))
    if not trusted_devices.revoke(db, user, device_id, client_ip(request)):
        raise NotFound("Trusted device not found")
    if device_id == current:
        trusted_devices.clear_cookie(response)


@router.post("/session", response_model=UserOut)
def start_session(request: Request, user: User = Depends(get_user_claiming_session),
                  db: Session = Depends(get_db)):
    """Called by the web app right after a Supabase sign-in. For artists this makes this device the
    only signed-in one (older devices get 401 on their next request). Admins: a new device raises an alert."""
    from app.services import security_service  # noqa: PLC0415
    security_service.check_device(db, user, client_ip(request), request.headers.get("user-agent"))
    db.commit()
    return user


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_any_user)):
    return user


@router.post("/change-password", response_model=TokenResponse)
@limiter.limit("5/minute")
def change_password(
    request: Request,
    body: ChangePasswordRequest,
    user: User = Depends(get_any_user),
    db: Session = Depends(get_db),
):
    # An admin still setting up their account has no code to give. If we can't tell, ask for one.
    if not trusted_devices.certainly_has_no_authenticator(user):
        ensure_fresh_code(user)
        if two_step.required(db, user) and not code_is_fresh(user):
            raise Forbidden("Enter your authenticator code to continue", code="step_up_required")
    token = auth_service.change_password(db, user, body.current_password, body.new_password, client_ip(request))
    return TokenResponse(
        access_token=token,
        expires_in=get_settings().access_token_expire_minutes * 60,
        user=UserOut.model_validate(user),
    )
