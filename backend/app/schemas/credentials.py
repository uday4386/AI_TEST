"""Request/response models for credentials (module 2 vault).

Secrets are write-only: ``password`` is accepted on create/update and
never appears in any response model (docs/SECURITY.md §1).
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

AuthType = Literal["password", "basic", "token"]


class CredentialCreate(BaseModel):
    label: str = Field(min_length=1, max_length=120)
    username: str = Field(min_length=1, max_length=512)
    password: str = Field(min_length=1, max_length=4096)
    auth_type: AuthType = "password"


class CredentialUpdate(BaseModel):
    label: str | None = Field(default=None, min_length=1, max_length=120)
    username: str | None = Field(default=None, min_length=1, max_length=512)
    password: str | None = Field(default=None, min_length=1, max_length=4096)
    auth_type: AuthType | None = None


class CredentialRead(BaseModel):
    """Never carries secret material - only metadata about the credential."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    application_id: uuid.UUID
    label: str
    username: str
    auth_type: str
    created_at: datetime
    updated_at: datetime
    revoked_at: datetime | None
