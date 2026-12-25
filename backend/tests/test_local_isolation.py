"""Local commands cannot reach production by accident.

Every subprocess either runs in an empty folder with its own fake .env, or is given DATABASE_URL explicitly,
so the developer's real .env never decides the target. Remote hosts use the reserved `.invalid` domain.
"""
import os
import subprocess
import sys
from pathlib import Path

import pytest
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from sqlalchemy import create_engine, text, inspect

from app.core.config import Settings
from app.core.database import Base

BACKEND = Path(__file__).resolve().parents[1]
REMOTE_DB = "postgresql://someone:hunter2-pw@db.example.invalid:5432/postgres"
SETTING_NAMES = {f.upper() for f in Settings.model_fields} | {"VERCEL", "VERCEL_ENV", "TEST_DATABASE_URL", "POSTGRES_TESTS"}


def run(cwd, *args, dotenv: str | None = None, **env):
    if dotenv is not None:
        (Path(cwd) / ".env").write_text(dotenv, encoding="utf-8")
    clean = {k: v for k, v in os.environ.items() if k.upper() not in SETTING_NAMES}
    return subprocess.run([sys.executable, *args], cwd=cwd, capture_output=True, text=True, timeout=120,
                          env={**clean, "PYTHONPATH": str(BACKEND), **env})


@pytest.fixture
def folder(tmp_path):
    inner = tmp_path / "work"  # so that "../.env" is inside the temporary folder too
    inner.mkdir()
    return inner


def connect(folder, **kwargs):
    return run(folder, "-c", "import app.core.database", **kwargs)


def refused(done) -> bool:
    return done.returncode != 0 and "Refusing" in done.stderr and "hunter2-pw" not in done.stderr + done.stdout


# ---------------- a .env file cannot select something remote ----------------

@pytest.mark.parametrize("url", [REMOTE_DB, "postgresql://u:hunter2-pw@localhost/x?host=db.example.invalid"])
def test_a_remote_database_in_a_dotenv_file_is_refused(folder, url):
    assert refused(connect(folder, dotenv=f"DATABASE_URL={url}\n"))


def test_the_last_line_wins_and_is_still_checked(folder):
    assert refused(connect(folder, dotenv=f"DATABASE_URL=sqlite:///a.db\nDATABASE_URL={REMOTE_DB}\n"))


SUPABASE_DOTENV = ("AUTH_PROVIDER=supabase\nSUPABASE_URL=https://abc.supabase.invalid\n"
                   "SUPABASE_SERVICE_ROLE_KEY=not-a-real-key\n")


@pytest.mark.parametrize("code", [
    "import app.main",
    "from app.services import identity; identity._admin_headers()",  # every account create/change/delete
])
def test_a_remote_supabase_project_in_a_dotenv_file_is_refused(folder, code):
    done = run(folder, "-c", code, dotenv=SUPABASE_DOTENV, DATABASE_URL="sqlite:///a.db")
    assert done.returncode != 0 and "Refusing to use the remote service in SUPABASE_URL" in done.stderr


def test_a_sqlite_database_in_a_dotenv_file_works(folder):
    done = connect(folder, dotenv="DATABASE_URL=sqlite:///a.db\n")
    assert done.returncode == 0, done.stderr[-1500:]


def test_a_host_that_sets_the_variables_itself_is_unaffected(folder):
    """Vercel, Render, Docker and CI pass settings as environment variables."""
    done = connect(folder, DATABASE_URL=REMOTE_DB, ENVIRONMENT="production", AUTH_PROVIDER="supabase",
                   SUPABASE_URL="https://abc.supabase.invalid")
    assert done.returncode == 0, done.stderr[-1500:]


def test_with_no_configuration_the_target_is_local(folder):
    done = run(folder, "-c", "from app.core.config import Settings, is_local_url as ok;"
                             "raise SystemExit(0 if ok(Settings().database_url) else 1)")
    assert done.returncode == 0


def test_blank_supabase_values_switch_off_the_ones_in_dotenv(folder):
    """run_local.ps1 passes a space: Windows PowerShell drops variables that are set to nothing."""
    done = run(folder, "-c", "from app.core.config import Settings; s = Settings();"
                             "raise SystemExit(0 if not (s.supabase_url or s.supabase_service_role_key) else 1)",
               dotenv="SUPABASE_URL=https://abc.supabase.invalid\nSUPABASE_SERVICE_ROLE_KEY=not-a-real-key\n",
               SUPABASE_URL=" ", SUPABASE_SERVICE_ROLE_KEY=" ")
    assert done.returncode == 0, done.stderr[-1500:]


# ---------------- demo data, tests, migrations ----------------

@pytest.mark.parametrize("env", [{"DATABASE_URL": REMOTE_DB},
                                 {"DATABASE_URL": "sqlite:///a.db", "ENVIRONMENT": "production"}])
def test_demo_seeding_refuses_anything_but_a_local_development_database(folder, env):
    done = run(folder, "-m", "scripts.seed_demo", **env)
    assert refused(done), done.stderr[-1500:]


def test_the_test_suite_refuses_to_wipe_a_remote_database(folder):
    done = run(folder, "-c", "import tests.conftest", TEST_DATABASE_URL=REMOTE_DB)
    assert refused(done), done.stderr[-1500:]


@pytest.mark.parametrize("url, label", [
    (REMOTE_DB, "REMOTE server"), ("postgresql://u:hunter2-pw@localhost:5432/studiotrack", "this computer")])
def test_alembic_says_which_database_it_will_change(url, label):
    done = run(BACKEND, "-m", "alembic", "upgrade", "head", "--sql", DATABASE_URL=url, ENVIRONMENT="production",
               AUTH_PROVIDER="local")
    assert done.returncode == 0, done.stderr[-1500:]
    assert "Alembic target" in done.stderr and label in done.stderr
    assert "hunter2-pw" not in done.stderr and "Alembic target" not in done.stdout


@pytest.mark.parametrize("revision", ["a6c3d4e5f782", "b7d4e5f6a893"])
def test_an_existing_local_database_is_brought_up_to_date_without_losing_data(tmp_path, revision):
    url = f"sqlite:///{(tmp_path / 'old.db').as_posix()}"
    old = create_engine(url)
    newer = {"trusted_devices", "project_banners", "user_avatars", "user_two_step", "studio_security", "two_step_backup_codes", "two_step_resets"}  # later migrations
    Base.metadata.create_all(old, tables=[t for t in Base.metadata.sorted_tables if t.name not in newer])
    with old.begin() as c:
        c.execute(text("CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL)"))
        c.execute(text("INSERT INTO alembic_version VALUES (:r)"), {"r": revision})
        c.execute(Base.metadata.tables["teams"].insert().values(name="Keep me", department="x", description=""))
    done = run(BACKEND, "-m", "scripts.init_local_db", DATABASE_URL=url, ENVIRONMENT="development")
    assert done.returncode == 0, done.stdout + done.stderr[-1500:]
    with old.connect() as c:
        assert MigrationContext.configure(c).get_current_revision() == "e0a7b8c9d136"
        assert all(inspect(old).has_table(t) for t in newer)
        assert c.execute(text("SELECT name FROM teams")).scalar_one() == "Keep me"
    old.dispose()
