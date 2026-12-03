"""Baseline Alembic migration tests.

Runs the real ``alembic upgrade head`` CLI in a subprocess against a fresh
disposable SQLite database (proves the migration path end-to-end exactly as
a user would run it), then verifies the resulting schema. The PostgreSQL
path of the same migration is exercised by the live verification runs and
by ``ATP_TEST_DATABASE_URL`` suites.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy import inspect
from sqlalchemy.ext.asyncio import create_async_engine

BACKEND_DIR = Path(__file__).resolve().parents[1]

EXPECTED_TABLES = {
    "applications",
    "credentials",
    "auth_profiles",
    "explorations",
    "pages",
    "features",
    "scenarios",
    "test_runs",
    "run_scenarios",
    "test_results",
    "step_results",
    "artifacts",
    "runner_tasks",
}


@pytest.fixture(scope="module")
def migrated_database(tmp_path_factory: pytest.TempPathFactory) -> str:
    """A clean database upgraded to head via the alembic CLI."""
    db_path = tmp_path_factory.mktemp("migrations") / "migrations.db"
    url = f"sqlite+aiosqlite:///{db_path.as_posix()}"
    env = {**os.environ, "ATP_DATABASE_URL": url}

    result = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=BACKEND_DIR,
        env=env,
        capture_output=True,
        text=True,
        timeout=180,
    )
    assert result.returncode == 0, f"alembic upgrade failed:\n{result.stderr}"
    return url


def test_upgrade_head_succeeds(migrated_database: str) -> None:
    # The fixture already asserts a zero exit code; re-running proves the
    # command is idempotent against an already-upgraded database.
    env = {**os.environ, "ATP_DATABASE_URL": migrated_database}
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=BACKEND_DIR,
        env=env,
        capture_output=True,
        text=True,
        timeout=180,
    )
    assert result.returncode == 0, f"re-run failed:\n{result.stderr}"


async def test_migration_creates_full_schema(migrated_database: str) -> None:
    engine = create_async_engine(migrated_database)
    try:
        def _tables(connection) -> set[str]:
            return set(inspect(connection).get_table_names())

        async with engine.connect() as connection:
            tables = await connection.run_sync(_tables)
    finally:
        await engine.dispose()

    assert EXPECTED_TABLES <= tables


async def test_migration_records_head_revision(migrated_database: str) -> None:
    engine = create_async_engine(migrated_database)
    try:
        from sqlalchemy import text

        async with engine.connect() as connection:
            revision = (
                await connection.execute(text("SELECT version_num FROM alembic_version"))
            ).scalar()
    finally:
        await engine.dispose()

    assert revision == "0002_runner_protocol"


async def test_baseline_is_usable_by_the_orm(migrated_database: str) -> None:
    """The migrated schema must accept ORM inserts without modification."""
    import uuid

    from sqlalchemy.ext.asyncio import async_sessionmaker

    from app.db.base import utcnow
    from app.models import Application

    engine = create_async_engine(migrated_database)
    try:
        application = Application(
            id=uuid.uuid4(),
            name="Migration Check",
            base_url="http://localhost:3000",
            status="active",
            scope={"allowed_hosts": ["localhost"], "path_prefixes": []},
            created_at=utcnow(),
            updated_at=utcnow(),
        )
        factory = async_sessionmaker(engine, expire_on_commit=False)
        async with factory() as session:
            session.add(application)
            await session.commit()
            loaded = await session.get(Application, application.id)
            assert loaded is not None
            assert loaded.name == "Migration Check"
            assert loaded.created_at is not None
    finally:
        await engine.dispose()
