"""Health-check endpoint (Milestone 1).

Reports that the service process is up and serving requests, together with
identity and uptime metadata. Dependency probes (database, AI provider,
runner fleet) arrive with a dedicated readiness endpoint in Milestone 2 and
later - see ``docs/API.md``.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime

from fastapi import APIRouter, Request

from app.core.config import Settings
from app.schemas.health import AppInfo, HealthResponse

logger = logging.getLogger(__name__)

router = APIRouter()


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="Service health check",
    description=(
        "Liveness probe for the backend service. Returns application "
        "metadata and uptime; it does not yet probe downstream dependencies "
        "(those checks are added in Milestone 2)."
    ),
)
def health_check(request: Request) -> HealthResponse:
    settings: Settings = request.app.state.settings
    started_at: datetime = request.app.state.started_at
    uptime_seconds = (datetime.now(UTC) - started_at).total_seconds()

    logger.debug("Health check served")
    return HealthResponse(
        app=AppInfo(
            name=settings.app_name,
            version=settings.app_version,
            environment=settings.environment,
        ),
        timestamp=datetime.now(UTC),
        uptime_seconds=max(uptime_seconds, 0.0),
    )
