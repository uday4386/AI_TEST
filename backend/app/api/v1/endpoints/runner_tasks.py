"""Platform-facing read endpoints for the runner task queue (M4).

Runners talk to ``/api/v1/runner/*`` (X-Runner-Token); these endpoints let
the UI/API consumers inspect queued and finished work (task kind, status,
attempts, summary, error) under the normal platform guard. Artifact files
are served from M6's report endpoints; this surface exposes their metadata
through the task's summary and the artifacts table.
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.db.session import get_session
from app.schemas.runner import TaskListResponse, TaskRead
from app.services import runner_queue

router = APIRouter(prefix="/runner-tasks", tags=["runner-tasks"])

_VALID_STATUSES = frozenset(
    {"pending", "leased", "running", "completed", "failed", "cancelled"}
)


@router.get("", response_model=TaskListResponse, summary="List runner tasks")
async def list_runner_tasks(
    application_id: uuid.UUID | None = None,
    status: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    session: AsyncSession = Depends(get_session),
) -> TaskListResponse:
    if status is not None and status not in _VALID_STATUSES:
        raise AppError(
            422,
            "invalid_status",
            f"status must be one of {sorted(_VALID_STATUSES)}",
        )
    items, total = await runner_queue.list_tasks(
        session,
        application_id=application_id,
        status=status,
        limit=limit,
        offset=offset,
    )
    return TaskListResponse(
        items=[TaskRead.model_validate(item) for item in items], total=total
    )


@router.get("/{task_id}", response_model=TaskRead, summary="Runner task detail")
async def get_runner_task(
    task_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
) -> TaskRead:
    task = await runner_queue.get_task(session, task_id)
    if task is None:
        raise AppError(404, "not_found", f"runner task {task_id} not found")
    return TaskRead.model_validate(task)