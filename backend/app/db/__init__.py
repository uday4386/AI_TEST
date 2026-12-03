"""Database layer (implemented in Milestone 2).

* ``base``    - declarative :class:`~app.db.base.Base`, portable JSONB
  variant, UTC timestamp helper.
* ``session`` - async engine factory and the ``get_session`` API dependency.

Migrations live in ``backend/alembic/`` (Alembic); the baseline revision
creates the full schema described in ``docs/ARCHITECTURE.md`` §6. Apply with::

    alembic upgrade head        # requires ATP_DATABASE_URL
"""

from app.db.base import Base, JSONVariant, utcnow

__all__ = ["Base", "JSONVariant", "utcnow"]
