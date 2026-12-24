"""Sectioned reports: templates, section editing, regeneration, copies, analytics."""
from datetime import timedelta

from app.core.timeutils import studio_today
from app.models import DailyReport
from app.services import report_ai
from tests.conftest import ARTIST, login

API = "/api/v1"


def make(client, who, **kw):
    r = client.post(f"{API}/reports", headers=who, json={"use_ai": False, **kw})
    assert r.status_code == 201, r.text
    return r.json()


def test_without_a_template_the_classic_report_is_unchanged(client, as_lead):
    r = make(client, as_lead)
    assert r["sections"] is None and r["template"] is None and "ARTIST PERFORMANCE" in r["body"]


def test_each_template_builds_its_sections_and_keeps_the_figures(client, as_lead):
    catalogue = client.get(f"{API}/reports/templates", headers=as_lead).json()
    assert len(catalogue["templates"]) == 7
    for t in catalogue["templates"]:
        r = make(client, as_lead, template=t["id"])
        assert r["template"] == t["id"]
        assert [s["id"] for s in r["sections"] if s["enabled"]] == t["sections"]
    assert client.post(f"{API}/reports", headers=as_lead, json={"template": "nope"}).status_code == 422


def test_client_update_leaves_out_names_attendance_and_internal_risks(client, as_lead):
    r = make(client, as_lead, template="client")
    for word in ("Arjun", "ATTENDANCE", "absent", "delayed", "ARTIST"):
        assert word not in r["body"]
    bad = [{"id": "artists", "enabled": True}]
    assert client.patch(f"{API}/reports/{r['id']}", headers=as_lead, json={"sections": bad}).status_code == 422
    assert client.patch(f"{API}/reports/{r['id']}", headers=as_lead, json={"template": "standard"}).status_code == 422
    notes = {"lead_input": {"blockers": "Secret farm problem", "artist_remarks": {"Arjun Mehta (Demo Artist)": "Slow"},
                            "tomorrow_plan": "Start lighting"}}
    body = client.patch(f"{API}/reports/{r['id']}", headers=as_lead, json=notes).json()["body"]
    assert "Start lighting" in body and "Secret" not in body and "Arjun" not in body


def test_editing_sections_keeps_hidden_text_and_never_changes_figures(client, as_lead):
    r = make(client, as_lead, template="standard")
    sections = [{k: s[k] for k in ("id", "enabled", "text", "note")} for s in r["sections"]]
    sections[0]["text"] = "My own summary."
    next(s for s in sections if s["id"] == "remarks")["note"] = "Good day."
    saved = client.patch(f"{API}/reports/{r['id']}", headers=as_lead, json={"sections": sections}).json()
    assert "My own summary." in saved["body"] and "Good day." in saved["body"] and saved["metrics"] == r["metrics"]
    switched = client.patch(f"{API}/reports/{r['id']}", headers=as_lead,
                            json={"template": "risk", "sections": [{**sections[0], "enabled": False}]}).json()
    assert "My own summary." not in switched["body"]
    assert next(s for s in switched["sections"] if s["id"] == "summary")["text"] == "My own summary."
    again = client.post(f"{API}/reports/{r['id']}/regenerate", headers=as_lead, json={"use_ai": False}).json()
    assert again["metrics"] == r["metrics"]
    summary = next(s for s in again["sections"] if s["id"] == "summary")
    assert summary["text"] == summary["original"] != "My own summary."
    assert next(s for s in again["sections"] if s["id"] == "remarks")["note"] == "Good day."


def test_hand_edited_text_is_not_overwritten_by_sections(client, as_lead):
    r = make(client, as_lead, template="standard")
    saved = client.patch(f"{API}/reports/{r['id']}", headers=as_lead, json={"body": "Written entirely by hand."}).json()
    assert saved["sections"] is None
    assert client.patch(f"{API}/reports/{r['id']}", headers=as_lead, json={"sections": []}).status_code == 409


