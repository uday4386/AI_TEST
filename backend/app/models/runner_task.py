"""Runner task queue model (module 3/7: browser execution).

Work queue between backend and runner processes. Leasing uses
``SELECT ... FOR UPDATE SKIP LOCKED`` with ``lease_expires_at`` so a dead
runner's tasks return to ``pending`` (at-least-once execution,
docs/ARCHITECTURE.md §8). Consumed from Milestone 4 onwards.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, JSONVariant, utcnow

if TYPE_CHECKING:
    from app.models.application import Application


class RunnerTask(Base):
    __tablename__ = "runner_tasks"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    # explore | execute_run | verify_login | verify_connectivity | scenario
    kind: Mapped[str] = mapped_column(String(40), index=True)
    application_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("applications.id", ondelete="CASCADE"), index=True
    )
    payload: Mapped[dict[str, Any]] = mapped_column(JSONVariant, default=dict)
    # pending | leased | running | completed | failed | cancelled
    status: Mapped[str] = mapped_column(String(20), default="pending", index=True)
    run_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("test_runs.id", ondelete="SET NULL")
    )
    runner_id: Mapped[str | None] = mapped_column(String(120))
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    # Execution outcome (M4): final summary JSON, failure detail, timings.
    summary: Mapped[dict[str, Any] | None] = mapped_column(JSONVariant)
    error: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, index=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )

    application: Mapped[Application] = relationship(back_populates="runner_tasks")
