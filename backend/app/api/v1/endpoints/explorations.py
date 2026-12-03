"""Exploration endpoints (module 4, milestone 5).

* ``POST /applications/{id}/explorations``       - validate config, queue explore task
* ``GET  /applications/{id}/explorations``       - list (status filter, page)
* ``GET  /explorations/{id}``                    - detail + stats
* ``GET  /explorations/{id}/app-map``            - pages + features
* ``GET  /explorations/{id}/events``             - SSE progress stream
* ``POST /explorations/{id}/cancel``             - cancel task + synthesis
"""

from __future__ import annotations

import logging
import uuid

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AppError
from app.db.base import utcnow
from app.db.session import get_session
from app.models import Application, Exploration, Feature, Page
from app.schemas.common import Page as PageEnvelope
from app.schemas.exploration import (
    AppMapRead,
    ExplorationConfigRequest,
    ExplorationCreated,
    ExplorationRead,
    FeatureRead,
    PageRead,
)
from app.services import explorer, runner_queue
from app.services.ai import cancellation

logger = logging.getLogger(__name__)

router = APIRouter(tags=["explorations"])


async def _get_exploration_or_404(
    session: AsyncSession, exploration_id: uuid.UUID
) -> Exploration:
    exploration = await session.get(Exploration, exploration_id)
    if exploration is None:
        raise AppError(404, "not_found", f"exploration {exploration_id} not found")
    return exploration


async def _get_application_or_404(
    session: AsyncSession, application_id: uuid.UUID
) -> Application:
    application = await session.get(Application, application_id)
    if application is None:
        raise AppError(404, "not_found", f"application {application_id} not found")
    return application


# --------------------------------------------------------------- exploration


@router.post(
    "/applications/{application_id}/explorations",
    response_model=ExplorationCreated,
    status_code=202,
    summary="Start an AI exploration",
)
async def start_exploration(
    application_id: uuid.UUID,
    body: ExplorationConfigRequest | None = None,
    request: Request = None,
    session: AsyncSession = Depends(get_session),
) -> ExplorationCreated:
    application = await _get_application_or_404(session, application_id)
    # extra="forbid" on the schema rejects unknown keys with 422; here we
    # normalise to plain dicts for the queue payload.
    config = body.model_dump(exclude_none=True) if body else {}
    settings: Settings = request.app.state.settings
    try:
        exploration, task = await explorer.start_exploration(
            session,
            application=application,
            config=config,
            ai_model=settings.ai_model,
        )
    except explorer.ExplorationConfigError as exc:
        raise AppError(422, "invalid_exploration_config", str(exc)) from exc
    return ExplorationCreated(
        exploration=ExplorationRead.from_model(exploration),
        task_id=str(task.id),
        message="Exploration queued; a runner will claim the explore task.",
    )


@router.get(
    "/applications/{application_id}/explorations",
    response_model=PageEnvelope[ExplorationRead],
    summary="List explorations for an application",
)
async def list_explorations(
    application_id: uuid.UUID,
    status: str | None = Query(
        default=None, description="queued | running | completed | failed | cancelled"
    ),
    limit: int = Query(default=20, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    session: AsyncSession = Depends(get_session),
) -> PageEnvelope[ExplorationRead]:
    await _get_application_or_404(session, application_id)
    stmt = select(Exploration).where(Exploration.application_id == application_id)
    if status is not None:
        stmt = stmt.where(Exploration.status == status)
    rows = (await session.scalars(stmt.order_by(Exploration.id))).all()
    total = len(rows)
    page = rows[offset : offset + limit]
    return PageEnvelope[ExplorationRead](
        items=[ExplorationRead.from_model(row) for row in page], total=total
    )


@router.get(
    "/explorations/{exploration_id}",
    response_model=ExplorationRead,
    summary="Exploration detail (status + stats)",
)
async def get_exploration(
    exploration_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
) -> ExplorationRead:
    exploration = await _get_exploration_or_404(session, exploration_id)
    return ExplorationRead.from_model(exploration)


@router.get(
    "/explorations/{exploration_id}/app-map",
    response_model=AppMapRead,
    summary="Persisted app map (pages + features)",
)
async def get_app_map(
    exploration_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
) -> AppMapRead:
    exploration = await _get_exploration_or_404(session, exploration_id)
    pages = (
        await session.scalars(
            select(Page)
            .where(Page.exploration_id == exploration_id)
            .order_by(Page.id)
        )
    ).all()
    features = (
        await session.scalars(
            select(Feature)
            .where(Feature.exploration_id == exploration_id)
            .order_by(Feature.id)
        )
    ).all()
    return AppMapRead(
        exploration_id=exploration.id,
        status=exploration.status,
        pages=[PageRead.model_validate(page) for page in pages],
        features=[FeatureRead.model_validate(feature) for feature in features],
    )


@router.get(
    "/explorations/{exploration_id}/events",
    summary="SSE stream: page visited / features found / done",
    response_class=StreamingResponse,
)
async def exploration_events(
    exploration_id: uuid.UUID,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> StreamingResponse:
    await _get_exploration_or_404(session, exploration_id)
    factory = request.app.state.session_factory
    if factory is None:
        raise AppError(
            503, "database_not_configured", "no database configured for event stream"
        )
    stream = explorer.sse_exploration_events(factory, exploration_id)

    async def event_source():
        async for chunk in stream:
            if await request.is_disconnected():
                return
            yield chunk

    return StreamingResponse(
        event_source(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post(
    "/explorations/{exploration_id}/cancel",
    response_model=ExplorationRead,
    summary="Cancel a queued/running exploration",
)
async def cancel_exploration(
    exploration_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
) -> ExplorationRead:
    exploration = await _get_exploration_or_404(session, exploration_id)
    if exploration.status in explorer.TERMINAL_STATUSES:
        return ExplorationRead.from_model(exploration)
    task_id = (exploration.config or {}).get("task_id")
    if task_id:
        try:
            await runner_queue.cancel_task(session, task_id=uuid.UUID(str(task_id)))
        except ValueError:
            logger.warning("exploration %s has malformed task_id %r", exploration_id, task_id)
    cancellation.set_event(exploration_id)
    exploration.status = "cancelled"
    exploration.finished_at = utcnow()
    await session.commit()
    logger.info("exploration %s cancelled", exploration_id)
    return ExplorationRead.from_model(exploration)