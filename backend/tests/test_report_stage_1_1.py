"""Stage 1.1: the 7 PM job uses the lead's saved report, sent reports are locked, and teams are never mixed."""
from datetime import timedelta

import pytest
from sqlalchemy import select

from app.core.timeutils import studio_eod, studio_today
from app.models import DailyReport, Team, User
from app.services import lead_service
from tests.conftest import ADMIN, ARTIST, ARTIST_OTHER_TEAM, LEAD, uid

NOTE = "Render farm down for two hours"


def notes(blockers=NOTE):
    return {"lead_input": {"blockers": blockers, "tomorrow_plan": "", "artist_remarks": {}, "links": []}}


def create(client, headers, **data):
    r = client.post("/api/v1/reports", headers=headers, json={"use_ai": False, **data})
    assert r.status_code == 201, r.text
    return r.json()


def save(client, headers, report_id, data):
    return client.patch(f"/api/v1/reports/{report_id}", headers=headers, json=data)


@pytest.fixture
def clock(db, monkeypatch):
    """Run the two evening jobs as if it were `minutes` away from the 7 PM deadline."""
    def run(minutes):
        monkeypatch.setattr(lead_service, "utcnow", lambda: studio_eod(studio_today()) + timedelta(minutes=minutes))
        lead_service.send_evening_summaries(db)
        lead_service.send_report_reminders(db)
    return run


def lead_reports(db):
    db.expire_all()
    q = select(DailyReport).where(DailyReport.created_by_id == uid(db, LEAD)).order_by(DailyReport.id)
    return list(db.scalars(q))


# ---------------- 1. the automatic send uses what the lead saved ----------------

def test_auto_send_uses_the_report_the_lead_saved_before_640(client, as_lead, db, clock):
    mine = create(client, as_lead)
    assert save(client, as_lead, mine["id"], notes()).status_code == 200

    clock(-15)
    clock(5)

    [only] = lead_reports(db)  # no second, automatic draft
    assert only.id == mine["id"] and only.submitted_at is not None
    assert NOTE in only.body and only.lead_input["blockers"] == NOTE


def test_auto_send_prefers_the_report_the_lead_edited_over_a_newer_untouched_one(client, as_lead, db, clock):
    edited = create(client, as_lead)
    assert save(client, as_lead, edited["id"], {"body": "My own words about today's work."}).status_code == 200
    create(client, as_lead)

    clock(5)

    assert [r.id for r in lead_reports(db) if r.submitted_at] == [edited["id"]]


def test_auto_send_uses_an_admin_made_report_that_the_lead_added_notes_to(client, as_admin, as_lead, db, clock):
    team_id = db.get(User, uid(db, LEAD)).team_id
    theirs = create(client, as_admin, team_id=team_id)
    assert save(client, as_lead, theirs["id"], notes()).status_code == 200

    clock(-15)
    clock(5)

    assert lead_reports(db) == []
    assert db.get(DailyReport, theirs["id"]).submitted_at is not None


def test_no_extra_draft_after_the_lead_already_sent(client, as_lead, db, clock):
    mine = create(client, as_lead)
    assert client.post(f"/api/v1/reports/{mine['id']}/submit", headers=as_lead, json={}).status_code == 200

    clock(-15)
    clock(5)

    assert [r.id for r in lead_reports(db)] == [mine["id"]]


# ---------------- 2. a sent report keeps its original content ----------------

@pytest.mark.parametrize("who", ["as_lead", "as_admin"])
@pytest.mark.parametrize("change", [{"body": "Rewritten after it was sent."}, {"subject": "A different subject"},
                                    notes("Added later")])
def test_sent_report_content_cannot_be_overwritten(client, request, as_lead, db, who, change):
    mine = create(client, as_lead)
    client.post(f"/api/v1/reports/{mine['id']}/submit", headers=as_lead, json={})
    before = db.get(DailyReport, mine["id"])
    original = (before.subject, before.body, before.lead_input)

    r = save(client, request.getfixturevalue(who), mine["id"], change)

    assert r.status_code == 409, r.text
    db.expire_all()
    after = db.get(DailyReport, mine["id"])
    assert (after.subject, after.body, after.lead_input) == original


def test_sent_report_still_allows_choosing_email_recipients(client, as_lead):
    mine = create(client, as_lead)
    client.post(f"/api/v1/reports/{mine['id']}/submit", headers=as_lead, json={})
    r = save(client, as_lead, mine["id"], {"subject": mine["subject"], "body": mine["body"],
                                          "recipients": ["producer@studiotrack.demo"]})
    assert r.status_code == 200, r.text
    assert r.json()["recipients"] == ["producer@studiotrack.demo"]


# ---------------- 4. a lead with two teams ----------------

@pytest.fixture
def two_teams(db):
    """The Animation lead also leads Compositing. Returns {team name: (team id, an artist in it)}."""
    lead = db.get(User, uid(db, LEAD))
    out = {}
    for email in (ARTIST, ARTIST_OTHER_TEAM):
        artist = db.get(User, uid(db, email))
        team = db.get(Team, artist.team_id)
        team.lead_id = lead.id
        out[team.name] = (team.id, artist.full_name)
    db.commit()
    return out


