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

from sqlalchemy import DateTime, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, utcnow

if TYPE_CHECKING:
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
    # screenshot | trace | video | log | snapshot | report
    type: Mapped[str] = mapped_column(String(20))
    path: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    run: Mapped[TestRun | None] = relationship(back_populates="artifacts")
    result: Mapped[TestResult | None] = relationship()
