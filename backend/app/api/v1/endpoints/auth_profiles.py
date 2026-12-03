"""Auth profile endpoints (module 2: login strategy definitions)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.endpoints.guards import ensure_application
from app.core.errors import AppError
from app.db.session import get_session
from app.schemas.auth_profiles import (
    AuthProfileCreate,
    AuthProfileRead,
    AuthProfileUpdate,
)
from app.schemas.runner import TaskEnqueuedResponse
from app.services import auth_profiles as service
from app.services import runner_queue
from app.services.auth_profiles import InvalidCredentialReference
from app.services.url_policy import UrlPolicyError

router = APIRouter(
    prefix="/applications/{application_id}/auth-profiles", tags=["auth-profiles"]
)


@router.get("", response_model=list[AuthProfileRead], summary="List auth profiles")
async def list_auth_profiles(
    application_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
) -> list[AuthProfileRead]:
    await ensure_application(session, application_id)
    profiles = await service.list_auth_profiles(session, application_id)
    return [AuthProfileRead.model_validate(profile) for profile in profiles]


@router.post(
    "",
    response_model=AuthProfileRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create an auth profile",
)
async def create_auth_profile(
    application_id: uuid.UUID,
    payload: AuthProfileCreate,
    session: AsyncSession = Depends(get_session),
) -> AuthProfileRead:
    await ensure_application(session, application_id)
    try:
        profile = await service.create_auth_profile(
            session,
            application_id=application_id,
            name=payload.name,
            login_url=payload.login_url,
            method=payload.method,
            config=payload.config,
            credential_id=payload.credential_id,
        )
    except UrlPolicyError as exc:
        raise AppError(
            422, "invalid_target_url", str(exc), details={"login_url": payload.login_url}
        ) from exc
    except InvalidCredentialReference as exc:
        raise AppError(422, "invalid_credential", str(exc)) from exc
    return AuthProfileRead.model_validate(profile)


@router.get("/{profile_id}", response_model=AuthProfileRead, summary="Auth profile detail")
async def get_auth_profile(
    application_id: uuid.UUID,
    profile_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
) -> AuthProfileRead:
    await ensure_application(session, application_id)
    profile = await service.get_auth_profile(session, application_id, profile_id)
    if profile is None:
        raise AppError(404, "not_found", f"auth profile {profile_id} not found")
    return AuthProfileRead.model_validate(profile)


@router.patch("/{profile_id}", response_model=AuthProfileRead, summary="Update an auth profile")
async def update_auth_profile(
    application_id: uuid.UUID,
    profile_id: uuid.UUID,
    payload: AuthProfileUpdate,
    session: AsyncSession = Depends(get_session),
) -> AuthProfileRead:
    await ensure_application(session, application_id)
    profile = await service.get_auth_profile(session, application_id, profile_id)
    if profile is None:
        raise AppError(404, "not_found", f"auth profile {profile_id} not found")
    try:
        profile = await service.update_auth_profile(
            session,
            profile,
            name=payload.name,
            login_url=payload.login_url,
            method=payload.method,
            config=payload.config,
            credential_id=payload.credential_id,
        )
    except UrlPolicyError as exc:
        raise AppError(
            422, "invalid_target_url", str(exc), details={"login_url": payload.login_url}
        ) from exc
    except InvalidCredentialReference as exc:
        raise AppError(422, "invalid_credential", str(exc)) from exc
    return AuthProfileRead.model_validate(profile)


@router.post(
    "/{profile_id}/test",
    response_model=TaskEnqueuedResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Queue a verify_login task for this profile",
)
async def test_auth_profile(
    application_id: uuid.UUID,
    profile_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
) -> TaskEnqueuedResponse:
    """Hand the profile to a runner for a real login attempt (M4).

    The runner leases the task, performs the login with the vault
    credential (injected into the lease response only, never persisted) and
    reports success/failure plus a screenshot artifact.
    """
    await ensure_application(session, application_id)
    profile = await service.get_auth_profile(session, application_id, profile_id)
    if profile is None:
        raise AppError(404, "not_found", f"auth profile {profile_id} not found")
    payload = {
        "profile_id": str(profile.id),
        "login_url": profile.login_url,
        "method": profile.method,
        "config": profile.config,
    }
    if profile.credential_id is not None:
        payload["credential_id"] = str(profile.credential_id)
    task = await runner_queue.enqueue_task(
        session,
        kind="verify_login",
        application_id=application_id,
        payload=payload,
    )
    return TaskEnqueuedResponse(
        task_id=task.id,
        kind=task.kind,
        status=task.status,
        message=(
            "verify_login queued; a running runner will attempt the login and "
            "report the result with a screenshot artifact"
        ),
    )


@router.delete(
    "/{profile_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete an auth profile",
)
async def delete_auth_profile(
    application_id: uuid.UUID,
    profile_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
) -> None:
    await ensure_application(session, application_id)
    profile = await service.get_auth_profile(session, application_id, profile_id)
    if profile is None:
        raise AppError(404, "not_found", f"auth profile {profile_id} not found")
    await service.delete_auth_profile(session, profile)
