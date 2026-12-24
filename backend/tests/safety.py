"""Guards for the destructive test suite, which deletes every table before each test."""
from sqlalchemy import inspect, text
from sqlalchemy.engine import make_url

from app.core.config import postgres_test_problem

MARKER = "studiotrack_disposable_test_database"


def url_problem(url: str | None) -> str | None:
    """Why TEST_DATABASE_URL is not acceptable. Checks the text only; the message never repeats a value."""
    if not url:
        return None
    try:
        backend = make_url(url).get_backend_name()
    except Exception:  # noqa: BLE001
        return "TEST_DATABASE_URL is not a database URL"
    if backend == "sqlite":
        return None
    if backend != "postgresql":
        return "TEST_DATABASE_URL must be SQLite or PostgreSQL"
    return postgres_test_problem(url)


def tables_problem(table_names: list[str]) -> str | None:
    """A localhost tunnel passes every URL check, so look inside: only an empty database, or one these tests
    marked earlier, may be wiped."""
    if not table_names or MARKER in table_names:
        return None
    return ("it holds tables that the tests did not create. Point TEST_DATABASE_URL at a new, empty database")


def claim_disposable_database(engine) -> None:
    """Call before the first drop. Reads the table list, then marks an empty database as the tests' own."""
    names = inspect(engine).get_table_names()
    if problem := tables_problem(names):
        raise RuntimeError("Refusing to wipe the test database: " + problem)
    if MARKER not in names:
        with engine.begin() as connection:
            connection.execute(text(f"CREATE TABLE {MARKER} (id INTEGER)"))
