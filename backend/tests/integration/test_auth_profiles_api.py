"""Integration tests for auth profile endpoints (module 2 login strategies)."""

from __future__ import annotations

import uuid

from conftest import ApiHarness

API = "/api/v1/applications"

FORM_CONFIG = {
    "username_selector": "#username",
    "password_selector": "#password",
    "submit_selector": "button[type=submit]",
    "success_criteria": {"url_contains": "/dashboard"},
}


async def _make_app(harness: ApiHarness, name: str = "Profile App") -> str:
    response = await harness.client.post(
        API, json={"name": name, "base_url": "http://localhost:3000"}
    )
    assert response.status_code == 201
    return response.json()["id"]


def _profiles_url(app_id: str) -> str:
    return f"{API}/{app_id}/auth-profiles"


def _credentials_url(app_id: str) -> str:
    return f"{API}/{app_id}/credentials"


async def _make_credential(harness: ApiHarness, app_id: str) -> str:
    response = await harness.client.post(
        _credentials_url(app_id),
        json={"label": "admin", "username": "admin@demo", "password": "secret-value"},
    )
    assert response.status_code == 201
    return response.json()["id"]


async def test_create_profile_with_credential(api: ApiHarness) -> None:
    app_id = await _make_app(api)
    credential_id = await _make_credential(api, app_id)

    response = await api.client.post(
        _profiles_url(app_id),
        json={
            "name": "main login",
            "login_url": "http://localhost:3000/login",
            "method": "form",
            "config": FORM_CONFIG,
            "credential_id": credential_id,
        },
    )

    assert response.status_code == 201
    body = response.json()
    assert body["method"] == "form"
    assert body["config"] == FORM_CONFIG
    assert body["credential_id"] == credential_id


async def test_create_profile_without_credential(api: ApiHarness) -> None:
    app_id = await _make_app(api)

    response = await api.client.post(
        _profiles_url(app_id),
        json={"name": "anon", "login_url": "http://localhost:3000/login", "method": "basic"},
    )

    assert response.status_code == 201
    assert response.json()["credential_id"] is None


async def test_credential_from_other_app_rejected(api: ApiHarness) -> None:
    app_a = await _make_app(api, name="App A")
    app_b = await _make_app(api, name="App B")
    credential_id = await _make_credential(api, app_a)

    response = await api.client.post(
        _profiles_url(app_b),
        json={
            "name": "sneaky",
            "login_url": "http://localhost:3000/login",
            "method": "form",
            "credential_id": credential_id,
        },
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_credential"


async def test_login_url_policy_enforced(api: ApiHarness) -> None:
    app_id = await _make_app(api)

    response = await api.client.post(
        _profiles_url(app_id),
        json={
            "name": "bad",
            "login_url": "http://169.254.169.254/latest/meta-data/",
            "method": "form",
        },
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_target_url"


async def test_invalid_method_rejected(api: ApiHarness) -> None:
    app_id = await _make_app(api)

    response = await api.client.post(
        _profiles_url(app_id),
        json={"name": "bad", "login_url": "http://localhost:3000/login", "method": "smoke"},
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


async def test_profile_crud_cycle(api: ApiHarness) -> None:
    app_id = await _make_app(api)
    created = (
        await api.client.post(
            _profiles_url(app_id),
            json={
                "name": "main login",
                "login_url": "http://localhost:3000/login",
                "method": "form",
                "config": FORM_CONFIG,
            },
        )
    ).json()

    listed = await api.client.get(_profiles_url(app_id))
    assert [item["id"] for item in listed.json()] == [created["id"]]

    detail = await api.client.get(f"{_profiles_url(app_id)}/{created['id']}")
    assert detail.status_code == 200

    patched = await api.client.patch(
        f"{_profiles_url(app_id)}/{created['id']}", json={"name": "renamed profile"}
    )
    assert patched.status_code == 200
    assert patched.json()["name"] == "renamed profile"

    deleted = await api.client.delete(f"{_profiles_url(app_id)}/{created['id']}")
    assert deleted.status_code == 204
    gone = await api.client.get(f"{_profiles_url(app_id)}/{created['id']}")
    assert gone.status_code == 404


async def test_profile_of_unknown_app_404(api: ApiHarness) -> None:
    response = await api.client.get(_profiles_url(str(uuid.uuid4())))
    assert response.status_code == 404
