"""Test scenario model (modules 5 & 6).

``steps`` is the ordered structured action list (declarative JSON action
language - docs/ARCHITECTURE.md §13); ``status`` + ``selected`` implement
the Scenario Selection Manager lifecycle:
draft -> approved/rejected/archived, with ``selected`` marking inclusion
in the next run.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import Boolean, DateTime, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, JSONVariant, utcnow

if TYPE_CHECKING:
    from app.models.application import Application


class Scenario(Base):
    __tablename__ = "scenarios"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    application_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("applications.id", ondelete="CASCADE"), index=True
    )
    exploration_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("explorations.id", ondelete="SET NULL")
    )
    feature_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("features.id", ondelete="SET NULL")
    )
    title: Mapped[str] = mapped_column(String(300))
    # smoke | navigation | form_validation | edge_case | regression
    category: Mapped[str] = mapped_column(String(40), default="smoke", index=True)
    # P0 | P1 | P2 | P3
    priority: Mapped[str] = mapped_column(String(10), default="P2")
    # draft | approved | rejected | archived
    status: Mapped[str] = mapped_column(String(20), default="draft", index=True)
    selected: Mapped[bool] = mapped_column(Boolean, default=False)
    steps: Mapped[list[dict[str, Any]]] = mapped_column(JSONVariant, default=list)
    rationale: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )

    application: Mapped[Application] = relationship(back_populates="scenarios")
