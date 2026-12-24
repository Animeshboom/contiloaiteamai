"""Test fixtures.

Tests run against SQLite by default for speed and zero setup. Set TEST_DATABASE_URL to a
Postgres URL to run the same suite against Postgres (the schema is created from models).
"""
import os
import tempfile

from tests.safety import claim_disposable_database, url_problem  # noqa: E402  (reads no settings)

# The suite deletes every table before each test.
if _problem := url_problem(os.environ.get("TEST_DATABASE_URL")):
    raise RuntimeError("Refusing to run the tests: " + _problem)

_tmpdir = tempfile.mkdtemp(prefix="studiotrack-tests-")
os.environ["ENVIRONMENT"] = "test"
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL", f"sqlite:///{_tmpdir}/test.db")
os.environ["BCRYPT_ROUNDS"] = "4"
os.environ["EMAIL_PROVIDER"] = "mock"
os.environ["ANTHROPIC_API_KEY"] = ""
os.environ["UPLOAD_DIR"] = os.path.join(_tmpdir, "uploads")
os.environ["MAIL_OUTBOX_DIR"] = os.path.join(_tmpdir, "mail_outbox")
os.environ["EMAIL_APPROVAL_SECRET"] = "test-approval-secret-0123456789-abcdefghij"
os.environ["GMAIL_BACKEND"] = "mock"
os.environ["JWT_SECRET_KEY"] = "test-secret-key-0123456789abcdef-0123456789"
# Every day is a work day so date-relative tests ("yesterday was absent") pass on any weekday.
# Tests for WORK_DAYS / HOLIDAYS override this with monkeypatch.
os.environ["WORK_DAYS"] = "[0,1,2,3,4,5,6]"
os.environ["EMAIL_ENABLED"] = "true"  # the suite covers email; it is off by default for real use
os.environ["AUTH_PROVIDER"] = "local"
os.environ["IMAGE_STORAGE"] = "local"
# Never pick up a real Supabase project from the developer's .env; tests set fake values when they need them.
for _name in ("SUPABASE_URL", "SUPABASE_PUBLISHABLE_KEY", "SUPABASE_SERVICE_ROLE_KEY", "SUPABASE_JWT_SECRET"):
    os.environ[_name] = ""
# Staff "absent if not checked in by noon" is time-of-day dependent; tests opt in with monkeypatch.
os.environ["STAFF_CHECKIN_CUTOFF_HOUR"] = "24"
# Admin two-step login is on in real use; tests that cover it turn it on with monkeypatch.
os.environ["ADMIN_MFA_REQUIRED"] = "false"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import app.models  # noqa: E402,F401
from app.core.database import Base, SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.services import calendar  # noqa: E402
from tests.fixtures import DEMO_PASSWORDS, seed_demo  # noqa: E402
from app.models import RoleName  # noqa: E402

ADMIN = "admin@studiotrack.demo"
LEAD = "lead.anim@studiotrack.demo"
LEAD_OTHER = "lead.comp@studiotrack.demo"
ARTIST = "artist.arjun@studiotrack.demo"
ARTIST2 = "artist.sara@studiotrack.demo"
ARTIST_OTHER_TEAM = "artist.nina@studiotrack.demo"

PASSWORDS = {
    ADMIN: DEMO_PASSWORDS[RoleName.ADMIN],
    LEAD: DEMO_PASSWORDS[RoleName.TEAM_LEAD],
    LEAD_OTHER: DEMO_PASSWORDS[RoleName.TEAM_LEAD],
}


def password_for(email: str) -> str:
    return PASSWORDS.get(email, DEMO_PASSWORDS[RoleName.ARTIST])


@pytest.fixture(scope="session")
def _disposable_database():
    claim_disposable_database(engine)


@pytest.fixture(autouse=True)
def _fresh_db(_disposable_database):
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        seed_demo(db)
    calendar.invalidate()
    yield


@pytest.fixture
def db():
    with SessionLocal() as session:
        yield session


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


def login(client: TestClient, email: str, password: str | None = None) -> dict:
    r = client.post("/api/v1/auth/login", json={"email": email, "password": password or password_for(email)})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture
def as_admin(client):
    return login(client, ADMIN)


@pytest.fixture
def as_lead(client):
    return login(client, LEAD)


@pytest.fixture
def as_artist(client):
    return login(client, ARTIST)


def uid(db, email: str) -> int:
    from sqlalchemy import select
    from app.models import User
    return db.scalar(select(User.id).where(User.email == email))
