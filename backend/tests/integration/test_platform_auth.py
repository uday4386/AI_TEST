"""Integration tests for the optional platform token guard (docs/SECURITY.md §3)."""

from __future__ import annotations

from conftest import ApiHarness
from pydantic import SecretStr

API = "/api/v1/applications"
TOKEN = "test-platform-token"


async def test_token_enforced_on_resource_endpoints(api_factory) -> None:
    harness = await api_factory(platform_token=SecretStr(TOKEN))

    unauthenticated = await harness.client.get(API)
    assert unauthenticated.status_code == 401
    assert unauthenticated.json()["error"]["code"] == "unauthorized"

    wrong = await harness.client.get(API, headers={"Authorization": "Bearer wrong-token"})
    assert wrong.status_code == 401

    authorised = await harness.client.get(
        API, headers={"Authorization": f"Bearer {TOKEN}"}
    )
    assert authorised.status_code == 200


async def test_token_allows_writes(api_factory) -> None:
    harness = await api_factory(platform_token=SecretStr(TOKEN))

    response = await harness.client.post(
        API,
        json={"name": "Guarded App", "base_url": "http://localhost:3000"},
        headers={"Authorization": f"Bearer {TOKEN}"},
    )

    assert response.status_code == 201


async def test_health_stays_open(api_factory) -> None:
    harness = await api_factory(platform_token=SecretStr(TOKEN))

    liveness = await harness.client.get("/api/v1/health")
    readiness = await harness.client.get("/api/v1/health/ready")

    assert liveness.status_code == 200
    assert readiness.status_code == 200


async def test_no_token_configured_stays_open(api: ApiHarness) -> None:
    response = await api.client.get(API)

    assert response.status_code == 200
