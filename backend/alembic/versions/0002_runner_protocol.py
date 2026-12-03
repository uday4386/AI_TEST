"""runner protocol columns

Milestone 4 adds the runner task-queue protocol columns:

* ``runner_tasks``: ``summary`` (JSON), ``error``, ``started_at``,
  ``finished_at`` so a task carries its own outcome for standalone kinds
  (``verify_login``, ``scenario``) that do not produce a test run.
* ``artifacts``: ``task_id`` (FK -> runner_tasks, CASCADE), ``name``,
  ``size_bytes``, ``content_type`` so the runner can upload screenshots /
  traces attached to a standalone task.
* ``step_results``: ``task_id`` (FK -> runner_tasks, CASCADE) and
  ``result_id`` becomes nullable - run-based steps (M6) keep ``result_id``,
  standalone task steps use ``task_id``.

All table modifications go through ``batch_alter_table`` so the same
migration runs on PostgreSQL and SQLite (the test suite migrates SQLite).

Revision ID: 0002_runner_protocol
Revises: 0001_baseline
Create Date: 2026-12-04

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0002_runner_protocol"
down_revision: str | Sequence[str] | None = "0001_baseline"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TSTZ = sa.DateTime(timezone=True)


def _json() -> sa.types.TypeEngine:
    """JSONB on PostgreSQL, JSON elsewhere (matches app.db.base.JSONVariant)."""
    return sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    # runner_tasks: outcome columns (plain adds work on both dialects).
    op.add_column("runner_tasks", sa.Column("summary", _json(), nullable=True))
    op.add_column("runner_tasks", sa.Column("error", sa.Text(), nullable=True))
    op.add_column("runner_tasks", sa.Column("started_at", TSTZ, nullable=True))
    op.add_column("runner_tasks", sa.Column("finished_at", TSTZ, nullable=True))
    op.create_index("ix_runner_tasks_created_at", "runner_tasks", ["created_at"])

    # artifacts: standalone-task attachment + metadata (batch for SQLite FKs).
    with op.batch_alter_table("artifacts") as batch_op:
        batch_op.add_column(sa.Column("task_id", sa.Uuid(), nullable=True))
        batch_op.add_column(sa.Column("name", sa.String(length=200), nullable=True))
        batch_op.add_column(sa.Column("size_bytes", sa.Integer(), nullable=True))
        batch_op.add_column(
            sa.Column("content_type", sa.String(length=100), nullable=True)
        )
        batch_op.create_foreign_key(
            "fk_artifacts_task_id_runner_tasks",
            "runner_tasks",
            ["task_id"],
            ["id"],
            ondelete="CASCADE",
        )
    op.create_index("ix_artifacts_task_id", "artifacts", ["task_id"])

    # step_results: standalone-task steps + result_id becomes optional.
    with op.batch_alter_table("step_results") as batch_op:
        batch_op.add_column(sa.Column("task_id", sa.Uuid(), nullable=True))
        batch_op.alter_column("result_id", existing_type=sa.Uuid(), nullable=True)
        batch_op.create_foreign_key(
            "fk_step_results_task_id_runner_tasks",
            "runner_tasks",
            ["task_id"],
            ["id"],
            ondelete="CASCADE",
        )
    op.create_index("ix_step_results_task_id", "step_results", ["task_id"])


def downgrade() -> None:
    op.drop_index("ix_step_results_task_id", table_name="step_results")
    with op.batch_alter_table("step_results") as batch_op:
        batch_op.drop_constraint(
            "fk_step_results_task_id_runner_tasks", type_="foreignkey"
        )
        batch_op.drop_column("task_id")
        batch_op.alter_column("result_id", existing_type=sa.Uuid(), nullable=False)

    op.drop_index("ix_artifacts_task_id", table_name="artifacts")
    with op.batch_alter_table("artifacts") as batch_op:
        batch_op.drop_constraint(
            "fk_artifacts_task_id_runner_tasks", type_="foreignkey"
        )
        batch_op.drop_column("content_type")
        batch_op.drop_column("size_bytes")
        batch_op.drop_column("name")
        batch_op.drop_column("task_id")

    op.drop_index("ix_runner_tasks_created_at", table_name="runner_tasks")
    op.drop_column("runner_tasks", "finished_at")
    op.drop_column("runner_tasks", "started_at")
    op.drop_column("runner_tasks", "error")
    op.drop_column("runner_tasks", "summary")