"""Scenario endpoints + Scenario Selection Manager (module 5, milestone 5).

* ``POST   /applications/{id}/scenarios/generate`` - queue generation
* ``GET    /applications/{id}/scenarios``          - list + filters
* ``GET    /scenarios/{id}``                       - detail
* ``PATCH  /scenarios/{id}``                       - edit (steps validated)
* ``POST   /scenarios/{id}/approve|reject``        - lifecycle
* ``DELETE /scenarios/{id}``                       - archive
* ``POST   /applications/{id}/scenarios/select``   - bulk selection
* ``GET    /scenarios/tasks/{task_id}``            - generation task status
* ``POST   /scenarios/tasks/{task_id}/cancel``     - cancel a generation task
"""

from __future__ import annotations

import logging
import uuid
from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.db.session import get_session
from app.models import Application, Exploration, RunnerTask, Scenario
from app.schemas.common import Page as PageEnvelope
from app.schemas.exploration import TaskCreated
from app.schemas.scenario import (
    GenerateScenariosRequest,
    ScenarioRead,
    ScenarioSelectionResult,
    ScenarioSelectRequest,
    ScenarioUpdate,
)
from app.services import generator, runner_queue, scenario_service
from app.services.ai import cancellation

logger = logging.getLogger(__name__)

router = APIRouter(tags=["scenarios"])

_STATUSES = {"draft", "approved", "rejected", "archived"}
_CATEGORIES = {"smoke", "navigation", "form_validation", "edge_case", "regression"}


async def _application_or_404(
    session: AsyncSession, application_id: uuid.UUID
) -> Application:
    application = await session.get(Application, application_id)
    if application is None:
        raise AppError(404, "not_found", f"application {application_id} not found")
    return application


# ------------------------------------------------------------------ generate


@router.post(
    "/applications/{application_id}/scenarios/generate",
    response_model=TaskCreated,
    status_code=202,
    summary="Queue scenario generation from an exploration",
)
async def generate_scenarios(
    application_id: uuid.UUID,
    body: GenerateScenariosRequest,
    session: AsyncSession = Depends(get_session),
) -> TaskCreated:
    await _application_or_404(session, application_id)
    exploration = await session.get(Exploration, body.exploration_id)
    if exploration is None or exploration.application_id != application_id:
        raise AppError(404, "not_found", f"exploration {body.exploration_id} not found")
    try:
        task = await generator.enqueue_generation(session, exploration=exploration)
    except generator.GeneratorError as exc:
        code = {
            "exploration_not_completed": "exploration_not_completed",
            "invalid_payload": "invalid_exploration_config",
        }.get(exc.code, "generation_failed")
        raise AppError(409 if code != "generation_failed" else 422, code, exc.message) from exc
    return TaskCreated(
        task_id=task.id,
        kind="generate_scenarios",
        message=(
            "Scenario generation queued; a runner will generate, validate and "
            "persist draft scenarios."
        ),
    )


@router.get(
    "/applications/{application_id}/scenarios",
    response_model=PageEnvelope[ScenarioRead],
    summary="List scenarios (filter: status, category, selected)",
)
async def list_scenarios(
    application_id: uuid.UUID,
    status: str | None = Query(default=None),
    category: str | None = Query(default=None),
    selected: bool | None = Query(default=None),
    exploration_id: uuid.UUID | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    session: AsyncSession = Depends(get_session),
) -> PageEnvelope[ScenarioRead]:
    await _application_or_404(session, application_id)
    if status is not None and status not in _STATUSES:
        raise AppError(
            422, "invalid_status", f"status must be one of {sorted(_STATUSES)}"
        )
    if category is not None and category not in _CATEGORIES:
        raise AppError(
            422, "invalid_category", f"category must be one of {sorted(_CATEGORIES)}"
        )
    rows, total = await scenario_service.list_scenarios(
        session,
        application_id=application_id,
        status=status,
        category=category,
        selected=selected,
        exploration_id=exploration_id,
        limit=limit,
        offset=offset,
    )
    return PageEnvelope[ScenarioRead](
        items=[ScenarioRead.model_validate(row) for row in rows], total=total
    )


# ---------------------------------------------------------------------- CRUD


async def _scenario_or_404(
    session: AsyncSession, scenario_id: uuid.UUID
) -> Scenario:
    return await scenario_service.get_scenario_or_404(session, scenario_id)


