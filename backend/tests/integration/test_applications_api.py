"""Integration tests for the Application Connection endpoints (module 1).

Runs against the harness database (SQLite by default, PostgreSQL when
ATP_TEST_DATABASE_URL is set) through real HTTP semantics via ASGI.
"""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from conftest import ApiHarness

API = "/api/v1/applications"


async def _create(
    harness: ApiHarness,
    *,
    name: str = "Demo App",
    base_url: str = "http://localhost:3000",
    **extra: Any,
):
    return await harness.client.post(
        API, json={"name": name, "base_url": base_url, **extra}
    )


async def test_create_and_get_roundtrip(api: ApiHarness) -> None:
    response = await _create(api, description="local demo")
    assert response.status_code == 201
    body = response.json()
    assert body["name"] == "Demo App"
    assert body["base_url"] == "http://localhost:3000"
    assert body["status"] == "active"
    assert body["scope"] == {"allowed_hosts": ["localhost"], "path_prefixes": []}
    uuid.UUID(body["id"])  # valid UUID

    detail = await api.client.get(f"{API}/{body['id']}")
    assert detail.status_code == 200
    assert detail.json()["description"] == "local demo"


async def test_create_with_explicit_scope(api: ApiHarness) -> None:
    response = await _create(
        api,
        scope={"allowed_hosts": ["localhost", "*.dev.local"], "path_prefixes": ["/app"]},
    )
    assert response.status_code == 201
    assert response.json()["scope"]["allowed_hosts"] == ["localhost", "*.dev.local"]


async def test_create_invalid_scheme_rejected(api: ApiHarness) -> None:
    response = await _create(api, base_url="ftp://localhost")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_target_url"


async def test_create_metadata_ip_rejected(api: ApiHarness) -> None:
    response = await _create(api, base_url="http://169.254.169.254/latest/meta-data/")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_target_url"


@pytest.mark.parametrize(
    "base_url",
    ["http://127.0.0.1:5173/", "http://192.168.1.10:8080", "http://10.1.2.3/app"],
)
async def test_localhost_and_private_targets_allowed(api: ApiHarness, base_url: str) -> None:
    response = await _create(api, base_url=base_url)
    assert response.status_code == 201


async def test_duplicate_name_conflict(api: ApiHarness) -> None:
    assert (await _create(api, name="Dup")).status_code == 201
    response = await _create(api, name="Dup", base_url="http://localhost:4000")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "duplicate_name"


async def test_validation_error_envelope(api: ApiHarness) -> None:
    response = await api.client.post(API, json={"name": ""})
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "validation_error"
    assert isinstance(error["details"], list)
    assert error["request_id"] == response.headers["x-request-id"]


async def test_list_pagination_and_archived_exclusion(api: ApiHarness) -> None:
    for index in range(3):
        assert (await _create(api, name=f"App {index}")).status_code == 201

    page = await api.client.get(API, params={"limit": 2})
    assert page.status_code == 200
    body = page.json()
    assert len(body["items"]) == 2
    assert body["total"] == 3

    archived_id = body["items"][0]["id"]
    assert (await api.client.delete(f"{API}/{archived_id}")).status_code == 204

    after = await api.client.get(API)
    assert after.json()["total"] == 2
    with_archived = await api.client.get(API, params={"include_archived": True})
    assert with_archived.json()["total"] == 3


async def test_detail_unknown_404_envelope(api: ApiHarness) -> None:
    response = await api.client.get(f"{API}/{uuid.uuid4()}")
    assert response.status_code == 404
    error = response.json()["error"]
    assert error["code"] == "not_found"
    assert error["request_id"] == response.headers["x-request-id"]


async def test_patch_name_and_status(api: ApiHarness) -> None:
    created = (await _create(api)).json()
    response = await api.client.patch(
        f"{API}/{created['id']}", json={"name": "Renamed", "status": "paused"}
    )
    assert response.status_code == 200
    body = response.json()
    assert body["name"] == "Renamed"
    assert body["status"] == "paused"


async def test_patch_base_url_outside_scope_rejected(api: ApiHarness) -> None:
    created = (await _create(api)).json()  # default scope: host 'localhost'
    response = await api.client.patch(
        f"{API}/{created['id']}", json={"base_url": "http://other-host.test"}
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "scope_violation"


async def test_patch_base_url_within_extended_scope(api: ApiHarness) -> None:
    created = (
        await _create(
            api,
            scope={"allowed_hosts": ["localhost", "staging.internal"], "path_prefixes": []},
        )
    ).json()
    response = await api.client.patch(
        f"{API}/{created['id']}", json={"base_url": "http://staging.internal/app"}
    )
    assert response.status_code == 200
    assert response.json()["base_url"] == "http://staging.internal/app"


async def test_delete_archives_but_detail_survives(api: ApiHarness) -> None:
    created = (await _create(api)).json()
    assert (await api.client.delete(f"{API}/{created['id']}")).status_code == 204

    detail = await api.client.get(f"{API}/{created['id']}")
    assert detail.status_code == 200
    assert detail.json()["status"] == "archived"


async def test_verify_against_live_local_target(api: ApiHarness, local_target: str) -> None:
    created = (await _create(api, base_url=local_target)).json()

    response = await api.client.post(f"{API}/{created['id']}/verify")

    assert response.status_code == 200
    body = response.json()
    assert body["reachable"] is True
    assert body["status_code"] == 200
    assert body["latency_ms"] is not None and body["latency_ms"] >= 0
    assert body["error"] is None

    # Result is persisted on the application.
    detail = (await api.client.get(f"{API}/{created['id']}")).json()
    assert detail["last_verification"]["reachable"] is True
    assert detail["last_verified_at"] is not None


async def test_verify_unreachable_target_reports_error(api: ApiHarness) -> None:
    # Port 1 on loopback: nothing listens -> connection refused.
    created = (await _create(api, base_url="http://127.0.0.1:1")).json()

    response = await api.client.post(f"{API}/{created['id']}/verify")

    assert response.status_code == 200
    body = response.json()
    assert body["reachable"] is False
    assert body["status_code"] is None
    assert body["error"]  # transport error message recorded


async def test_verify_unknown_app_404(api: ApiHarness) -> None:
    response = await api.client.post(f"{API}/{uuid.uuid4()}/verify")
    assert response.status_code == 404


async def test_database_not_configured_returns_503(api_factory) -> None:
    harness = await api_factory(database_url=None)

    response = await harness.client.get(API)

    assert response.status_code == 503
    error = response.json()["error"]
    assert error["code"] == "database_not_configured"
    assert "ATP_DATABASE_URL" in error["message"]
