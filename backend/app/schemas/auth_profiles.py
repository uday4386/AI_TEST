"""Request/response models for auth profiles (module 2 login strategies)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

AuthMethod = Literal["form", "basic", "token"]


class AuthProfileCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    login_url: str = Field(min_length=1, max_length=2048)
    method: AuthMethod
    config: dict[str, Any] = Field(default_factory=dict)
    credential_id: uuid.UUID | None = None


class AuthProfileUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    login_url: str | None = Field(default=None, min_length=1, max_length=2048)
    method: AuthMethod | None = None
    config: dict[str, Any] | None = None
    credential_id: uuid.UUID | None = None


class AuthProfileRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    application_id: uuid.UUID
    credential_id: uuid.UUID | None
    name: str
    login_url: str
    method: str
    config: dict[str, Any]
    created_at: datetime
    updated_at: datetime
