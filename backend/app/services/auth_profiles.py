"""Auth profile service (module 2: login strategy definitions)."""

from __future__ import annotations

import logging
import uuid
from collections.abc import Sequence
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AuthProfile, Credential
from app.services.url_policy import validate_target_url

logger = logging.getLogger(__name__)


class InvalidCredentialReference(Exception):
    """Raised when a credential_id is unknown, foreign, or revoked."""


async def list_auth_profiles(
    session: AsyncSession, application_id: uuid.UUID
) -> Sequence[AuthProfile]:
    result = await session.scalars(
        select(AuthProfile)
        .where(AuthProfile.application_id == application_id)
        .order_by(AuthProfile.created_at)
    )
    return result.all()


async def get_auth_profile(
    session: AsyncSession, application_id: uuid.UUID, profile_id: uuid.UUID
) -> AuthProfile | None:
    return await session.scalar(
        select(AuthProfile).where(
            AuthProfile.id == profile_id,
            AuthProfile.application_id == application_id,
        )
    )


async def _validate_credential_reference(
    session: AsyncSession,
    *,
    application_id: uuid.UUID,
    credential_id: uuid.UUID | None,
) -> None:
    """Ensure the referenced credential exists, belongs to the app, is live."""
    if credential_id is None:
        return
    credential = await session.get(Credential, credential_id)
    if credential is None or credential.application_id != application_id:
        raise InvalidCredentialReference(
            f"credential {credential_id} does not exist for this application"
        )
    if credential.revoked_at is not None:
        raise InvalidCredentialReference(f"credential {credential_id} is revoked")


async def create_auth_profile(
    session: AsyncSession,
    *,
    application_id: uuid.UUID,
    name: str,
    login_url: str,
    method: str,
    config: dict[str, Any],
    credential_id: uuid.UUID | None = None,
) -> AuthProfile:
    validate_target_url(login_url)
    await _validate_credential_reference(
        session, application_id=application_id, credential_id=credential_id
    )
    profile = AuthProfile(
        application_id=application_id,
        name=name,
        login_url=login_url.strip(),
        method=method,
        config=config,
        credential_id=credential_id,
    )
    session.add(profile)
    await session.commit()
    logger.info(
        "created auth profile %r (id=%s, method=%s) for application %s",
        name,
        profile.id,
        method,
        application_id,
    )
    return profile


async def update_auth_profile(
    session: AsyncSession,
    profile: AuthProfile,
    *,
    name: str | None = None,
    login_url: str | None = None,
    method: str | None = None,
    config: dict[str, Any] | None = None,
    credential_id: uuid.UUID | None = None,
) -> AuthProfile:
    if login_url is not None:
        validate_target_url(login_url)
        profile.login_url = login_url.strip()
    if credential_id is not None and credential_id != profile.credential_id:
        await _validate_credential_reference(
            session, application_id=profile.application_id, credential_id=credential_id
        )
        profile.credential_id = credential_id
    if name is not None:
        profile.name = name
    if method is not None:
        profile.method = method
    if config is not None:
        profile.config = config
    await session.commit()
    return profile


async def delete_auth_profile(session: AsyncSession, profile: AuthProfile) -> None:
    await session.delete(profile)
    await session.commit()
    logger.info("deleted auth profile id=%s", profile.id)
