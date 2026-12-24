"""A host name is not proof of which database answers (a localhost tunnel looks local), and some PostgreSQL
settings do not name a server at all. These tests need no database server: addresses are only examined, and
the only databases opened are throwaway SQLite files.
"""
import os
import sqlite3

import pytest

from app.core.config import database_ambiguity, is_local_url
from tests.safety import MARKER, tables_problem, url_problem
from tests.test_local_isolation import BACKEND, connect, folder, refused, run  # noqa: F401  (folder: fixture)

PG_VARIABLES = ["PGHOST", "PGHOSTADDR", "PGPORT", "PGDATABASE", "PGSERVICE", "PGSERVICEFILE", "PGSYSCONFDIR"]
CI = "postgresql+psycopg://postgres:x@localhost:5432/studiotrack_test"
AMBIGUOUS = [
    "postgresql:///postgres",                                 # PGHOST or the default socket decides
    "postgresql:///?service=prod",
    "postgresql://u:hunter2-pw@localhost/x?service=prod",
    "postgresql://u:hunter2-pw@localhost/x?hostaddr=10.0.0.9",
]


@pytest.fixture(autouse=True)
def _opted_in_without_pg_variables(monkeypatch):
    monkeypatch.setenv("POSTGRES_TESTS", "isolated")
    for name in PG_VARIABLES:
        monkeypatch.delenv(name, raising=False)


# ---------------- ambiguous configurations ----------------

@pytest.mark.parametrize("url", AMBIGUOUS)
def test_an_address_that_does_not_name_its_server_is_ambiguous_and_not_local(url):
    reason = database_ambiguity(url)
    assert reason and "hunter2-pw" not in reason
    assert not is_local_url(url)


@pytest.mark.parametrize("name", ["PGHOSTADDR", "PGSERVICE", "PGSERVICEFILE"])
def test_environment_overrides_of_the_server_make_an_address_ambiguous(monkeypatch, name):
    monkeypatch.setenv(name, "anything")
    assert database_ambiguity(CI) and not is_local_url(CI)


@pytest.mark.parametrize("url", ["sqlite:///a.db", CI, "postgresql://u:p@db.example.invalid/x?sslmode=require",
                                 "postgresql:///x?host=/cloudsql/project:region:instance"])
def test_ordinary_addresses_are_not_ambiguous(url):
    assert database_ambiguity(url) is None


@pytest.mark.parametrize("url", AMBIGUOUS[:3])
def test_the_app_will_not_use_an_ambiguous_address_however_it_was_set(folder, url):
    assert refused(connect(folder, DATABASE_URL=url))


# ---------------- what the destructive tests may point at ----------------

@pytest.mark.parametrize("url", [
    "postgresql://postgres.ref:hunter2-pw@localhost:6543/postgres",   # tunnel to a hosted project
    "postgresql://u:hunter2-pw@127.0.0.1:5432/studiotrack",           # not named as a test database
    "postgresql://u:hunter2-pw@db:5432/studiotrack_test",
    "postgresql://u:hunter2-pw@db.example.invalid/studiotrack_test",
    "postgresql://u:hunter2-pw@localhost/studiotrack_test?sslmode=require",
    "postgresql://u:hunter2-pw@localhost/studiotrack_test?host=db.example.invalid",
    "postgresql://u:hunter2-pw@localhost/studiotrack_test?dbname=postgres",
    "postgresql:///studiotrack_test",
    "postgresql://u:hunter2-pw@localhost,db.example.invalid/studiotrack_test",
    "mysql://u:hunter2-pw@localhost/studiotrack_test",
    "not a url",
])
def test_unverifiable_test_databases_are_refused(url):
    reason = url_problem(url)
    assert reason and "hunter2-pw" not in reason


@pytest.mark.parametrize("name", PG_VARIABLES)
def test_any_pg_override_blocks_postgres_tests(monkeypatch, name):
    monkeypatch.setenv(name, "anything")
    assert name in url_problem(CI)


@pytest.mark.parametrize("url", [None, "", "sqlite:///a.db", CI,
                                 "postgresql+psycopg://studiotrack:x@localhost:5434/studiotrack_test"])
def test_the_ci_and_readme_test_databases_are_allowed(url):
    assert url_problem(url) is None


def test_only_an_empty_database_or_one_the_tests_made_may_be_wiped():
    assert tables_problem([]) is None
    assert tables_problem([MARKER, "users"]) is None
    assert tables_problem(["users"])
    assert tables_problem(["alembic_version"])


def test_the_suite_stops_at_a_tunnel_style_address(folder):
    done = run(folder, "-c", "import tests.conftest",
               TEST_DATABASE_URL="postgresql://postgres.ref:hunter2-pw@localhost:1/postgres")
    assert refused(done), done.stderr[-1500:]


def test_the_suite_does_not_wipe_a_database_it_did_not_create(tmp_path):
    """The URL looks acceptable; what is inside the database gives it away."""
    path = tmp_path / "real_data.db"
    with sqlite3.connect(path) as c:
        c.execute("CREATE TABLE teams (name TEXT)")
        c.execute("INSERT INTO teams VALUES ('Keep me')")
    done = run(BACKEND, "-m", "pytest", "-p", "no:cacheprovider", "-q",
               "tests/test_foundation.py::test_cors_allows_frontend_origin",
               TEST_DATABASE_URL=f"sqlite:///{path.as_posix()}")
    assert done.returncode != 0 and "did not create" in done.stdout + done.stderr
    with sqlite3.connect(path) as c:
        assert c.execute("SELECT name FROM teams").fetchall() == [("Keep me",)]


# ---------------- demo data is SQLite only ----------------

def test_demo_seeding_refuses_postgres_even_on_localhost(folder):
    done = run(folder, "-m", "scripts.seed_demo", ENVIRONMENT="development",
               DATABASE_URL="postgresql://postgres.ref:hunter2-pw@localhost:1/postgres")
    assert refused(done), done.stderr[-1500:]


def test_demo_seeding_still_works_on_sqlite(folder):
    env = {"DATABASE_URL": f"sqlite:///{(folder / 'local.db').as_posix()}", "ENVIRONMENT": "development"}
    create = "from app.core.database import Base, engine; import app.models; Base.metadata.create_all(engine)"
    assert run(folder, "-c", create, **env).returncode == 0
    done = run(folder, "-m", "scripts.seed_demo", **env)
    assert done.returncode == 0, done.stderr[-1500:]
    with sqlite3.connect(folder / "local.db") as c:
        assert c.execute("SELECT count(*) FROM users").fetchone()[0] > 0
