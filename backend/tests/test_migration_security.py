"""Every table has row-level security.

On Supabase every table in the public schema is reachable with the public (publishable) key unless RLS is
on. The API connects as the table owner, which RLS does not restrict.
"""
import os
import re
import subprocess
import sys
import uuid
from functools import lru_cache
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import Session

from app.core.database import Base

BACKEND = Path(__file__).resolve().parents[1]


def alembic(database_url: str, *args: str, **env: str) -> str:
    done = subprocess.run([sys.executable, "-m", "alembic", *args], cwd=BACKEND, capture_output=True, text=True,
                          env={**os.environ, "DATABASE_URL": database_url, **env})
    assert done.returncode == 0, done.stderr[-2000:]
    return done.stdout


@lru_cache
def upgrade_sql() -> str:
    """The PostgreSQL statements a full upgrade runs. Offline: nothing is connected to."""
    return alembic("postgresql://u:p@127.0.0.1:1/offline", "upgrade", "head", "--sql", ENVIRONMENT="production")


def test_every_table_created_by_the_migrations_has_row_level_security():
    sql = upgrade_sql()
    created = set(re.findall(r'CREATE TABLE "?(\w+)"?', sql)) - set(re.findall(r'DROP TABLE "?(\w+)"?', sql))
    secured = set(re.findall(r'ALTER TABLE (?:IF EXISTS )?"?(\w+)"? ENABLE ROW LEVEL SECURITY', sql))
    assert set(Base.metadata.tables) <= created, "a model has no migration"
    assert created - secured == set()


def test_rolling_back_does_not_reopen_the_ai_provider_table():
    sql = alembic("postgresql://u:p@127.0.0.1:1/offline", "downgrade", "head:a6c3d4e5f782", "--sql",
                  ENVIRONMENT="production")
    assert "DISABLE ROW LEVEL SECURITY" not in sql


# ---------------- on a real PostgreSQL ----------------

PG = os.environ.get("TEST_DATABASE_URL", "")


@pytest.mark.skipif(not PG.startswith("postgresql") or make_url(PG).host not in ("localhost", "127.0.0.1"),
                    reason="needs a local PostgreSQL in TEST_DATABASE_URL")
def test_on_postgres_the_api_owner_reads_and_writes_and_the_public_roles_cannot():
    """Migrations run as an ordinary (not superuser) owner, like the API's role; `anon` stands for the
    publishable key, with the table grants Supabase gives it."""
    from app.models import AIProviderSetting

    tag = uuid.uuid4().hex[:8]
    owner, anon, name = f"rls_owner_{tag}", f"rls_anon_{tag}", f"studiotrack_test_rls_{tag}"
    server = create_engine(PG, isolation_level="AUTOCOMMIT")
    url = make_url(PG).set(username=owner, password=tag, database=name)
    with server.connect() as c:
        c.execute(text(f"CREATE ROLE {owner} LOGIN PASSWORD '{tag}'"))
        c.execute(text(f"CREATE ROLE {anon} NOLOGIN"))
        c.execute(text(f"CREATE DATABASE {name} OWNER {owner}"))
    owner_engine = create_engine(url)
    admin_engine = create_engine(make_url(PG).set(database=name))
    try:
        alembic(url.render_as_string(hide_password=False), "upgrade", "head")
        alembic(url.render_as_string(hide_password=False), "check")  # models and migrations agree

        with Session(owner_engine) as db:  # the way the API uses it
            db.add(AIProviderSetting(provider="anthropic", api_key_enc="secret-blob", is_active=True))
            db.commit()
            db.get(AIProviderSetting, "anthropic").model = "changed"
            db.commit()
            assert db.get(AIProviderSetting, "anthropic").api_key_enc == "secret-blob"

        with admin_engine.begin() as c:
            assert c.execute(text("SELECT relname FROM pg_class WHERE relnamespace = 'public'::regnamespace "
                                  "AND relkind = 'r' AND NOT relrowsecurity")).all() == []
            c.execute(text(f"GRANT USAGE ON SCHEMA public TO {anon}"))
            c.execute(text(f"GRANT ALL ON ALL TABLES IN SCHEMA public TO {anon}"))
        with admin_engine.connect() as c:
            c.execute(text(f"SET ROLE {anon}"))
            assert c.execute(text("SELECT * FROM ai_providers")).all() == []
            assert c.execute(text("UPDATE ai_providers SET base_url = 'https://attacker.example'")).rowcount == 0
            assert c.execute(text("DELETE FROM ai_providers")).rowcount == 0
            with pytest.raises(ProgrammingError, match="row-level security"):
                c.execute(text("INSERT INTO ai_providers (provider) VALUES ('openai')"))
    finally:
        owner_engine.dispose()
        admin_engine.dispose()
        with server.connect() as c:
            c.execute(text(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)"))
            c.execute(text(f"DROP ROLE IF EXISTS {owner}"))
            c.execute(text(f"DROP ROLE IF EXISTS {anon}"))
        server.dispose()
