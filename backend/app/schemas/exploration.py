"""Request/response models for the Exploration endpoints (module 4, M5)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

ExplorationStatus = Literal["queued", "running", "completed", "failed", "cancelled"]


class ExplorationConfigRequest(BaseModel):
    """Exploration config; all budgets are validated + bounded server-side."""

    model_config = {"extra": "forbid"}

    start_url: str | None = Field(
        default=None, max_length=2048, description="Defaults to the application base_url"
    )
    max_pages: int | None = Field(default=None, ge=1, le=200)
    depth: int | None = Field(default=None, ge=0, le=6)
    max_tokens: int | None = Field(default=None, ge=1_000, le=5_000_000)
    path_filters: list[str] | None = Field(
        default=None, description="Optional absolute path prefixes to include"
    )
    auth_profile_id: uuid.UUID | None = Field(
        default=None,
        description="Use this auth profile's login (credential) for authenticated exploration",
    )


class ExplorationRead(BaseModel):
    id: uuid.UUID
    application_id: uuid.UUID
    status: ExplorationStatus
    ai_model: str | None = None
    config: dict[str, Any] | None = None
    stats: dict[str, Any] | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None
    task_id: str | None = Field(
        default=None, description="Runner task driving this exploration"
    )

    model_config = {"from_attributes": True}

    @classmethod
    def from_model(cls, model: Any) -> ExplorationRead:
        config = model.config or {}
        task_id = config.get("task_id")
        return cls(
            id=model.id,
            application_id=model.application_id,
            status=model.status,
            ai_model=model.ai_model,
            config=config or None,
            stats=model.stats,
            started_at=model.started_at,
            finished_at=model.finished_at,
            task_id=str(task_id) if task_id else None,
        )


class PageRead(BaseModel):
    id: uuid.UUID
    url: str
    title: str | None = None
    discovered_from_id: uuid.UUID | None = None
    dom_snapshot_path: str | None = None

    model_config = {"from_attributes": True}


class FeatureRead(BaseModel):
    id: uuid.UUID
    page_id: uuid.UUID | None = None
    name: str
    kind: str
    location: dict[str, Any] | None = None
    description: str | None = None

    model_config = {"from_attributes": True}


class AppMapRead(BaseModel):
    """Persisted app map: pages with their discovered features."""

    exploration_id: uuid.UUID
    status: ExplorationStatus
    pages: list[PageRead]
    features: list[FeatureRead]


class ExplorationCreated(BaseModel):
    exploration: ExplorationRead
    task_id: str
    message: str


class TaskCreated(BaseModel):
    """The ``/scenarios/generate`` queue response (API.md)."""

    task_id: uuid.UUID
    kind: str = "generate_scenarios"
    status: Literal["pending"] = "pending"
    message: str

    model_config = {"from_attributes": True}