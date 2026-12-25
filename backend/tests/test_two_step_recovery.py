"""Backup codes, lost-phone recovery, and sessions that a password alone must not end."""
import time
from concurrent.futures import ThreadPoolExecutor

import jwt
import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.core.database import SessionLocal
from app.models import TwoStepBackupCode, TwoStepReset, User
from app.services import identity, security_service, two_step, two_step_recovery
from tests.conftest import ADMIN, ARTIST, LEAD, login, password_for, uid
from tests.test_trusted_devices import DEVICES, SUB, supabase, trust  # noqa: F401 (fixture)
from tests.test_two_step_settings import (  # noqa: F401 (fixture)
    API, EVERY_ROLE, MINE, _as_in_production, bearer, enrol, password_step, set_policy, turn_off, with_code, works,
)

CODES = f"{API}/security/backup-codes"
RECOVER = f"{API}/security/recover"


def codes_for(client, headers):
    r = client.post(CODES, headers=headers)
    assert r.status_code == 200, r.text
    return r.json()["codes"]


def recover(client, email, code, password=None, ticket=None):
    ticket = ticket or password_step(client, email)["mfa_token"]
    return client.post(RECOVER, json={"code": code, "password": password or password_for(email), "mfa_token": ticket})


def alive(client, headers) -> bool:
    return client.get(f"{API}/auth/me", headers=headers).status_code == 200


# ---------------- backup codes ----------------

@pytest.mark.parametrize("email", EVERY_ROLE)
def test_backup_codes_are_shown_once_and_only_hashes_are_kept(client, db, email):
    _, h = enrol(client, email)
    codes = codes_for(client, h)
    assert len(codes) == len(set(codes)) == 10
    stored = db.scalars(select(TwoStepBackupCode.code_hash)).all()
    assert len(stored) == 10 and all(len(x) == 64 for x in stored)
    assert not (set(codes) | {c.replace("-", "") for c in codes}) & set(stored)
    assert client.get(CODES, headers=h).json() == {"remaining": 10}
    codes_for(client, h)  # new ones replace the old
    assert len(db.scalars(select(TwoStepBackupCode.id)).all()) == 10
    assert recover(client, email, codes[0]).status_code == 422


def test_a_password_only_or_stale_session_cannot_make_codes(client, db):
    enrol(client, ARTIST)
    assert turn_off(client, with_code(client, ARTIST, _secret(db, ARTIST)), ARTIST).status_code == 200
    r = client.post(CODES, headers=login(client, ARTIST))
    assert r.status_code == 403 and r.json()["error"] == "step_up_required"
    assert client.post(CODES, headers=login(client, LEAD)).status_code == 422  # no authenticator
    assert client.post(CODES).status_code == 401 and client.get(CODES).status_code == 401


def _secret(db, email):
    db.expire_all()
    user = db.scalar(select(User).where(User.email == email))
    return security_service.decrypt_secret(user.totp_secret)


@pytest.mark.parametrize("email", EVERY_ROLE)
def test_a_backup_code_removes_the_authenticator_and_every_session(client, db, email):
    _, h = enrol(client, email)
    code = codes_for(client, h)[3]
    r = recover(client, email, code.lower().replace("-", " "))
    assert r.status_code == 204, r.text
    assert not alive(client, h)  # the old session ended
    body = password_step(client, email)
    assert not body["mfa_required"]  # nothing to type: the authenticator is gone
    fresh = bearer(body["access_token"])
    assert works(client, fresh) is False  # but two-step still applies: a new one must be set up
    _, again = enrol_from(client, fresh)
    assert works(client, again) is True
    assert client.get(CODES, headers=again).json() == {"remaining": 0}
    assert recover(client, email, code).status_code == 422  # spent


