"""Endpoint helpers shared across resource routers."""

from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.models import Application
from app.services import applications as applications_service


async def ensure_application(session: AsyncSession, application_id: uuid.UUID) -> Application:
    """Load an application or raise the standard 404 envelope error."""
    application = await applications_service.get_application(session, application_id)
    if application is None:
        raise AppError(404, "not_found", f"application {application_id} not found")
    return application
