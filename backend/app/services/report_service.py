"""End-of-day reports: generate (deterministic metrics + AI narrative) -> edit -> approve -> send.

Sending is a separate, explicit action by an authorized team lead or admin. It signs an
approval token over (report, approver, approval time, exact recipients) that the Gmail MCP
server verifies before sending the report's stored content. Nothing an AI produces can send.
"""
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import approval
from app.core.config import get_settings
from app.core.errors import Conflict, Forbidden, NotFound, ValidationFailed
from app.core.timeutils import studio_today, utcnow
from app.models import (
    AuditLog, AuthorizedRecipient, DailyReport, EmailLog, EmailStatus, ReportStatus, Role, RoleName, Team, User,
)
from app.schemas.reports import ReportGenerate, ReportListItem, ReportOut, ReportUpdate
from app.services import (
    ai_provider, audit, email_service, notification_service, report_ai, report_doc, report_metrics, scope,
)


# ---------------- rendering ----------------

def _fmt_date(d: str) -> str:
    return date.fromisoformat(d).strftime("%a, %d %b %Y")


def render_body(m: dict, narrative: dict, ai_status: str, ai_source: str | None = None) -> str:
    """Plain-text email. Narrative from the AI provider (or template); every table is computed data."""
    t = m["totals"]
    lines = [f"{get_settings().app_name} — Daily Production Report", f"Date: {_fmt_date(m['report_date'])} ({m['as_of']})"]
    if m["scope"]["teams"]:
        lines.append("Team: " + ", ".join(m["scope"]["teams"]))
    if m["scope"]["filters"]:
        lines.append("Filters: " + ", ".join(f"{k}: {v}" for k, v in m["scope"]["filters"].items()))
    lines += ["", "SUMMARY", narrative.get("summary", "")]  # mail clients wrap plain text themselves
    for title, key in (("HIGHLIGHTS", "highlights"), ("CONCERNS", "concerns")):
        if narrative.get(key):
            lines += ["", title, *[f"  • {x}" for x in narrative[key]]]

    lines += render_attendance(m)

    lines += ["", "PRODUCTION",
              f"  Assignments distributed: {t['assignments_distributed']} · Active: {t['assignments_active']} · "
              f"Projects worked on: {t['projects_worked_on']}",
              f"  Scenes assigned: {t['scenes_assigned']} · Submitted: {t['scenes_submitted']} · "
              f"Approved: {t['scenes_approved']} · Rejected: {t['scenes_rejected']}",
              f"  Pending reviews: {t['pending_reviews']} · Incomplete (due today): {t['incomplete_assignments']} · "
              f"Delayed: {t['delayed_assignments']}"]
    if m["projects"]:
        lines += ["", "PROJECTS"]
        for p in m["projects"]:
            lines.append(f"  {p['code']} {p['title']}: active {p['assignments_active']}, new {p['assignments_distributed']}, "
                         f"submitted {p['scenes_submitted']}, approved {p['scenes_approved']}, rejected {p['scenes_rejected']}")

    lines += ["", "ARTIST PERFORMANCE",
              f"  {'Artist':<32}{'Attend.':<16}{'Active':>7}{'Subm.':>7}{'Appr.':>7}{'Rej.':>6}{'Pend.':>7}{'Late':>6}"]
    for a in m["artists"]:
        show_time = get_settings().show_checkin_times and a.get("check_in")
        att = a["attendance"].replace("_", " ") + (f" {a['check_in']}" if show_time else "")
        lines.append(f"  {a['name'][:31]:<32}{att[:15]:<16}{a['active_assignments']:>7}{a['scenes_submitted']:>7}"
                     f"{a['scenes_approved']:>7}{a['scenes_rejected']:>6}{a['pending_reviews']:>7}{a['delayed_assignments']:>6}")

    notes = [a for a in m["artists"] if a.get("work_note")]
    if notes:
        lines += ["", "NOTES FROM THE TEAM (what I did / blockers)", *[f"  • {a['name']}: {a['work_note']}" for a in notes]]

    for title, key in (("DELAYED ASSIGNMENTS", "delayed_assignments"), ("INCOMPLETE (DUE TODAY)", "incomplete_assignments")):
        if m[key]:
            lines += ["", title]
            lines += [f"  • {r['project']} · {r['title']} — {r['artist']} (due {r['deadline']}, {r['status'].replace('_', ' ')})"
                      for r in m[key]]
    if m["remarks"]:
        lines += ["", "REMARKS", *[f"  • {r}" for r in m["remarks"]]]

    source = (f"Narrative drafted by {ai_source or 'AI'} from the figures above" if ai_status == "generated"
              else "Narrative generated from a template")
    lines += ["", "—", f"All figures are computed from {get_settings().app_name} records. {source}; reviewed and approved by the team lead before sending."]
    return "\n".join(lines)


