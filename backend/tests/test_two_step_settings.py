"""Each person's own two-step setting, and the studio-wide requirement that overrides it."""
import time

import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.core.database import engine
from app.core.security import create_access_token
from app.models import StudioSecurity, User, UserTwoStep
from app.services import identity, security_service, trusted_devices, two_step
from tests.conftest import ADMIN, ARTIST, ARTIST2, LEAD, login, password_for, uid
from tests.test_trusted_devices import supabase  # noqa: F401 (fixture)

API = "/api/v1"
MINE = f"{API}/security/two-step"
POLICY = f"{API}/security/studio-policy"
USERS = f"{API}/security/users"
EVERY_ROLE = [ADMIN, LEAD, ARTIST]


@pytest.fixture(autouse=True)
def _as_in_production(monkeypatch):
    monkeypatch.setattr(get_settings(), "admin_mfa_required", True)
    trusted_devices.forget_factor_cache()
    two_step.forget_availability()
    yield
    two_step.forget_availability()


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def password_step(client, email):
    r = client.post(f"{API}/auth/login", json={"email": email, "password": password_for(email)})
    assert r.status_code == 200, r.text
    return r.json()


def enrol(client, email):
    """Set up an authenticator, which also turns two-step on. Returns (secret, two-step headers)."""
    h = login(client, email)
    r = client.post(f"{API}/auth/mfa/setup", headers=h)
    assert r.status_code == 200, r.text
    secret = r.json()["secret"]
    r = client.post(f"{API}/auth/mfa/enable", headers=h, json={"code": security_service.totp_code(secret)})
    assert r.status_code == 200, r.text
    return secret, bearer(r.json()["access_token"])


def with_code(client, email, secret):
    body = password_step(client, email)
    assert body["mfa_required"], body
    r = client.post(f"{API}/auth/login/mfa",
                    json={"mfa_token": body["mfa_token"], "code": security_service.totp_code(secret)})
    assert r.status_code == 200, r.text
    return bearer(r.json()["access_token"])


def turn_off(client, headers, email, password=None):
    return client.put(MINE, headers=headers, json={"enabled": False, "password": password or password_for(email)})


def set_policy(client, headers, required):
    return client.put(POLICY, headers=headers, json={"required": required})


