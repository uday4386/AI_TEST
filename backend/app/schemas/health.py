"""Response models for the health endpoints."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class AppInfo(BaseModel):
    """Identity of the running service."""

    name: str = Field(description="Human-readable service name.")
    version: str = Field(description="Backend package version.")
    environment: str = Field(description="Deployment environment (development/staging/production).")


class HealthResponse(BaseModel):
    """Payload returned by ``GET /api/v1/health`` (liveness)."""

    status: Literal["ok"] = Field(
        default="ok",
        description="Always 'ok' when the service serves this response.",
    )
    app: AppInfo
    timestamp: datetime = Field(description="UTC time at which the check was served.")
    uptime_seconds: float = Field(
        ge=0,
        description="Seconds elapsed since this application instance started.",
    )


class DependencyCheck(BaseModel):
    """Status of one dependency in the readiness report.

    ``ok``/``error`` are live-probe results; ``configured``/
    ``not_configured`` describe optional subsystems that are not (yet)
    part of this service's request path.
    """

    status: Literal["ok", "error", "configured", "not_configured"]
    detail: str | None = None


class ReadinessResponse(BaseModel):
    """Payload returned by ``GET /api/v1/health/ready``."""

    status: Literal["ok", "degraded"] = Field(
        description="'degraded' (HTTP 503) when a configured dependency fails its probe."
    )
    checks: dict[str, DependencyCheck]
