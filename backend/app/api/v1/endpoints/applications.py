"""Application Connection endpoints (module 1)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AppError
from app.db.session import get_session
from app.schemas.applications import (
    ApplicationCreate,
    ApplicationRead,
    ApplicationUpdate,
    ConnectivityResult,
)
from app.schemas.common import Page
from app.services import applications as service
from app.services.applications import DuplicateApplicationName, ScopeViolationError
from app.services.url_policy import UrlPolicyError, validate_target_url

router = APIRouter(prefix="/applications", tags=["applications"])


@router.get("", response_model=Page[ApplicationRead], summary="List applications")
async def list_applications(
    session: AsyncSession = Depends(get_session),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    include_archived: bool = Query(default=False),
) -> Page[ApplicationRead]:
    items, total = await service.list_applications(
        session, limit=limit, offset=offset, include_archived=include_archived
    )
    return Page[ApplicationRead](
        items=[ApplicationRead.model_validate(item) for item in items],
        total=total,
    )


@router.post(
    "",
    response_model=ApplicationRead,
    status_code=status.HTTP_201_CREATED,
    summary="Register an application",
)
async def create_application(
    payload: ApplicationCreate,
    session: AsyncSession = Depends(get_session),
) -> ApplicationRead:
    try:
        application = await service.create_application(
            session,
            name=payload.name,
            base_url=payload.base_url,
            description=payload.description,
            scope=payload.scope.model_dump() if payload.scope is not None else None,
        )
    except UrlPolicyError as exc:
        raise AppError(
            422, "invalid_target_url", str(exc), details={"base_url": payload.base_url}
        ) from exc
    except DuplicateApplicationName as exc:
        raise AppError(409, "duplicate_name", str(exc)) from exc
    return ApplicationRead.model_validate(application)


@router.get("/{application_id}", response_model=ApplicationRead, summary="Application detail")
async def get_application(
    application_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
) -> ApplicationRead:
    application = await service.get_application(session, application_id)
    if application is None:
        raise AppError(404, "not_found", f"application {application_id} not found")
    return ApplicationRead.model_validate(application)


@router.patch("/{application_id}", response_model=ApplicationRead, summary="Update an application")
async def update_application(
    application_id: uuid.UUID,
    payload: ApplicationUpdate,
    session: AsyncSession = Depends(get_session),
) -> ApplicationRead:
    application = await service.get_application(session, application_id)
    if application is None:
        raise AppError(404, "not_found", f"application {application_id} not found")
    try:
        application = await service.update_application(
            session,
            application,
            name=payload.name,
            base_url=payload.base_url,
            description=payload.description,
            status=payload.status,
            scope=payload.scope.model_dump() if payload.scope is not None else None,
        )
    except UrlPolicyError as exc:
        raise AppError(
            422, "invalid_target_url", str(exc), details={"base_url": payload.base_url}
        ) from exc
    except ScopeViolationError as exc:
        raise AppError(422, "scope_violation", str(exc)) from exc
    except DuplicateApplicationName as exc:
        raise AppError(409, "duplicate_name", str(exc)) from exc
    return ApplicationRead.model_validate(application)


@router.delete(
    "/{application_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Archive an application (soft delete)",
)
async def archive_application(
    application_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
) -> None:
    application = await service.get_application(session, application_id)
    if application is None:
        raise AppError(404, "not_found", f"application {application_id} not found")
    await service.archive_application(session, application)


@router.post(
    "/{application_id}/verify",
    response_model=ConnectivityResult,
    summary="Probe target reachability",
    description=(
        "Performs a real HTTP GET against the application's base_url from "
        "this machine (so localhost and private-network targets are "
        "reachable) and persists the result on the application."
    ),
)
async def verify_application(
    application_id: uuid.UUID,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> ConnectivityResult:
    settings: Settings = request.app.state.settings
    application = await service.get_application(session, application_id)
    if application is None:
        raise AppError(404, "not_found", f"application {application_id} not found")
    try:
        validate_target_url(application.base_url)
    except UrlPolicyError as exc:
        raise AppError(
            422, "invalid_target_url", str(exc), details={"base_url": application.base_url}
        ) from exc
    result = await service.probe_target(application.base_url, settings.connectivity_timeout_seconds)
    await service.record_verification(session, application, result)
    return ConnectivityResult.model_validate(result)