def test_duplicate_leaves_a_sent_report_alone(client, as_lead, db):
    r = make(client, as_lead, template="standard")
    client.post(f"{API}/reports/{r['id']}/submit", headers=as_lead, json={"issues": "x"})
    for path, body in (("regenerate", {"use_ai": False}),):
        assert client.post(f"{API}/reports/{r['id']}/{path}", headers=as_lead, json=body).status_code == 409
    copy = client.post(f"{API}/reports/{r['id']}/duplicate", headers=as_lead)
    assert copy.status_code == 201
    assert copy.json()["id"] != r["id"] and copy.json()["status"] == "draft" and copy.json()["submitted_at"] is None
    assert db.get(DailyReport, r["id"]).submitted_at is not None


def test_new_routes_respect_roles_and_scope(client, as_lead, as_other_lead=None):
    r = make(client, as_lead, template="standard")
    artist = login(client, ARTIST)
    day = str(studio_today())
    other = login(client, "lead.comp@studiotrack.demo")
    for who, expected in ((artist, 403), ({}, 401)):
        assert client.get(f"{API}/reports/templates", headers=who).status_code == expected
        assert client.get(f"{API}/reports/analytics?date_from={day}&date_to={day}", headers=who).status_code == expected
        assert client.post(f"{API}/reports/{r['id']}/duplicate", headers=who).status_code == expected
    assert client.post(f"{API}/reports/{r['id']}/duplicate", headers=other).status_code == 404
    assert client.post(f"{API}/reports/{r['id']}/regenerate", headers=other, json={}).status_code == 404


def test_analytics_matches_report_figures_and_limits_range(client, as_lead):
    today = studio_today()
    q = f"date_from={today - timedelta(days=2)}&date_to={today}"
    a = client.get(f"{API}/reports/analytics?{q}", headers=as_lead).json()
    live = client.get(f"{API}/reports/metrics?report_date={today}", headers=as_lead).json()["totals"]
    assert len(a["days"]) == 3 and a["days"][-1]["partial"]
    assert a["days"][-1]["scenes_submitted"] == live["scenes_submitted"]
    assert {x["name"] for x in a["artists"]} and all(x["user_id"] for x in a["artists"])
    bad = f"date_from={today - timedelta(days=60)}&date_to={today}"
    assert client.get(f"{API}/reports/analytics?{bad}", headers=as_lead).status_code == 422


def test_record_ids_are_neither_sent_to_the_ai_nor_allowed_in_its_text():
    metrics = {"report_date": "2026-01-05", "artists": [{"user_id": 4711, "name": "A"}]}
    assert report_ai.unverified_figures("Artist 4711 did well.", metrics) == ["4711"]
    assert "4711" not in str(report_ai._without_ids(metrics))


def test_hand_editing_a_client_report_never_lets_internal_notes_in(client, as_lead):
    r = make(client, as_lead, template="client")
    notes = {"lead_input": {"blockers": "Secret farm problem", "artist_remarks": {"Arjun Mehta (Demo Artist)": "Slow"}}}
    client.patch(f"{API}/reports/{r['id']}", headers=as_lead, json=notes)
    client.patch(f"{API}/reports/{r['id']}", headers=as_lead, json={"body": "Rewritten by hand."})
    body = client.patch(f"{API}/reports/{r['id']}", headers=as_lead, json=notes).json()["body"]
    assert "Secret" not in body and "Arjun" not in body


def test_saving_unchanged_sections_is_not_a_content_edit(client, as_lead, db):
    from app.models import AuditLog
    r = make(client, as_lead, template="standard")
    same = [{k: s[k] for k in ("id", "enabled", "text", "note")} for s in r["sections"]]
    saved = client.patch(f"{API}/reports/{r['id']}", headers=as_lead, json={"sections": same, "template": "standard"}).json()
    assert saved["body"] == r["body"]
    assert db.query(AuditLog).filter_by(action="report.edit").one().after["content"] is False


def test_work_due_today_and_not_done_is_listed(client, as_lead):
    from app.services import report_doc
    row = {"project": "P", "title": "Shot 9", "artist": "A", "deadline": "d", "status": "assigned"}
    lines = report_doc.facts("in_progress", {"totals": {}, "artists": [], "incomplete_assignments": [row]}, None)
    assert lines[0] == "Due today, not done:" and "Shot 9" in lines[1]
