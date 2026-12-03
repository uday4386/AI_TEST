"""Tests for GET /api/v1/health and the root metadata route."""

from __future__ import annotations

from datetime import datetime

from fastapi.testclient import TestClient

from app import __version__

HEALTH_URL = "/api/v1/health"


def test_health_returns_ok(client: TestClient) -> None:
    response = client.get(HEALTH_URL)

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["app"]["name"] == "Test Platform"
    assert payload["app"]["version"] == __version__
    assert payload["app"]["environment"] == "development"

    # Timestamp must be a valid ISO-8601 datetime carrying a timezone.
    parsed = datetime.fromisoformat(payload["timestamp"])
    assert parsed.tzinfo is not None
    assert payload["uptime_seconds"] >= 0


def test_health_reports_monotonic_uptime(client: TestClient) -> None:
    first = client.get(HEALTH_URL).json()["uptime_seconds"]
    second = client.get(HEALTH_URL).json()["uptime_seconds"]

    assert second >= first


def test_health_sets_request_id_header(client: TestClient) -> None:
    response = client.get(HEALTH_URL)

    request_id = response.headers.get("x-request-id")
    assert request_id, "middleware must assign a request id"
    assert len(request_id) >= 8


def test_health_echoes_client_supplied_request_id(client: TestClient) -> None:
    response = client.get(HEALTH_URL, headers={"X-Request-ID": "trace-abc-123"})

    assert response.headers["x-request-id"] == "trace-abc-123"


def test_root_route_returns_service_metadata(client: TestClient) -> None:
    response = client.get("/")

    assert response.status_code == 200
    payload = response.json()
    assert payload["name"] == "Test Platform"
    assert payload["health"] == HEALTH_URL
    assert payload["api"] == "/api/v1"


def test_unknown_route_returns_404(client: TestClient) -> None:
    response = client.get("/api/v1/does-not-exist")

    assert response.status_code == 404


def test_readiness_without_database(client: TestClient) -> None:
    """No ATP_DATABASE_URL: readiness stays 'ok' but reports not_configured."""
    response = client.get("/api/v1/health/ready")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["checks"]["database"]["status"] == "not_configured"
    assert body["checks"]["credential_vault"]["status"] == "not_configured"


async def test_readiness_with_database(api) -> None:
    """Configured database is probed live (SELECT 1)."""
    response = await api.client.get("/api/v1/health/ready")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["checks"]["database"]["status"] == "ok"
    assert body["checks"]["credential_vault"]["status"] == "configured"