@router.get(
    "/scenarios/{scenario_id}",
    response_model=ScenarioRead,
    summary="Scenario detail",
)
async def get_scenario(
    scenario_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
) -> ScenarioRead:
    scenario = await _scenario_or_404(session, scenario_id)
    return ScenarioRead.model_validate(scenario)


@router.patch(
    "/scenarios/{scenario_id}",
    response_model=ScenarioRead,
    summary="Edit a scenario (steps are schema-validated)",
)
async def update_scenario(
    scenario_id: uuid.UUID,
    body: ScenarioUpdate,
    session: AsyncSession = Depends(get_session),
) -> ScenarioRead:
    scenario = await _scenario_or_404(session, scenario_id)
    updated = await scenario_service.update_scenario(
        session, scenario, fields=body.model_dump(exclude_unset=True)
    )
    return ScenarioRead.model_validate(updated)


@router.post(
    "/scenarios/{scenario_id}/approve",
    response_model=ScenarioRead,
    summary="Approve a scenario (draft -> approved)",
)
async def approve_scenario(
    scenario_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
) -> ScenarioRead:
    scenario = await _scenario_or_404(session, scenario_id)
    updated = await scenario_service.set_status(session, scenario, status="approved")
    return ScenarioRead.model_validate(updated)


@router.post(
    "/scenarios/{scenario_id}/reject",
    response_model=ScenarioRead,
    summary="Reject a scenario (draft -> rejected)",
)
async def reject_scenario(
    scenario_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
) -> ScenarioRead:
    scenario = await _scenario_or_404(session, scenario_id)
    updated = await scenario_service.set_status(session, scenario, status="rejected")
    return ScenarioRead.model_validate(updated)


@router.delete(
    "/scenarios/{scenario_id}",
    response_model=ScenarioRead,
    summary="Archive a scenario (soft delete)",
)
async def archive_scenario(
    scenario_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
) -> ScenarioRead:
    scenario = await _scenario_or_404(session, scenario_id)
    updated = await scenario_service.set_status(session, scenario, status="archived")
    return ScenarioRead.model_validate(updated)


# ------------------------------------------------------------------ selection


@router.post(
    "/applications/{application_id}/scenarios/select",
    response_model=ScenarioSelectionResult,
    summary="Bulk-select scenarios for the next run",
)
async def select_scenarios(
    application_id: uuid.UUID,
    body: ScenarioSelectRequest,
    session: AsyncSession = Depends(get_session),
) -> ScenarioSelectionResult:
    await _application_or_404(session, application_id)
    rows, selected, deselected = await scenario_service.select_scenarios(
        session,
        application_id=application_id,
        scenario_ids=body.scenario_ids,
    )
    return ScenarioSelectionResult(
        selected=selected,
        deselected=deselected,
        scenarios=[ScenarioRead.model_validate(row) for row in rows],
    )


# --------------------------------------------------------- generation tasks


@router.get(
    "/scenarios/tasks/{task_id}",
    response_model=dict,
    summary="Generation task status + result summary",
)
async def get_generation_task(
    task_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    task = await session.get(RunnerTask, task_id)
    if task is None or task.kind != "generate_scenarios":
        raise AppError(404, "not_found", f"generation task {task_id} not found")
    return {
        "task_id": str(task.id),
        "kind": task.kind,
        "status": task.status,
        "summary": task.summary,
        "error": task.error,
        "created_at": task.created_at,
        "started_at": task.started_at,
        "finished_at": task.finished_at,
    }


@router.post(
    "/scenarios/tasks/{task_id}/cancel",
    response_model=dict,
    summary="Cancel a pending/leased generation task",
)
async def cancel_generation_task(
    task_id: uuid.UUID,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    task = await session.get(RunnerTask, task_id)
    if task is None or task.kind != "generate_scenarios":
        raise AppError(404, "not_found", f"generation task {task_id} not found")
    cancellation.set_event(task_id)
    task = await runner_queue.cancel_task(session, task_id=task_id)
    if task is None:
        raise AppError(404, "not_found", "task disappeared")
    # Cancelling generation never touches the exploration itself - the
    # app map stays available for re-generation.
    return {"task_id": str(task.id), "status": task.status}