"""The app refuses to start with an unsafe production configuration, and trusts no web origin by default."""
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from app.core.config import Settings
from tests.conftest import ADMIN, password_for

BACKEND = Path(__file__).resolve().parents[1]
SAFE = dict(environment="production", jwt_secret_key="x" * 48, email_approval_secret="y" * 48,
            database_url="postgresql+psycopg://u:p@db:5432/studiotrack", auth_provider="local",
            admin_mfa_required=True, cors_origins=["https://studiotrack.example.com"], cors_origin_regex=None,
            email_enabled=False)


def problems(**changes) -> str:
    return " | ".join(Settings(_env_file=None, **{**SAFE, **changes}).startup_problems())


@pytest.fixture(autouse=True)
def _not_on_vercel(monkeypatch):
    for name in ("VERCEL", "VERCEL_ENV"):
        monkeypatch.delenv(name, raising=False)


def test_a_safe_production_configuration_starts():
    assert problems() == ""


@pytest.mark.parametrize("value", ["prod", "staging", "", "productoin"])
def test_an_unknown_environment_name_is_refused_not_treated_as_development(value):
    assert "ENVIRONMENT" in problems(environment=value)


def test_the_environment_name_is_not_case_or_space_sensitive():
    assert Settings(_env_file=None, **{**SAFE, "environment": " Production "}).is_production


@pytest.mark.parametrize("vercel_env", ["production", "preview", None])
def test_a_vercel_deployment_must_run_in_production_mode(monkeypatch, vercel_env):
    monkeypatch.setenv("VERCEL", "1")
    if vercel_env:
        monkeypatch.setenv("VERCEL_ENV", vercel_env)
    assert "ENVIRONMENT" in problems(environment="development")
    assert problems() == ""


def test_local_development_and_vercel_dev_still_start(monkeypatch):
    weak = dict(environment="development", jwt_secret_key="dev-only-change-me-0123456789abcdefgh",
                database_url="sqlite:///local.db", cors_origins=["http://localhost:5173"], admin_mfa_required=False)
    assert problems(**weak) == ""
    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.setenv("VERCEL_ENV", "development")
    assert problems(**weak) == ""


def test_production_refuses_sqlite_and_admins_without_two_step():
    assert "DATABASE_URL" in problems(database_url="sqlite:///local_run.db")
    assert "ADMIN_MFA_REQUIRED" in problems(admin_mfa_required=False)


@pytest.mark.parametrize("regex", [
    r"^https://.*\.vercel\.app$", r".*", r"https?://.*", r"^https://[a-z0-9-]+\.pages\.dev$",
    r"https://.*\.onrender\.com", r"(unclosed",
])
def test_production_refuses_an_origin_pattern_that_lets_strangers_in(regex):
    assert "CORS_ORIGIN_REGEX" in problems(cors_origin_regex=regex)


@pytest.mark.parametrize("regex", ["", r"^https://[a-z0-9-]+\.studiotrack-ai\.pages\.dev$",
                                   r"^https://studiotrack-[a-z0-9]+-contiloe\.vercel\.app$"])
def test_production_accepts_an_origin_pattern_tied_to_this_project(regex):
    assert problems(cors_origin_regex=regex) == ""


def test_no_origin_pattern_is_trusted_by_default(monkeypatch):
    monkeypatch.delenv("CORS_ORIGIN_REGEX", raising=False)
    assert Settings(_env_file=None).cors_origin_regex is None


def test_the_api_does_not_allow_another_vercel_site(client):
    preflight = {"Access-Control-Request-Method": "POST"}
    r = client.options("/api/v1/auth/login", headers={"Origin": "https://someone-else.vercel.app", **preflight})
    assert "access-control-allow-origin" not in r.headers
    # The website calling its own domain (how the Vercel rewrites work) needs no CORS entry.
    r = client.post("/api/v1/auth/login", headers={"Origin": "https://someone-else.vercel.app"},
                    json={"email": ADMIN, "password": password_for(ADMIN)})
    assert r.status_code == 200


# ---------------- the real start-up, in a fresh process ----------------

def start_app(tmp_path, **env):
    """Import the app the way a server does. Run from an empty folder so no .env file is read."""
    base = {k: v for k, v in os.environ.items()
            if k.upper() not in {f.upper() for f in Settings.model_fields} | {"VERCEL", "VERCEL_ENV"}}
    return subprocess.run([sys.executable, "-c", "import app.main"], cwd=tmp_path, capture_output=True, text=True,
                          env={**base, "PYTHONPATH": str(BACKEND), **env})


GOOD_ENV = dict(ENVIRONMENT="production", JWT_SECRET_KEY="q7" * 24, EMAIL_APPROVAL_SECRET="z3" * 24,
                DATABASE_URL="postgresql://u:hunter2-pw@127.0.0.1:1/none",
                CORS_ORIGINS='["https://studiotrack.example.com"]', VERCEL="1", VERCEL_ENV="production")


def test_start_up_succeeds_with_a_safe_configuration(tmp_path):
    done = start_app(tmp_path, **GOOD_ENV)
    assert done.returncode == 0, done.stderr[-2000:]


@pytest.mark.parametrize("change", [{"ENVIRONMENT": "development"}, {"ENVIRONMENT": "prod"},
                                    {"CORS_ORIGIN_REGEX": r"^https://.*\.vercel\.app$"}])
def test_start_up_is_refused_and_prints_no_values(tmp_path, change):
    done = start_app(tmp_path, **{**GOOD_ENV, **change})
    assert done.returncode != 0 and "Refusing to" in done.stderr
    for value in (GOOD_ENV["JWT_SECRET_KEY"], GOOD_ENV["EMAIL_APPROVAL_SECRET"], "hunter2-pw"):
        assert value not in done.stderr + done.stdout


def test_production_refuses_the_local_only_values_written_in_run_local():
    script = (BACKEND.parent / "run_local.ps1").read_text(encoding="utf-8")
    values = dict(re.findall(r'^\$env:(JWT_SECRET_KEY|EMAIL_APPROVAL_SECRET) = "([^"]+)"', script, re.M))
    assert len(values) == 2
    for name, value in values.items():
        for written in (value, value.upper()):
            found = problems(**{name.lower(): written})
            assert name in found and written not in found
