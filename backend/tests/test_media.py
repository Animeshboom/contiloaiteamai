"""Project banners and profile pictures: permissions, file validation, storage, and the not-yet-migrated case."""
import io

import httpx
import pytest
from PIL import Image
from sqlalchemy import select

from app.core.config import get_settings
from app.core.database import engine
from app.models import AuditLog, Project, ProjectBanner, User, UserAvatar
from app.services import image_storage
from tests.conftest import ADMIN, ARTIST, LEAD, LEAD_OTHER, login, uid

API = "/api/v1"


def picture(fmt="PNG", size=(1600, 600), color=(120, 20, 30), **save) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", size, color).save(out, fmt, **save)
    return out.getvalue()


def send(client, url, headers, data: bytes, name="banner.png", mime="image/png"):
    return client.post(url, headers=headers, files={"file": (name, data, mime)})


def project_of(db, lead_email=LEAD) -> Project:
    lead = db.get(User, uid(db, lead_email))
    return db.scalar(select(Project).where(Project.team_id == lead.team_id).order_by(Project.id))


@pytest.fixture
def pid(db):
    value = project_of(db).id
    db.rollback()
    return value


def banner_url(pid):
    return f"{API}/projects/{pid}/banner"


# ---------------- banners: who may do what ----------------

@pytest.mark.parametrize("who", [ADMIN, LEAD])
def test_admin_and_the_owning_lead_upload_replace_and_remove_a_banner(client, pid, who, db):
    h = login(client, who)
    first = send(client, banner_url(pid), h, picture())
    assert first.status_code == 200, first.text
    v1 = first.json()["banner_version"]
    assert v1
    second = send(client, banner_url(pid), h, picture("JPEG", color=(1, 2, 3)), "b.jpg", "image/jpeg")
    assert second.json()["banner_version"] != v1
    assert client.get(f"{API}/projects/{pid}", headers=h).json()["banner_version"] == second.json()["banner_version"]

    assert client.delete(banner_url(pid), headers=h).status_code == 204
    assert client.get(f"{API}/projects/{pid}", headers=h).json()["banner_version"] is None
    assert client.get(banner_url(pid), headers=h).status_code == 404
    actions = set(db.scalars(select(AuditLog.action)))
    assert {"project.banner_set", "project.banner_remove"} <= actions


def test_a_lead_of_another_team_can_view_but_not_change(client, pid, as_admin):
    send(client, banner_url(pid), as_admin, picture())
    other = login(client, LEAD_OTHER)
    assert client.get(banner_url(pid), headers=other).status_code == 200
    assert send(client, banner_url(pid), other, picture()).status_code == 403
    assert client.delete(banner_url(pid), headers=other).status_code == 403


def test_an_assigned_artist_views_but_cannot_change_and_others_see_nothing(client, db, as_admin):
    mine = project_of(db).id
    hidden = db.scalar(select(Project.id).where(Project.id != mine))
    artist_id = uid(db, ARTIST)
    db.rollback()
    r = client.post(f"{API}/assignments", headers=login(client, LEAD),
                    json={"project_id": mine, "artist_ids": [artist_id], "description": "Animate the opening shot"})
    assert r.status_code == 201, r.text
    send(client, banner_url(mine), as_admin, picture())
    send(client, banner_url(hidden), as_admin, picture())
    artist = login(client, ARTIST)
    assert client.get(banner_url(mine), headers=artist).status_code == 200
    assert send(client, banner_url(mine), artist, picture()).status_code == 403
    assert client.delete(banner_url(mine), headers=artist).status_code == 403
    assert client.get(banner_url(hidden), headers=artist).status_code == 404


def test_banner_needs_sign_in(client, pid):
    assert client.get(banner_url(pid)).status_code == 401
    assert send(client, banner_url(pid), {}, picture()).status_code == 401


# ---------------- banners: what may be uploaded ----------------

