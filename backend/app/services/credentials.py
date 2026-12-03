"""Credential vault service (module 2: Authentication Manager).

All secret material passes through :class:`~app.services.vault.CredentialVault`
here; plaintext exists only as a function argument and is never logged.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Credential
from app.services.vault import CredentialVault

logger = logging.getLogger(__name__)


async def list_credentials(
    session: AsyncSession, application_id: uuid.UUID
) -> Sequence[Credential]:
    """All credentials of an application (including revoked ones)."""
    result = await session.scalars(
        select(Credential)
        .where(Credential.application_id == application_id)
        .order_by(Credential.created_at)
    )
    return result.all()


async def get_credential(
    session: AsyncSession, application_id: uuid.UUID, credential_id: uuid.UUID
) -> Credential | None:
    """Fetch a credential scoped to its application (None if foreign/missing)."""
    return await session.scalar(
        select(Credential).where(
            Credential.id == credential_id,
            Credential.application_id == application_id,
        )
    )


async def create_credential(
    session: AsyncSession,
    *,
    application_id: uuid.UUID,
    label: str,
    username: str,
    password: str,
    auth_type: str,
    vault: CredentialVault,
) -> Credential:
    credential = Credential(
        application_id=application_id,
        label=label,
        username=username,
        secret_encrypted=vault.encrypt(password),
        auth_type=auth_type,
    )
    session.add(credential)
    await session.commit()
    # Log metadata only - never the secret.
    logger.info(
        "stored credential %r (id=%s, auth_type=%s) for application %s",
        label,
        credential.id,
        auth_type,
        application_id,
    )
    return credential


async def update_credential(
    session: AsyncSession,
    credential: Credential,
    *,
    label: str | None = None,
    username: str | None = None,
    password: str | None = None,
    auth_type: str | None = None,
    vault: CredentialVault | None = None,
) -> Credential:
    if label is not None:
        credential.label = label
    if username is not None:
        credential.username = username
    if auth_type is not None:
        credential.auth_type = auth_type
    if password is not None:
        if vault is None:
            raise ValueError("vault is required to update a password")
        credential.secret_encrypted = vault.encrypt(password)
    await session.commit()
    logger.info("updated credential id=%s", credential.id)
    return credential


async def revoke_credential(session: AsyncSession, credential: Credential) -> Credential:
    """Revoke (soft delete): stamp ``revoked_at``; ciphertext stays for audit."""
    from app.db.base import utcnow

    credential.revoked_at = utcnow()
    await session.commit()
    logger.info("revoked credential id=%s", credential.id)
    return credential
