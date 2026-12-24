"""Application settings, loaded from environment variables / .env file."""
import os
import re
from datetime import date
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

from typing import Literal
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url


ENVIRONMENTS = ("development", "test", "production")

# Addresses anybody can create on shared hosting. A CORS pattern that matches one of these trusts strangers.
_STRANGER_ORIGINS = tuple(f"https://unrelated-probe-7f3a.{host}"
                          for host in ("vercel.app", "pages.dev", "onrender.com", "example.com"))


# "db" is the database service name in docker-compose.yml.
_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", "db"}


def database_ambiguity(url: str) -> str | None:
    """Why a PostgreSQL configuration does not say for certain which server it means."""
    if not url.startswith("postgres"):
        return None
    try:
        parsed = make_url(url)
    except Exception:  # noqa: BLE001
        return "DATABASE_URL is not a valid database URL"
    if {"service", "servicefile"} & set(parsed.query) or os.environ.get("PGSERVICE") or os.environ.get("PGSERVICEFILE"):
        return "DATABASE_URL takes its settings from a PostgreSQL service file (?service= or PGSERVICE)"
    if "hostaddr" in parsed.query or os.environ.get("PGHOSTADDR"):
        return "the database host is overridden by hostaddr or PGHOSTADDR"
    if not parsed.host and not parsed.query.get("host"):
        return "DATABASE_URL names no host, so PGHOST or a default would decide the server"
    return None


def is_local_url(url: str | None) -> bool:
    """True when the address names this computer (or a SQLite file). This is a statement about the address
    only: a tunnel listening on localhost looks exactly the same."""
    if not url or url.startswith("sqlite"):
        return True
    if database_ambiguity(url):
        return False
    try:
        parsed = make_url(url)  # the same parser that opens the connection
    except Exception:  # noqa: BLE001
        return False
    extra = parsed.query.get("host") or ()
    hosts = [parsed.host, *([extra] if isinstance(extra, str) else extra)]  # ?host= overrides
    hosts = [h for h in hosts if h]
    return bool(hosts) and all(h in _LOCAL_HOSTS or h.startswith("/") for h in hosts)


# ---- PostgreSQL is used only in a context that was declared on purpose ----
# A localhost address can be a tunnel to a real server, so an address alone never makes PostgreSQL safe.

TEST_DATABASE_NAME = "studiotrack_test"          # or studiotrack_test_<something>
_CONTAINER_MARKER = Path("/.dockerenv")          # exists inside a Docker container
_PG_OVERRIDES = ("PGHOST", "PGHOSTADDR", "PGPORT", "PGDATABASE", "PGSERVICE", "PGSERVICEFILE", "PGSYSCONFDIR")


def postgres_test_problem(url: str) -> str | None:
    """Why a PostgreSQL address may not be used for tests. Messages never repeat a configured value."""
    if os.environ.get("POSTGRES_TESTS") != "isolated":
        return "set POSTGRES_TESTS=isolated (in the environment) to test against PostgreSQL"
    if overrides := [name for name in _PG_OVERRIDES if os.environ.get(name)]:
        return "unset these variables before testing against PostgreSQL: " + ", ".join(overrides)
    parsed = make_url(url)
    if parsed.query:
        return "a test database URL must not have ?options: they can change the server or database"
    if parsed.host not in ("localhost", "127.0.0.1", "::1"):
        return "a test database URL must name localhost, 127.0.0.1 or ::1"
    name = parsed.database or ""
    dedicated = name == TEST_DATABASE_NAME or name.startswith(TEST_DATABASE_NAME + "_")
    if not (dedicated and name.replace("_", "").replace("-", "").isalnum()):
        return f"the PostgreSQL test database must be called {TEST_DATABASE_NAME} or {TEST_DATABASE_NAME}_<name>"
    return None


