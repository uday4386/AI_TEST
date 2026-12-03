"""Artifact metadata model (module 8: Results and Reporting).

Files live on local disk (artifact store under ``backend/artifacts/``,
gitignored); rows hold metadata for listing/serving. Screenshots, traces
and videos may contain session material and are handled as secrets
(docs/SECURITY.md §4).
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, utcnow

if TYPE_CHECKING:
    from app.models.runner_task import RunnerTask
    from app.models.test_run import TestResult, TestRun


class Artifact(Base):
    __tablename__ = "artifacts"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    run_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("test_runs.id", ondelete="CASCADE"), index=True
    )
    result_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("test_results.id", ondelete="CASCADE"), index=True
    )
    # Standalone task artifacts (M4): verify_login / scenario tasks have no
    # test run; exactly one of run_id / result_id / task_id is set.
    task_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("runner_tasks.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str | None] = mapped_column(String(200))
    # screenshot | trace | video | log | snapshot | report
    type: Mapped[str] = mapped_column(String(20))
    # Path relative to the artifact store root.
    path: Mapped[str] = mapped_column(Text)
    size_bytes: Mapped[int | None] = mapped_column(Integer)
    content_type: Mapped[str | None] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    run: Mapped[TestRun | None] = relationship(back_populates="artifacts")
    result: Mapped[TestResult | None] = relationship()
    task: Mapped[RunnerTask | None] = relationship()