def enrol_from(client, headers):
    secret = client.post(f"{API}/auth/mfa/setup", headers=headers).json()["secret"]
    r = client.post(f"{API}/auth/mfa/enable", headers=headers, json={"code": security_service.totp_code(secret)})
    assert r.status_code == 200, r.text
    return secret, bearer(r.json()["access_token"])


def test_recovery_needs_the_password_the_code_and_a_password_step(client, db):
    _, h = enrol(client, LEAD)
    code = codes_for(client, h)[0]
    assert recover(client, LEAD, code, password="Wrong@12345").status_code == 422
    assert recover(client, LEAD, "AAAA-BBBB-CCCC-DDDD").status_code == 422
    assert client.post(RECOVER, json={"code": code, "password": password_for(LEAD)}).status_code == 401
    assert client.post(RECOVER, headers=h, json={"code": code, "password": password_for(LEAD)}).status_code == 401
    assert alive(client, h) and client.get(CODES, headers=h).json() == {"remaining": 10}


def test_guessing_backup_codes_locks_the_account(client):
    _, h = enrol(client, ARTIST)
    codes = codes_for(client, h)
    ticket = password_step(client, ARTIST)["mfa_token"]
    for _ in range(5):
        recover(client, ARTIST, "AAAA-BBBB-CCCC-DDDD", ticket=ticket)
    assert recover(client, ARTIST, codes[0], ticket=ticket).status_code == 429
    assert alive(client, h)  # locking sign-in ends no session


def test_one_code_cannot_be_used_twice_at_once(client, db):
    _, h = enrol(client, ARTIST)
    code = codes_for(client, h)[0]
    user_id = uid(db, ARTIST)

    def claim(_):
        with SessionLocal() as s:
            return two_step_recovery.claim_code(s, s.get(User, user_id), code)

    with ThreadPoolExecutor(8) as pool:
        assert sorted(pool.map(claim, range(8))).count(True) == 1


def test_before_the_migration_there_are_no_backup_codes(client, db, monkeypatch):
    h = login(client, ADMIN)
    monkeypatch.setattr(two_step, "available", lambda db: False)
    assert client.get(CODES, headers=h).json() == {"remaining": 0}
    assert client.post(CODES, headers=h).status_code == 422


# ---------------- an admin resetting somebody else ----------------

@pytest.mark.parametrize("email", [LEAD, ARTIST])
def test_admin_reset_removes_the_authenticator_sessions_and_password(client, db, email):
    _, theirs = enrol(client, email)
    codes_for(client, theirs)
    _, boss = enrol(client, ADMIN)
    r = client.post(f"{API}/users/{uid(db, email)}/reset-two-step", headers=boss)
    assert r.status_code == 200, r.text
    temporary = r.json()["password"]
    assert not alive(client, theirs)
    assert client.post(f"{API}/auth/login", json={"email": email, "password": password_for(email)}).status_code == 401
    body = client.post(f"{API}/auth/login", json={"email": email, "password": temporary}).json()
    assert not body["mfa_required"] and works(client, bearer(body["access_token"])) is False
    assert db.scalars(select(TwoStepBackupCode.id)).all() == []


def test_only_an_admin_with_a_fresh_code_resets_and_never_themselves(client, db):
    _, boss = enrol(client, ADMIN)
    _, lead = enrol(client, LEAD)
    assert client.post(f"{API}/users/{uid(db, ARTIST)}/reset-two-step", headers=lead).status_code == 403
    assert client.post(f"{API}/users/{uid(db, ADMIN)}/reset-two-step", headers=boss).status_code == 422
    assert client.post(f"{API}/users/{uid(db, ARTIST)}/reset-two-step").status_code == 401


# ---------------- sessions ----------------

def test_a_password_alone_or_a_wrong_code_ends_no_session(client):
    secret, first = enrol(client, ARTIST)
    ticket = password_step(client, ARTIST)["mfa_token"]
    assert works(client, first)
    r = client.post(f"{API}/auth/login/mfa", json={"mfa_token": ticket, "code": "000000"})
    assert r.status_code == 401 and works(client, first)
    second = with_code(client, ARTIST, secret)
    assert works(client, second) and not alive(client, first)  # one device, once both steps passed


