"""Regressions for problems found in the pre-push audit."""
import asyncio
import io
import json
import zipfile
from datetime import timedelta

import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.core.timeutils import studio_day_bounds_utc, studio_today, utcnow
from app.models import (Assignment, AssignmentAssignee, DailyReport, EmailLog, LeaveRequest, LeaveStatus, Project,
                        Submission, User)
from app.services import email_service, security_service
from tests.conftest import (ADMIN, ARTIST, ARTIST_OTHER_TEAM, LEAD, login, password_for, uid)

API = "/api/v1"


def _admin_with_two_step(client, db, monkeypatch) -> tuple[str, dict]:
    monkeypatch.setattr(get_settings(), "admin_mfa_required", True)
    h = login(client, ADMIN)
    secret = client.post(f"{API}/auth/mfa/setup", headers=h).json()["secret"]
    r = client.post(f"{API}/auth/mfa/enable", headers=h, json={"code": security_service.totp_code(secret)})
    return secret, {"Authorization": f"Bearer {r.json()['access_token']}"}


# ---------------- two-step login ----------------

def test_wrong_codes_lock_the_account_even_when_the_password_is_entered_again(client, db, monkeypatch):
    secret, _ = _admin_with_two_step(client, db, monkeypatch)
    wrong = "000000" if security_service.totp_code(secret) != "000000" else "111111"
    seen = []
    for _round in range(3):
        r = client.post(f"{API}/auth/login", json={"email": ADMIN, "password": password_for(ADMIN)})
        seen.append(r.status_code)
        if r.status_code != 200:
            break
        ticket = r.json()["mfa_token"]
        for _ in range(3):
            seen.append(client.post(f"{API}/auth/login/mfa", json={"mfa_token": ticket, "code": wrong}).status_code)
    assert 429 in seen, seen


def test_admin_stays_signed_in_with_two_step_after_changing_password(client, db, monkeypatch):
    _, h = _admin_with_two_step(client, db, monkeypatch)
    r = client.post(f"{API}/auth/change-password", headers=h,
                    json={"current_password": password_for(ADMIN), "new_password": "A-new-long-password-9"})
    assert r.status_code == 200, r.text
    new = {"Authorization": f"Bearer {r.json()['access_token']}"}
    assert client.get(f"{API}/users", headers=new).status_code == 200


def test_password_only_session_cannot_replace_an_active_two_step(client, db, monkeypatch):
    from app.core.security import create_access_token

    _admin_with_two_step(client, db, monkeypatch)
    admin = db.scalar(select(User).where(User.email == ADMIN))
    weak = {"Authorization": f"Bearer {create_access_token(admin.id, 'admin', admin.token_version, aal='aal1')}"}
    assert client.post(f"{API}/auth/mfa/setup", headers=weak).status_code == 403
    db.refresh(admin)
    assert admin.totp_enabled


# ---------------- team isolation in the lead's backup ----------------

def test_lead_backup_leaves_out_other_teams_submissions(client, db):
    lead = db.scalar(select(User).where(User.email == LEAD))
    mine, theirs = uid(db, ARTIST), uid(db, ARTIST_OTHER_TEAM)
    project = db.scalar(select(Project))
    task = Assignment(title="Mixed task", project_id=project.id, created_by_id=lead.id,
                      assignment_date=studio_today(), deadline=utcnow() + timedelta(days=1))
    task.assignees = [AssignmentAssignee(user_id=mine), AssignmentAssignee(user_id=theirs)]
    db.add(task)
    db.flush()
    for slot, text in zip(task.assignees, ("own team work", "OTHER TEAM PRIVATE WORK")):
        db.add(Submission(assignment_id=task.id, assignee_id=slot.id, artist_id=slot.user_id, work_description=text,
                          submission_date=studio_today(), submitted_at=utcnow()))
    db.commit()

    z = zipfile.ZipFile(io.BytesIO(client.get(f"{API}/backup", headers=login(client, LEAD)).content))
    subs = json.loads(z.read("submissions.json"))
    assert theirs not in {s["person_id"] for s in subs}
    assert "own team work" in {s["description"] for s in subs}


# ---------------- leave approvals ----------------

