"""Login strategy model (module 2: Authentication Manager).

``config`` is a free-form JSON document whose structure is defined per
``method`` and consumed by the runner's login executor (Milestone 4), e.g.
for ``form``: username/password/submit selectors and success criteria.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, JSONVariant, utcnow

if TYPE_CHECKING:
    from app.models.application import Application
    from app.models.credential import Credential


class AuthProfile(Base):
    __tablename__ = "auth_profiles"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    application_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("applications.id", ondelete="CASCADE"), index=True
    )
    credential_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("credentials.id", ondelete="SET NULL"), index=True
    )
    name: Mapped[str] = mapped_column(String(120))
    login_url: Mapped[str] = mapped_column(String(2048))
    # form | basic | token
    method: Mapped[str] = mapped_column(String(20))
    config: Mapped[dict[str, Any]] = mapped_column(JSONVariant, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )

    application: Mapped[Application] = relationship(back_populates="auth_profiles")
    credential: Mapped[Credential | None] = relationship()
