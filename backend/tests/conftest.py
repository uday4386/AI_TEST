"""Shared pytest fixtures.

Settings are constructed explicitly per test (``_env_file=None``) so the
suite stays hermetic and is unaffected by a developer's local ``.env`` file.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


@pytest.fixture()
def settings() -> Settings:
    """Isolated settings instance for tests."""
    return Settings(
        _env_file=None,
        app_name="Test Platform",
        environment="development",
        log_level="INFO",
    )


@pytest.fixture()
def client(settings: Settings) -> TestClient:
    """TestClient bound to a fresh app instance; runs the lifespan."""
    application = create_app(settings)
    with TestClient(application) as test_client:
        yield test_client