_ATT_LABEL = {"present": "present", "half_day": "half day", "leave": "on leave", "absent": "absent",
              "not_checked_in": "not checked in", "day_off": "day off"}
_ATT_ORDER = {"absent": 0, "not_checked_in": 1, "leave": 2, "half_day": 3, "present": 4, "day_off": 5}


def render_attendance(m: dict) -> list[str]:
    """Everyone in scope (staff and students), absent / not checked in first, with a one-line count."""
    t = m["totals"]
    lines = ["", "ATTENDANCE",
             f"  Present {t['present']} of {t['team_members']}"
             + (f" (half day: {t['half_day']})" if t["half_day"] else "")
             + f" · On leave {t['on_leave']} · Absent {t['absent']}"
             + (f" · Not checked in {t['not_checked_in']}" if t["not_checked_in"] else "")]
    show_time = get_settings().show_checkin_times
    people = sorted(m["artists"], key=lambda a: (_ATT_ORDER.get(a["attendance"], 9), a["name"]))
    missing = [a for a in people if a["attendance"] in ("absent", "not_checked_in")]
    if missing:
        lines.append("  ⚠ NOT PRESENT:")
        lines += [f"    ✗ {a['name']} — {_ATT_LABEL.get(a['attendance'], a['attendance'])}" for a in missing]
    rest = [a for a in people if a not in missing]
    if rest:
        lines.append("  Everyone else:")
        for a in rest:
            mark = "✓" if a["attendance"] in ("present", "half_day") else "·"
            time = f" (in {a['check_in']})" if show_time and a.get("check_in") else ""
            lines.append(f"    {mark} {a['name']} — {_ATT_LABEL.get(a['attendance'], a['attendance'])}{time}")
    return lines


# ---------------- team lead notes (kept as a marked block inside the editable body) ----------------

LEAD_START = "──── TEAM LEAD NOTES ────"
LEAD_END = "──── END OF TEAM LEAD NOTES ────"


def render_lead_block(li: dict | None) -> str | None:
    if not li:
        return None
    lines: list[str] = []
    if (li.get("blockers") or "").strip():
        lines += ["BLOCKERS / ISSUES", *[f"  {x}" for x in li["blockers"].strip().splitlines()]]
    if (li.get("tomorrow_plan") or "").strip():
        lines += (["", ] if lines else []) + ["PLAN FOR TOMORROW", *[f"  {x}" for x in li["tomorrow_plan"].strip().splitlines()]]
    remarks = {k: v.strip() for k, v in (li.get("artist_remarks") or {}).items() if (v or "").strip()}
    if remarks:
        lines += (["", ] if lines else []) + ["REMARKS PER ARTIST", *[f"  • {k}: {v}" for k, v in sorted(remarks.items())]]
    links = li.get("links") or []
    if links:
        lines += (["", ] if lines else []) + ["FILES & LINKS",
                                             *[f"  • {(x.get('label') or 'Link').strip()}: {x['url']}" for x in links]]
    if not lines:
        return None
    return "\n".join([LEAD_START, *lines, LEAD_END])


def apply_lead_block(body: str, li: dict | None) -> str:
    """Replace (or insert) the lead-notes block; the rest of the body keeps the lead's own edits."""
    start, end = body.find(LEAD_START), body.find(LEAD_END)
    if start != -1 and end != -1 and end > start:
        body = (body[:start].rstrip("\n") + "\n" + body[end + len(LEAD_END):].lstrip("\n")).strip("\n")
    block = render_lead_block(li)
    if not block:
        return body
    footer = body.rfind("\n\n—\n")
    if footer != -1:
        return body[:footer] + "\n\n" + block + body[footer:]
    return body.rstrip("\n") + "\n\n" + block


