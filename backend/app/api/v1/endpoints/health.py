"""Health endpoints.

* ``GET /api/v1/health``      - liveness: process is up and serving
  (implemented in Milestone 1).
* ``GET /api/v1/health/ready`` - readiness: real probes of configured
  dependencies (database connectivity probe added in Milestone 2; AI
  provider, vault and runner auth report configuration state).
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime

from fastapi import APIRouter, Request, Response
from sqlalchemy import text

from app.core.config import Settings
from app.schemas.health import AppInfo, DependencyCheck, HealthResponse, ReadinessResponse

logger = logging.getLogger(__name__)

router = APIRouter()


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="Service health check",
    description=(
        "Liveness probe for the backend service. Returns application "
        "metadata and uptime; use /health/ready for dependency probes."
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


@router.get(
    "/health/ready",
    response_model=ReadinessResponse,
    summary="Dependency readiness",
    description=(
        "Probes configured dependencies. The database is probed live "
        "(SELECT 1) when ATP_DATABASE_URL is set; a probe failure returns "
        "HTTP 503 with status 'degraded'. Optional subsystems (vault, AI "
        "provider, runner auth) report whether they are configured."
    ),
)
async def readiness_check(request: Request, response: Response) -> ReadinessResponse:
    settings: Settings = request.app.state.settings
    engine = getattr(request.app.state, "engine", None)
    checks: dict[str, DependencyCheck] = {}
    degraded = False

    if engine is None:
        checks["database"] = DependencyCheck(
            status="not_configured", detail="ATP_DATABASE_URL is not set"
        )
    else:
        try:
            async with engine.connect() as connection:
                await connection.execute(text("SELECT 1"))
            checks["database"] = DependencyCheck(status="ok", detail=None)
        except Exception as exc:  # noqa: BLE001 - readiness must report any failure
            degraded = True
            checks["database"] = DependencyCheck(
                status="error", detail=f"{type(exc).__name__}: {exc}"
            )

    vault_configured = settings.master_key is not None
    checks["credential_vault"] = DependencyCheck(
        status="configured" if vault_configured else "not_configured",
        detail=None if vault_configured else "ATP_MASTER_KEY is not set",
    )
    ai_configured = settings.ai_api_key is not None and settings.ai_model is not None
    checks["ai_provider"] = DependencyCheck(
        status="configured" if ai_configured else "not_configured",
        detail=(
            None
            if ai_configured
            else "ATP_AI_API_KEY / ATP_AI_MODEL not set (used from Milestone 5)"
        ),
    )
    runner_configured = settings.runner_token is not None
    checks["runner_auth"] = DependencyCheck(
        status="configured" if runner_configured else "not_configured",
        detail=None if runner_configured else "ATP_RUNNER_TOKEN not set (used from Milestone 4)",
    )

    if degraded:
        response.status_code = 503
    return ReadinessResponse(
        status="degraded" if degraded else "ok",
        checks=checks,
    )
