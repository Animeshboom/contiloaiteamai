"""Two-step login settings: your own, and (admins) the studio's."""
from fastapi import APIRouter, Depends, Request
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.core.deps import bearer, client_ip, get_any_user, require_admin
from app.core.errors import Forbidden
from app.core.rate_limit import limiter
from app.models import User
from app.schemas.security import (
    BackupCodes, BackupCodesLeft, Recovery, StudioPolicy, TwoStepChange, TwoStepStatus, TwoStepUser,
)
from app.services import auth_service

router = APIRouter(prefix="/security", tags=["security"])


@router.get("/two-step", response_model=TwoStepStatus)
def my_two_step(user: User = Depends(get_any_user), db: Session = Depends(get_db)):
    return auth_service.two_step_status(db, user)


@router.put("/two-step", response_model=TwoStepStatus)
@limiter.limit(get_settings().login_rate_limit)
def set_my_two_step(request: Request, body: TwoStepChange, user: User = Depends(get_any_user),
                    db: Session = Depends(get_db)):
    """Reachable without a code, so it asks for one itself wherever the account has an authenticator."""
    auth_service.set_own_two_step(db, user, body.enabled, body.password, client_ip(request))
    return auth_service.two_step_status(db, user)


@router.get("/backup-codes", response_model=BackupCodesLeft)
def my_backup_codes(user: User = Depends(get_any_user), db: Session = Depends(get_db)):
    return BackupCodesLeft(remaining=auth_service.backup_codes_left(db, user))


@router.post("/backup-codes", response_model=BackupCodes)
@limiter.limit(get_settings().login_rate_limit)
def create_backup_codes(request: Request, user: User = Depends(get_any_user), db: Session = Depends(get_db)):
    """New codes (the old ones stop working). Needs a code from the authenticator entered just now."""
    return BackupCodes(codes=auth_service.create_backup_codes(db, user, client_ip(request)))


@router.post("/recover", status_code=204)
@limiter.limit(get_settings().login_rate_limit)
def recover(request: Request, body: Recovery, creds: HTTPAuthorizationCredentials | None = Depends(bearer),
            db: Session = Depends(get_db)):
    """Lost phone, at sign-in: password + backup code removes the authenticator and ends every session."""
    if get_settings().uses_supabase:
        user = get_any_user(creds, db)
        if not user.token_password:
            raise Forbidden("Sign in with your password first")
    else:
        user = auth_service.user_from_mfa_ticket(db, body.mfa_token or "")
    auth_service.recover_with_backup_code(db, user, body.password, body.code, client_ip(request))


@router.put("/studio-policy", response_model=TwoStepStatus)
def set_studio_policy(request: Request, body: StudioPolicy, user: User = Depends(require_admin),
                      db: Session = Depends(get_db)):
    auth_service.set_studio_two_step(db, user, body.required, client_ip(request))
    return auth_service.two_step_status(db, user)


@router.get("/users", response_model=list[TwoStepUser])
def two_step_users(user: User = Depends(require_admin), db: Session = Depends(get_db)):
    return auth_service.two_step_users(db)