def mine(client, headers):
    r = client.get(MINE, headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def works(client, headers) -> bool:
    """A normal (not sign-in related) route."""
    r = client.get(f"{API}/me/announcements", headers=headers)
    assert r.status_code == 200 or r.json()["error"] == "mfa_required", r.text
    return r.status_code == 200


# ---------------- defaults: nothing changes until somebody changes it ----------------

def test_admins_start_on_and_others_start_off(client):
    admin = password_step(client, ADMIN)
    assert mine(client, bearer(admin["access_token"]))["enabled"] is True
    assert not works(client, bearer(admin["access_token"]))
    for email in (LEAD, ARTIST):
        h = login(client, email)
        status = mine(client, h)
        assert status["enabled"] is False and status["ask_at_login"] is False
        assert works(client, h)


# ---------------- turning your own on ----------------

@pytest.mark.parametrize("email", EVERY_ROLE)
def test_anyone_can_turn_two_step_on_and_it_persists(client, email):
    secret, h = enrol(client, email)
    assert mine(client, h)["enabled"] is True
    assert works(client, with_code(client, email, secret))


def test_it_cannot_be_turned_on_without_an_authenticator(client):
    h = login(client, LEAD)
    r = client.put(MINE, headers=h, json={"enabled": True})
    assert r.status_code == 422 and mine(client, h)["enabled"] is False


# ---------------- turning your own off ----------------

@pytest.mark.parametrize("email", EVERY_ROLE)
def test_anyone_can_turn_their_own_off_and_is_not_asked_again(client, email):
    secret, h = enrol(client, email)
    r = turn_off(client, h, email)
    assert r.status_code == 200, r.text
    assert r.json()["enabled"] is False
    body = password_step(client, email)
    assert not body["mfa_required"]
    h = bearer(body["access_token"])
    assert works(client, h) and mine(client, h)["enabled"] is False
    # The authenticator is kept, so turning it back on only needs a code.
    assert mine(client, h)["enrolled"] is True


def test_turning_off_needs_the_password(client):
    _, h = enrol(client, LEAD)
    assert turn_off(client, h, LEAD, password="wrong-password").status_code == 422
    assert client.put(MINE, headers=h, json={"enabled": False}).status_code == 422
    assert mine(client, h)["enabled"] is True


def test_wrong_passwords_here_count_towards_the_lockout(client):
    _, h = enrol(client, LEAD)
    codes = [turn_off(client, h, LEAD, password="wrong-password").status_code
             for _ in range(get_settings().login_max_attempts)]
    assert codes[-1] == 429, codes
    assert turn_off(client, h, LEAD).status_code == 429


def test_a_password_only_session_cannot_turn_it_off(client):
    enrol(client, LEAD)
    secret_less = create_access_token(_user(LEAD).id, "team_lead", _user(LEAD).token_version)
    r = turn_off(client, bearer(secret_less), LEAD)
    assert r.status_code == 403 and r.json()["error"] == "step_up_required"


def test_an_old_code_is_not_enough_to_turn_it_off(client):
    enrol(client, LEAD)
    u = _user(LEAD)
    old = create_access_token(u.id, "team_lead", u.token_version, aal="aal2", mfa_at=int(time.time()) - 3600)
    assert turn_off(client, bearer(old), LEAD).json()["error"] == "step_up_required"


def _user(email):
    from app.core.database import SessionLocal
    with SessionLocal() as s:
        return s.scalar(select(User).where(User.email == email))


def test_one_persons_setting_does_not_touch_another(client, db):
    _, lead = enrol(client, LEAD)
    secret, _ = enrol(client, ARTIST)
    assert turn_off(client, lead, LEAD).status_code == 200
    assert password_step(client, ARTIST)["mfa_required"]
    assert db.get(UserTwoStep, uid(db, ARTIST)).enabled is True
    assert db.get(UserTwoStep, uid(db, ARTIST2)) is None


def test_nobody_can_name_another_user_in_their_own_setting(client, db):
    enrol(client, ARTIST)
    _, lead = enrol(client, LEAD)
    r = client.put(MINE, headers=lead, json={"enabled": False, "password": password_for(LEAD),
                                             "user_id": uid(db, ARTIST)})
    assert r.status_code == 422
    assert password_step(client, ARTIST)["mfa_required"]


def test_you_must_be_signed_in(client):
    assert client.get(MINE).status_code == 401
    assert client.put(MINE, json={"enabled": False}).status_code == 401


# ---------------- studio-wide requirement ----------------

def test_the_studio_requirement_overrides_everyone_who_is_off(client):
    _, lead = enrol(client, LEAD)
    assert turn_off(client, lead, LEAD).status_code == 200
    artist = login(client, ARTIST)
    _, admin = enrol(client, ADMIN)
    r = set_policy(client, admin, True)
    assert r.status_code == 200, r.text

    assert not works(client, artist)  # already signed in, never enrolled
    body = password_step(client, LEAD)  # enrolled, had turned it off
    assert body["mfa_required"]
    status = mine(client, artist)
    assert status["studio_required"] is True and status["enabled"] is True and status["ask_at_login"] is True
    r = turn_off(client, artist, ARTIST)
    assert r.status_code == 403 and "studio" in r.json()["detail"].lower()


def test_a_required_person_can_still_set_up_an_authenticator(client):
    _, admin = enrol(client, ADMIN)
    assert set_policy(client, admin, True).status_code == 200
    secret, h = enrol(client, ARTIST)
    assert works(client, h) and works(client, with_code(client, ARTIST, secret))


def test_lifting_the_requirement_restores_each_persons_own_setting(client):
    artist = login(client, ARTIST)
    _, admin = enrol(client, ADMIN)
    set_policy(client, admin, True)
    assert set_policy(client, admin, False).status_code == 200
    assert works(client, artist)


@pytest.mark.parametrize("email", [LEAD, ARTIST])
def test_only_admins_can_change_or_view_studio_security(client, db, email):
    h = login(client, email)
    assert set_policy(client, h, True).status_code == 403
    assert client.get(USERS, headers=h).status_code == 403
    assert db.get(StudioSecurity, 1) is None


def test_an_admin_needs_their_own_authenticator_to_change_the_policy(client, db):
    h = bearer(password_step(client, ADMIN)["access_token"])
    assert set_policy(client, h, True).status_code == 403
    u = _user(ADMIN)
    two_step_token = create_access_token(u.id, "admin", u.token_version, aal="aal2", mfa_at=int(time.time()))
    assert set_policy(client, bearer(two_step_token), True).status_code == 422
    assert db.get(StudioSecurity, 1) is None


def test_the_policy_needs_a_fresh_code(client):
    enrol(client, ADMIN)
    u = _user(ADMIN)
    old = create_access_token(u.id, "admin", u.token_version, aal="aal2", mfa_at=int(time.time()) - 3600)
    assert set_policy(client, bearer(old), True).json()["error"] == "step_up_required"


def test_admin_sees_everyones_status(client):
    enrol(client, LEAD)
    _, admin = enrol(client, ADMIN)
    rows = {r["email"]: r for r in client.get(USERS, headers=admin).json()}
    assert rows[LEAD]["enabled"] is True and rows[LEAD]["enrolled"] is True
    assert rows[ARTIST]["enabled"] is False and rows[ARTIST]["enrolled"] is False
    assert not {"totp_secret", "password_hash"} & set(rows[LEAD])


# ---------------- admins who turned it off ----------------

def test_an_admin_who_turned_it_off_signs_in_with_the_password_but_sensitive_work_asks(client):
    _, h = enrol(client, ADMIN)
    assert turn_off(client, h, ADMIN).status_code == 200
    h = bearer(password_step(client, ADMIN)["access_token"])
    assert works(client, h)
    assert set_policy(client, h, True).json()["error"] == "step_up_required"


def test_an_admin_without_an_authenticator_is_not_locked_out_before_or_after(client):
    h = bearer(password_step(client, ADMIN)["access_token"])
    assert client.post(f"{API}/auth/mfa/setup", headers=h).status_code == 200  # the way in stays open


# ---------------- trusted devices ----------------

def test_a_trusted_device_still_skips_the_code_even_under_the_studio_requirement(client):
    _, admin = enrol(client, ADMIN)
    assert set_policy(client, admin, True).status_code == 200
    assert client.post(f"{API}/auth/trusted-devices", headers=admin).status_code == 201
    body = password_step(client, ADMIN)
    assert not body["mfa_required"] and works(client, bearer(body["access_token"]))


def test_turning_it_off_forgets_trusted_devices(client):
    _, h = enrol(client, ADMIN)
    assert client.post(f"{API}/auth/trusted-devices", headers=h).status_code == 201
    assert turn_off(client, h, ADMIN).status_code == 200
    assert client.get(f"{API}/auth/trusted-devices", headers=h).json() == []


# ---------------- code deployed before migration 0020 ----------------

def test_before_the_migration_nothing_changes(client):
    UserTwoStep.__table__.drop(engine)
    StudioSecurity.__table__.drop(engine)
    two_step.forget_availability()

    admin = bearer(password_step(client, ADMIN)["access_token"])
    assert not works(client, admin)  # admins still need two-step, as before
    lead = login(client, LEAD)
    assert works(client, lead) and mine(client, lead)["available"] is False
    assert client.put(MINE, headers=lead, json={"enabled": True}).status_code == 422
    assert client.post(f"{API}/auth/mfa/setup", headers=lead).status_code == 422
    secret, h = enrol(client, ADMIN)
    assert works(client, h) and works(client, with_code(client, ADMIN, secret))
    assert turn_off(client, h, ADMIN).status_code == 422
    assert set_policy(client, h, True).status_code == 422


# ---------------- Supabase sign-in (production), all calls faked ----------------


def test_supabase_admin_turns_their_own_off_and_on_again(client, supabase, monkeypatch):
    monkeypatch.setattr(identity, "password_is_correct", lambda email, password: password == "right-password")
    password_only = supabase.token("password")
    with_factor = supabase.token("password", "totp")
    assert mine(client, password_only)["enabled"] is True and works(client, password_only) is False

    r = turn_off(client, password_only, ADMIN, "right-password")  # the password alone is not enough
    assert r.status_code == 403 and r.json()["error"] == "step_up_required"
    r = turn_off(client, with_factor, ADMIN, "wrong-password")
    assert r.status_code == 422 and r.json()["detail"] == "Password is incorrect"
    assert turn_off(client, with_factor, ADMIN, "right-password").status_code == 200
    status = mine(client, password_only)
    assert status["enabled"] is False and status["ask_at_login"] is False
    assert works(client, password_only) is True

    r = client.put(MINE, headers=password_only, json={"enabled": True})
    assert r.status_code == 403 and r.json()["error"] == "step_up_required"
    assert client.put(MINE, headers=with_factor, json={"enabled": True}).status_code == 200
    assert mine(client, password_only)["ask_at_login"] is True and works(client, password_only) is False
