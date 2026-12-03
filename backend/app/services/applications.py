"""Application registry service (module 1: Application Connection).

Owns CRUD, the connectivity probe and scope handling. HTTP concerns
(status codes, error envelopes) stay in the endpoint layer, which
translates the domain exceptions raised here.
"""

from __future__ import annotations

import logging
import time
import uuid
from collections.abc import Sequence
from typing import Any

import httpx
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import utcnow
from app.models import Application
from app.services.url_policy import (
    default_scope,
    host_of,
    is_in_scope,
    validate_target_url,
)

logger = logging.getLogger(__name__)


class DuplicateApplicationName(Exception):
    """Raised when a name collides with an existing application."""

    def __init__(self, name: str) -> None:
        super().__init__(f"application name {name!r} already exists")
        self.name = name


class ScopeViolationError(Exception):
    """Raised when an update would move the app outside its scope."""


async def list_applications(
    session: AsyncSession,
    *,
    limit: int = 50,
    offset: int = 0,
    include_archived: bool = False,
) -> tuple[Sequence[Application], int]:
    """Return a page of applications plus the total matching count."""
    stmt = select(Application)
    if not include_archived:
        stmt = stmt.where(Application.status != "archived")
    total = await session.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = (
        await session.scalars(
            stmt.order_by(Application.created_at.desc()).limit(limit).offset(offset)
        )
    ).all()
    return rows, int(total or 0)


async def get_application(session: AsyncSession, application_id: uuid.UUID) -> Application | None:
    return await session.get(Application, application_id)


async def create_application(
    session: AsyncSession,
    *,
    name: str,
    base_url: str,
    description: str | None = None,
    scope: dict[str, Any] | None = None,
) -> Application:
    """Register a new application after URL-policy validation.

    Raises:
        UrlPolicyError: The base_url violates the target policy.
        DuplicateApplicationName: The name is already taken.
    """
    validate_target_url(base_url)
    effective_scope = scope if scope is not None else default_scope(base_url)
    application = Application(
        name=name.strip(),
        base_url=base_url.strip(),
        description=description,
        status="active",
        scope=effective_scope,
    )
    session.add(application)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise DuplicateApplicationName(name) from exc
    logger.info(
        "registered application %r (id=%s, base_url=%s)",
        application.name,
        application.id,
        application.base_url,
    )
    return application


async def update_application(
    session: AsyncSession,
    application: Application,
    *,
    name: str | None = None,
    base_url: str | None = None,
    description: str | None = None,
    status: str | None = None,
    scope: dict[str, Any] | None = None,
) -> Application:
    """Apply a partial update; revalidates URL policy and scope coverage.

    Raises:
        UrlPolicyError: New base_url violates the target policy.
        ScopeViolationError: New base_url falls outside the stored scope.
        DuplicateApplicationName: Renamed onto an existing name.
    """
    if name is not None and name.strip() != application.name:
        application.name = name.strip()
    if base_url is not None and base_url.strip() != application.base_url:
        new_url = base_url.strip()
        validate_target_url(new_url)
        effective_scope = scope if scope is not None else application.scope
        if effective_scope and not is_in_scope(new_url, effective_scope):
            raise ScopeViolationError(
                f"new base_url host {host_of(new_url)!r} is outside the application scope"
            )
        application.base_url = new_url
    if description is not None:
        application.description = description
    if status is not None:
        application.status = status
    if scope is not None:
        application.scope = scope
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise DuplicateApplicationName(application.name) from exc
    return application


async def archive_application(session: AsyncSession, application: Application) -> Application:
    """Soft-delete: mark archived (history referencing it stays intact)."""
    application.status = "archived"
    await session.commit()
    logger.info("archived application %r (id=%s)", application.name, application.id)
    return application


async def probe_target(url: str, timeout_seconds: float) -> dict[str, Any]:
    """Perform a real HTTP GET against the target; never raises on
    transport errors - they are reported inside the result.

    Any HTTP status counts as "reachable" (a 404 still proves the server
    answered); only connection/timeout/protocol failures do not.
    """
    started = time.perf_counter()
    result: dict[str, Any] = {
        "url": url,
        "reachable": False,
        "status_code": None,
        "latency_ms": None,
        "error": None,
        "checked_at": None,
    }
    try:
        async with httpx.AsyncClient(timeout=timeout_seconds, follow_redirects=False) as client:
            response = await client.get(url)
        result["reachable"] = True
        result["status_code"] = response.status_code
    except httpx.HTTPError as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"
    result["latency_ms"] = round((time.perf_counter() - started) * 1000, 2)
    result["checked_at"] = utcnow().isoformat()
    return result


async def record_verification(
    session: AsyncSession, application: Application, result: dict[str, Any]
) -> Application:
    """Persist the latest probe result on the application row."""
    application.last_verification = result
    application.last_verified_at = utcnow()
    await session.commit()
    return application