def _subject(m: dict) -> str:
    scope_label = ", ".join(m["scope"]["teams"]) or "Studio"
    return f"Daily production report — {_fmt_date(m['report_date'])} · {scope_label}"


def render_doc(m: dict, doc: dict, ai_status: str) -> str:
    """Body of a sectioned report, with the same heading and closing line as the classic one."""
    header = [f"{get_settings().app_name} — Daily Production Report",
              f"Date: {_fmt_date(m['report_date'])} ({m['as_of']})"]
    if m["scope"]["teams"]:
        header.append("Team: " + ", ".join(m["scope"]["teams"]))
    if m["scope"]["filters"]:
        header.append("Filters: " + ", ".join(f"{k}: {v}" for k, v in m["scope"]["filters"].items()
                                              if doc["template"] != "client" or k != "artist"))
    source = (f"Narrative drafted by {doc.get('source') or 'AI'} from the figures above" if ai_status == "generated"
              else "Narrative generated from a template")
    footer = (f"All figures are computed from {get_settings().app_name} records. {source}; reviewed and approved "
              "by the team lead before sending.")
    return report_doc.render(doc, m, header, footer, render_attendance)


def _lead_input_for(r: DailyReport) -> dict | None:
    """What of the lead's notes goes into the body: a client never gets blockers or remarks on artists."""
    n = r.narrative or {}
    if r.lead_input and (n.get("client") or (n.get("doc") or {}).get("template") == "client"):
        return {**r.lead_input, "blockers": None, "artist_remarks": {}}
    return r.lead_input


# ---------------- access ----------------

def _query(db: Session, user: User):
    q = select(DailyReport)
    if scope.is_admin(user):
        return q
    if scope.is_lead(user):
        teams = scope.lead_team_ids(db, user)
        return q.where((DailyReport.created_by_id == user.id) | DailyReport.team_id.in_(teams or {-1}))
    return q.where(DailyReport.id == -1)


def get(db: Session, user: User, report_id: int, *, lock: bool = False) -> DailyReport:
    q = _query(db, user).where(DailyReport.id == report_id)
    if lock:  # so a save cannot slip in while the report is being sent (PostgreSQL; a no-op on SQLite)
        # populate_existing: a row this session already loaded must show what is in the database now
        q = q.with_for_update(of=DailyReport).execution_options(populate_existing=True)
    r = db.scalar(q)
    if not r:
        raise NotFound("Report not found")
    return r


def list_for(db: Session, user: User, status: ReportStatus | None = None, limit: int = 100,
             date_from: date | None = None, date_to: date | None = None) -> list[DailyReport]:
    q = _query(db, user)
    if date_from:
        q = q.where(DailyReport.report_date >= date_from)
    if date_to:
        q = q.where(DailyReport.report_date <= date_to)
    if status:
        q = q.where(DailyReport.status == status)
    return list(db.scalars(q.order_by(DailyReport.report_date.desc(), DailyReport.id.desc()).limit(limit)))


def _names(db: Session, ids: set[int | None]) -> dict[int, str]:
    ids = {i for i in ids if i}
    return dict(db.execute(select(User.id, User.full_name).where(User.id.in_(ids or {-1}))).all())


def to_list_item(db: Session, r: DailyReport) -> ReportListItem:
    n = _names(db, {r.created_by_id, r.sent_by_id, r.submitted_by_id, r.admin_commented_by_id})
    team = db.get(Team, r.team_id) if r.team_id else None
    return ReportListItem(id=r.id, report_date=r.report_date, status=r.status, subject=r.subject, recipients=r.recipients,
                          team_id=r.team_id, team_name=team.name if team else None,
                          project_label=(((r.metrics or {}).get("scope") or {}).get("filters") or {}).get("project"),
                          template=((r.narrative or {}).get("doc") or {}).get("template"),
                          ai_status=r.ai_status, created_by_name=n.get(r.created_by_id, "—"), created_at=r.created_at,
                          approved_at=r.approved_at, sent_at=r.sent_at, sent_by_name=n.get(r.sent_by_id),
                          delivery_status=r.delivery_status, filters=r.filters, auto_generated=r.auto_generated,
                          issues=r.issues, submitted_at=r.submitted_at, submitted_by_name=n.get(r.submitted_by_id),
                          admin_comment=r.admin_comment, admin_commented_at=r.admin_commented_at,
                          admin_commented_by_name=n.get(r.admin_commented_by_id))


