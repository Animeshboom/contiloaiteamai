"""The code can be deployed before migration 0018. Until then "Remember this device" is off, every admin
sign-in needs the authenticator code, and everything else works.
"""
import os
import shutil
import subprocess
from pathlib import Path

import pytest
from sqlalchemy import inspect

from app.core.config import get_settings
from app.core.database import engine
from app.models import TrustedDevice
from app.services import security_service, trusted_devices
from tests.conftest import ADMIN, ARTIST, LEAD, login, uid
from tests.test_trusted_devices import (
    API, COOKIE, DEVICES, PASSWORD, bearer, enable_two_step, password_step, trust, with_code,
)

SECOND = "second.admin@studiotrack.demo"


@pytest.fixture(autouse=True)
def _two_step_required(monkeypatch):
    monkeypatch.setattr(get_settings(), "admin_mfa_required", True)
    trusted_devices.forget_factor_cache()


def drop_table() -> None:
    TrustedDevice.__table__.drop(engine)


def table_exists() -> bool:
    return inspect(engine).has_table("trusted_devices")


def test_sign_in_needs_the_code_even_with_an_old_cookie(client):
    secret, h = enable_two_step(client)
    trust(client, h)
    token = bearer(client.post(f"{API}/auth/login/mfa", json={
        "mfa_token": password_step_without_cookie(client)["mfa_token"],
        "code": security_service.totp_code(secret)}).json()["access_token"])
    drop_table()
    body = password_step(client)
    assert body["mfa_required"] and body["access_token"] is None
    assert client.get(f"{API}/users", headers=with_code(client, secret)).status_code == 200
    assert client.get(f"{API}/users", headers=token).status_code == 200  # a two-step session is unaffected
    assert not table_exists()  # nothing creates it behind the operator's back


def password_step_without_cookie(client) -> dict:
    raw = client.cookies[COOKIE]
    client.cookies.clear()
    body = password_step(client)
    client.cookies.set(COOKIE, raw)
    return body


def test_an_open_trusted_session_is_refused(client):
    _, h = enable_two_step(client)
    trust(client, h)
    trusted = bearer(password_step(client)["access_token"])
    drop_table()
    r = client.get(f"{API}/users", headers=trusted)
    assert r.status_code == 403 and r.json()["error"] == "mfa_required"
    assert client.post(f"{API}/auth/trusted-devices/resume", headers=trusted).json() == {"trusted": False}


def test_the_device_endpoints_say_no_without_failing(client):
    _, h = enable_two_step(client)
    drop_table()
    r = client.post(DEVICES, headers=h)
    assert r.status_code == 422 and "not available yet" in r.json()["detail"], r.text
    assert COOKIE not in client.cookies
    assert client.get(DEVICES, headers=h).json() == []
    assert client.delete(f"{DEVICES}/1", headers=h).status_code == 404
    assert client.post(f"{DEVICES}/revoke-all", headers=h).status_code == 204


@pytest.mark.parametrize("change", ["reset_two_step", "deactivate", "remove_role", "reset_password"])
def test_account_changes_still_work(client, change):
    _, h = enable_two_step(client)
    made = client.post(f"{API}/users", headers=h, json={"email": SECOND, "full_name": "Second Admin",
                                                        "role": "admin", "password": "Second@Pass123"}).json()
    drop_table()
    url = f"{API}/users/{made['id']}"
    calls = {"reset_two_step": ("POST", f"{url}/reset-two-step", None),
             "deactivate": ("POST", f"{url}/deactivate", None),
             "remove_role": ("PATCH", url, {"role": "team_lead"}),
             "reset_password": ("POST", f"{url}/reset-password", {"new_password": "Reset@Pass12345"})}
    method, path, body = calls[change]
    r = client.request(method, path, headers=h, json=body)
    assert r.status_code < 300, r.text


def test_an_admin_can_still_set_up_two_step_and_change_password(client):
    drop_table()
    _, h = enable_two_step(client)
    r = client.post(f"{API}/auth/change-password", headers=h,
                    json={"current_password": PASSWORD, "new_password": "A-brand-new-password-7"})
    assert r.status_code == 200, r.text
    assert password_step(client, password="A-brand-new-password-7")["mfa_required"]


def test_artist_password_reset_still_works(client, db):
    _, h = enable_two_step(client)
    artist_id = uid(db, ARTIST)
    db.rollback()  # an open read of users would make PostgreSQL's DROP TABLE wait for ever
    drop_table()
    r = client.post(f"{API}/artists/{artist_id}/reset-password", headers=h)
    assert r.status_code < 300, r.text


@pytest.mark.parametrize("email", [ADMIN, LEAD, ARTIST])
def test_everyday_pages_still_work(client, email):
    secret = None
    if email == ADMIN:
        secret, _ = enable_two_step(client)
    drop_table()
    h = with_code(client, secret) if secret else login(client, email)
    paths = ["/auth/me", "/projects", "/attendance/today", "/attendance/me", "/notifications", "/assignments"]
    if email != ARTIST:
        paths.append("/reports")  # artists have no reports page
    if email == ADMIN:
        paths += ["/users", "/teams", "/backup"]
    for path in paths:
        r = client.get(API + path, headers=h)
        assert r.status_code == 200, (path, r.status_code, r.text)


# ---------------- starting the container never changes a database ----------------

def run_entrypoint(tmp_path, **extra) -> list[str]:
    """Run docker-entrypoint.sh with stand-ins for alembic, python and uvicorn, and return what it called."""
    sh = shutil.which("sh")
    if not sh:
        pytest.skip("needs a POSIX shell")
    log = tmp_path / "calls.log"
    for name in ("alembic", "python", "uvicorn"):
        stub = tmp_path / name
        stub.write_bytes(f'#!/bin/sh\necho "{name} $*" >> "{log.as_posix()}"\n'.encode())
        stub.chmod(0o755)
    script = tmp_path / "entrypoint.sh"
    source = Path(__file__).resolve().parents[1] / "docker-entrypoint.sh"
    script.write_bytes(source.read_bytes().replace(b"\r", b""))  # as the Dockerfile does
    env = {k: v for k, v in os.environ.items()
           if k not in ("RUN_MIGRATIONS", "GMAIL_CREDENTIALS_JSON", "GMAIL_TOKEN_JSON")}
    env.update(extra, PATH=str(tmp_path) + os.pathsep + env["PATH"])
    r = subprocess.run([sh, str(script)], env=env, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    return log.read_text().splitlines()


@pytest.mark.parametrize("value", [None, "", "false", "1"])
def test_the_container_does_not_migrate_by_default(tmp_path, value):
    calls = run_entrypoint(tmp_path, **({} if value is None else {"RUN_MIGRATIONS": value}))
    assert not [c for c in calls if c.startswith("alembic")], calls
    assert any(c.startswith("uvicorn app.main:app") for c in calls)


def test_migrations_run_only_when_asked_for(tmp_path):
    assert "alembic upgrade head" in run_entrypoint(tmp_path, RUN_MIGRATIONS="true")


@pytest.mark.parametrize("environment", ["production", "Production", " production "])
def test_production_never_migrates_even_when_asked(tmp_path, environment):
    """docker-compose.yml sets RUN_MIGRATIONS for its own local database, also with APP_ENVIRONMENT=production."""
    calls = run_entrypoint(tmp_path, RUN_MIGRATIONS="true", ENVIRONMENT=environment)
    assert not [c for c in calls if c.startswith("alembic")], calls
    assert any(c.startswith("uvicorn app.main:app") for c in calls)
