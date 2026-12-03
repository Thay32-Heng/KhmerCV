"""FastAPI application for the local-only KhmerCV backend.

Binds to 127.0.0.1 only (see run instructions). CORS is restricted to the exact
local Vite development origin(s) configured in ``app/config.py``.
"""

from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import func, select, text

from .ai.provider import translator_status
from .auth import AuthMiddleware, adopt_orphan_rows, seed_admin
from .config import settings
from .cv_file_import import CVUploadBodyLimitMiddleware
from .db import SessionLocal, init_db
from .errors import install_error_handlers
from .models import CV, JobListing, User
from .routers import ai as ai_routes
from .routers import auth as auth_routes
from .routers import canva as canva_routes
from .routers import companies as company_routes
from .routers import cvs, enrich, files, jobs, translate, translation
from .seed import link_listings_to_companies, seed_datasheet_jobs
from .util import utcnow_iso

APP_VERSION = "1.0.0"

logger = logging.getLogger("khmercv.main")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    if settings.uses_postgres and settings.auth_enabled and not settings.secret_key:
        raise RuntimeError(
            "KHMERCV_SECRET_KEY is required on a hosted deployment. "
            'Generate one with: python -c "import secrets;print(secrets.token_urlsafe(48))"'
        )
    init_db()
    with SessionLocal() as session:
        admin = seed_admin(session) if settings.auth_enabled else None
        try:
            seed_datasheet_jobs(session)
        except Exception:
            # A broken seed must not take the API down. It did once: a
            # duplicate key raised inside lifespan, and every request to that
            # instance failed until Vercel recycled it. The catalog is
            # replaceable; sign-in and existing CVs are not.
            logger.exception("Catalog seed failed; starting without re-seeding it.")
            session.rollback()
        # Adopt rows that predate the company table before anyone lists them.
        link_listings_to_companies(session)
        if admin is not None:
            adopt_orphan_rows(session, admin)
            # The seeded fictional CV belongs to the administrator so volunteers
            # never inherit another account's records. A released row belongs to
            # a deleted account and must stay unowned, like every other release.
            demo = session.scalar(select(CV).where(CV.id == "demo-sokha-chan"))
            if demo is not None and demo.owner_id is None and demo.released_at is None:
                demo.owner_id = admin.id
                session.commit()
    yield


app = FastAPI(
    title="KhmerCV local backend",
    description=(
        "API for the HRCC volunteer CV tool. No candidate data leaves this computer while "
        "KHMERCV_AI_PROVIDER is none; a configured provider is called only when a volunteer "
        "asks for a translation, and its answer is stored as needs-review."
    ),
    version=APP_VERSION,
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
    lifespan=lifespan,
)

# Bound CV uploads before FastAPI's multipart parser can spool the request body.
app.add_middleware(CVUploadBodyLimitMiddleware)

# Added before CORS so preflight requests are answered without a token.
app.add_middleware(AuthMiddleware)

app.add_middleware(
    CORSMiddleware,
    allow_origins=list(settings.allowed_origins),
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "If-Match", "Authorization"],
)

install_error_handlers(app)

app.include_router(auth_routes.router)
app.include_router(cvs.router)
app.include_router(files.router)
app.include_router(jobs.router)
app.include_router(company_routes.router)
app.include_router(translation.router)
app.include_router(translate.router)
app.include_router(enrich.router)
app.include_router(ai_routes.router)
app.include_router(canva_routes.router)


@app.get("/api/health")
def health() -> dict:
    database = "unavailable"
    demo_jobs = 0
    drafts = 0
    completed = 0
    listings_total = 0
    listings_visible = 0
    listings_archived = 0
    try:
        with SessionLocal() as session:
            session.execute(text("SELECT 1"))
            database = "ready"
            demo_jobs = (
                session.scalar(
                    select(func.count())
                    .select_from(JobListing)
                    .where(JobListing.is_demo.is_(True))
                )
                or 0
            )
            listings_total = (
                session.scalar(select(func.count()).select_from(JobListing)) or 0
            )
            listings_visible = (
                session.scalar(
                    select(func.count())
                    .select_from(JobListing)
                    .where(
                        JobListing.archived_at.is_(None),
                        JobListing.published_at.is_not(None),
                    )
                )
                or 0
            )
            listings_archived = (
                session.scalar(
                    select(func.count())
                    .select_from(JobListing)
                    .where(JobListing.archived_at.is_not(None))
                )
                or 0
            )
            drafts = (
                session.scalar(
                    select(func.count()).select_from(CV).where(CV.status == "Draft")
                )
                or 0
            )
            completed = (
                session.scalar(
                    select(func.count()).select_from(CV).where(CV.status == "Completed")
                )
                or 0
            )
    except Exception:  # noqa: BLE001 - health must never raise
        database = "error"

    ai_status = translator_status(settings)
    return {
        "status": "ok" if database == "ready" else "degraded",
        "app": "khmercv-local",
        "version": APP_VERSION,
        "time": utcnow_iso(),
        "database": database,
        # In db storage there is no upload directory to check.
        "uploads_writable": True
        if settings.file_storage == "db"
        else os.access(settings.upload_dir, os.W_OK),
        "demo_jobs": demo_jobs,
        # The catalog is 247 listings; anything less means the boot seed could
        # not find its file. Checkable without a login. "visible" is what a
        # volunteer can see (published, not archived), so a deployment where
        # everything is a draft reports zero instead of a healthy full count.
        "job_listings": {
            "total": listings_total,
            "visible": listings_visible,
            "archived": listings_archived,
            "draft": max(0, listings_total - listings_visible - listings_archived),
        },
        "cvs": {"draft": drafts, "completed": completed},
        "deployment": "local" if not settings.uses_postgres else "hosted",
        "allowed_origins": list(settings.allowed_origins),
        "auth_mode": settings.auth_mode,
        "auth_enabled": settings.auth_enabled,
        "file_storage": settings.file_storage,
        "accounts": session_accounts() if database == "ready" else 0,
        "ai": ai_status,
        "prototype_only": prototype_only_features(
            configured=bool(ai_status["configured"])
        ),
    }


def prototype_only_features(*, configured: bool) -> list[str]:
    """What still has no real backend, so the UI never over-promises."""
    features = ["certificate text extraction", "outfit/blazer preview"]
    if not configured:
        features.insert(0, "translation samples (no AI provider configured)")
    return features


def session_accounts() -> int:
    try:
        with SessionLocal() as session:
            return session.scalar(select(func.count()).select_from(User)) or 0
    except Exception:  # noqa: BLE001
        return 0


@app.get("/")
def root() -> dict:
    return {
        "app": "KhmerCV local backend",
        "docs": "/api/docs",
        "health": "/api/health",
        "note": (
            "Translation stays offline until KHMERCV_AI_PROVIDER is configured; "
            "nothing else calls a third party."
        ),
    }
