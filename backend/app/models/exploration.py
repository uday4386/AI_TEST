"""Exploration models (module 4: AI Application Explorer).

``Exploration`` is one autonomous exploration session; ``Page`` and
``Feature`` are its app-map artefacts. Populated from Milestone 5 onwards;
the tables exist from the baseline migration so the schema is stable.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import DateTime, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, JSONVariant

if TYPE_CHECKING:
    from app.models.application import Application


class Exploration(Base):
    __tablename__ = "explorations"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    application_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("applications.id", ondelete="CASCADE"), index=True
    )
    # queued | running | completed | failed | cancelled
    status: Mapped[str] = mapped_column(String(20), default="queued", index=True)
    ai_model: Mapped[str | None] = mapped_column(String(200))
    config: Mapped[dict[str, Any] | None] = mapped_column(JSONVariant)
    stats: Mapped[dict[str, Any] | None] = mapped_column(JSONVariant)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    application: Mapped[Application] = relationship(back_populates="explorations")
    pages: Mapped[list[Page]] = relationship(
        back_populates="exploration", cascade="all, delete-orphan"
    )
    features: Mapped[list[Feature]] = relationship(
        back_populates="exploration", cascade="all, delete-orphan"
    )


class Page(Base):
    __tablename__ = "pages"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    exploration_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("explorations.id", ondelete="CASCADE"), index=True
    )
    url: Mapped[str] = mapped_column(String(2048))
    title: Mapped[str | None] = mapped_column(String(500))
    discovered_from_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("pages.id"))
    dom_snapshot_path: Mapped[str | None] = mapped_column(Text)

    exploration: Mapped[Exploration] = relationship(back_populates="pages")
    features: Mapped[list[Feature]] = relationship(back_populates="page")


class Feature(Base):
    __tablename__ = "features"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    exploration_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("explorations.id", ondelete="CASCADE"), index=True
    )
    page_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("pages.id", ondelete="SET NULL"), index=True
    )
    name: Mapped[str] = mapped_column(String(200))
    # form | link | button | api | auth | ...
    kind: Mapped[str] = mapped_column(String(40))
    location: Mapped[dict[str, Any] | None] = mapped_column(JSONVariant)
    description: Mapped[str | None] = mapped_column(Text)

    exploration: Mapped[Exploration] = relationship(back_populates="features")
    page: Mapped[Page | None] = relationship(back_populates="features")
