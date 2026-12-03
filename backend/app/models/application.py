"""Application registry model (module 1: Application Connection)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, JSONVariant, utcnow

if TYPE_CHECKING:
    from app.models.auth_profile import AuthProfile
    from app.models.credential import Credential
    from app.models.exploration import Exploration
    from app.models.runner_task import RunnerTask
    from app.models.scenario import Scenario
    from app.models.test_run import TestRun


class Application(Base):
    """A web application registered for autonomous testing.

    ``scope`` stores the authorisation boundary for exploration/execution:
    ``{"allowed_hosts": [...], "path_prefixes": [...]}`` (docs/SECURITY.md
    §2). ``last_verification`` caches the most recent connectivity probe
    result written by ``POST /applications/{id}/verify``.
    """

    __tablename__ = "applications"
    # Named explicitly so create_all and the baseline migration agree byte for
    # byte (future alembic autogenerate runs stay diff-free).
    __table_args__ = (UniqueConstraint("name", name="uq_applications_name"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(200), index=True)
    base_url: Mapped[str] = mapped_column(String(2048))
    description: Mapped[str | None] = mapped_column(Text)
    # active | paused | archived
    status: Mapped[str] = mapped_column(String(20), default="active", index=True)
    scope: Mapped[dict | None] = mapped_column(JSONVariant)
    last_verification: Mapped[dict | None] = mapped_column(JSONVariant)
    last_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )

    credentials: Mapped[list[Credential]] = relationship(
        back_populates="application", cascade="all, delete-orphan"
    )
    auth_profiles: Mapped[list[AuthProfile]] = relationship(
        back_populates="application", cascade="all, delete-orphan"
    )
    explorations: Mapped[list[Exploration]] = relationship(
        back_populates="application", cascade="all, delete-orphan"
    )
    scenarios: Mapped[list[Scenario]] = relationship(
        back_populates="application", cascade="all, delete-orphan"
    )
    test_runs: Mapped[list[TestRun]] = relationship(
        back_populates="application", cascade="all, delete-orphan"
    )
    runner_tasks: Mapped[list[RunnerTask]] = relationship(
        back_populates="application", cascade="all, delete-orphan"
    )
