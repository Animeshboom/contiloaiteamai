from datetime import date

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import client_ip, require_admin, require_lead_or_admin
from app.core.errors import Forbidden
from app.core.rate_limit import limiter
from app.core.timeutils import studio_today
from app.models import ReportStatus, User
from app.schemas.reports import (
    ReportApprove, ReportComment, ReportGenerate, ReportListItem, ReportOut, ReportRegenerate, ReportSubmit,
    ReportUpdate,
)
from app.services import report_analytics, report_doc, report_metrics, scope
from app.services import report_service as svc

router = APIRouter(prefix="/reports", tags=["EOD reports"])


@router.get("/metrics")
def preview_metrics(report_date: date | None = None, project_id: int | None = None, episode_id: int | None = None,
                    artist_id: int | None = None, team_id: int | None = None,
                    user: User = Depends(require_lead_or_admin), db: Session = Depends(get_db)):
    """Live deterministic metrics (no AI, nothing saved) for the EOD dashboard."""
    if team_id and not scope.is_admin(user) and team_id not in scope.lead_team_ids(db, user):
        raise Forbidden("That is not your team")
    return report_metrics.compute(db, user, report_date or studio_today(), project_id=project_id,
                                  episode_id=episode_id, artist_id=artist_id, team_id=team_id)


@router.get("", response_model=list[ReportListItem])
def list_reports(status: ReportStatus | None = None, date_from: date | None = None, date_to: date | None = None,
                 user: User = Depends(require_lead_or_admin), db: Session = Depends(get_db)):
    return [svc.to_list_item(db, r) for r in svc.list_for(db, user, status, date_from=date_from, date_to=date_to)]


@router.post("", response_model=ReportOut, status_code=201)
@limiter.limit("10/minute")
def generate_report(request: Request, body: ReportGenerate, user: User = Depends(require_lead_or_admin),
                    db: Session = Depends(get_db)):
    """Compute metrics, draft the narrative (Claude, or template fallback) and save a DRAFT report."""
    return svc.to_out(db, svc.generate(db, user, body, client_ip(request)))


@router.get("/team-status")
def team_status(report_date: date | None = None, _: User = Depends(require_admin), db: Session = Depends(get_db)):
    """Admin: each team lead's report for the day and whether it has been sent."""
    return svc.team_status(db, report_date or studio_today())


@router.get("/templates")
def templates(_: User = Depends(require_lead_or_admin)):
    """The built-in report templates."""
    return {"sections": report_doc.SECTIONS, "templates": report_doc.TEMPLATES}


@router.get("/analytics")
@limiter.limit("20/minute")
def analytics(request: Request, date_from: date, date_to: date, team_id: int | None = None,
              user: User = Depends(require_lead_or_admin), db: Session = Depends(get_db)):
    return report_analytics.compute(db, user, date_from, date_to, team_id=team_id)


@router.post("/{report_id}/duplicate", response_model=ReportOut, status_code=201)
@limiter.limit("10/minute")
def duplicate_report(request: Request, report_id: int, user: User = Depends(require_lead_or_admin),
                     db: Session = Depends(get_db)):
    return svc.to_out(db, svc.duplicate(db, user, report_id, client_ip(request)))


@router.post("/{report_id}/regenerate", response_model=ReportOut)
@limiter.limit("10/minute")
def regenerate_report(request: Request, report_id: int, body: ReportRegenerate,
                      user: User = Depends(require_lead_or_admin), db: Session = Depends(get_db)):
    return svc.to_out(db, svc.regenerate(db, user, report_id, body.use_ai, client_ip(request)))


@router.post("/{report_id}/submit", response_model=ReportOut)
def submit_report(report_id: int, body: ReportSubmit, request: Request, user: User = Depends(require_lead_or_admin),
                  db: Session = Depends(get_db)):
    """Send the day report to the admin in the app, with the lead's issues / remarks."""
    return svc.to_out(db, svc.submit_to_admin(db, user, report_id, body.issues, client_ip(request)))


@router.post("/{report_id}/comment", response_model=ReportOut)
def comment_report(report_id: int, body: ReportComment, request: Request, user: User = Depends(require_admin),
                   db: Session = Depends(get_db)):
    """Admin reply on a lead's report; the lead is notified."""
    return svc.to_out(db, svc.comment(db, user, report_id, body.comment, client_ip(request)))


@router.get("/{report_id}", response_model=ReportOut)
def get_report(report_id: int, user: User = Depends(require_lead_or_admin), db: Session = Depends(get_db)):
    return svc.to_out(db, svc.get(db, user, report_id))


@router.patch("/{report_id}", response_model=ReportOut)
def update_report(report_id: int, body: ReportUpdate, request: Request, user: User = Depends(require_lead_or_admin),
                  db: Session = Depends(get_db)):
    return svc.to_out(db, svc.update(db, user, report_id, body, client_ip(request)))


@router.post("/{report_id}/approve", response_model=ReportOut)
def approve_report(report_id: int, body: ReportApprove, request: Request, user: User = Depends(require_lead_or_admin),
                   db: Session = Depends(get_db)):
    return svc.to_out(db, svc.approve(db, user, report_id, [str(e) for e in body.recipients], client_ip(request)))


@router.post("/{report_id}/revoke", response_model=ReportOut)
def revoke_approval(report_id: int, request: Request, user: User = Depends(require_lead_or_admin),
                    db: Session = Depends(get_db)):
    return svc.to_out(db, svc.revoke(db, user, report_id, client_ip(request)))


@router.post("/{report_id}/send", response_model=ReportOut)
@limiter.limit("10/minute")
async def send_report(request: Request, report_id: int, user: User = Depends(require_lead_or_admin),
                      db: Session = Depends(get_db)):
    """Send an APPROVED report through the Gmail MCP server. Requires a separate approve step."""
    r = await svc.send(db, user, report_id, client_ip(request))
    return svc.to_out(db, r)


@router.post("/{report_id}/gmail-draft", response_model=ReportOut)
@limiter.limit("10/minute")
async def gmail_draft(request: Request, report_id: int, user: User = Depends(require_lead_or_admin),
                      db: Session = Depends(get_db)):
    """Optional: save the current report text as a Gmail draft (never sends)."""
    return svc.to_out(db, await svc.create_gmail_draft(db, user, report_id, client_ip(request)))

