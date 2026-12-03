"""Async engine and session management (SQLAlchemy 2.0 asyncio).

The engine is created once per application instance in
:func:`~app.main.create_app` and exposed as ``app.state.engine`` /
``app.state.session_factory``. When no ``ATP_DATABASE_URL`` is configured the
engine is ``None`` and the :func:`get_session` dependency answers with a
clear ``503 database_not_configured`` - preserving the Milestone 1
zero-config boot behaviour.
"""

from __future__ import annotations

from collections.abc import AsyncIterator

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, create_async_engine

from app.core.config import Settings
from app.core.errors import AppError


def create_engine_from_settings(settings: Settings) -> AsyncEngine | None:
    """Create the async engine from configuration, or ``None`` if unconfigured.

    Engine creation is lazy (no connection is attempted here), so importing
    the app without a database configured is safe.
    """
    if not settings.database_url:
        return None
    return create_async_engine(
        settings.database_url,
        echo=settings.database_echo,
        pool_pre_ping=True,
    )


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    """FastAPI dependency yielding a per-request :class:`AsyncSession`.

    Raises:
        AppError: 503 ``database_not_configured`` when no database URL is set.
    """
    factory = getattr(request.app.state, "session_factory", None)
    if factory is None:
        raise AppError(
            status_code=503,
            code="database_not_configured",
            message=(
                "No database configured. Set ATP_DATABASE_URL in backend/.env "
                "(e.g. postgresql+asyncpg://user:pass@localhost:5432/atp) and "
                "run 'alembic upgrade head'."
            ),
        )
    async with factory() as session:
        yield session
