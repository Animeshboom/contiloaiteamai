"""Remember this device for 7 days: an admin may skip the authenticator code on a device they approved.

The device cookie never replaces the password, and never replaces a fresh code for sensitive operations.
"""
import hashlib
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.config import get_settings
from app.core.security import create_access_token
from app.core.timeutils import ensure_utc, utcnow
from app.main import app
from app.models import AuditLog, Notification, TrustedDevice, User
from app.services import identity, security_service, trusted_devices
from tests.conftest import ADMIN, ARTIST, LEAD, login, password_for, uid

API = "/api/v1"
DEVICES = f"{API}/auth/trusted-devices"
COOKIE = "st_trusted_device"
PASSWORD = password_for(ADMIN)


@pytest.fixture(autouse=True)
def _two_step_required(monkeypatch):
    monkeypatch.setattr(get_settings(), "admin_mfa_required", True)
    trusted_devices.forget_factor_cache()


def bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def enable_two_step(client, email=ADMIN, password=PASSWORD) -> tuple[str, dict]:
    h = login(client, email, password)
    secret = client.post(f"{API}/auth/mfa/setup", headers=h).json()["secret"]
    r = client.post(f"{API}/auth/mfa/enable", headers=h, json={"code": security_service.totp_code(secret)})
    assert r.status_code == 200, r.text
    return secret, bearer(r.json()["access_token"])


def trust(client, headers):
    r = client.post(DEVICES, headers=headers)
    assert r.status_code == 201, r.text
    return r