def to_out(db: Session, r: DailyReport) -> ReportOut:
    n = _names(db, {r.created_by_id, r.sent_by_id, r.approved_by_id})
    err = db.scalar(select(EmailLog.error).where(EmailLog.entity_type == "daily_report", EmailLog.entity_id == r.id)
                    .order_by(EmailLog.id.desc()).limit(1)) if r.status == ReportStatus.FAILED else None
    base = to_list_item(db, r).model_dump()
    doc = (r.narrative or {}).get("doc")
    return ReportOut(**base, sections=report_doc.view(doc, r.metrics, render_attendance) if doc else None, metrics=r.metrics, lead_input=r.lead_input, narrative=r.narrative, ai_note=r.ai_note, body=r.body,
                     approved_by_name=n.get(r.approved_by_id), gmail_message_id=r.gmail_message_id,
                     gmail_draft_id=r.gmail_draft_id, email_error=err)


# ---------------- one report per team, per day ----------------

def report_teams(db: Session, lead: User) -> list[int]:
    """The lead's teams that have artists. With more than one, each team gets its own report."""
    ids = scope.lead_team_ids(db, lead)
    return sorted(db.scalars(select(User.team_id).join(Role).where(
        Role.name == RoleName.ARTIST, User.is_active.is_(True), User.deleted_at.is_(None),
        User.team_id.in_(ids or {-1})).distinct()))


def report_scopes(db: Session, lead: User) -> list[int | None]:
    """One entry per report this lead owes: a team id when they lead several teams, else [None]. A team with
    no artists owes nothing, so it can never stand in for one that has."""
    staffed = report_teams(db, lead)
    if len(staffed) > 1 or (staffed and len(scope.lead_team_ids(db, lead)) > 1):
        return staffed
    return [None]


def _is_partial(r: DailyReport) -> bool:
    return any(k in (r.filters or {}) for k in ("project_id", "episode_id", "artist_id"))


def lead_day_report(db: Session, lead: User, d: date, team_id: int | None = None) -> DailyReport | None:
    """The report that stands for this lead's day (and team): one already sent, else the one the lead saved
    last, else one they generated, else the automatic draft. Untouched project/artist extracts don't count."""
    q = _query(db, lead).where(DailyReport.report_date == d)
    if team_id:
        q = q.where(DailyReport.team_id == team_id)
    rows = list(db.scalars(q.order_by(DailyReport.id)))
    sent = [r for r in rows if r.submitted_at and lead.id in (r.created_by_id, r.submitted_by_id)]
    if sent:
        return sent[-1]
    # When the lead last changed the content. Choosing email recipients is not writing the report.
    saved_at = {e.entity_id: e.created_at for e in db.scalars(select(AuditLog).where(
        AuditLog.actor_id == lead.id, AuditLog.action == "report.edit", AuditLog.entity_type == "daily_report",
        AuditLog.entity_id.in_([r.id for r in rows] or [-1])).order_by(AuditLog.id))
        if (e.after or {}).get("content")}
    candidates = [r for r in rows if not r.submitted_at
                  and (r.id in saved_at or (r.created_by_id == lead.id and not _is_partial(r)))]

    def rank(r: DailyReport):  # saved team report > saved extract > lead's own draft > automatic draft
        if r.id in saved_at:
            return 2, not _is_partial(r), saved_at[r.id], r.id
        return 1, not r.auto_generated, r.id

    return max(candidates, default=None, key=rank)


# ---------------- generate ----------------

def default_recipients(db: Session) -> list[str]:
    return list(db.scalars(select(AuthorizedRecipient.email).where(AuthorizedRecipient.is_active.is_(True))
                           .order_by(AuthorizedRecipient.email)))