@pytest.mark.parametrize("fmt, name", [("PNG", "a.png"), ("JPEG", "a.jpg"), ("WEBP", "a.webp")])
def test_stored_banners_are_reencoded_to_webp_with_a_thumbnail(client, pid, as_admin, fmt, name):
    assert send(client, banner_url(pid), as_admin, picture(fmt, (3000, 1000)), name).status_code == 200
    full = client.get(banner_url(pid), headers=as_admin)
    thumb = client.get(banner_url(pid) + "?size=thumb", headers=as_admin)
    assert full.headers["content-type"] == thumb.headers["content-type"] == "image/webp"
    assert Image.open(io.BytesIO(full.content)).size == (2400, 800)
    assert Image.open(io.BytesIO(thumb.content)).size == (640, 213)
    assert "private" in full.headers["cache-control"]
    assert full.headers["x-content-type-options"] == "nosniff"


def test_hidden_data_in_the_upload_is_not_kept(client, pid, as_admin):
    exif = Image.Exif()
    exif[0x010E] = "secret-location"
    data = picture("JPEG", exif=exif) + b"<script>alert(1)</script>"
    assert send(client, banner_url(pid), as_admin, data, "a.jpg").status_code == 200
    stored = client.get(banner_url(pid), headers=as_admin).content
    assert b"secret-location" not in stored and b"<script>" not in stored


@pytest.mark.parametrize("data, name, why", [
    (b"", "a.png", "empty"),
    (b"MZ\x90\x00 not a picture", "a.png", "JPEG, PNG or WebP"),
    (b"<svg xmlns='http://www.w3.org/2000/svg'/>", "a.svg", "JPEG, PNG or WebP"),
    (b"\x89PNG\r\n\x1a\ntruncated", "a.png", "JPEG, PNG or WebP"),
    (picture("GIF"), "a.png", "JPEG, PNG or WebP"),
    (picture(size=(600, 200)), "a.png", "at least"),
    (picture(size=(1000, 1000)), "a.png", "landscape"),
    (picture(size=(8200, 1000)), "a.png", "too large"),
    (b"\xff\xd8\xff" + b"0" * (5 * 1024 * 1024), "a.jpg", "5 MB"),
])
def test_bad_banner_files_are_refused(client, pid, as_admin, data, name, why):
    r = send(client, banner_url(pid), as_admin, data, name)
    assert r.status_code == 422, r.text
    assert why.lower() in r.json()["detail"].lower()
    assert client.get(banner_url(pid), headers=as_admin).status_code == 404


def test_replacing_and_removing_deletes_the_old_files(client, pid, as_admin):
    folder = lambda: sorted((image_storage.local_root()).rglob("*.webp"))  # noqa: E731
    before = len(folder())
    send(client, banner_url(pid), as_admin, picture())
    send(client, banner_url(pid), as_admin, picture(color=(9, 9, 9)))
    assert len(folder()) == before + 2
    client.delete(banner_url(pid), headers=as_admin)
    assert len(folder()) == before


# ---------------- profile pictures ----------------

PROFILE = f"{API}/profile/avatar"


def test_nobody_has_an_avatar_until_they_choose_one(client, db, as_artist):
    r = client.get(PROFILE, headers=as_artist).json()
    assert r["avatar"] is None and r["available"] is True
    assert r["default_seed"] == client.get(PROFILE, headers=as_artist).json()["default_seed"]
    assert ARTIST.split("@")[0] not in r["default_seed"]  # no personal details in the seed
    assert db.scalars(select(UserAvatar)).all() == []


def test_choosing_a_drawn_avatar_is_saved_for_that_person_only(client, db, as_artist, as_lead):
    r = client.put(PROFILE, headers=as_artist, json={"style": "jonna-kids", "seed": "abc-123"})
    assert r.status_code == 200, r.text
    assert r.json()["avatar"] == {"kind": "drawn", "style": "jonna-kids", "seed": "abc-123", "version": None}
    assert client.get(PROFILE, headers=as_lead).json()["avatar"] is None
    assert [a.user_id for a in db.scalars(select(UserAvatar))] == [uid(db, ARTIST)]


@pytest.mark.parametrize("body", [{"style": "lorelei", "seed": "a"}, {"style": "jonna-kids", "seed": ""},
                                  {"style": "jonna-kids", "seed": "<script>"},
                                  {"style": "jonna-kids", "seed": "x" * 65}])
def test_only_the_offered_style_and_a_plain_seed_are_accepted(client, as_artist, body):
    assert client.put(PROFILE, headers=as_artist, json=body).status_code == 422


