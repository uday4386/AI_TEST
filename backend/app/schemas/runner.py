"""Request/response models for the runner protocol (module 3/7).

The runner protocol is internal: every endpoint requires the
``X-Runner-Token`` header (docs/SECURITY.md §3). These schemas define the
wire contract between the backend task queue and standalone runner
processes (``python -m app.runner``, docs/ARCHITECTURE.md §8).
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

TaskKind = Literal[
    "explore", "execute_run", "verify_login", "verify_connectivity", "scenario"
]
TaskStatus = Literal["pending", "leased", "running", "completed", "failed", "cancelled"]
StepStatus = Literal["passed", "failed", "error", "skipped"]

# ------------------------------------------------------------------ heartbeat


class HeartbeatRequest(BaseModel):
    runner_id: str = Field(min_length=1, max_length=120)
    capabilities: list[str] = Field(default_factory=list, max_length=50)


class HeartbeatResponse(BaseModel):
    runner_id: str
    # Number of tasks whose lease was extended by this heartbeat.
    refreshed: int
    server_time: datetime


# ---------------------------------------------------------------------- lease


class LeaseResponse(BaseModel):
    """A leased task handed to a runner."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    kind: str
    application_id: uuid.UUID
    payload: dict[str, Any]
    attempts: int
    lease_expires_at: datetime | None = None


# ------------------------------------------------------------------- progress


class StepProgress(BaseModel):
    """One declarative step result streamed by the runner (M4 step model)."""

    step_index: int = Field(ge=0)
    action: str = Field(min_length=1, max_length=60)
    status: StepStatus
    duration_ms: int | None = Field(default=None, ge=0)
    target: dict[str, Any] | None = None
    expected: dict[str, Any] | None = None
    actual: dict[str, Any] | None = None
    log: str | None = Field(default=None, max_length=20_000)


class ProgressRequest(BaseModel):
    runner_id: str = Field(min_length=1, max_length=120)
    # Optional free-form progress note (e.g. "step 3/9").
    message: str | None = Field(default=None, max_length=2_000)
    steps: list[StepProgress] = Field(default_factory=list, max_length=200)


class ProgressResponse(BaseModel):
    task_id: uuid.UUID
    accepted: int


# ------------------------------------------------------------------ complete


class CompleteRequest(BaseModel):
    runner_id: str = Field(min_length=1, max_length=120)
    summary: dict[str, Any] = Field(default_factory=dict)


class CompleteResponse(BaseModel):
    task_id: uuid.UUID
    status: str


# ----------------------------------------------------------------------- fail


class FailRequest(BaseModel):
    runner_id: str = Field(min_length=1, max_length=120)
    error: str = Field(min_length=1, max_length=10_000)
    # When true the backend marks the task failed immediately instead of
    # retrying (useful for deterministic failures like unknown actions).
    retryable: bool = True


class FailResponse(BaseModel):
    task_id: uuid.UUID
    status: str  # pending (will retry) | failed
    attempts: int


# ------------------------------------------------------------------- artifacts


class ArtifactRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    task_id: uuid.UUID | None = None
    run_id: uuid.UUID | None = None
    result_id: uuid.UUID | None = None
    name: str | None = None
    type: str
    size_bytes: int | None = None
    content_type: str | None = None
    created_at: datetime


class ArtifactUploadResponse(BaseModel):
    id: uuid.UUID
    type: str
    size_bytes: int


# ---------------------------------------------------------------- task status


class TaskRead(BaseModel):
    """Admin/queue view of a task (platform-token guarded)."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    kind: str
    application_id: uuid.UUID
    payload: dict[str, Any]
    status: str
    run_id: uuid.UUID | None = None
    runner_id: str | None = None
    lease_expires_at: datetime | None = None
    attempts: int
    summary: dict[str, Any] | None = None
    error: str | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class TaskListResponse(BaseModel):
    items: list[TaskRead]
    total: int


class TaskEnqueuedResponse(BaseModel):
    """Returned when the platform queues work for a runner (e.g. /test)."""

    task_id: uuid.UUID
    kind: str
    status: str
    message: str