"""Runner protocol endpoints (module 3/7: browser execution).

Internal API consumed exclusively by standalone runner processes
(``python -m app.runner``). Every route requires the ``X-Runner-Token``
header (see :func:`app.api.deps.require_runner_auth`); these endpoints are
mounted **without** the platform-token guard because runners authenticate
with their own secret (docs/SECURITY.md §3).

Credential handling: task payloads may reference a vault credential via
``credential_id``. Plaintext is injected into the *lease response only*
(never persisted in ``runner_tasks.payload``, never logged) so the runner
holds decrypted material in memory for the duration of one task
(docs/SECURITY.md §4).
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Request, Response, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import build_vault, require_runner_auth
from app.core.config import Settings
from app.core.errors import AppError
from app.db.base import utcnow
from app.db.session import get_session
from app.models import Artifact, Credential, RunnerTask
from app.schemas.runner import (
    ArtifactUploadResponse,
    CompleteRequest,
    CompleteResponse,
    FailRequest,
    FailResponse,
    HeartbeatRequest,
    HeartbeatResponse,
    LeaseResponse,
    ProgressRequest,
    ProgressResponse,
)
from app.services import explorer, runner_queue
from app.services.ai import cancellation
from app.services.artifact_store import store_upload

logger = logging.getLogger(__name__)

#: Strong references to fire-and-forget background tasks (prevents GC of
#: pending tasks). Entries are dropped via a done-callback when they finish.
_BACKGROUND_TASKS: set[asyncio.Task] = set()


def _schedule_exploration_synthesis(
    request: Request, task: RunnerTask, settings: Settings
) -> None:
    """Background AI synthesis after an explore task completes.

    Registers the exploration's cancel signal, then hands the completed
    task summary to :func:`app.services.explorer.synthesize_exploration`
    as an asyncio background task (never blocks the runner response).
    """
    exploration_id_raw = task.payload.get("exploration_id")
    if not exploration_id_raw:
        return
    exploration_id = uuid.UUID(str(exploration_id_raw))
    signal = cancellation.register(exploration_id)
    factory = request.app.state.session_factory
    if factory is None:  # defensive: complete_task already needed the db
        return
    root = settings.artifact_dir

    async def _run() -> None:
        try:
            await explorer.synthesize_exploration(
                session_factory=factory,
                artifact_root=root,
                settings=settings,
                task_id=task.id,
                summary=task.summary or {},
                cancel_signal=signal,
            )
        except Exception:  # noqa: BLE001 - synthesis must never kill the API
            logger.exception("exploration synthesis failed (exploration %s)", exploration_id)
        finally:
            cancellation.forget(exploration_id)

    bg_task = asyncio.create_task(_run())
    _BACKGROUND_TASKS.add(bg_task)
    bg_task.add_done_callback(_BACKGROUND_TASKS.discard)

router = APIRouter(
    prefix="/runner",
    tags=["runner"],
    dependencies=[Depends(require_runner_auth)],
)


def get_runner_settings(request: Request) -> Settings:
    """Expose app settings to runner endpoints (same pattern as the vault dep)."""
    settings: Settings = request.app.state.settings
    return settings


# ------------------------------------------------------------------ heartbeat


@router.post(
    "/heartbeat", response_model=HeartbeatResponse, summary="Extend task leases"
)
async def heartbeat(
    body: HeartbeatRequest,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_runner_settings),
) -> HeartbeatResponse:
    refreshed = await runner_queue.heartbeat(
        session,
        runner_id=body.runner_id,
        lease_seconds=settings.task_lease_seconds,
        max_attempts=settings.task_max_attempts,
    )
    return HeartbeatResponse(
        runner_id=body.runner_id, refreshed=refreshed, server_time=utcnow()
    )


# ---------------------------------------------------------------------- lease


async def _resolve_credential(
    session: AsyncSession, task: RunnerTask, settings: Settings
) -> dict[str, str] | None:
    """Decrypt the task's vault credential (lease-response only, never stored).

    The vault is built lazily so tasks without a ``credential_id`` can be
    leased on installations that never configured ``ATP_MASTER_KEY``.
    """
    credential_id = task.payload.get("credential_id")
    if not credential_id:
        return None
    vault = build_vault(settings)  # raises 503 vault_not_configured when unset
    try:
        credential_uuid = uuid.UUID(str(credential_id))
    except ValueError as exc:
        raise AppError(
            422, "invalid_credential", "task payload has a malformed credential_id"
        ) from exc
    credential = await session.get(Credential, credential_uuid)
    if credential is None:
        raise AppError(404, "not_found", f"credential {credential_uuid} not found")
    if credential.revoked_at is not None:
        raise AppError(
            409, "credential_revoked", f"credential {credential_uuid} is revoked"
        )
    return {
        "username": credential.username,
        "secret": vault.decrypt(credential.secret_encrypted),
        "auth_type": credential.auth_type,
    }


@router.post(
    "/tasks/lease",
    response_model=LeaseResponse,
    responses={204: {"description": "No pending tasks - the queue is empty."}},
    summary="Claim the next pending task",
)
async def lease_task(
    body: HeartbeatRequest,
    response: Response,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_runner_settings),
) -> LeaseResponse | Response:
    task = await runner_queue.lease_next_task(
        session,
        runner_id=body.runner_id,
        lease_seconds=settings.task_lease_seconds,
        max_attempts=settings.task_max_attempts,
    )
    if task is None:
        response.status_code = status.HTTP_204_NO_CONTENT
        return response
    payload = dict(task.payload)
    exploration_id = task.payload.get("exploration_id")
    if task.kind == "explore" and exploration_id:
        cancellation.register(uuid.UUID(str(exploration_id)))
    try:
        credential = await _resolve_credential(session, task, settings)
    except AppError as exc:
        # Credential problems (missing/revoked/malformed/vault unconfigured)
        # are deterministic: fail the task instead of stranding the lease.
        await runner_queue.fail_task(
            session,
            task_id=task.id,
            runner_id=body.runner_id,
            error=exc.message,
            retryable=False,
            max_attempts=settings.task_max_attempts,
        )
        raise
    if credential is not None:
        payload["credential"] = credential
    if task.kind == "explore":
        await explorer.mark_running_for_task(session, task)
    return LeaseResponse(
        id=task.id,
        kind=task.kind,
        application_id=task.application_id,
        payload=payload,
        attempts=task.attempts,
        lease_expires_at=task.lease_expires_at,
    )


# ------------------------------------------------------------------- progress


@router.post(
    "/tasks/{task_id}/progress",
    response_model=ProgressResponse,
    summary="Stream step results",
)
async def task_progress(
    task_id: uuid.UUID,
    body: ProgressRequest,
    session: AsyncSession = Depends(get_session),
) -> ProgressResponse:
    try:
        accepted = await runner_queue.record_progress(
            session,
            task_id=task_id,
            runner_id=body.runner_id,
            steps=[step.model_dump() for step in body.steps],
            message=body.message,
        )
    except runner_queue.TaskNotOwned as exc:
        raise AppError(409, "task_not_owned", str(exc)) from exc
    return ProgressResponse(task_id=task_id, accepted=accepted)


# ------------------------------------------------------------------ complete


@router.post(
    "/tasks/{task_id}/complete",
    response_model=CompleteResponse,
    summary="Finalise a task",
)
async def task_complete(
    task_id: uuid.UUID,
    body: CompleteRequest,
    request: Request,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_runner_settings),
) -> CompleteResponse:
    try:
        task = await runner_queue.complete_task(
            session, task_id=task_id, runner_id=body.runner_id, summary=body.summary
        )
    except runner_queue.TaskNotOwned as exc:
        raise AppError(409, "task_not_owned", str(exc)) from exc
    if task.kind == "explore":
        _schedule_exploration_synthesis(request, task, settings)
    return CompleteResponse(task_id=task.id, status=task.status)


# ----------------------------------------------------------------------- fail


@router.post(
    "/tasks/{task_id}/fail", response_model=FailResponse, summary="Report a task failure"
)
async def task_fail(
    task_id: uuid.UUID,
    body: FailRequest,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_runner_settings),
) -> FailResponse:
    try:
        task = await runner_queue.fail_task(
            session,
            task_id=task_id,
            runner_id=body.runner_id,
            error=body.error,
            retryable=body.retryable,
            max_attempts=settings.task_max_attempts,
        )
    except runner_queue.TaskNotOwned as exc:
        raise AppError(409, "task_not_owned", str(exc)) from exc
    if task.kind == "explore" and task.status == "failed":
        await explorer.mark_failed_for_task(session, task, body.error)
    return FailResponse(task_id=task.id, status=task.status, attempts=task.attempts)


# ------------------------------------------------------------------ artifacts


@router.post(
    "/artifacts",
    response_model=ArtifactUploadResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload a task artifact (screenshot/trace/log)",
)
async def upload_artifact(
    task_id: Annotated[uuid.UUID, Form()],
    type: Annotated[
        str, Form(description="screenshot | trace | video | log | snapshot | report")
    ],
    file: Annotated[UploadFile, File()],
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_runner_settings),
) -> ArtifactUploadResponse:
    task = await session.get(RunnerTask, task_id)
    if task is None:
        raise AppError(404, "not_found", f"task {task_id} not found")
    content = await file.read()
    relative = store_upload(
        root=settings.artifact_dir,
        task_id=task_id,
        type_=type,
        filename=file.filename,
        content=content,
        content_type=file.content_type,
    )
    artifact = Artifact(
        task_id=task_id,
        name=file.filename,
        type=type,
        path=str(relative),
        size_bytes=len(content),
        content_type=file.content_type,
    )
    session.add(artifact)
    await session.commit()
    return ArtifactUploadResponse(id=artifact.id, type=type, size_bytes=len(content))