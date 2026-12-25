"""Two-step login against a REAL Supabase Auth server running on this computer.

Skipped unless GOTRUE_TEST_URL and GOTRUE_TEST_JWT_SECRET name a local one (for example
supabase/auth v2.x, or `supabase start`). Nothing here is faked: factors, sessions and passwords are the server's.
"""
import os
import time
import uuid
from urllib.parse import urlparse

import httpx
import jwt
import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.models import User
from app.services import identity, security_service, trusted_devices
from tests.conftest import ADMIN, ARTIST, LEAD
from tests.test_two_step_settings import API, MINE, _as_in_production, bearer, works  # noqa: F401 (fixture)

URL = os.environ.get("GOTRUE_TEST_URL", "")
SECRET = os.environ.get("GOTRUE_TEST_JWT_SECRET", "")
pytestmark = pytest.mark.skipif(
    not (URL and SECRET and urlparse(URL).hostname in ("127.0.0.1", "localhost")),
    reason="needs a local Supabase Auth server (GOTRUE_TEST_URL, GOTRUE_TEST_JWT_SECRET)")
PASSWORD = "Passw0rd!live"


@pytest.fixture
def live(monkeypatch, db):
    s = get_settings()

    def key(role):
        return jwt.encode({"role": role, "aud": "authenticated", "exp": int(time.time()) + 3600}, SECRET, "HS256")

    for name, value in (("auth_provider", "supabase"), ("supabase_url", URL), ("supabase_jwt_secret", SECRET),
                        ("supabase_service_role_key", key("service_role")), ("supabase_publishable_key", key("anon"))):
        monkeypatch.setattr(s, name, value)
    accounts = {}
    for seeded in (ADMIN, LEAD, ARTIST):
        user = db.scalar(select(User).where(User.email == seeded))
        user.email = f"{uuid.uuid4().hex[:10]}@studiotrack.demo"
        user.auth_user_id = identity.create_login(user.email, PASSWORD)[1]
        accounts[seeded] = user.email
    db.commit()
    return accounts


def auth(path, token=None, **kw):
    return httpx.post(f"{URL}/auth/v1{path}", headers=bearer(token) if token else {}, **kw)


def sign_in(email, password=PASSWORD) -> dict:
    r = auth("/token?grant_type=password", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return r.json()


def refresh(session) -> int:
    return auth("/token?grant_type=refresh_token", json={"refresh_token": session["refresh_token"]}).status_code


def totp(secret):
    return security_service.totp_code(secret)


def verify(session, factor_id, code):
    challenge = auth(f"/factors/{factor_id}/challenge", session["access_token"]).json()
    return auth(f"/factors/{factor_id}/verify", session["access_token"],
                json={"challenge_id": challenge["id"], "code": code})


def enrol(client, email):
    """Enrol like the web app does. Returns (factor id, secret, two-step session)."""
    session = sign_in(email)
    f = auth("/factors", session["access_token"], json={"factor_type": "totp"}).json()
    r = verify(session, f["id"], totp(f["totp"]["secret"]))
    assert r.status_code == 200, r.text
    trusted_devices.forget_factor_cache()
    session = r.json()
    r = client.put(MINE, headers=bearer(session["access_token"]), json={"enabled": True})
    assert r.status_code == 200, r.text
    return f["id"], f["totp"]["secret"], session


def factors(db, email):
    return identity.list_factors(db.scalar(select(User.auth_user_id).where(User.email == email)))


@pytest.mark.parametrize("who", [ADMIN, LEAD, ARTIST])
def test_backup_code_recovery(client, db, live, who):
    email = live[who]
    _, _, session = enrol(client, email)
    h = bearer(session["access_token"])
    code = client.post(f"{API}/security/backup-codes", headers=h).json()["codes"][0]
    locked_out = sign_in(email)  # a new sign-in without the phone
    r = client.post(f"{API}/security/recover", headers=bearer(locked_out["access_token"]),
                    json={"code": code, "password": PASSWORD})
    assert r.status_code == 204, r.text
    assert factors(db, email) == []
    assert client.get(f"{API}/auth/me", headers=h).status_code == 401  # still unexpired, refused here
    assert refresh(session) == 400 and refresh(locked_out) == 400  # ended at Supabase
    time.sleep(1.1)
    fresh = sign_in(email)
    assert works(client, bearer(fresh["access_token"])) is False  # must set up a new authenticator
    enrol(client, email)


@pytest.mark.parametrize("who", [LEAD, ARTIST])
def test_admin_reset(client, db, live, who):
    email = live[who]
    _, _, theirs = enrol(client, email)
    _, _, boss = enrol(client, live[ADMIN])
    user_id = db.scalar(select(User.id).where(User.email == email))
    r = client.post(f"{API}/users/{user_id}/reset-two-step", headers=bearer(boss["access_token"]))
    assert r.status_code == 200, r.text
    assert factors(db, email) == []
    assert client.get(f"{API}/auth/me", headers=bearer(theirs["access_token"])).status_code == 401
    assert refresh(theirs) == 400
    assert auth("/token?grant_type=password", json={"email": email, "password": PASSWORD}).status_code == 400
    sign_in(email, r.json()["password"])


def test_a_password_alone_and_a_wrong_code_leave_the_artists_session(client, live):
    email = live[ARTIST]
    factor, secret, first = enrol(client, email)
    h = bearer(first["access_token"])
    assert works(client, h)
    time.sleep(1.1)
    second = sign_in(email)
    assert client.post(f"{API}/auth/session", headers=bearer(second["access_token"])).status_code == 200
    assert works(client, h) and works(client, bearer(second["access_token"])) is False
    wrong = f"{(int(totp(secret)) + 500000) % 1000000:06d}"
    assert verify(second, factor, wrong).status_code == 422
    r = client.post(f"{API}/auth/session", headers=h)
    assert r.status_code == 200 and works(client, h)
    renewed = auth("/token?grant_type=refresh_token", json={"refresh_token": first["refresh_token"]})
    assert renewed.status_code == 200
    h = bearer(renewed.json()["access_token"])
    both = verify(second, factor, totp(secret)).json()
    assert works(client, bearer(both["access_token"])) is True
    assert client.get(f"{API}/auth/me", headers=h).status_code == 401  # replaced only now


def test_known_limit_supabase_itself_lets_a_password_end_refresh(client, live):
    """Not something this app can prevent: Supabase accepts /logout from a password-only session."""
    email = live[LEAD]
    _, _, session = enrol(client, email)
    intruder = sign_in(email)
    assert auth("/logout?scope=others", intruder["access_token"]).status_code == 204
    assert refresh(session) == 400
    assert works(client, bearer(session["access_token"])) is True  # until its access token expires
