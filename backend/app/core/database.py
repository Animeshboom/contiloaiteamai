"""SQLAlchemy engine/session management."""
from collections.abc import Generator

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import get_settings


class Base(DeclarativeBase):
    pass


def _make_engine(url: str):
    # pre_ping + recycle: serverless Postgres (Neon) suspends idle compute and drops connections;
    # connect_timeout bounds the wait while it wakes instead of hanging a request.
    kwargs: dict = {"pool_pre_ping": True, "pool_recycle": 300, "connect_args": {"connect_timeout": 15}}
    if url.startswith("sqlite"):
        kwargs = {"connect_args": {"check_same_thread": False}}
    engine = create_engine(url, **kwargs)
    if url.startswith("sqlite"):
        @event.listens_for(engine, "connect")
        def _fk_on(dbapi_conn, _):  # enforce FKs in sqlite (tests)
            dbapi_conn.execute("PRAGMA foreign_keys=ON")
    return engine


# Checked here because the app, the scripts and Alembic all reach the database through this module.
if _unsafe := get_settings().database_problem():
    raise RuntimeError(_unsafe)

engine = _make_engine(get_settings().database_url)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
