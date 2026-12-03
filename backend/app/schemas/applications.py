"""Request/response models for the Application Connection endpoints."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

ApplicationStatus = Literal["active", "paused", "archived"]


class ApplicationScope(BaseModel):
    """Authorisation boundary for exploration/execution (docs/SECURITY.md §2).

    ``allowed_hosts`` entries match exactly or as ``*.example.com``
    wildcards; ``path_prefixes`` (optional) restrict paths below the host.
    """

    allowed_hosts: list[str] = Field(default_factory=list)
    path_prefixes: list[str] = Field(default_factory=list)


class ApplicationCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    base_url: str = Field(min_length=1, max_length=2048)
    description: str | None = Field(default=None, max_length=2000)
    scope: ApplicationScope | None = None


class ApplicationUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    base_url: str | None = Field(default=None, min_length=1, max_length=2048)
    description: str | None = Field(default=None, max_length=2000)
    status: ApplicationStatus | None = None
    scope: ApplicationScope | None = None


class ApplicationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    base_url: str
    description: str | None
    status: str
    scope: dict[str, Any] | None
    last_verification: dict[str, Any] | None
    last_verified_at: datetime | None
    created_at: datetime
    updated_at: datetime


class ConnectivityResult(BaseModel):
    """Outcome of a real HTTP probe against the target (module 1)."""

    url: str
    reachable: bool
    status_code: int | None = None
    latency_ms: float | None = None
    error: str | None = None
    checked_at: datetime
