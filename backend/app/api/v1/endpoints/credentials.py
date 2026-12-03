"""Credential vault endpoints (module 2: Authentication Manager).

Secrets are write-only: accepted on create/update, never returned.
Requires ``ATP_MASTER_KEY`` (503 ``vault_not_configured`` otherwise).
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import build_vault, get_vault
from app.api.v1.endpoints.guards import ensure_application
from app.core.errors import AppError
from app.db.session import get_session
from app.schemas.credentials import (
    CredentialCreate,
    CredentialRead,
    CredentialUpdate,
)
from app.services import credentials as service
from app.services.vault import CredentialVault

router = APIRouter(prefix="/applications/{application_id}/credentials", tags=["credentials"])


@router.get("", response_model=list[CredentialRead], summary="List credentials (secrets masked)")
async def list_credentials(
    application_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
) -> list[CredentialRead]:
    await ensure_application(session, application_id)
    credentials = await service.list_credentials(session, application_id)
    return [CredentialRead.model_validate(credential) for credential in credentials]


@router.post(
    "",
    response_model=CredentialRead,
    status_code=status.HTTP_201_CREATED,
    summary="Store a credential (encrypted at rest)",
)
async def create_credential(
    application_id: uuid.UUID,
    payload: CredentialCreate,
    session: AsyncSession = Depends(get_session),
    vault: CredentialVault = Depends(get_vault),
) -> CredentialRead:
    await ensure_application(session, application_id)
    credential = await service.create_credential(
        session,
        application_id=application_id,
        label=payload.label,
        username=payload.username,
        password=payload.password,
        auth_type=payload.auth_type,
        vault=vault,
    )
    return CredentialRead.model_validate(credential)


@router.get("/{credential_id}", response_model=CredentialRead, summary="Credential detail")
async def get_credential(
    application_id: uuid.UUID,
    credential_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
) -> CredentialRead:
    await ensure_application(session, application_id)
    credential = await service.get_credential(session, application_id, credential_id)
    if credential is None:
        raise AppError(
            404, "not_found", f"credential {credential_id} not found for this application"
        )
    return CredentialRead.model_validate(credential)


@router.patch("/{credential_id}", response_model=CredentialRead, summary="Update a credential")
async def update_credential(
    application_id: uuid.UUID,
    credential_id: uuid.UUID,
    payload: CredentialUpdate,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> CredentialRead:
    await ensure_application(session, application_id)
    credential = await service.get_credential(session, application_id, credential_id)
    if credential is None:
        raise AppError(
            404, "not_found", f"credential {credential_id} not found for this application"
        )
    # The vault is only required when a new password is being stored.
    vault = build_vault(request.app.state.settings) if payload.password is not None else None
    await service.update_credential(
        session,
        credential,
        label=payload.label,
        username=payload.username,
        password=payload.password,
        auth_type=payload.auth_type,
        vault=vault,
    )
    return CredentialRead.model_validate(credential)


@router.delete(
    "/{credential_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Revoke a credential",
)
async def revoke_credential(
    application_id: uuid.UUID,
    credential_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
) -> None:
    await ensure_application(session, application_id)
    credential = await service.get_credential(session, application_id, credential_id)
    if credential is None:
        raise AppError(
            404, "not_found", f"credential {credential_id} not found for this application"
        )
    await service.revoke_credential(session, credential)
