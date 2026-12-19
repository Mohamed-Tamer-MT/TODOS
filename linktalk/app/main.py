"""LinkTalk application factory and ASGI entry point.

Run locally with::

    uvicorn app.main:app --reload
"""

from __future__ import annotations

import logging
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncIterator

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api.router import api_router
from app.api.routes.redirect import router as redirect_router
from app.core.config import Settings, get_settings
from app.core.exceptions import register_exception_handlers
from app.db.session import create_engine, create_session_factory, init_db
from app.realtime.manager import ConnectionManager

logger = logging.getLogger("linktalk")
STATIC_DIR = Path(__file__).resolve().parent / "static"

TAGS_METADATA = [
    {"name": "system", "description": "Health and operational endpoints."},
    {"name": "auth", "description": "Register, sign in, and inspect the current account."},
    {"name": "links", "description": "Create and manage short links, and read click analytics."},
    {"name": "rooms", "description": "Create chat rooms, join or leave, and manage members."},
    {"name": "messages", "description": "Read room history and send messages over REST."},
    {
        "name": "realtime",
        "description": (
            "WebSocket channel for live messages, typing indicators, and presence. "
            "Connect to `/api/v1/ws/rooms/{room_id}` with a Bearer token."
        ),
    },
    {"name": "redirect", "description": "Public short-link redirects with click tracking."},
]

DESCRIPTION = """
**LinkTalk** combines a URL shortener with real-time chat in one authenticated workspace.

### Quick start
1. `POST /api/v1/auth/register` to create an account and receive a Bearer token.
2. Click **Authorize** and paste the token (no `Bearer ` prefix).
3. Create short links, inspect click analytics, create or join chat rooms, and chat
   over WebSockets.

Every error uses the same envelope: `{"error": {"code", "message", "details"}}`.
"""


def _configure_logging(settings: Settings) -> None:
    logging.basicConfig(
        level=logging.DEBUG if settings.debug else logging.INFO,
        format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
    )
    logging.getLogger("linktalk").setLevel(logging.DEBUG if settings.debug else logging.INFO)


def _redact_database_url(url: str) -> str:
    """Hide credentials when logging the database URL."""
    if "@" not in url or "://" not in url:
        return url
    scheme, rest = url.split("://", 1)
    credentials, host = rest.split("@", 1)
    return f"{scheme}://***@{host}"


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build a configured FastAPI application.

    Passing explicit ``settings`` keeps tests isolated from environment files
    and lets several apps with different databases coexist in one process.
    """
    settings = settings or get_settings()
    _configure_logging(settings)

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        engine = create_engine(settings.database_url)
        session_factory = create_session_factory(engine)
        application.state.engine = engine
        application.state.session_factory = session_factory
        application.state.connection_manager = ConnectionManager()

        await init_db(engine)
        logger.info(
            "%s %s started (env=%s, database=%s)",
            settings.app_name,
            settings.version,
            settings.environment,
            _redact_database_url(settings.database_url),
        )
        try:
            yield
        finally:
            await engine.dispose()
            logger.info("%s stopped", settings.app_name)

    app = FastAPI(
        title=f"{settings.app_name} API",
        version=settings.version,
        description=DESCRIPTION,
        openapi_tags=TAGS_METADATA,
        lifespan=lifespan,
        debug=settings.debug,
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
    )
    app.state.settings = settings

    register_exception_handlers(app)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Request-ID"],
    )

    @app.middleware("http")
    async def request_context(request: Request, call_next):  # type: ignore[no-untyped-def]
        request_id = request.headers.get("x-request-id") or uuid.uuid4().hex[:16]
        started = time.perf_counter()
        response = await call_next(request)
        elapsed_ms = (time.perf_counter() - started) * 1000
        response.headers["X-Request-ID"] = request_id
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        if not request.url.path.startswith("/static/"):
            logger.info(
                "%s %s -> %s (%.1f ms) [%s]",
                request.method,
                request.url.path,
                response.status_code,
                elapsed_ms,
                request_id,
            )
        return response

    # API endpoints are registered before the catch-all redirect route.
    app.include_router(api_router, prefix="/api/v1")

    # Single-page frontend (vanilla JS, no build step).
    if STATIC_DIR.is_dir():
        app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

        @app.get("/", include_in_schema=False)
        async def serve_spa() -> FileResponse:
            return FileResponse(
                STATIC_DIR / "index.html",
                media_type="text/html",
                headers={"Cache-Control": "no-cache"},
            )

        @app.get("/favicon.ico", include_in_schema=False)
        async def favicon() -> FileResponse:
            return FileResponse(STATIC_DIR / "favicon.svg", media_type="image/svg+xml")

    # Must stay last: GET /{code} matches a single path segment and would
    # otherwise shadow application routes.
    app.include_router(redirect_router)

    return app


app = create_app()