def generate(db: Session, actor: User, data: ReportGenerate, ip: str | None, *, auto: bool = False) -> DailyReport:
    d = data.report_date or studio_today()
    if d > studio_today():
        raise ValidationFailed("Reports cannot be generated for future dates")
    team_id = data.team_id
    own_team_id = team_id  # the team the report is filed under
    if not scope.is_admin(actor):
        led = scope.lead_team_ids(db, actor)
        staffed = report_teams(db, actor)
        if team_id and team_id not in led:
            raise Forbidden("That is not your team")
        if not team_id:
            if len(staffed) > 1:
                raise ValidationFailed("You lead more than one team. Choose which team this report is for.")
            if len(led) > 1 and staffed:
                team_id = staffed[0]
        own_team_id = team_id or (next(iter(led)) if len(led) == 1 else None)
    if data.template:
        report_doc.template(data.template)  # refuse an unknown one before doing any work
    use_ai = data.use_ai and data.template != "client"  # client wording is fixed, so nothing internal can slip in
    metrics = report_metrics.compute(db, actor, d, project_id=data.project_id, episode_id=data.episode_id,
                                     artist_id=data.artist_id, team_id=team_id)
    result = report_ai.generate(metrics, use_ai=use_ai, cfg=ai_provider.active_config(db) if use_ai else None)
    narrative = result.narrative.model_dump()
    source = f"{result.provider} ({result.model})" if result.provider else None
    if data.template:
        narrative["doc"] = {**report_doc.build(data.template, metrics, narrative), "source": source}
        body = render_doc(metrics, narrative["doc"], result.status)
    else:
        body = render_body(metrics, narrative, result.status, source)
    r = DailyReport(
        report_date=d, team_id=own_team_id,
        filters={k: v for k, v in data.model_dump(exclude={"use_ai", "report_date", "template"}).items() if v},
        metrics=metrics, narrative=narrative, ai_summary=narrative["summary"],
        ai_generated=result.status == "generated", ai_status=result.status, ai_note=result.note,
        subject=_subject(metrics), body=body,
        status=ReportStatus.DRAFT, recipients=default_recipients(db), created_by_id=actor.id, auto_generated=auto,
    )
    db.add(r)
    db.flush()
    audit.record(db, actor_id=actor.id, action="report.generate", entity_type="daily_report", entity_id=r.id,
                 after={"report_date": d, "filters": r.filters, "ai_status": result.status}, ip=ip)
    if not auto:  # the 7 PM job sends its own "ready to send" notification
        notification_service.daily_report_generated(db, r.id, actor.id, d.isoformat())
    db.commit()
    db.refresh(r)
    return r


# ---------------- in-app: lead -> admin ----------------

def submit_to_admin(db: Session, actor: User, report_id: int, issues: str | None, ip: str | None) -> DailyReport:
    """The lead adds issues/remarks and sends the report to the admins (in the app; no email needed)."""
    r = get(db, actor, report_id, lock=True)
    if r.submitted_at is not None:
        raise Conflict("This report was already sent to the admin")
    r.issues = (issues or "").strip() or None
    r.submitted_at, r.submitted_by_id = utcnow(), actor.id
    audit.record(db, actor_id=actor.id, action="report.submit", entity_type="daily_report", entity_id=r.id,
                 after={"issues": r.issues}, ip=ip)
    admins = db.scalars(select(User.id).join(Role).where(
        Role.name == RoleName.ADMIN, User.is_active.is_(True), User.deleted_at.is_(None), User.id != actor.id))
    for admin_id in admins:
        notification_service.notify(
            db, user_id=admin_id, event_type="report_submitted",
            title=f"Day report from {actor.full_name}: {r.report_date:%d %b}",
            message=(r.issues[:200] if r.issues else "No issues reported."), link=f"/admin/reports/{r.id}",
            entity_type="daily_report", entity_id=r.id, dedupe_key=f"report:{r.id}:submitted:{admin_id}")
    db.commit()
    db.refresh(r)
    return r


