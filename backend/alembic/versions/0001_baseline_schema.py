"""baseline schema

Full platform schema as specified in docs/ARCHITECTURE.md section 6:
applications, credentials, auth_profiles, explorations, pages, features,
scenarios, test_runs, run_scenarios, test_results, step_results, artifacts,
runner_tasks.

JSON columns are JSONB on PostgreSQL (plain JSON elsewhere, e.g. SQLite in
tests) via the same variant pattern used by the ORM models.

Revision ID: 0001_baseline
Revises:
Create Date: 2026-12-03

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0001_baseline"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TSTZ = sa.DateTime(timezone=True)


def _json() -> sa.types.TypeEngine:
    """JSONB on PostgreSQL, JSON elsewhere (matches app.db.base.JSONVariant)."""
    return sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def _fk(
    name: str,
    columns: list[str],
    target: str,
    *,
    ondelete: str | None = None,
) -> sa.ForeignKeyConstraint:
    # Alembic/SQLAlchemy expect the referenced side as a list of
    # "table.column" strings.
    return sa.ForeignKeyConstraint(columns, [target], ondelete=ondelete, name=name)


def _ix(name: str, table: str, columns: list[str], *, unique: bool = False) -> None:
    op.create_index(name, table, columns, unique=unique)


def upgrade() -> None:
    op.create_table(
        "applications",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("base_url", sa.String(length=2048), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("scope", _json(), nullable=True),
        sa.Column("last_verification", _json(), nullable=True),
        sa.Column("last_verified_at", TSTZ, nullable=True),
        sa.Column("created_at", TSTZ, nullable=False),
        sa.Column("updated_at", TSTZ, nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name", name="uq_applications_name"),
    )
    _ix("ix_applications_name", "applications", ["name"])
    _ix("ix_applications_status", "applications", ["status"])

    op.create_table(
        "credentials",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("application_id", sa.Uuid(), nullable=False),
        sa.Column("label", sa.String(length=120), nullable=False),
        sa.Column("username", sa.String(length=512), nullable=False),
        sa.Column("secret_encrypted", sa.LargeBinary(), nullable=False),
        sa.Column("auth_type", sa.String(length=20), nullable=False),
        sa.Column("created_at", TSTZ, nullable=False),
        sa.Column("updated_at", TSTZ, nullable=False),
        sa.Column("revoked_at", TSTZ, nullable=True),
        _fk(
            "fk_credentials_application_id_applications",
            ["application_id"],
            "applications.id",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    _ix("ix_credentials_application_id", "credentials", ["application_id"])

    op.create_table(
        "auth_profiles",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("application_id", sa.Uuid(), nullable=False),
        sa.Column("credential_id", sa.Uuid(), nullable=True),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("login_url", sa.String(length=2048), nullable=False),
        sa.Column("method", sa.String(length=20), nullable=False),
        sa.Column("config", _json(), nullable=False),
        sa.Column("created_at", TSTZ, nullable=False),
        sa.Column("updated_at", TSTZ, nullable=False),
        _fk(
            "fk_auth_profiles_application_id_applications",
            ["application_id"],
            "applications.id",
            ondelete="CASCADE",
        ),
        _fk(
            "fk_auth_profiles_credential_id_credentials",
            ["credential_id"],
            "credentials.id",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    _ix("ix_auth_profiles_application_id", "auth_profiles", ["application_id"])
    _ix("ix_auth_profiles_credential_id", "auth_profiles", ["credential_id"])

    op.create_table(
        "explorations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("application_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("ai_model", sa.String(length=200), nullable=True),
        sa.Column("config", _json(), nullable=True),
        sa.Column("stats", _json(), nullable=True),
        sa.Column("started_at", TSTZ, nullable=True),
        sa.Column("finished_at", TSTZ, nullable=True),
        _fk(
            "fk_explorations_application_id_applications",
            ["application_id"],
            "applications.id",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    _ix("ix_explorations_application_id", "explorations", ["application_id"])
    _ix("ix_explorations_status", "explorations", ["status"])

    op.create_table(
        "pages",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("exploration_id", sa.Uuid(), nullable=False),
        sa.Column("url", sa.String(length=2048), nullable=False),
        sa.Column("title", sa.String(length=500), nullable=True),
        sa.Column("discovered_from_id", sa.Uuid(), nullable=True),
        sa.Column("dom_snapshot_path", sa.Text(), nullable=True),
        _fk(
            "fk_pages_exploration_id_explorations",
            ["exploration_id"],
            "explorations.id",
            ondelete="CASCADE",
        ),
        _fk("fk_pages_discovered_from_id_pages", ["discovered_from_id"], "pages.id"),
        sa.PrimaryKeyConstraint("id"),
    )
    _ix("ix_pages_exploration_id", "pages", ["exploration_id"])

    op.create_table(
        "features",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("exploration_id", sa.Uuid(), nullable=False),
        sa.Column("page_id", sa.Uuid(), nullable=True),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("kind", sa.String(length=40), nullable=False),
        sa.Column("location", _json(), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        _fk(
            "fk_features_exploration_id_explorations",
            ["exploration_id"],
            "explorations.id",
            ondelete="CASCADE",
        ),
        _fk("fk_features_page_id_pages", ["page_id"], "pages.id", ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    _ix("ix_features_exploration_id", "features", ["exploration_id"])
    _ix("ix_features_page_id", "features", ["page_id"])

    op.create_table(
        "scenarios",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("application_id", sa.Uuid(), nullable=False),
        sa.Column("exploration_id", sa.Uuid(), nullable=True),
        sa.Column("feature_id", sa.Uuid(), nullable=True),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("category", sa.String(length=40), nullable=False),
        sa.Column("priority", sa.String(length=10), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("selected", sa.Boolean(), nullable=False),
        sa.Column("steps", _json(), nullable=False),
        sa.Column("rationale", sa.Text(), nullable=True),
        sa.Column("created_at", TSTZ, nullable=False),
        sa.Column("updated_at", TSTZ, nullable=False),
        _fk(
            "fk_scenarios_application_id_applications",
            ["application_id"],
            "applications.id",
            ondelete="CASCADE",
        ),
        _fk(
            "fk_scenarios_exploration_id_explorations",
            ["exploration_id"],
            "explorations.id",
            ondelete="SET NULL",
        ),
        _fk("fk_scenarios_feature_id_features", ["feature_id"], "features.id", ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    _ix("ix_scenarios_application_id", "scenarios", ["application_id"])
    _ix("ix_scenarios_category", "scenarios", ["category"])
    _ix("ix_scenarios_status", "scenarios", ["status"])

    op.create_table(
        "test_runs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("application_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("triggered_by", sa.String(length=20), nullable=False),
        sa.Column("selection", _json(), nullable=False),
        sa.Column("summary", _json(), nullable=True),
        sa.Column("started_at", TSTZ, nullable=True),
        sa.Column("finished_at", TSTZ, nullable=True),
        _fk(
            "fk_test_runs_application_id_applications",
            ["application_id"],
            "applications.id",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    _ix("ix_test_runs_application_id", "test_runs", ["application_id"])
    _ix("ix_test_runs_status", "test_runs", ["status"])

    op.create_table(
        "run_scenarios",
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("scenario_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        _fk("fk_run_scenarios_run_id_test_runs", ["run_id"], "test_runs.id", ondelete="CASCADE"),
        _fk(
            "fk_run_scenarios_scenario_id_scenarios",
            ["scenario_id"],
            "scenarios.id",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("run_id", "scenario_id"),
    )

    op.create_table(
        "test_results",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("scenario_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("started_at", TSTZ, nullable=True),
        sa.Column("finished_at", TSTZ, nullable=True),
        _fk("fk_test_results_run_id_test_runs", ["run_id"], "test_runs.id", ondelete="CASCADE"),
        _fk("fk_test_results_scenario_id_scenarios", ["scenario_id"], "scenarios.id"),
        sa.PrimaryKeyConstraint("id"),
    )
    _ix("ix_test_results_run_id", "test_results", ["run_id"])

    op.create_table(
        "step_results",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("result_id", sa.Uuid(), nullable=False),
        sa.Column("step_index", sa.Integer(), nullable=False),
        sa.Column("action", sa.String(length=60), nullable=False),
        sa.Column("target", _json(), nullable=True),
        sa.Column("expected", _json(), nullable=True),
        sa.Column("actual", _json(), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("log", sa.Text(), nullable=True),
        _fk(
            "fk_step_results_result_id_test_results",
            ["result_id"],
            "test_results.id",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    _ix("ix_step_results_result_id", "step_results", ["result_id"])

    op.create_table(
        "artifacts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=True),
        sa.Column("result_id", sa.Uuid(), nullable=True),
        sa.Column("type", sa.String(length=20), nullable=False),
        sa.Column("path", sa.Text(), nullable=False),
        sa.Column("created_at", TSTZ, nullable=False),
        _fk("fk_artifacts_run_id_test_runs", ["run_id"], "test_runs.id", ondelete="CASCADE"),
        _fk(
            "fk_artifacts_result_id_test_results",
            ["result_id"],
            "test_results.id",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    _ix("ix_artifacts_run_id", "artifacts", ["run_id"])
    _ix("ix_artifacts_result_id", "artifacts", ["result_id"])

    op.create_table(
        "runner_tasks",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=40), nullable=False),
        sa.Column("application_id", sa.Uuid(), nullable=False),
        sa.Column("payload", _json(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=True),
        sa.Column("runner_id", sa.String(length=120), nullable=True),
        sa.Column("lease_expires_at", TSTZ, nullable=True),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("created_at", TSTZ, nullable=False),
        sa.Column("updated_at", TSTZ, nullable=False),
        _fk(
            "fk_runner_tasks_application_id_applications",
            ["application_id"],
            "applications.id",
            ondelete="CASCADE",
        ),
        _fk("fk_runner_tasks_run_id_test_runs", ["run_id"], "test_runs.id", ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    _ix("ix_runner_tasks_application_id", "runner_tasks", ["application_id"])
    _ix("ix_runner_tasks_kind", "runner_tasks", ["kind"])
    _ix("ix_runner_tasks_status", "runner_tasks", ["status"])


def downgrade() -> None:
    op.drop_table("runner_tasks")
    op.drop_table("artifacts")
    op.drop_table("step_results")
    op.drop_table("test_results")
    op.drop_table("run_scenarios")
    op.drop_table("test_runs")
    op.drop_table("scenarios")
    op.drop_table("features")
    op.drop_table("pages")
    op.drop_table("explorations")
    op.drop_table("auth_profiles")
    op.drop_table("credentials")
    op.drop_table("applications")
