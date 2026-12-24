"""Outside an explicit production or isolated-test context, only SQLite is used.

An address on localhost can be a tunnel to a real server, so no address makes PostgreSQL acceptable by
itself. Refused addresses are never connected to; offline Alembic runs only print SQL.
"""
import pytest

from app.core.config import postgres_context_problem
from tests.test_local_isolation import BACKEND, connect, folder, refused, run  # noqa: F401  (folder: fixture)

TUNNEL = "postgresql://postgres.ref:hunter2-pw@localhost:6543/postgres"
REMOTE = "postgresql://u:hunter2-pw@db.example.invalid:5432/postgres"
ISOLATED = "postgresql://u:hunter2-pw@localhost:5432/studiotrack_test"
OPT_IN = {"ENVIRONMENT": "test", "POSTGRES_TESTS": "isolated"}
PROD = {"ENVIRONMENT": "production"}


def alembic(*args, **env):
    return run(BACKEND, "-m", "alembic", *args, AUTH_PROVIDER="local", **env)


# ---------------- normal local use ----------------

@pytest.mark.parametrize("url", [TUNNEL, REMOTE, ISOLATED])
@pytest.mark.parametrize("environment", [None, "development", "test"])
def test_local_startup_refuses_postgres_even_from_the_shell(folder, url, environment):
    env = {"ENVIRONMENT": environment} if environment else {}
    assert refused(connect(folder, DATABASE_URL=url, **env))


@pytest.mark.parametrize("command", [["upgrade", "head"], ["current"], ["upgrade", "head", "--sql"]])
@pytest.mark.parametrize("url", [TUNNEL, REMOTE])
def test_local_alembic_refuses_a_tunnel_or_remote_database(url, command):
    done = alembic(*command, DATABASE_URL=url, ENVIRONMENT="development")
    assert refused(done), done.stderr[-800:]
    assert "Running upgrade" not in done.stderr


def test_with_no_configuration_nothing_is_connected_to(folder):
    assert refused(connect(folder))


# ---------------- production has to be asked for, in the environment ----------------

def test_a_dotenv_file_cannot_declare_the_production_context(folder):
    """The developer's .env says production; a tunnel URL in the shell must still be refused."""
    assert refused(connect(folder, dotenv="ENVIRONMENT=production\n", DATABASE_URL=TUNNEL))
    assert refused(connect(folder, dotenv=f"DATABASE_URL={TUNNEL}\n", ENVIRONMENT="production"))


def test_production_with_both_set_by_the_host_works(folder):
    assert connect(folder, DATABASE_URL=REMOTE, **PROD).returncode == 0
    assert alembic("upgrade", "head", "--sql", DATABASE_URL=REMOTE, **PROD).returncode == 0


# ---------------- isolated PostgreSQL tests ----------------

def test_an_explicit_isolated_test_database_is_accepted(folder):
    done = connect(folder, DATABASE_URL=ISOLATED, **OPT_IN)
    assert done.returncode == 0, done.stderr[-800:]
    offline = alembic("upgrade", "head", "--sql", DATABASE_URL=ISOLATED, **OPT_IN)
    assert offline.returncode == 0, offline.stderr[-800:]


@pytest.mark.parametrize("change", [
    {"POSTGRES_TESTS": ""}, {"POSTGRES_TESTS": "yes"}, {"ENVIRONMENT": "development"},
    {"DATABASE_URL": TUNNEL},                                                    # not the dedicated name
    {"DATABASE_URL": "postgresql://u:hunter2-pw@localhost/latest_contest"},      # merely contains "test"
    {"DATABASE_URL": "postgresql://u:hunter2-pw@db.example.invalid/studiotrack_test"},
])
def test_the_opt_in_needs_every_part(folder, change):
    assert refused(connect(folder, **{"DATABASE_URL": ISOLATED, **OPT_IN, **change}))


def test_the_opt_in_is_not_read_from_dotenv(folder):
    assert refused(connect(folder, dotenv="POSTGRES_TESTS=isolated\n", DATABASE_URL=ISOLATED, ENVIRONMENT="test"))


# ---------------- the Docker Compose stack ----------------

def test_the_compose_database_counts_only_inside_a_container(monkeypatch, tmp_path):
    from app.core import config

    url = "postgresql+psycopg://studiotrack:x@db:5432/studiotrack"
    monkeypatch.setattr(config, "_CONTAINER_MARKER", tmp_path / "absent")
    assert postgres_context_problem(url, production=False)
    (tmp_path / "dockerenv").write_text("")
    monkeypatch.setattr(config, "_CONTAINER_MARKER", tmp_path / "dockerenv")
    monkeypatch.delenv("POSTGRES_TESTS", raising=False)
    assert postgres_context_problem(url, production=False) is None
    assert postgres_context_problem(TUNNEL, production=False)


# ---------------- SQLite keeps working ----------------

def test_local_sqlite_startup_and_alembic_still_work(tmp_path):
    env = {"DATABASE_URL": f"sqlite:///{(tmp_path / 'fresh.db').as_posix()}", "ENVIRONMENT": "development"}
    created = run(BACKEND, "-m", "scripts.init_local_db", AUTH_PROVIDER="local", **env)
    assert created.returncode == 0, created.stderr[-800:]
    current = alembic("current", **env)
    assert current.returncode == 0 and "(head)" in current.stdout, current.stderr[-800:]
    assert alembic("upgrade", "head", **env).returncode == 0