def comment(db: Session, actor: User, report_id: int, text: str, ip: str | None) -> DailyReport:
    """An admin replies on a lead's report; the lead is notified."""
    r = get(db, actor, report_id)
    r.admin_comment = text.strip()
    r.admin_commented_at, r.admin_commented_by_id = utcnow(), actor.id
    audit.record(db, actor_id=actor.id, action="report.comment", entity_type="daily_report", entity_id=r.id,
                 after={"comment": r.admin_comment}, ip=ip)
    # Tell whoever made the report and the lead of its team: an admin may have made it themselves.
    told = {r.created_by_id}
    if r.team_id:
        told.add(db.scalar(select(Team.lead_id).where(Team.id == r.team_id)))
    for user_id in told - {None, actor.id}:
        notification_service.notify(
            db, user_id=user_id, event_type="report_comment", title=f"Admin replied on {r.report_date:%d %b}",
            message=r.admin_comment[:200], link=f"/lead/reports/{r.id}", entity_type="daily_report", entity_id=r.id,
            dedupe_key=f"report:{r.id}:comment:{int(r.admin_commented_at.timestamp())}:{user_id}")
    db.commit()
    db.refresh(r)
    return r


def team_status(db: Session, report_date: date) -> list[dict]:
    """Admin view: for each active team lead, today's report and whether it was sent."""
    leads = db.scalars(select(User).join(Role).where(
        Role.name == RoleName.TEAM_LEAD, User.is_active.is_(True), User.deleted_at.is_(None)).order_by(User.full_name))
    out = []
    for lead in leads:
        led = list(db.scalars(select(Team).where(Team.lead_id == lead.id, Team.deleted_at.is_(None))))
        for team_id in report_scopes(db, lead):  # a lead with several teams: one row per team
            q = select(DailyReport).where(
                DailyReport.report_date == report_date,
                (DailyReport.created_by_id == lead.id) | (DailyReport.submitted_by_id == lead.id))
            if team_id:
                q = q.where(DailyReport.team_id == team_id)
            r = db.scalar(q.order_by(DailyReport.submitted_at.is_(None), DailyReport.id.desc()).limit(1))
            teams = [db.get(Team, team_id).name] if team_id else sorted(t.name for t in led)
            out.append({"lead_id": lead.id, "lead": lead.full_name, "team_id": team_id, "teams": teams,
                        "report_id": r.id if r else None, "submitted_at": r.submitted_at if r else None,
                        "issues": r.issues if r else None})
    return out


# ---------------- edit / approve / revoke ----------------

def _authorized(db: Session, emails: list[str]) -> list[str]:
    cleaned = sorted({e.strip().lower() for e in emails})
    allowed = set(default_recipients(db))
    bad = [e for e in cleaned if e not in allowed]
    if bad:
        raise ValidationFailed("Not an authorized report recipient: " + ", ".join(bad))
    if not cleaned:
        raise ValidationFailed("Select at least one recipient")
    return cleaned


def update(db: Session, actor: User, report_id: int, data: ReportUpdate, ip: str | None) -> DailyReport:
    r = get(db, actor, report_id, lock=True)
    if r.status != ReportStatus.DRAFT:
        raise Conflict("Only draft reports can be edited. Revoke the approval first.")
    doc = (r.narrative or {}).get("doc")
    sectioned = data.sections is not None or data.template is not None
    if sectioned and not doc:
        raise Conflict("This report has no sections. Edit its text instead.")
    edited = report_doc.edit(doc, None if data.sections is None else [s.model_dump() for s in data.sections],
                             data.template) if sectioned else None
    sectioned = sectioned and edited != doc
    content = ((data.subject is not None and data.subject.strip() != r.subject)
               or (data.body is not None and data.body != r.body) or data.lead_input is not None or sectioned)
    # What the admin was sent stays as it was. Email recipients may still be chosen.
    if r.submitted_at and content:
        raise Conflict("This report was already sent to the admin and cannot be changed. "
                       "To correct it, generate a new report and send that.")
    before = {"subject": r.subject, "body_len": len(r.body), "recipients": r.recipients}
    if data.subject is not None:
        r.subject = data.subject.strip()
    if data.body is not None:
        if doc and not sectioned and data.body != r.body:
            # Text rewritten by hand: drop the sections, so a later section save cannot overwrite it.
            client = {"client": True} if doc["template"] == "client" else {}
            r.narrative = {**{k: v for k, v in r.narrative.items() if k != "doc"}, **client}
        r.body = data.body
    if data.recipients is not None:
        r.recipients = _authorized(db, [str(e) for e in data.recipients])
    if data.lead_input is not None:
        li = data.lead_input.model_dump(mode="json")
        known = {a["name"] for a in r.metrics.get("artists", [])}
        li["artist_remarks"] = {k: v.strip()[:500] for k, v in li["artist_remarks"].items() if k in known and v.strip()}
        r.lead_input = li
        r.body = apply_lead_block(r.body, _lead_input_for(r))
    if sectioned:
        r.narrative = {**r.narrative, "doc": edited}
        r.body = apply_lead_block(render_doc(r.metrics, edited, r.ai_status), _lead_input_for(r))
    audit.record(db, actor_id=actor.id, action="report.edit", entity_type="daily_report", entity_id=r.id,
                 before=before, after={"subject": r.subject, "body_len": len(r.body), "recipients": r.recipients,
                                       "lead_notes": data.lead_input is not None, "content": content}, ip=ip)
    db.commit()
    return r


