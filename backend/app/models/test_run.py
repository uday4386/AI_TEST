"""Test run models (modules 7-9: execution, results, history).

``TestRun`` membership is snapshotted into ``run_scenarios`` at run
creation, so later edits to scenarios never change what a historical run
executed. ``TestResult``/``StepResult`` carry per-scenario and per-step
detail; ``summary`` caches aggregate stats for list views.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    Column,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Table,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, JSONVariant

if TYPE_CHECKING:
    from app.models.application import Application
    from app.models.artifact import Artifact


class TestRun(Base):
    __tablename__ = "test_runs"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    application_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("applications.id", ondelete="CASCADE"), index=True
    )
    # queued | running | completed | failed | cancelled | error
    status: Mapped[str] = mapped_column(String(20), default="queued", index=True)
    # ui | api
    triggered_by: Mapped[str] = mapped_column(String(20), default="api")
    selection: Mapped[dict[str, Any]] = mapped_column(JSONVariant, default=dict)
    summary: Mapped[dict[str, Any] | None] = mapped_column(JSONVariant)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    application: Mapped[Application] = relationship(back_populates="test_runs")
    results: Mapped[list[TestResult]] = relationship(
        back_populates="run", cascade="all, delete-orphan"
    )
    artifacts: Mapped[list[Artifact]] = relationship(back_populates="run")


run_scenarios = Table(
    "run_scenarios",
    Base.metadata,
    Column("run_id", ForeignKey("test_runs.id", ondelete="CASCADE"), primary_key=True),
    Column("scenario_id", ForeignKey("scenarios.id", ondelete="CASCADE"), primary_key=True),
    Column("position", Integer, nullable=False, default=0),
)


class TestResult(Base):
    __tablename__ = "test_results"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    run_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("test_runs.id", ondelete="CASCADE"), index=True
    )
    scenario_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("scenarios.id"))
    # passed | failed | error | skipped
    status: Mapped[str] = mapped_column(String(20), default="skipped")
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    error: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    run: Mapped[TestRun] = relationship(back_populates="results")
    steps: Mapped[list[StepResult]] = relationship(
        back_populates="result", cascade="all, delete-orphan", order_by="StepResult.step_index"
    )


class StepResult(Base):
    __tablename__ = "step_results"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    # Run-based steps (M6) hang off a TestResult; standalone task steps (M4:
    # verify_login / scenario tasks) set task_id instead.
    result_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("test_results.id", ondelete="CASCADE"), index=True
    )
    task_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("runner_tasks.id", ondelete="CASCADE"), index=True
    )
    step_index: Mapped[int] = mapped_column(Integer)
    action: Mapped[str] = mapped_column(String(60))
    target: Mapped[dict[str, Any] | None] = mapped_column(JSONVariant)
    expected: Mapped[dict[str, Any] | None] = mapped_column(JSONVariant)
    actual: Mapped[dict[str, Any] | None] = mapped_column(JSONVariant)
    # passed | failed | error | skipped
    status: Mapped[str] = mapped_column(String(20), default="skipped")
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    log: Mapped[str | None] = mapped_column(Text)

    result: Mapped[TestResult | None] = relationship(back_populates="steps")