def test_a_photo_replaces_the_drawn_avatar_and_can_be_removed(client, as_artist):
    client.put(PROFILE, headers=as_artist, json={"style": "jonna-kids", "seed": "abc"})
    r = send(client, PROFILE + "/photo", as_artist, picture(size=(900, 600)), "me.png")
    assert r.status_code == 200, r.text
    assert r.json()["avatar"]["kind"] == "photo" and r.json()["avatar"]["version"]
    img = client.get(PROFILE + "/photo", headers=as_artist)
    assert Image.open(io.BytesIO(img.content)).size == (512, 512)
    assert client.delete(PROFILE, headers=as_artist).status_code == 204
    assert client.get(PROFILE, headers=as_artist).json()["avatar"] is None
    assert client.get(PROFILE + "/photo", headers=as_artist).status_code == 404


def test_a_tiny_photo_is_refused(client, as_artist):
    r = send(client, PROFILE + "/photo", as_artist, picture(size=(64, 64)), "me.png")
    assert r.status_code == 422 and "at least" in r.json()["detail"]


def test_one_persons_photo_is_not_reachable_by_another(client, as_artist, as_lead):
    send(client, PROFILE + "/photo", as_artist, picture(size=(300, 300)), "me.png")
    assert client.get(PROFILE + "/photo", headers=as_lead).status_code == 404


# ---------------- code deployed before migration 0019 ----------------

def test_without_the_new_tables_the_app_still_works(client, pid, as_admin):
    ProjectBanner.__table__.drop(engine)
    UserAvatar.__table__.drop(engine)
    assert client.get(f"{API}/projects/{pid}", headers=as_admin).json()["banner_version"] is None
    assert client.get(f"{API}/projects", headers=as_admin).status_code == 200
    assert client.get(banner_url(pid), headers=as_admin).status_code == 404
    assert client.get(PROFILE, headers=as_admin).json()["available"] is False
    for r in (send(client, banner_url(pid), as_admin, picture()),
              client.put(PROFILE, headers=as_admin, json={"style": "jonna-kids", "seed": "a"})):
        assert r.status_code == 422 and "not available yet" in r.json()["detail"]
    assert client.delete(PROFILE, headers=as_admin).status_code == 204


# ---------------- storage ----------------

def test_uploads_are_refused_where_local_files_would_be_lost(client, pid, as_admin, monkeypatch):
    monkeypatch.setenv("VERCEL", "1")
    r = send(client, banner_url(pid), as_admin, picture())
    assert r.status_code == 422 and "storage" in r.json()["detail"].lower()


def test_supabase_storage_uses_the_private_bucket_with_the_server_key(monkeypatch):
    calls = []

    def fake(method, url, **kw):
        calls.append((method, url, kw["headers"]))
        return httpx.Response(200, content=b"bytes")

    monkeypatch.setattr(image_storage.httpx, "request", fake)
    monkeypatch.setenv("SUPABASE_URL", "http://127.0.0.1:1")
    s = get_settings()
    monkeypatch.setattr(s, "image_storage", "supabase")
    monkeypatch.setattr(s, "supabase_url", "http://127.0.0.1:1")
    monkeypatch.setattr(s, "supabase_service_role_key", "server-key")
    image_storage.put("banners/1/x.webp", b"data")
    assert image_storage.get("banners/1/x.webp") == b"bytes"
    image_storage.delete("banners/1/x.webp")
    assert [(m, u) for m, u, _ in calls] == [
        ("POST", "http://127.0.0.1:1/storage/v1/object/studiotrack-images/banners/1/x.webp"),
        ("GET", "http://127.0.0.1:1/storage/v1/object/authenticated/studiotrack-images/banners/1/x.webp"),
        ("DELETE", "http://127.0.0.1:1/storage/v1/object/studiotrack-images/banners/1/x.webp"),
    ]
    assert all(h["Authorization"] == "Bearer server-key" for *_, h in calls)
    assert all("/public/" not in u for _, u, _ in calls)


def test_local_keys_cannot_leave_the_upload_folder():
    from app.core.errors import ValidationFailed

    with pytest.raises(ValidationFailed):
        image_storage.get("../../secrets.txt")