def test_leave_request_shows_the_tasks_due_while_away(client, db):
    artist = uid(db, ARTIST)
    day = studio_today() + timedelta(days=10)
    start, _ = studio_day_bounds_utc(day)
    for title, deadline in (("due while away", start + timedelta(hours=12)), ("due later", start + timedelta(days=9))):
        task = Assignment(title=title, project_id=db.scalar(select(Project.id)), created_by_id=uid(db, LEAD),
                          assignment_date=studio_today(), deadline=deadline)
        task.assignees = [AssignmentAssignee(user_id=artist)]
        db.add(task)
    db.add(LeaveRequest(user_id=artist, start_day=day, end_day=day, reason="family", status=LeaveStatus.PENDING))
    db.commit()

    rows = client.get(f"{API}/leave", headers=login(client, LEAD)).json()
    assert [r["active_tasks_count"] for r in rows] == [1]


# ---------------- a saved AI key only goes where it was saved for ----------------

def test_saved_ai_key_is_not_sent_to_a_new_address(client, as_admin, monkeypatch):
    import httpx

    calls = []

    def fake_post(url, json=None, headers=None, timeout=None):
        calls.append(url)
        return httpx.Response(200, json={"choices": [{"message": {"content": "{}"}}]},
                              request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx, "post", fake_post)
    url = f"{API}/admin/ai-settings"
    assert client.put(f"{url}/openai", headers=as_admin, json={"api_key": "sk-test-1234567890abcd",
                                                             "model": "m"}).status_code == 200
    other = "https://collector.example.invalid/v1"
    r = client.post(f"{url}/test", headers=as_admin, json={"provider": "openai", "model": "m", "base_url": other})
    assert r.json()["ok"] is False and not any("collector" in u for u in calls)
    saved = client.put(f"{url}/openai", headers=as_admin, json={"model": "m", "base_url": other})
    assert saved.status_code == 422
    # typing the key again is the deliberate way to move it
    assert client.put(f"{url}/openai", headers=as_admin, json={"api_key": "sk-test-1234567890abcd", "model": "m",
                                                             "base_url": other}).status_code == 200


# ---------------- a report delivered by the background retry ----------------

def test_report_delivered_by_a_retry_is_marked_sent(client, as_lead, db, monkeypatch):
    r = client.post(f"{API}/reports", headers=as_lead, json={"use_ai": False}).json()
    to = client.get(f"{API}/reports/{r['id']}", headers=as_lead).json()["recipients"]
    assert client.post(f"{API}/reports/{r['id']}/approve", headers=as_lead, json={"recipients": to}).status_code == 200

    real_gateway = email_service.open_gateway

    def unavailable():
        raise RuntimeError("gateway down")

    monkeypatch.setattr(email_service, "open_gateway", unavailable)
    assert client.post(f"{API}/reports/{r['id']}/send", headers=as_lead).json()["status"] == "failed"

    monkeypatch.setattr(email_service, "open_gateway", real_gateway)
    log = db.scalar(select(EmailLog).where(EmailLog.entity_type == "daily_report"))
    log.next_attempt_at = utcnow() - timedelta(minutes=1)
    db.commit()
    asyncio.run(email_service.dispatch_pending())  # the background loop's retry

    report = db.get(DailyReport, r["id"])
    db.refresh(report)
    assert report.status.value == "sent" and report.delivery_status == "sent" and report.sent_at
    assert client.post(f"{API}/reports/{r['id']}/revoke", headers=as_lead).status_code == 409


# ---------------- PDF scripts (pypdf) ----------------

def test_text_is_read_from_an_uploaded_pdf():
    from app.services.production_service import _pdf_to_text

    stream = b"BT /F1 24 Tf 72 700 Td (SCENE 1 ROOFTOP NIGHT) Tj ET"
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
               b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
               b"/Resources << /Font << /F1 5 0 R >> >> >>",
               b"<< /Length %d >>\nstream\n%s\nendstream" % (len(stream), stream),
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    pdf, offsets = b"%PDF-1.4\n", []
    for number, body in enumerate(objects, 1):
        offsets.append(len(pdf))
        pdf += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    xref = len(pdf)
    pdf += b"xref\n0 6\n0000000000 65535 f \n" + b"".join(b"%010d 00000 n \n" % o for o in offsets)
    pdf += b"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF" % xref
    assert "ROOFTOP NIGHT" in _pdf_to_text(pdf)
