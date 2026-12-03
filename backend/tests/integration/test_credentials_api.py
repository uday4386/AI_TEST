"""Integration tests for the credential vault endpoints (module 2).

Verifies the core security property: plaintext secrets never appear in API
responses, and the database only ever holds ciphertext that the vault can
decrypt with the configured master key.
"""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from conftest import ApiHarness
from sqlalchemy import select

from app.models import Credential
from app.services.vault import CredentialVault

API = "/api/v1/applications"
SECRET = "sup3r-s3cr3t-value"


async def _make_app(harness: ApiHarness, name: str = "Cred App") -> str:
    response = await harness.client.post(
        API, json={"name": name, "base_url": f"http://localhost:{8000 + len(name)}"}
    )
    assert response.status_code == 201
    return response.json()["id"]


def _credentials_url(app_id: str) -> str:
    return f"{API}/{app_id}/credentials"


async def test_create_credential_is_write_only(api: ApiHarness) -> None:
    app_id = await _make_app(api)

    response = await api.client.post(
        _credentials_url(app_id),
        json={"label": "admin", "username": "admin@demo", "password": SECRET},
    )

    assert response.status_code == 201
    body = response.json()
    assert body["label"] == "admin"
    assert body["username"] == "admin@demo"
    assert body["auth_type"] == "password"
    assert body["revoked_at"] is None
    # No secret material in the response...
    assert "password" not in body
    assert "secret_encrypted" not in body
    assert SECRET not in response.text


async def test_database_holds_ciphertext_only(api: ApiHarness) -> None:
    app_id = await _make_app(api)
    await api.client.post(
        _credentials_url(app_id),
        json={"label": "admin", "username": "admin@demo", "password": SECRET},
    )

    async with api.session() as session:
        credential = (
            await session.scalars(
                select(Credential).where(Credential.application_id == uuid.UUID(app_id))
            )
        ).one()
        stored: bytes = credential.secret_encrypted

    assert isinstance(stored, bytes)
    assert SECRET.encode() not in stored
    # And the configured vault can decrypt it back.
    settings = api.app.state.settings
    vault = CredentialVault(settings.master_key.get_secret_value())
    assert vault.decrypt(stored) == SECRET


async def test_list_never_leaks_secrets(api: ApiHarness) -> None:
    app_id = await _make_app(api)
    await api.client.post(
        _credentials_url(app_id),
        json={"label": "admin", "username": "admin@demo", "password": SECRET},
    )

    response = await api.client.get(_credentials_url(app_id))

    assert response.status_code == 200
    assert len(response.json()) == 1
    assert SECRET not in response.text


async def test_update_password_re_encrypts(api: ApiHarness) -> None:
    app_id = await _make_app(api)
    created = (
        await api.client.post(
            _credentials_url(app_id),
            json={"label": "admin", "username": "admin@demo", "password": SECRET},
        )
    ).json()

    async with api.session() as session:
        before = (
            await session.scalar(
                select(Credential).where(Credential.id == uuid.UUID(created["id"]))
            )
        ).secret_encrypted

    new_secret = "rotated-value-9"
    response = await api.client.patch(
        f"{_credentials_url(app_id)}/{created['id']}", json={"password": new_secret}
    )
    assert response.status_code == 200
    assert new_secret not in response.text

    async with api.session() as session:
        after = (
            await session.scalar(
                select(Credential).where(Credential.id == uuid.UUID(created["id"]))
            )
        ).secret_encrypted

    vault = CredentialVault(api.app.state.settings.master_key.get_secret_value())
    assert before != after
    assert vault.decrypt(before) == SECRET
    assert vault.decrypt(after) == new_secret


async def test_revoke_stamps_revoked_at(api: ApiHarness) -> None:
    app_id = await _make_app(api)
    created = (
        await api.client.post(
            _credentials_url(app_id),
            json={"label": "admin", "username": "admin@demo", "password": SECRET},
        )
    ).json()

    response = await api.client.delete(f"{_credentials_url(app_id)}/{created['id']}")

    assert response.status_code == 204
    listed = (await api.client.get(_credentials_url(app_id))).json()
    assert listed[0]["revoked_at"] is not None


async def test_auth_type_token_accepted(api: ApiHarness) -> None:
    app_id = await _make_app(api)

    response = await api.client.post(
        _credentials_url(app_id),
        json={"label": "api-key", "username": "svc", "password": SECRET, "auth_type": "token"},
    )

    assert response.status_code == 201
    assert response.json()["auth_type"] == "token"


async def test_credential_of_unknown_app_404(api: ApiHarness) -> None:
    response = await api.client.post(
        _credentials_url(str(uuid.uuid4())),
        json={"label": "x", "username": "x", "password": SECRET},
    )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


async def test_update_unknown_credential_404(api: ApiHarness) -> None:
    app_id = await _make_app(api)
    response = await api.client.patch(
        f"{_credentials_url(app_id)}/{uuid.uuid4()}", json={"label": "nope"}
    )
    assert response.status_code == 404


async def test_vault_not_configured_returns_503(api_factory) -> None:
    harness = await api_factory(master_key=None)
    app_id = await _make_app(harness)

    response = await harness.client.post(
        _credentials_url(app_id),
        json={"label": "admin", "username": "admin@demo", "password": SECRET},
    )

    assert response.status_code == 503
    error = response.json()["error"]
    assert error["code"] == "vault_not_configured"
    assert "ATP_MASTER_KEY" in error["message"]


@pytest.mark.parametrize("field", ["label", "username", "password"])
async def test_required_fields_validated(api: ApiHarness, field: str) -> None:
    app_id = await _make_app(api)
    payload: dict[str, Any] = {"label": "admin", "username": "admin@demo", "password": SECRET}
    payload[field] = ""

    response = await api.client.post(_credentials_url(app_id), json=payload)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
