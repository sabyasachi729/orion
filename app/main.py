"""ORION application entry point (Stages 2 and 6).

One application server, one origin: FastAPI serves the compiled React
frontend from app/static and the API under /api/v1/. Valid frontend deep
links survive a refresh via the SPA fallback; unknown API routes return a
proper JSON error and are never served the frontend HTML.

The app is built by create_app() (called once at import) so tests can
rebuild it with different settings — e.g. ENV=production — and check
that the production behaviour (docs off, secure cookies, CORS) actually
applies.
"""
from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from starlette.middleware.cors import CORSMiddleware
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

from app import database
from app.api.v1 import (
    accounts, activity, auth, budgets_goals, import_export, insights,
    recurring_assets, transactions, workspaces,
)
from app.config import settings
from app.database import init_db
from app.middleware import RateLimitMiddleware, SecurityHeadersMiddleware

APP_DIR = Path(__file__).resolve().parent
STATIC_DIR = APP_DIR / "static"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Create tables if they do not exist yet (Alembic migrations are the
    # normal path; this keeps a fresh local install working out of the box).
    try:
        init_db()
    except Exception:
        # Database may be unreachable at import time in tooling contexts;
        # the start script reports the real error.
        pass
    yield


def _db_status() -> tuple[bool, str]:
    """True + "ok" when a query round-trips to the database."""
    try:
        with database.engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True, "ok"
    except Exception:
        return False, "unreachable"


def _health_payload():
    db_ok, db_status = _db_status()
    payload = {"ok": db_ok, "app": settings.app_name, "database": db_status}
    return payload, (200 if db_ok else 503)


def create_app() -> FastAPI:
    # In production the interactive API docs are off entirely — a public
    # app has no reason to publish its API surface at /docs.
    production = settings.is_production
    application = FastAPI(
        title="ORION",
        description="Your Money. Your Universe. Your Future.",
        version="1.0.0",
        lifespan=lifespan,
        docs_url=None if production else "/docs",
        redoc_url=None if production else "/redoc",
        openapi_url=None if production else "/openapi.json",
    )

    # Middleware, added outermost-first (the first added runs first):
    # security headers on every response, then proxy headers (production
    # only, so secure cookies and URLs work behind the host's proxy),
    # then CORS (only when origins are configured), then the auth
    # rate limit closest to the routes.
    application.add_middleware(SecurityHeadersMiddleware)
    if production:
        application.add_middleware(ProxyHeadersMiddleware, trusted_hosts="*")
    if settings.cors_origins.strip():
        origins = [o.strip() for o in settings.cors_origins.split(",") if o.strip()]
        application.add_middleware(
            CORSMiddleware,
            allow_origins=origins,
            allow_credentials=True,
            allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
            allow_headers=["Content-Type", "X-Workspace-Id"],
        )
    application.add_middleware(RateLimitMiddleware)

    @application.get("/api/health")
    def health():
        payload, status = _health_payload()
        return JSONResponse(content=payload, status_code=status)

    @application.get("/api/v1/health")
    def health_v1():
        payload, status = _health_payload()
        return JSONResponse(content=payload, status_code=status)

    if production:
        # The SPA fallback below would otherwise serve the frontend
        # shell for these paths with a 200 — say plainly that they do
        # not exist, so the API schema is never published.
        @application.get("/docs")
        @application.get("/redoc")
        @application.get("/openapi.json")
        def docs_disabled():
            return JSONResponse({"detail": "Not Found"}, status_code=404)

    application.include_router(auth.router, prefix="/api/v1")
    application.include_router(workspaces.router, prefix="/api/v1")
    application.include_router(accounts.router, prefix="/api/v1")
    application.include_router(transactions.router, prefix="/api/v1")
    application.include_router(activity.router, prefix="/api/v1")
    application.include_router(budgets_goals.router, prefix="/api/v1")
    application.include_router(recurring_assets.router, prefix="/api/v1")
    application.include_router(insights.router, prefix="/api/v1")
    application.include_router(import_export.router, prefix="/api/v1")

    # ---- static frontend ---------------------------------------------
    if STATIC_DIR.joinpath("index.html").exists():
        application.mount("/assets", StaticFiles(directory=STATIC_DIR / "assets"), name="assets")

        @application.get("/{full_path:path}")
        def spa_fallback(full_path: str, request: Request):
            if full_path.startswith("api/"):
                return JSONResponse({"detail": "Unknown API route"}, status_code=404)
            candidate = STATIC_DIR / full_path
            if candidate.is_file() and full_path:
                return FileResponse(candidate)
            return FileResponse(STATIC_DIR / "index.html")
    else:

        @application.get("/")
        def no_frontend():
            return {
                "app": settings.app_name,
                "detail": "Frontend has not been built yet. Run the build (npm run build in frontend/) "
                          "or start with the shipped build, then open this address again.",
            }

    return application


app = create_app()
