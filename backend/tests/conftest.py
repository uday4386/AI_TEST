"""Shared pytest fixtures.

Two fixture families:

* ``settings`` / ``client`` - synchronous, database-free app instances for
  unit-style tests (config, logging, health). Settings are constructed
  explicitly (``_env_file=None``) so the suite is hermetic and unaffected by
  a developer's local ``.env``.
* ``api_factory`` / ``api`` - asynchronous harness around a real app with a
  disposable database: ``ATP_TEST_DATABASE_URL`` when set (e.g. a dedicated
  PostgreSQL database), otherwise a per-test SQLite file. HTTP calls go
  through httpx ``ASGITransport``; direct DB access is available via
  ``harness.session()``.
"""

from __future__ import annotations

import json
import os
import threading
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

import pytest
import pytest_asyncio
from fastapi import FastAPI
from fastapi.testclient import TestClient
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

import app.models  # noqa: F401,E402  (ensure every mapper is registered)
from app.core.config import Settings
from app.db.base import Base
from app.main import create_app
from app.services.vault import generate_master_key

# --------------------------------------------------------------------------
# Synchronous, database-free fixtures (M1 suite)
# --------------------------------------------------------------------------


@pytest.fixture()
def settings() -> Settings:
    """Isolated settings instance for tests (no DB, no secrets)."""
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


# --------------------------------------------------------------------------
# Asynchronous harness with a disposable database (M2 suite)
# --------------------------------------------------------------------------


@dataclass
class ApiHarness:
    """Async API test harness: HTTP client + live app + direct DB access."""

    client: AsyncClient
    app: FastAPI
    engine: AsyncEngine | None

    @property
    def session_factory(self) -> async_sessionmaker[AsyncSession]:
        factory = self.app.state.session_factory
        assert factory is not None, "harness has no database configured"
        return factory

    @asynccontextmanager
    async def session(self) -> AsyncIterator[AsyncSession]:
        async with self.session_factory() as db_session:
            yield db_session


def _database_url(tmp_path: Path) -> str:
    """Disposable database for integration tests.

    Uses ``ATP_TEST_DATABASE_URL`` when set (e.g. a dedicated PostgreSQL
    database such as ``postgresql+asyncpg://...@localhost:5432/atp_test``);
    otherwise a per-test SQLite file so the suite runs with zero services.
    """
    configured = os.environ.get("ATP_TEST_DATABASE_URL")
    if configured:
        return configured
    return f"sqlite+aiosqlite:///{(tmp_path / 'atp_test.db').as_posix()}"


@pytest.fixture
def fake_ai_server():
    """A mock OpenRouter-compatible ``/chat/completions`` server.

    Yields a factory ``install(handler)``; the handler receives the parsed
    request body and returns ``(status, dict_body)`` or a callable that
    inspects each call. Tests point ``ai_base_url`` at it, so the whole AI
    path (client, prompts, self-healing, persistence) is exercised without
    a live provider (docs/ARCHITECTURE.md §10).
    """
    servers: list[HTTPServer] = []

    def _install(handler) -> dict[str, Any]:
        state: dict[str, Any] = {"calls": []}

        class _Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:  # noqa: N802 - http.server API naming
                length = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(length) or b"{}")
                state["calls"].append(body)
                result = handler(body, len(state["calls"]))
                if callable(result):
                    result = result(body, len(state["calls"]))
                status, payload = result
                data = json.dumps(payload).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *args: object) -> None:
                return  # silence request logging during tests

        server = HTTPServer(("127.0.0.1", 0), _Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        servers.append(server)
        state["calls"] = []
        state["url"] = f"http://127.0.0.1:{server.server_address[1]}/api/v1"
        state["server"] = server
        return state

    try:
        yield _install
    finally:
        for server in servers:
            server.shutdown()
            server.server_close()


@pytest_asyncio.fixture
async def api_factory(tmp_path: Path) -> AsyncIterator[Any]:
    """Factory yielding harnesses; torn down (schema dropped, engines closed)."""
    instances: list[ApiHarness] = []

    async def _make(**settings_overrides: Any) -> ApiHarness:
        overrides: dict[str, Any] = {
            "app_name": "Test Platform",
            "database_url": _database_url(tmp_path),
            "master_key": SecretStr(generate_master_key()),
            "log_level": "INFO",
        }
        overrides.update(settings_overrides)
        application = create_app(Settings(_env_file=None, **overrides))
        engine: AsyncEngine | None = application.state.engine
        if engine is not None:
            async with engine.begin() as connection:
                await connection.run_sync(Base.metadata.create_all)
        transport = ASGITransport(app=application)
        http_client = AsyncClient(transport=transport, base_url="http://testserver")
        harness = ApiHarness(client=http_client, app=application, engine=engine)
        instances.append(harness)
        return harness

    yield _make

    for harness in instances:
        await harness.client.aclose()
        if harness.engine is not None:
            async with harness.engine.begin() as connection:
                await connection.run_sync(Base.metadata.drop_all)
            await harness.engine.dispose()


@pytest_asyncio.fixture
async def api(api_factory: Any) -> ApiHarness:
    """Default harness (database configured, vault key configured)."""
    return await api_factory()


@pytest.fixture
def local_target() -> Iterator[str]:
    """A real local HTTP server for connectivity-probe tests."""

    class _Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802 - http.server API naming
            body = b"ok"
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args: object) -> None:
            return  # silence request logging during tests

    server = HTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        thread.join(timeout=5)
        server.server_close()
