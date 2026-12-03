"""Declarative base and portable column helpers.

The platform targets PostgreSQL (JSONB, UUID, timestamptz). The same models
also run on SQLite so the test suite can execute without an external
database; :data:`JSONVariant` provides JSONB on PostgreSQL and plain JSON
everywhere else.
"""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import JSON, MetaData
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import DeclarativeBase

# JSONB on PostgreSQL, JSON elsewhere (SQLite in tests).
JSONVariant = JSON().with_variant(postgresql.JSONB(), "postgresql")


class Base(DeclarativeBase):
    """Declarative base for all ORM models."""

    metadata = MetaData()


def utcnow() -> datetime:
    """Timezone-aware UTC 'now', used for column defaults."""
    return datetime.now(UTC)
