"""FastAPI application entry point.

Local development::

    uvicorn app.main:app --reload --host 127.0.0.1 --port 8000

The module exposes ``app`` (built by :func:`create_app`) so ASGI servers
can import it directly. Tests build isolated instances through ``create_app``
with explicit settings.
"""

from __future__ import annotations

import logging
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.base import BaseHTTPMiddleware

from app import __version__
from app.api.errors import (
    app_error_handler,
    http_exception_handler,
    unhandled_exception_handler,
    validation_exception_handler,
)
from app.api.v1.router import api_router
from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.core.logging import reset_request_id, set_request_id, setup_logging
from app.db.session import create_engine_from_settings

logger = logging.getLogger(__name__)

API_V1_PREFIX = "/api/v1"


class RequestLoggingMiddleware(BaseHTTPMiddleware):
    """Assign/propagate a request id and log every request exactly once.

    * Honours an incoming ``X-Request-ID`` header (useful when the frontend
      or a runner correlates its own calls); otherwise generates one.
    * Echoes the id back on the response so clients can reference it in bug
      reports; every log line emitted during the request carries it too.
    * Logs unhandled exceptions with full context before re-raising.
    """

    async def dispatch(
        self,
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        request_id = request.headers.get("x-request-id") or uuid.uuid4().hex
        token = set_request_id(request_id)
        started = time.perf_counter()
        try:
            response = await call_next(request)
            duration_ms = (time.perf_counter() - started) * 1000
            response.headers["X-Request-ID"] = request_id
            logger.info(
                "%s %s -> %d (%.1f ms)",
                request.method,
                request.url.path,
                response.status_code,
                duration_ms,
            )
            return response
        except Exception:
            duration_ms = (time.perf_counter() - started) * 1000
            logger.exception(
                "unhandled error while serving %s %s (%.1f ms)",
                request.method,
                request.url.path,
                duration_ms,
            )
            raise
        finally:
            reset_request_id(token)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings: Settings = app.state.settings
    logger.info(
        "Starting %s v%s (environment=%s, debug=%s)",
        settings.app_name,
        settings.app_version,
        settings.environment,
        settings.debug,
    )
    logger.info("Effective configuration: %s", settings.public_summary())
    yield
    engine: AsyncEngine | None = getattr(app.state, "engine", None)
    if engine is not None:
        await engine.dispose()
    logger.info("Shutting down %s", settings.app_name)


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build a fully configured FastAPI application.

    Args:
        settings: Optional explicit configuration. When omitted, the cached
            process-wide settings (:func:`~app.core.config.get_settings`) are
            used. Tests pass isolated instances to stay hermetic.
    """
    settings = settings or get_settings()
    setup_logging(settings)

    app = FastAPI(
        title=settings.app_name,
        version=__version__,
        debug=settings.debug,
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.started_at = datetime.now(UTC)

    # Database (Milestone 2): engine is None when ATP_DATABASE_URL is unset,
    # and DB-backed endpoints then answer 503 database_not_configured.
    engine = create_engine_from_settings(settings)
    app.state.engine = engine
    app.state.session_factory: async_sessionmaker[AsyncSession] | None = (
        async_sessionmaker(engine, expire_on_commit=False) if engine is not None else None
    )

    # Error envelope handlers (docs/API.md).
    app.add_exception_handler(AppError, app_error_handler)
    app.add_exception_handler(StarletteHTTPException, http_exception_handler)
    app.add_exception_handler(RequestValidationError, validation_exception_handler)
    app.add_exception_handler(Exception, unhandled_exception_handler)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Request-ID"],
    )
    app.add_middleware(RequestLoggingMiddleware)
    app.include_router(api_router, prefix=API_V1_PREFIX)

    @app.get("/", include_in_schema=False)
    def service_metadata() -> dict[str, str]:
        """Small metadata document pointing at the API entry points."""
        return {
            "name": settings.app_name,
            "version": __version__,
            "api": API_V1_PREFIX,
            "health": f"{API_V1_PREFIX}/health",
            "ready": f"{API_V1_PREFIX}/health/ready",
            "docs": "/docs",
        }

    return app


app = create_app()
