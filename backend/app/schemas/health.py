"""Response models for the health endpoint."""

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
    """Payload returned by ``GET /api/v1/health``."""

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