def approve(db: Session, actor: User, report_id: int, recipients: list[str], ip: str | None) -> DailyReport:
    r = get(db, actor, report_id)
    if r.status != ReportStatus.DRAFT:
        raise Conflict(f"Report is already {r.status.value}")
    r.recipients = _authorized(db, recipients)
    r.status = ReportStatus.APPROVED
    r.approved_by_id = actor.id
    r.approved_at = utcnow().replace(microsecond=0)
    # Bind the approval to exactly these recipients now; any later change invalidates it at the MCP server.
    r.approval_token = approval.sign(get_settings().email_approval_secret, r.id, actor.id, r.approved_at, r.recipients)
    audit.record(db, actor_id=actor.id, action="report.approve", entity_type="daily_report", entity_id=r.id,
                 after={"recipients": r.recipients, "subject": r.subject}, ip=ip)
    db.commit()
    return r


def revoke(db: Session, actor: User, report_id: int, ip: str | None) -> DailyReport:
    r = get(db, actor, report_id)
    if r.status not in (ReportStatus.APPROVED, ReportStatus.FAILED):
        raise Conflict("Only approved (unsent) reports can be returned to draft")
    r.status = ReportStatus.DRAFT
    r.approved_by_id = r.approved_at = r.approval_token = None
    audit.record(db, actor_id=actor.id, action="report.revoke", entity_type="daily_report", entity_id=r.id, ip=ip)
    db.commit()
    return r


# ---------------- copy / new wording ----------------

def duplicate(db: Session, actor: User, report_id: int, ip: str | None) -> DailyReport:
    """A new draft with the same figures and text. The original is not touched."""
    src = get(db, actor, report_id)
    r = DailyReport(
        report_date=src.report_date, team_id=src.team_id, filters=dict(src.filters), metrics=dict(src.metrics),
        narrative=dict(src.narrative), ai_summary=src.ai_summary, ai_generated=src.ai_generated,
        ai_status=src.ai_status, ai_note=src.ai_note, subject=src.subject, body=src.body,
        lead_input=dict(src.lead_input) if src.lead_input else None, status=ReportStatus.DRAFT,
        recipients=default_recipients(db), created_by_id=actor.id,
    )
    db.add(r)
    db.flush()
    audit.record(db, actor_id=actor.id, action="report.duplicate", entity_type="daily_report", entity_id=r.id,
                 after={"from": src.id}, ip=ip)
    db.commit()
    db.refresh(r)
    return r


def regenerate(db: Session, actor: User, report_id: int, use_ai: bool, ip: str | None) -> DailyReport:
    """Write the wording again from the report's stored figures, which stay exactly as they are."""
    r = get(db, actor, report_id, lock=True)
    doc = (r.narrative or {}).get("doc")
    if not doc:
        raise Conflict("This report has no sections, so its wording cannot be regenerated. Generate a new report.")
    if r.status != ReportStatus.DRAFT or r.submitted_at:
        raise Conflict("Only unsent draft reports can be changed")
    use_ai = use_ai and doc["template"] != "client"
    result = report_ai.generate(r.metrics, use_ai=use_ai, cfg=ai_provider.active_config(db) if use_ai else None)
    narrative = result.narrative.model_dump()
    source = f"{result.provider} ({result.model})" if result.provider else None
    doc = {**report_doc.rewrite(doc, r.metrics, narrative), "source": source}
    r.narrative = {**narrative, "doc": doc}
    r.ai_summary, r.ai_generated = narrative["summary"], result.status == "generated"
    r.ai_status, r.ai_note = result.status, result.note
    r.body = apply_lead_block(render_doc(r.metrics, doc, r.ai_status), _lead_input_for(r))
    audit.record(db, actor_id=actor.id, action="report.edit", entity_type="daily_report", entity_id=r.id,
                 after={"regenerated": result.status, "content": True}, ip=ip)
    db.commit()
    return r