def password_step(client, email=ADMIN, password=PASSWORD):
    r = client.post(f"{API}/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return r.json()


def trusted_login(client) -> dict:
    body = password_step(client)
    assert not body["mfa_required"], body
    return bearer(body["access_token"])


def with_code(client, secret, email=ADMIN, password=PASSWORD) -> dict:
    body = password_step(client, email, password)
    r = client.post(f"{API}/auth/login/mfa",
                    json={"mfa_token": body["mfa_token"], "code": security_service.totp_code(secret)})
    assert r.status_code == 200, r.text
    return bearer(r.json()["access_token"])


def actions(db) -> list[str]:
    db.expire_all()
    return list(db.scalars(select(AuditLog.action).order_by(AuditLog.id)))


def old_code_session(db, email=ADMIN, minutes=60) -> dict:
    """A two-step session whose code was entered a while ago."""
    db.expire_all()
    u = db.scalar(select(User).where(User.email == email))
    return bearer(create_access_token(u.id, "admin", u.token_version, aal="aal2",
                                      mfa_at=int(time.time()) - minutes * 60))


# ---------------- creating and using ----------------

def test_first_sign_in_needs_the_code(client):
    enable_two_step(client)
    body = password_step(client)
    assert body["mfa_required"] and body["access_token"] is None


def test_the_code_alone_does_not_remember_the_device(client):
    secret, _ = enable_two_step(client)
    with_code(client, secret)
    assert COOKIE not in client.cookies and password_step(client)["mfa_required"]


def test_a_remembered_device_skips_the_code_for_seven_days_and_never_longer(client, db):
    _, h = enable_two_step(client)
    r = trust(client, h)
    header = r.headers["set-cookie"].lower()
    for part in ("httponly", "samesite=strict", "path=/api/v1", "max-age=604800"):
        assert part in header, header
    assert "secure" not in header  # http development

    raw = client.cookies[COOKIE]
    row = db.scalar(select(TrustedDevice))
    assert row.token_hash == hashlib.sha256(raw.encode()).hexdigest()
    assert raw not in r.text and raw not in str([getattr(row, c.name) for c in row.__table__.columns])
    expires = ensure_utc(row.expires_at)
    assert timedelta(days=6, hours=23) < expires - utcnow() <= timedelta(days=7)

    again = trusted_login(client)
    assert client.get(f"{API}/users", headers=again).status_code == 200
    db.refresh(row)
    assert row.last_used_at and ensure_utc(row.expires_at) == expires  # using it does not extend it
    assert "set-cookie" not in client.post(f"{API}/auth/login", json={"email": ADMIN, "password": PASSWORD}).headers


def test_production_cookie_is_secure(client, monkeypatch):
    _, h = enable_two_step(client)
    monkeypatch.setattr(get_settings(), "environment", "production")
    assert "secure" in trust(client, h).headers["set-cookie"].lower()


def test_the_cookie_alone_is_not_a_sign_in(client):
    _, h = enable_two_step(client)
    trust(client, h)
    assert client.get(f"{API}/users").status_code == 401
    r = client.post(f"{API}/auth/login", json={"email": ADMIN, "password": "wrong-password"})
    assert r.status_code == 401


def test_a_password_only_token_is_useless_without_the_cookie(client):
    _, h = enable_two_step(client)
    trust(client, h)
    token = trusted_login(client)
    client.cookies.clear()
    r = client.get(f"{API}/users", headers=token)
    assert r.status_code == 403 and r.json()["error"] == "mfa_required"


def test_only_a_fresh_two_step_session_can_add_a_device(client, db):
    _, h = enable_two_step(client)
    trust(client, h)
    trusted = trusted_login(client)
    for headers in (trusted, old_code_session(db)):
        r = client.post(DEVICES, headers=headers)
        assert r.status_code == 403 and r.json()["error"] == "step_up_required"


# ---------------- expiry, revocation, other people ----------------

def test_an_expired_device_needs_the_code_again(client, db):
    _, h = enable_two_step(client)
    trust(client, h)
    token = trusted_login(client)
    db.scalar(select(TrustedDevice)).expires_at = utcnow() - timedelta(seconds=1)
    db.commit()
    assert client.get(f"{API}/users", headers=token).status_code == 403  # also ends an open trusted session
    r = client.post(f"{API}/auth/login", json={"email": ADMIN, "password": PASSWORD})
    assert r.json()["mfa_required"] and f'{COOKIE}=""' in r.headers["set-cookie"]
    assert "auth.trusted_device_expired" in actions(db)


def test_a_revoked_device_needs_the_code_again_and_its_cookie_is_removed(client, db):
    _, h = enable_two_step(client)
    trust(client, h)
    raw = client.cookies[COOKIE]
    token = trusted_login(client)
    [device] = client.get(DEVICES, headers=h).json()
    assert device["current"] and device["description"] and device["expires_at"] and device["created_at"]
    assert client.delete(f"{DEVICES}/{device['id']}", headers=h).status_code == 204
    assert COOKIE not in client.cookies
    client.cookies.set(COOKIE, raw)  # somebody kept a copy
    assert client.get(f"{API}/users", headers=token).status_code == 403
    r = client.post(f"{API}/auth/login", json={"email": ADMIN, "password": PASSWORD})
    assert r.json()["mfa_required"] and f'{COOKIE}=""' in r.headers["set-cookie"]
    assert client.get(DEVICES, headers=h).json() == []
    assert {"auth.trusted_device_created", "auth.trusted_device_used", "auth.trusted_device_revoked",
            "auth.trusted_device_rejected"} <= set(actions(db))


def test_revoke_all(client, db):
    secret, h = enable_two_step(client)
    trust(client, h)
    client.cookies.clear()
    trust(client, with_code(client, secret))
    assert len(client.get(DEVICES, headers=h).json()) == 2
    assert client.post(f"{DEVICES}/revoke-all", headers=h).status_code == 204
    assert client.get(DEVICES, headers=h).json() == []
    assert password_step(client)["mfa_required"]
    assert "auth.trusted_devices_revoked_all" in actions(db)


def test_trusting_the_same_browser_again_replaces_the_old_record(client):
    secret, h = enable_two_step(client)
    trust(client, h)
    old = client.cookies[COOKIE]
    r = client.post(f"{API}/auth/mfa/verify", headers=trusted_login(client),
                    json={"code": security_service.totp_code(secret)})
    h2 = bearer(r.json()["access_token"])
    trust(client, h2)
    assert client.cookies[COOKIE] != old and len(client.get(DEVICES, headers=h2).json()) == 1


def test_a_device_belongs_to_one_admin(client, db):
    _, h = enable_two_step(client)
    second = "second.admin@studiotrack.demo"
    assert client.post(f"{API}/users", headers=h, json={"email": second, "full_name": "Second Admin",
                                                        "role": "admin", "password": "Second@Pass123"}).status_code == 201
    trust(client, h)
    mine = client.cookies[COOKIE]
    [device] = client.get(DEVICES, headers=h).json()

    client.cookies.clear()
    _, h2 = enable_two_step(client, second, "Second@Pass123")
    assert client.get(DEVICES, headers=h2).json() == []
    assert client.delete(f"{DEVICES}/{device['id']}", headers=h2).status_code == 404
    client.cookies.set(COOKIE, mine)  # the first admin's cookie in the second admin's sign-in
    assert password_step(client, second, "Second@Pass123")["mfa_required"]
    u = db.scalar(select(User).where(User.email == second))
    weak = bearer(create_access_token(u.id, "admin", u.token_version))
    assert client.get(f"{API}/users", headers=weak).status_code == 403


@pytest.mark.parametrize("forged", ["", "x", "0" * 43, "' OR 1=1 --", "hash"])
def test_a_forged_cookie_is_refused(client, db, forged):
    _, h = enable_two_step(client)
    trust(client, h)
    if forged == "hash":  # knowing the stored hash is not knowing the token
        forged = db.scalar(select(TrustedDevice.token_hash))
    client.cookies.clear()
    client.cookies.set(COOKIE, forged)
    assert password_step(client)["mfa_required"]


def test_request_parameters_cannot_claim_trust(client):
    enable_two_step(client)
    r = client.post(f"{API}/auth/login?trusted=true&remember_device=true",
                    json={"email": ADMIN, "password": PASSWORD, "trusted": True, "device_id": 1})
    assert r.json()["mfa_required"] and r.json()["access_token"] is None


def test_password_change_revokes(client, db):
    secret, h = enable_two_step(client)
    trust(client, h)
    r = client.post(f"{API}/auth/change-password", headers=h,
                    json={"current_password": PASSWORD, "new_password": "A-brand-new-password-7"})
    assert r.status_code == 200, r.text
    assert client.get(DEVICES, headers=bearer(r.json()["access_token"])).json() == []
    assert password_step(client, password="A-brand-new-password-7")["mfa_required"]
    assert "auth.trusted_devices_revoked_all" in actions(db)


def test_setting_up_two_step_again_revokes(client):
    _, h = enable_two_step(client)
    trust(client, h)
    secret = client.post(f"{API}/auth/mfa/setup", headers=h).json()["secret"]
    r = client.post(f"{API}/auth/mfa/enable", headers=h, json={"code": security_service.totp_code(secret)})
    assert client.get(DEVICES, headers=bearer(r.json()["access_token"])).json() == []
    assert password_step(client)["mfa_required"]


@pytest.mark.parametrize("change", ["reset_two_step", "deactivate", "remove_role", "reset_password"])
def test_changes_to_the_admin_account_revoke(client, db, change):
    _, h = enable_two_step(client)
    second = "second.admin@studiotrack.demo"
    made = client.post(f"{API}/users", headers=h, json={"email": second, "full_name": "Second Admin",
                                                        "role": "admin", "password": "Second@Pass123"}).json()
    client.cookies.clear()
    _, h2 = enable_two_step(client, second, "Second@Pass123")
    trust(client, h2)
    url = f"{API}/users/{made['id']}"
    calls = {"reset_two_step": ("POST", f"{url}/reset-two-step", None),
             "deactivate": ("POST", f"{url}/deactivate", None),
             "remove_role": ("PATCH", url, {"role": "team_lead"}),
             "reset_password": ("POST", f"{url}/reset-password", {"new_password": "Reset@Pass12345"})}
    method, path, body = calls[change]
    assert client.request(method, path, headers=h, json=body).status_code < 300
    db.expire_all()
    assert all(d.revoked_at for d in db.scalars(select(TrustedDevice).where(TrustedDevice.user_id == made["id"])))


def test_a_password_changed_some_other_way_still_ends_trust(client, db):
    _, h = enable_two_step(client)
    trust(client, h)
    db.scalar(select(User).where(User.email == ADMIN)).token_version += 1  # e.g. a maintenance script
    db.commit()
    assert password_step(client)["mfa_required"]


def test_the_admin_is_told_about_a_new_device_without_email(client, db):
    _, h = enable_two_step(client)
    trust(client, h)
    db.expire_all()
    [note] = db.scalars(select(Notification).where(Notification.event_type == "security_alert",
                                                   Notification.title.contains("trusted device")))
    assert note.user_id == uid(db, ADMIN) and client.cookies[COOKIE] not in note.message
    logs = db.scalars(select(AuditLog).where(AuditLog.action.like("auth.trusted%")))
    assert all(client.cookies[COOKIE] not in f"{a.before} {a.after}" for a in logs)


# ---------------- sensitive operations ----------------

def _sensitive(admin_id):
    return [
        ("POST", "/users", {"email": "n@studiotrack.demo", "full_name": "New Admin", "role": "admin",
                            "password": "Newadmin@12345"}),
        ("PATCH", f"/users/{admin_id}", {"job_title": "x"}),
        ("POST", f"/users/{admin_id}/reset-password", {"new_password": "Another@Pass123"}),
        ("POST", f"/users/{admin_id}/deactivate", None),
        ("POST", f"/users/{admin_id}/activate", None),
        ("POST", f"/users/{admin_id}/unlock", None),
        ("POST", f"/users/{admin_id}/reset-two-step", None),
        ("POST", f"/artists/{admin_id}/reset-password", None),
        ("PUT", "/admin/ai-settings/openai", {"api_key": "sk-test-1234567890abcd", "model": "m"}),
        ("POST", "/admin/ai-settings/test", {"provider": "openai", "model": "m"}),
        ("DELETE", "/admin/ai-settings/openai/key", None),
        ("POST", "/admin/ai-settings/openai/deactivate", None),
        ("PATCH", "/recipients/1", {"is_active": False}),
        ("POST", "/recipients", {"email": "boss@studiotrack.demo", "name": "Boss"}),
        ("POST", "/auth/change-password", {"current_password": PASSWORD, "new_password": "Something@Else123"}),
        ("POST", "/auth/mfa/setup", None),
        ("GET", "/backup", None),
    ]


@pytest.mark.parametrize("required", [True, False], ids=["two-step required", "two-step optional"])
def test_a_trusted_device_does_not_replace_the_code_for_sensitive_work(client, db, monkeypatch, required):
    monkeypatch.setattr(get_settings(), "admin_mfa_required", required)
    _, h = enable_two_step(client)
    trust(client, h)
    trusted = trusted_login(client)
    stale = old_code_session(db)
    admin_id = uid(db, ADMIN)
    promote = ("PATCH", f"/users/{uid(db, ARTIST)}", {"role": "admin"})
    for headers in (trusted, stale):
        for method, path, body in [*_sensitive(admin_id), promote]:
            r = client.request(method, API + path, headers=headers, json=body)
            # mfa/setup from a password-only session is refused even before freshness is considered
            assert r.status_code == 403, (method, path, r.status_code, r.text)
            assert r.json()["error"] in ("step_up_required", "mfa_required"), (path, r.json())


def test_ordinary_admin_work_needs_no_extra_code(client, db):
    _, h = enable_two_step(client)
    trust(client, h)
    trusted = trusted_login(client)
    for path in ("/users", "/teams", "/reports", "/activity", "/admin/ai-settings", "/recipients"):
        assert client.get(API + path, headers=trusted).status_code == 200, path
    artist = uid(db, ARTIST)
    assert client.patch(f"{API}/users/{artist}", headers=trusted, json={"job_title": "Animator"}).status_code == 200
    assert client.post(f"{API}/users/{artist}/unlock", headers=trusted).status_code == 200


@pytest.mark.parametrize("required", [True, False], ids=["two-step required", "two-step optional"])
def test_entering_the_code_in_a_trusted_session_unlocks_sensitive_work(client, db, monkeypatch, required):
    monkeypatch.setattr(get_settings(), "admin_mfa_required", required)
    secret, h = enable_two_step(client)
    trust(client, h)
    trusted = trusted_login(client)
    assert client.post(f"{API}/auth/mfa/verify", headers=trusted, json={"code": "000000"}).status_code == 422
    r = client.post(f"{API}/auth/mfa/verify", headers=trusted,
                    json={"code": security_service.totp_code(secret)})
    assert r.status_code == 200, r.text
    fresh = bearer(r.json()["access_token"])
    assert client.get(f"{API}/backup", headers=fresh).status_code == 200


def test_where_optional_an_admin_without_two_step_is_not_asked_for_a_code(client, db, monkeypatch):
    monkeypatch.setattr(get_settings(), "admin_mfa_required", False)
    h = login(client, ADMIN)
    assert client.get(f"{API}/backup", headers=h).status_code == 200
    assert client.post(f"{API}/recipients", headers=h,
                       json={"email": "boss@studiotrack.demo", "name": "Boss"}).status_code == 201
    assert client.put(f"{API}/admin/ai-settings/openai", headers=h,
                      json={"api_key": "sk-test-1234567890abcd", "model": "m"}).status_code == 200
    assert client.patch(f"{API}/users/{uid(db, ADMIN)}", headers=h, json={"job_title": "x"}).status_code == 200
    assert client.post(f"{API}/auth/change-password", headers=h, json={
        "current_password": PASSWORD, "new_password": "Something@Else123"}).status_code == 200


def test_setup_confirmation_cannot_be_used_to_guess_a_fresh_code(client):
    """Once two-step is on, only /auth/mfa/verify (which counts wrong codes) may turn a code into a session."""
    secret, h = enable_two_step(client)
    trust(client, h)
    trusted = trusted_login(client)
    for code in ("000000", security_service.totp_code(secret)):
        r = client.post(f"{API}/auth/mfa/enable", headers=trusted, json={"code": code})
        assert r.status_code == 422 and "access_token" not in r.json(), r.text
    assert client.get(f"{API}/backup", headers=trusted).json()["error"] == "step_up_required"


def test_wrong_codes_in_a_trusted_session_lock_the_account(client):
    _, h = enable_two_step(client)
    trust(client, h)
    trusted = trusted_login(client)
    seen = [client.post(f"{API}/auth/mfa/verify", headers=trusted, json={"code": "000000"}).status_code
            for _ in range(5)]
    assert seen[-1] == 429, seen


# ---------------- everyone else, lockout, concurrency ----------------

def test_leads_and_artists_sign_in_as_before(client):
    for email in (LEAD, ARTIST):
        body = password_step(client, email, password_for(email))
        assert body["access_token"] and not body["mfa_required"]
        h = bearer(body["access_token"])
        assert client.post(DEVICES, headers=h).status_code == 403
        assert client.get(DEVICES, headers=h).status_code == 403
        assert "set-cookie" not in client.post(f"{API}/auth/login",
                                               json={"email": email, "password": password_for(email)}).headers


def test_a_locked_account_stays_locked_on_a_trusted_device(client):
    _, h = enable_two_step(client)
    trust(client, h)
    for _ in range(5):
        client.post(f"{API}/auth/login", json={"email": ADMIN, "password": "wrong-password"})
    r = client.post(f"{API}/auth/login", json={"email": ADMIN, "password": PASSWORD})
    assert r.status_code == 429


def test_revoking_while_the_device_is_in_use(client):
    _, h = enable_two_step(client)
    trust(client, h)
    raw = client.cookies[COOKIE]
    trusted = trusted_login(client)

    def call(_):
        with TestClient(app, cookies={COOKIE: raw}) as c:
            return c.get(f"{API}/users", headers=trusted).status_code

    with ThreadPoolExecutor(max_workers=4) as pool:
        running = [pool.submit(call, i) for i in range(8)]
        assert client.post(f"{DEVICES}/revoke-all", headers=h).status_code == 204
        assert {f.result() for f in running} <= {200, 403}
    assert call(0) == 403


# ---------------- Supabase sign-in (production), all calls faked ----------------

SECRET = "test-supabase-jwt-secret-0123456789-abcdef"
SUB = "11111111-1111-1111-1111-111111111111"


@pytest.fixture
def supabase(monkeypatch, db):
    s = get_settings()
    monkeypatch.setattr(s, "auth_provider", "supabase")
    monkeypatch.setattr(s, "supabase_jwt_secret", SECRET)
    factors = [{"id": "factor-1", "factor_type": "totp", "status": "verified"}]
    calls = []

    def fake(method, path, **kw):
        calls.append((method, path))
        if path == f"/admin/users/{SUB}/factors":
            return list(factors)
        return {}

    monkeypatch.setattr(identity, "_request", fake)
    db.scalar(select(User).where(User.email == ADMIN)).auth_user_id = SUB
    db.commit()

    def token(*methods, age=0):
        now = int(time.time())
        claims = {"sub": SUB, "aud": "authenticated", "exp": now + 3600, "session_id": "s1",
                  "aal": "aal2" if "totp" in methods else "aal1",
                  "amr": [{"method": m, "timestamp": now - age} for m in methods]}
        return bearer(jwt.encode(claims, SECRET, algorithm="HS256"))

    return type("Fake", (), {"token": staticmethod(token), "factors": factors, "calls": calls})


def test_supabase_trusted_device(client, db, supabase):
    password_only = supabase.token("password")
    assert client.get(f"{API}/users", headers=password_only).status_code == 403
    assert client.post(f"{DEVICES}/resume", headers=password_only).json() == {"trusted": False}

    trust(client, supabase.token("password", "totp"))
    assert client.post(f"{DEVICES}/resume", headers=password_only).json() == {"trusted": True}
    assert client.get(f"{API}/users", headers=password_only).status_code == 200
    r = client.get(f"{API}/backup", headers=password_only)
    assert r.status_code == 403 and r.json()["error"] == "step_up_required"
    # a sign-in that did not use the password (magic link, recovery) is not helped by the cookie
    assert client.get(f"{API}/users", headers=supabase.token("otp")).status_code == 403

    old = supabase.token("password", "totp", age=3600)
    assert client.get(f"{API}/backup", headers=old).json()["error"] == "step_up_required"
    assert client.post(DEVICES, headers=old).status_code == 403


@pytest.mark.parametrize("factors", [[], [{"id": "factor-2", "factor_type": "totp", "status": "verified"}]])
def test_supabase_reset_or_new_authenticator_ends_trust(client, supabase, factors):
    trust(client, supabase.token("password", "totp"))
    supabase.factors[:] = factors
    trusted_devices.forget_factor_cache()
    assert client.get(f"{API}/users", headers=supabase.token("password")).status_code == 403


def test_supabase_unreachable_means_ask_for_the_code(client, supabase, monkeypatch):
    trust(client, supabase.token("password", "totp"))
    trusted_devices.forget_factor_cache()

    def down(*a, **kw):
        raise identity.IdentityError("unreachable")

    monkeypatch.setattr(identity, "_request", down)
    assert client.get(f"{API}/users", headers=supabase.token("password")).status_code == 403


def test_supabase_outage_does_not_open_sensitive_work(client, supabase, monkeypatch):
    old = supabase.token("password", "totp", age=3600)

    def down(*a, **kw):
        raise identity.IdentityError("unreachable")

    monkeypatch.setattr(identity, "_request", down)
    assert client.get(f"{API}/backup", headers=old).json()["error"] == "step_up_required"
    r = client.post(f"{API}/auth/change-password", headers=supabase.token("password"),
                    json={"current_password": "x", "new_password": "Something@Else123"})
    assert r.status_code == 403 and r.json()["error"] == "step_up_required"


@pytest.mark.parametrize("state", ["enrolled", "not enrolled", "unknown"])
def test_supabase_where_optional_follows_the_enrolled_factors(client, supabase, monkeypatch, state):
    monkeypatch.setattr(get_settings(), "admin_mfa_required", False)
    password_only = supabase.token("password")
    if state == "not enrolled":
        supabase.factors.clear()
    if state == "unknown":
        def down(*a, **kw):
            raise identity.IdentityError("unreachable")

        monkeypatch.setattr(identity, "_request", down)
    r = client.get(f"{API}/backup", headers=password_only)
    if state == "not enrolled":
        assert r.status_code == 200, r.text
    else:
        assert r.status_code == 403 and r.json()["error"] == "step_up_required", r.text
    assert client.get(f"{API}/backup", headers=supabase.token("password", "totp")).status_code == 200


# ---------------- turning two-step off (only where it is optional) ----------------

def test_two_step_cannot_be_turned_off_where_it_is_required(client):
    secret, h = enable_two_step(client)
    r = client.post(f"{API}/auth/mfa/disable", headers=h, json={"code": security_service.totp_code(secret)})
    assert r.status_code == 403
    assert password_step(client)["mfa_required"]
    assert client.get(f"{API}/meta/config", headers=h).json()["admin_mfa_required"] is True


def test_where_optional_it_can_be_turned_off_with_the_current_code(client, db, monkeypatch):
    secret, h = enable_two_step(client)
    trust(client, h)
    monkeypatch.setattr(get_settings(), "admin_mfa_required", False)
    assert client.post(f"{API}/auth/mfa/disable", headers=h, json={"code": "000000"}).status_code == 422
    r = client.post(f"{API}/auth/mfa/disable", headers=h, json={"code": security_service.totp_code(secret)})
    assert r.status_code == 200 and r.json()["user"]["mfa_enabled"] is False, r.text
    new = bearer(r.json()["access_token"])
    assert client.get(f"{API}/users", headers=new).status_code == 200
    assert client.get(f"{API}/auth/me", headers=h).status_code == 401  # other sessions end
    assert client.get(DEVICES, headers=new).json() == []
    assert not password_step(client)["mfa_required"]
    assert "auth.mfa_disabled" in actions(db)


def test_leads_cannot_call_it(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "admin_mfa_required", False)
    r = client.post(f"{API}/auth/mfa/disable", headers=login(client, LEAD), json={"code": "123456"})
    assert r.status_code == 403