def names(report):
    return {a["name"] for a in report["metrics"]["artists"]}


def test_two_team_lead_must_choose_a_team(client, as_lead, two_teams):
    r = client.post("/api/v1/reports", headers=as_lead, json={"use_ai": False})
    assert r.status_code == 422, r.text


def test_two_team_lead_gets_one_report_per_team(client, as_lead, db, two_teams):
    (name_a, (team_a, artist_a)), (_, (team_b, artist_b)) = two_teams.items()
    report = create(client, as_lead, team_id=team_a)

    assert artist_a in names(report) and artist_b not in names(report)
    assert report["metrics"]["scope"]["teams"] == [name_a]
    assert db.get(DailyReport, report["id"]).team_id == team_a
    live = client.get(f"/api/v1/reports/metrics?team_id={team_b}", headers=as_lead).json()
    assert artist_b in {a["name"] for a in live["artists"]} and artist_a not in {a["name"] for a in live["artists"]}


def test_lead_cannot_report_on_a_team_they_do_not_lead(client, as_lead, db):
    other = db.get(User, uid(db, ARTIST_OTHER_TEAM)).team_id
    assert client.post("/api/v1/reports", headers=as_lead, json={"use_ai": False, "team_id": other}).status_code == 403
    assert client.get(f"/api/v1/reports/metrics?team_id={other}", headers=as_lead).status_code == 403


def test_auto_send_makes_a_separate_report_for_each_team(client, as_lead, as_admin, db, two_teams, clock):
    (_, (team_a, artist_a)), (_, (team_b, artist_b)) = two_teams.items()
    mine = create(client, as_lead, team_id=team_a)
    assert save(client, as_lead, mine["id"], notes()).status_code == 200

    clock(-15)
    clock(5)

    sent = {r.team_id: r for r in lead_reports(db) if r.submitted_at}
    assert set(sent) == {team_a, team_b} and len(lead_reports(db)) == 2
    assert sent[team_a].id == mine["id"] and NOTE in sent[team_a].body
    other = {a["name"] for a in sent[team_b].metrics["artists"]}
    assert artist_b in other and artist_a not in other

    rows = client.get("/api/v1/reports/team-status", headers=as_admin).json()
    by_report = {r["report_id"]: r["teams"] for r in rows if r["lead_id"] == uid(db, LEAD)}
    assert set(by_report) == {sent[team_a].id, sent[team_b].id}
    assert all(len(teams) == 1 for teams in by_report.values())


# ---------------- review follow-ups ----------------

def test_a_send_that_lands_first_is_not_overwritten_by_the_job(client, as_lead, db):
    """The job has the row loaded; the lead's own Send commits before the job submits it."""
    from app.core.database import SessionLocal
    from app.core.errors import Conflict
    from app.services import report_service
    mine = create(client, as_lead)
    loaded = db.get(DailyReport, mine["id"])  # held, as the job holds it
    assert loaded.submitted_at is None
    r = client.post(f"/api/v1/reports/{mine['id']}/submit", headers=as_lead, json={"issues": "My issue"})
    assert r.status_code == 200
    with pytest.raises(Conflict):
        report_service.submit_to_admin(db, db.get(User, uid(db, LEAD)), mine["id"], "safety net", ip=None)
    with SessionLocal() as fresh:
        assert fresh.get(DailyReport, mine["id"]).issues == "My issue"


def test_choosing_recipients_on_an_extract_does_not_make_it_the_day_report(client, as_lead, db, clock):
    full = create(client, as_lead)
    extract = create(client, as_lead, artist_id=uid(db, ARTIST))
    assert save(client, as_lead, extract["id"], {"recipients": ["producer@studiotrack.demo"]}).status_code == 200
    clock(5)
    assert [r.id for r in lead_reports(db) if r.submitted_at] == [full["id"]]


def test_a_saved_full_report_wins_over_an_extract_saved_later(client, as_lead, db, clock):
    full = create(client, as_lead)
    save(client, as_lead, full["id"], notes())
    extract = create(client, as_lead, artist_id=uid(db, ARTIST))
    save(client, as_lead, extract["id"], notes("About one artist"))
    clock(5)
    assert [r.id for r in lead_reports(db) if r.submitted_at] == [full["id"]]


def test_an_empty_second_team_is_never_sent_in_place_of_the_staffed_one(client, as_lead, db, clock):
    lead = db.get(User, uid(db, LEAD))
    staffed = lead.team_id
    empty = Team(name="New Unit", lead_id=lead.id)
    db.add(empty)
    db.commit()
    mine = create(client, as_lead, team_id=staffed)
    save(client, as_lead, mine["id"], notes())
    other = create(client, as_lead, team_id=empty.id)
    save(client, as_lead, other["id"], notes("Nobody here yet"))
    clock(5)
    assert [r.id for r in lead_reports(db) if r.submitted_at] == [mine["id"]]