# ---------------- send ----------------

def _require_email() -> None:
    if not get_settings().email_enabled:
        raise Conflict("Email is turned off (EMAIL_ENABLED=false). The report is saved and can be copied.")


async def send(db: Session, actor: User, report_id: int, ip: str | None) -> DailyReport:
    """Explicit, authorized send of an approved report through the Gmail MCP server."""
    _require_email()
    r = get(db, actor, report_id)
    if r.status == ReportStatus.SENT:
        raise Conflict("This report has already been sent")
    if r.status not in (ReportStatus.APPROVED, ReportStatus.FAILED) or not r.approved_at or not r.approval_token:
        raise Conflict("Approve the report before sending it")
    token = r.approval_token  # issued at approval time — never re-signed at send time
    key = f"report:{r.id}:send:{token[:24]}"  # exactly one delivery per distinct approval
    log = db.scalar(select(EmailLog).where(EmailLog.idempotency_key == key))
    if log is None:
        log = email_service.enqueue(
            db, tool="send_daily_report", idempotency_key=key,
            args={"report_id": r.id, "authorized_recipients": r.recipients, "approval_reference": token},
            recipients=r.recipients, subject=r.subject, preview=r.body, entity_type="daily_report", entity_id=r.id,
            triggered_by_id=actor.id,
        )
    elif log.status == EmailStatus.FAILED:
        log.attempts, log.next_attempt_at = 0, utcnow()
    audit.record(db, actor_id=actor.id, action="report.send", entity_type="daily_report", entity_id=r.id,
                 after={"recipients": r.recipients}, ip=ip)
    db.commit()

    delivered = await email_service.deliver_now(log.id)
    db.refresh(r)
    r.sent_by_id = actor.id
    r.delivery_status = delivered.status.value
    if delivered.status == EmailStatus.SENT:
        r.status = ReportStatus.SENT
        r.sent_at = delivered.sent_at
        r.gmail_message_id = delivered.provider_message_id
    elif delivered.status in (EmailStatus.FAILED, EmailStatus.BLOCKED):
        r.status = ReportStatus.FAILED
    db.commit()
    db.refresh(r)
    return r


async def create_gmail_draft(db: Session, actor: User, report_id: int, ip: str | None) -> DailyReport:
    """Optional: put the current text in the sender's Gmail drafts for a final look. Never sends."""
    _require_email()
    r = get(db, actor, report_id)
    if r.status == ReportStatus.SENT:
        raise Conflict("This report has already been sent")
    n = db.scalar(select(func.count(EmailLog.id)).where(EmailLog.entity_type == "daily_report_draft",
                                                        EmailLog.entity_id == r.id)) or 0
    log = email_service.enqueue(
        db, tool="create_daily_report_draft", idempotency_key=f"report:{r.id}:draft:{n + 1}",
        args={"report_date": r.report_date.isoformat(), "report_content": r.body, "subject": r.subject,
              "authorized_recipients": r.recipients},
        recipients=r.recipients, subject=r.subject, preview=r.body, entity_type="daily_report_draft", entity_id=r.id,
        triggered_by_id=actor.id,
    )
    db.commit()
    res = await email_service.deliver_now(log.id)
    if res.status != EmailStatus.DRAFTED:
        raise Conflict(f"Could not create the Gmail draft: {res.error or res.status.value}")
    r.gmail_draft_id = res.provider_message_id
    audit.record(db, actor_id=actor.id, action="report.gmail_draft", entity_type="daily_report", entity_id=r.id, ip=ip)
    db.commit()
    return r

