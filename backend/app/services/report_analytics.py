"""Trends over a date range, made only of the same daily figures the reports use."""
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import Forbidden, ValidationFailed
from app.core.timeutils import studio_today
from app.models import Attendance, User
from app.services import report_metrics, scope

MAX_DAYS = 31
_DAY_KEYS = ("team_members", "present", "on_leave", "absent", "scenes_assigned", "scenes_submitted",
             "scenes_approved", "scenes_rejected", "pending_reviews", "delayed_assignments")


def compute(db: Session, actor: User, date_from: date, date_to: date, team_id: int | None = None) -> dict:
    today = studio_today()
    date_to = min(date_to, today)
    if date_from > date_to or (date_to - date_from).days >= MAX_DAYS:
        raise ValidationFailed(f"Choose a range of 1 to {MAX_DAYS} days, not in the future")
    if team_id and not scope.is_admin(actor) and team_id not in scope.lead_team_ids(db, actor):
        raise Forbidden("That is not your team")

    days, projects, artists = [], {}, {}
    for n in range((date_to - date_from).days + 1):
        d = date_from + timedelta(days=n)
        m = report_metrics.compute(db, actor, d, team_id=team_id)
        t = m["totals"]
        ids = [a["user_id"] for a in m["artists"]]
        attendance = bool(ids) and db.scalar(select(Attendance.id).where(
            Attendance.work_date == d, Attendance.user_id.in_(ids)).limit(1)) is not None
        activity = any(t[k] for k in ("scenes_assigned", "scenes_submitted", "scenes_approved", "scenes_rejected"))
        days.append({"date": d.isoformat(), "has_attendance": attendance,
                     "has_data": attendance or activity, "partial": d == today, **{k: t[k] for k in _DAY_KEYS}})
        for p in m["projects"]:
            row = projects.setdefault(p["project_id"], {"code": p["code"], "title": p["title"], "scenes_submitted": 0,
                                                        "scenes_approved": 0, "scenes_rejected": 0})
            for k in ("scenes_submitted", "scenes_approved", "scenes_rejected"):
                row[k] += p[k]
        for a in m["artists"]:
            row = artists.setdefault(a["user_id"], {"user_id": a["user_id"], "name": a["name"], "days_present": 0,
                                                    "scenes_submitted": 0, "scenes_approved": 0,
                                                    "scenes_rejected": 0})
            row["days_present"] += a["attendance"] in ("present", "half_day")
            for k in ("scenes_submitted", "scenes_approved", "scenes_rejected"):
                row[k] += a[k]
    return {"date_from": date_from.isoformat(), "date_to": date_to.isoformat(), "days": days,
            "projects": sorted(projects.values(), key=lambda p: p["code"]),
            "artists": sorted(artists.values(), key=lambda a: a["name"])}