def test_a_password_only_sign_in_waiting_for_setup_ends_no_session(client, db):
    _, boss = enrol(client, ADMIN)
    old = login(client, ARTIST)
    assert set_policy(client, boss, True).status_code == 200
    newer = login(client, ARTIST)
    assert alive(client, old) and alive(client, newer)  # neither may work yet, and neither is thrown out
    assert works(client, newer) is False


def test_with_two_step_off_the_newest_sign_in_still_wins(client):
    old = login(client, ARTIST)
    login(client, ARTIST)
    assert not alive(client, old)


def test_a_changed_password_ends_other_sessions_and_needs_the_code(client):
    secret, h = enrol(client, LEAD)
    other = with_code(client, LEAD, secret)
    r = client.post(f"{API}/auth/change-password", headers=h,
                    json={"current_password": password_for(LEAD), "new_password": "Another@Pass123"})
    assert r.status_code == 200, r.text
    assert not alive(client, other) and alive(client, bearer(r.json()["access_token"]))


def test_an_expired_token_is_refused(client, db):
    s = get_settings()
    old = jwt.encode({"sub": str(uid(db, ARTIST)), "tv": 0, "aal": "aal2", "exp": int(time.time()) - 1},
                     s.jwt_secret_key, algorithm=s.jwt_algorithm)
    assert client.get(f"{API}/auth/me", headers=bearer(old)).status_code == 401


# ---------------- Supabase sign-in, calls faked (the real server: test_supabase_live.py) ----------------

@pytest.fixture
def faked(supabase, monkeypatch):
    calls = []

    def fake(method, path, **kw):
        calls.append((method, path))
        if path == f"/admin/users/{SUB}/factors":
            return list(supabase.factors)
        if method == "DELETE":
            supabase.factors.clear()
        return {}

    monkeypatch.setattr(identity, "_request", fake)
    monkeypatch.setattr(identity, "password_is_correct", lambda e, p: p == "right-password")
    return supabase, calls


def test_supabase_recovery_removes_the_factor_sets_the_password_and_refuses_old_tokens(client, db, faked):
    supabase, calls = faked
    old = supabase.token("password", "totp", age=60)
    code = codes_for(client, old)[0]
    r = client.post(RECOVER, headers=supabase.token("password"), json={"code": code, "password": "right-password"})
    assert r.status_code == 204, r.text
    assert ("DELETE", f"/admin/users/{SUB}/factors/factor-1") in calls
    assert ("PUT", f"/admin/users/{SUB}") in calls
    assert client.get(f"{API}/auth/me", headers=old).status_code == 401
    assert db.scalar(select(TwoStepReset.valid_from)) is not None


def test_supabase_failure_keeps_the_code_usable(client, db, faked, monkeypatch):
    supabase, _ = faked
    code = codes_for(client, supabase.token("password", "totp"))[0]

    def down(method, path, **kw):
        raise identity.IdentityError("unreachable")

    monkeypatch.setattr(identity, "_request", down)
    r = client.post(RECOVER, headers=supabase.token("password"), json={"code": code, "password": "right-password"})
    assert r.status_code == 422 and "Try again" in r.json()["detail"]
    db.expire_all()
    assert db.scalars(select(TwoStepBackupCode).where(TwoStepBackupCode.used_at.is_not(None))).all() == []


def test_supabase_recovery_needs_a_password_sign_in(client, faked):
    supabase, calls = faked
    r = client.post(RECOVER, headers=supabase.token("otp"), json={"code": "AAAA-BBBB", "password": "right-password"})
    assert r.status_code == 403
    assert client.post(RECOVER, json={"code": "AAAA-BBBB", "password": "x"}).status_code == 401
