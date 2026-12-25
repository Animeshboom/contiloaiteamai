import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi.errors import RateLimitExceeded
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.services import chat_service
from app.api.routes import (
    ai_settings, activity, announcements, artists, backup, chat, assignments, attendance, auth, dashboard, holidays, lead, media, notifications, org, production,
    reports, security,
    submissions,
)
from app.core.config import get_settings
from app.core.database import engine
from app.core.errors import AppError
from app.core.rate_limit import limiter
from app.services import jobs

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("studiotrack")

settings = get_settings()

_problems = settings.startup_problems()
if _problems:  # fail fast rather than run with insecure defaults
    raise RuntimeError("Refusing to start in production:\n  - " + "\n  - ".join(_problems))


@asynccontextmanager
async def lifespan(_: FastAPI):
    chat_service.hub.attach(asyncio.get_running_loop())  # live chat delivery from request threads
    stop = asyncio.Event()
    task = None
    if settings.background_jobs and settings.environment != "test":
        task = asyncio.create_task(jobs.run_forever(stop))
        log.info("background jobs started (email provider: %s)", settings.email_provider)
    if not settings.email_configured:
        log.warning("Gmail is not configured (GMAIL_CREDENTIALS_FILE/GMAIL_TOKEN_FILE or *_JSON): emails are queued "
                    "and will be sent once it is. In-app notifications work normally. See docs/GMAIL_SETUP.md")
    yield
    stop.set()
    if task:
        await task


app = FastAPI(
    lifespan=lifespan,
    title="Contiloe StudioTrack AI API",
    version="0.1.0",
    description="Artist attendance, task assignment, quality review and EOD production reporting.",
    # Interactive API docs only outside production.
    docs_url=None if settings.is_production else "/docs",
    redoc_url=None if settings.is_production else "/redoc",
    openapi_url=None if settings.is_production else "/openapi.json",
)
app.state.limiter = limiter

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_origin_regex=settings.cors_origin_regex or None,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)


@app.exception_handler(AppError)
async def _app_error(_: Request, exc: AppError):
    return JSONResponse(status_code=exc.status_code, content={"error": exc.code, "detail": exc.message})


@app.exception_handler(RateLimitExceeded)
async def _rate_limited(_: Request, exc: RateLimitExceeded):
    return JSONResponse(status_code=429, content={"error": "rate_limited", "detail": f"Too many requests: {exc.detail}"})


@app.exception_handler(IntegrityError)
async def _integrity(_: Request, exc: IntegrityError):
    log.warning("Integrity error: %s", exc.orig.__class__.__name__)
    return JSONResponse(status_code=409, content={"error": "conflict", "detail": "This record conflicts with existing data."})


@app.exception_handler(RequestValidationError)
async def _validation(_: Request, exc: RequestValidationError):
    errors = [{"field": ".".join(str(p) for p in e["loc"][1:]), "message": e["msg"]} for e in exc.errors()]
    return JSONResponse(status_code=422, content={"error": "validation_failed", "detail": "Invalid input", "errors": errors})


@app.exception_handler(Exception)
async def _unhandled(_: Request, exc: Exception):
    log.exception("Unhandled error")  # stack trace to server logs only
    return JSONResponse(status_code=500, content={"error": "server_error", "detail": "An unexpected error occurred."})


API = "/api/v1"
app.include_router(auth.router, prefix=API)
app.include_router(org.users, prefix=API)
app.include_router(org.teams, prefix=API)
app.include_router(org.recipients, prefix=API)
app.include_router(production.router, prefix=API)
app.include_router(attendance.router, prefix=API)
app.include_router(assignments.router, prefix=API)
app.include_router(dashboard.router, prefix=API)
app.include_router(submissions.router, prefix=API)
app.include_router(notifications.router, prefix=API)
app.include_router(reports.router, prefix=API)
app.include_router(artists.artists, prefix=API)
app.include_router(artists.leave, prefix=API)
app.include_router(holidays.router, prefix=API)
app.include_router(announcements.router, prefix=API)
app.include_router(announcements.me, prefix=API)
app.include_router(activity.router, prefix=API)
app.include_router(lead.router, prefix=API)
app.include_router(backup.router, prefix=API)
app.include_router(chat.router, prefix=API)
app.include_router(ai_settings.router, prefix=API)
app.include_router(media.router, prefix=API)
app.include_router(security.router, prefix=API)


@app.get("/api/health", tags=["meta"])
def health():
    with engine.connect() as conn:
        conn.execute(text("SELECT 1"))
    return {"status": "ok", "environment": settings.environment, "email_provider": settings.email_provider}