def postgres_context_problem(url: str, production: bool) -> str | None:
    """Why this process may not connect to a PostgreSQL (or any non-SQLite) database. Allowed:
    production declared by the host or shell, an opted-in test database, or the Docker Compose stack."""
    set_by_host = {key.upper() for key in os.environ}  # a .env file cannot declare any of this
    if production:
        if {"ENVIRONMENT", "DATABASE_URL"} <= set_by_host:
            return None
        return ("Refusing to connect: production needs ENVIRONMENT and DATABASE_URL both set as environment "
                "variables, not read from a .env file")
    parsed = make_url(url)
    if _CONTAINER_MARKER.exists() and not parsed.query and (parsed.host, parsed.database) == ("db", "studiotrack"):
        return None  # the database service in docker-compose.yml, reachable only inside that stack
    if os.environ.get("ENVIRONMENT", "").strip().lower() == "test" and not postgres_test_problem(url):
        return None
    return ("Refusing to connect: local development uses SQLite only (run run_local.ps1, or set "
            "DATABASE_URL=sqlite:///local_run.db). PostgreSQL needs ENVIRONMENT=production, or the isolated "
            "test settings described in README.md")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(".env", "../.env"), extra="ignore")

    app_name: str = "Contiloe StudioTrack AI"
    environment: str = "development"  # development | test | production
    debug: bool = False

    database_url: str = "postgresql+psycopg://studiotrack:studiotrack@localhost:5434/studiotrack"

    # Auth
    jwt_secret_key: str = Field(default="dev-insecure-change-me-please-32bytes!!", min_length=32)
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 60 * 8  # one working shift
    bcrypt_rounds: int = 12

    # Sign-in provider
    # local:    email/Employee ID + password checked by this API (tests, offline development)
    # supabase: Supabase Auth issues the tokens; this API verifies them and manages accounts
    auth_provider: str = "local"
    supabase_url: str | None = None  # https://<project>.supabase.co
    supabase_publishable_key: str | None = None  # public key; used to verify a password on change
    supabase_service_role_key: str | None = None  # SECRET: creates/updates logins. Server only
    supabase_jwt_secret: str | None = None  # only for legacy HS256 projects; otherwise JWKS is used
    # People without an email sign in with an Employee ID (e.g. EMP001), stored as emp001@<domain>.
    # Must look like a real domain (email validators reject .local/.test).
    login_id_email_domain: str = "staff.studiotrack.app"
    staff_checkin_cutoff_hour: int = 12  # not checked in by this hour (studio time) shows as Absent; late check-in works
    show_checkin_times: bool = False  # times are always saved; set true to show check-in/out times in the app
    low_attendance_pct: int = 75
    chat_retention_days: int = 90  # chat messages older than this are deleted automatically  # people below this month's attendance % are flagged for leads and admins

    # CORS
    cors_origins: list[str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ]  # env: JSON array
    # Optional regex for extra origins (preview builds). Nothing is trusted unless set, and it must name
    # this project, e.g. ^https://[a-z0-9-]+\.studiotrack-ai\.pages\.dev$
    cors_origin_regex: str | None = None

    # Studio
    studio_timezone: str = "Asia/Kolkata"
    eod_deadline_hour: int = 19  # default "end of day" deadline, local studio time
    half_day_max_hours: float = 4.5  # shorter shifts are auto-marked Half Day at check-out
    max_shift_hours: float = 16  # check-out allowed this long after check-in (night shifts); then auto-closed
    work_days: list[int] = [0, 1, 2, 3, 4, 5]  # Mon=0 … Sun=6; env: JSON array. Other days aren't counted absent
    holidays: list[date] = []  # env: JSON array of "YYYY-MM-DD"; not counted absent

    # Uploads
    upload_dir: str = "uploads"
    max_upload_mb: int = 25
    # Project banners and profile photos: "local" (UPLOAD_DIR) or "supabase" (a private Storage bucket).
    image_storage: Literal["local", "supabase"] = "local"
    supabase_storage_bucket: str = "studiotrack-images"
    allowed_upload_extensions: list[str] = [
        ".png", ".jpg", ".jpeg", ".webp", ".gif", ".mp4", ".mov", ".webm",
        ".pdf", ".txt", ".zip", ".json", ".wav", ".mp3",
    ]

    # Rate limits and account protection
    login_rate_limit: str = "10/minute"  # per client IP
    login_max_attempts: int = 5  # wrong passwords in a row before the account is locked (database, survives restarts)
    login_lock_minutes: int = 15
    # Extra per-account backstop kept in memory (also counts unknown emails), independent of forgeable IP headers
    login_max_failures: int = 10
    login_failure_window_minutes: int = 15
    admin_mfa_required: bool = True  # admins must use two-step login (authenticator app code)

    # AI (Claude)
    anthropic_api_key: str | None = None
    anthropic_model: str = "claude-opus-5-5"

    # Email / notifications
    # Off: notifications are in-app only and no email is queued. Turn on once Gmail is set up.
    email_enabled: bool = False
    # mcp:  deliver through the Gmail MCP server (the only provider for real use)
    # mock: in-process provider, used by the automated test suite only
    email_provider: str = "mcp"
    email_sender: str | None = None
    email_approval_secret: str = Field(default="dev-only-approval-secret-change-me-0123456789", min_length=32)
    gmail_mcp_url: str | None = None  # e.g. http://gmail-mcp:8765/mcp ; unset = spawn via stdio
    gmail_mcp_dir: str = "../mcp_servers"  # where the gmail_mcp package lives (stdio mode)
    gmail_backend: str = "gmail"  # passed to the MCP server: gmail (real) | mock (tests only)
    gmail_credentials_file: str | None = None  # OAuth client secret json (MCP server)
    gmail_token_file: str | None = None  # authorized user token json (MCP server)
    mail_outbox_dir: str = "mail_outbox"  # where mock deliveries are written as .eml
    app_base_url: str = "http://localhost:5173"  # links in emails
    email_max_attempts: int = 5
    deadline_reminder_hours: float = 2.0
    background_jobs: bool = True  # outbox dispatcher + deadline reminders

    @field_validator("environment")
    @classmethod
    def _tidy_environment(cls, v: str) -> str:
        return v.strip().lower()

    @field_validator("supabase_url", "supabase_publishable_key", "supabase_service_role_key", "supabase_jwt_secret")
    @classmethod
    def _blank_is_unset(cls, v: str | None) -> str | None:
        # A blank environment variable switches off a value from .env. run_local.ps1 passes a single space
        # because Windows PowerShell removes a variable that is set to an empty string.
        return v.strip() or None if v else None

    @field_validator("cors_origins")
    @classmethod
    def _normalize_origins(cls, v: list[str]) -> list[str]:
        # Browsers send Origin as scheme://host[:port] with no trailing slash, and CORS matching is exact,
        # so "https://app.pages.dev/" would silently match nothing. Strip whitespace and trailing slashes only;
        # every other character (including "*") is kept, so production_problems() still rejects bad values.
        normalized = [o.strip().rstrip("/") for o in v]
        return [o for o in normalized if o]

    @field_validator("database_url")
    @classmethod
    def _psycopg_driver(cls, v: str) -> str:
        # Hosted Postgres (Render, Neon, Supabase, Railway) hands out postgres:// URLs.
        for prefix in ("postgres://", "postgresql://"):
            if v.startswith(prefix):
                return "postgresql+psycopg://" + v[len(prefix):]
        return v

    def database_problem(self) -> str | None:
        """Why DATABASE_URL must not be connected to."""
        url = self.database_url
        if reason := database_ambiguity(url):
            return f"Refusing to connect: {reason}"
        if url.startswith("sqlite"):
            return None
        return postgres_context_problem(url, self.is_production)

    def dotenv_remote_problem(self, name: str) -> str | None:
        """Why the remote address in setting `name` must not be used: it came from a .env file, not from the
        shell or the hosting platform. A developer's .env often holds live values."""
        if name.upper() in {key.upper() for key in os.environ} or is_local_url(getattr(self, name)):
            return None
        return (f"Refusing to use the remote service in {name.upper()}: it was read from a .env file. For local "
                "work use run_local.ps1. To really use it, set it as an environment variable in your shell.")

    def startup_problems(self) -> list[str]:
        """Why the app must not start with this configuration. Nothing here repeats a configured value."""
        if self.environment not in ENVIRONMENTS:
            return ["ENVIRONMENT must be one of: " + ", ".join(ENVIRONMENTS)]
        if self.uses_supabase and (problem := self.dotenv_remote_problem("supabase_url")):
            return [problem]
        if self.is_production:
            return self.production_problems()
        # On Vercel, both production and preview deployments are reachable by anyone.
        if os.environ.get("VERCEL") and os.environ.get("VERCEL_ENV") != "development":
            return ["ENVIRONMENT must be 'production' on a Vercel deployment"]
        return []

    def production_problems(self) -> list[str]:
        """Configuration that is acceptable in development but unsafe in production."""
        problems = []
        # "local-development-only" marks the values written in run_local.ps1, which anyone can read.
        weak = ("change-me", "dev-only", "dev-insecure", "test-", "local-development-only")
        for name in ("jwt_secret_key", "email_approval_secret"):
            value = getattr(self, name)
            if len(value) < 32 or any(w in value.lower() for w in weak):
                problems.append(f"{name.upper()} must be a long random value (not a placeholder)")
        if self.database_url.endswith("studiotrack:studiotrack@localhost:5434/studiotrack"):
            problems.append("DATABASE_URL still points at the local development database")
        if self.database_url.startswith("sqlite"):
            problems.append("DATABASE_URL must be a PostgreSQL database, not a SQLite file")
        if not self.admin_mfa_required:
            problems.append("ADMIN_MFA_REQUIRED must stay true: admins sign in with two steps")
        if self.email_enabled:
            if self.email_provider != "mcp":
                problems.append("EMAIL_PROVIDER must be 'mcp' in production")
            if self.gmail_backend != "gmail":
                problems.append("GMAIL_BACKEND must be 'gmail' in production (mock only writes .eml files)")
            if "localhost" in self.app_base_url or "127.0.0.1" in self.app_base_url:
                problems.append("APP_BASE_URL must be the public URL of the web app (used in email links)")
        if self.auth_provider not in ("local", "supabase"):
            problems.append("AUTH_PROVIDER must be 'local' or 'supabase'")
        if self.auth_provider == "supabase":
            for name in ("supabase_url", "supabase_publishable_key", "supabase_service_role_key"):
                if not getattr(self, name):
                    problems.append(f"{name.upper()} is required when AUTH_PROVIDER=supabase")
        public_origins = [o for o in self.cors_origins if "localhost" not in o and "127.0.0.1" not in o]
        if "*" in self.cors_origins or not public_origins:
            problems.append('CORS_ORIGINS must be a JSON list of the web app URL(s), e.g. ["https://studiotrack-ai.pages.dev"]')
        if self.cors_origin_regex:
            try:
                pattern = re.compile(self.cors_origin_regex)
                too_wide = any(pattern.fullmatch(origin) for origin in _STRANGER_ORIGINS)
            except re.error:
                too_wide = True
            if too_wide:
                problems.append("CORS_ORIGIN_REGEX is invalid or matches other people's sites; "
                                "name this project in it or leave it empty")
        return problems

    @property
    def uses_supabase(self) -> bool:
        return self.auth_provider == "supabase"

    @property
    def email_configured(self) -> bool:
        """False until Gmail OAuth is set up. Emails then stay queued (pending) and go out once it is."""
        if self.email_provider == "mock" or self.gmail_backend == "mock" or self.gmail_mcp_url:
            return True
        return bool(self.gmail_credentials_file and self.gmail_token_file)

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.studio_timezone)

    @property
    def is_production(self) -> bool:
        return self.environment == "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()
