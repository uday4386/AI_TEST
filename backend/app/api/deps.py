"""Shared API dependencies: platform authentication and vault access."""

from __future__ import annotations

import hmac

from fastapi import Request

from app.core.config import Settings
from app.core.errors import AppError
from app.services.vault import CredentialVault


async def require_platform_auth(request: Request) -> None:
    """Guard UI-facing endpoints when ``ATP_PLATFORM_TOKEN`` is set.

    With no token configured the API stays open on loopback - the documented
    zero-config trade-off for a local single-user tool (docs/SECURITY.md
    §3). The health endpoints are never guarded; runners authenticate with
    their own ``X-Runner-Token`` (enforced from Milestone 4).
    """
    settings: Settings = request.app.state.settings
    token = settings.platform_token
    if token is None:
        return
    expected = token.get_secret_value()
    if not expected:
        return  # empty value behaves as "not configured"
    header = request.headers.get("authorization", "")
    scheme, _, provided = header.partition(" ")
    if scheme.lower() == "bearer" and provided and hmac.compare_digest(provided.strip(), expected):
        return
    raise AppError(
        status_code=401,
        code="unauthorized",
        message="A valid platform token is required (Authorization: Bearer <token>).",
    )


async def require_runner_auth(request: Request) -> None:
    """Guard the runner protocol endpoints (``/api/v1/runner/*``).

    Unlike the platform token, the runner token has **no open mode**: a
    missing/empty ``ATP_RUNNER_TOKEN`` makes every runner endpoint answer
    503 ``runner_not_configured``. The runner can execute scenarios with
    stored credentials, so leaving the protocol open on loopback would be
    a privilege escalation over the already-open UI API
    (docs/SECURITY.md §3).
    """
    settings: Settings = request.app.state.settings
    token = settings.runner_token
    if token is None or not token.get_secret_value():
        raise AppError(
            status_code=503,
            code="runner_not_configured",
            message=(
                "ATP_RUNNER_TOKEN is not set. Generate a shared secret and set it "
                "in the backend .env and in the runner environment "
                "(ATP_RUNNER_TOKEN=... python -m app.runner)."
            ),
        )
    expected = token.get_secret_value()
    provided = request.headers.get("x-runner-token", "")
    if not provided or not hmac.compare_digest(provided, expected):
        raise AppError(
            status_code=401,
            code="unauthorized",
            message="A valid runner token is required (X-Runner-Token header).",
        )


def build_vault(settings: Settings) -> CredentialVault:
    """Build a :class:`CredentialVault` from settings.

    Raises:
        AppError: 503 ``vault_not_configured`` when ``ATP_MASTER_KEY`` is
            missing - with instructions to generate a key.
    """
    if settings.master_key is None:
        raise AppError(
            status_code=503,
            code="vault_not_configured",
            message=(
                "ATP_MASTER_KEY is not set. Generate a Fernet key with: "
                'python -c "from cryptography.fernet import Fernet; '
                'print(Fernet.generate_key().decode())"'
            ),
        )
    return CredentialVault(settings.master_key.get_secret_value())


def get_vault(request: Request) -> CredentialVault:
    """FastAPI dependency exposing the credential vault."""
    return build_vault(request.app.state.settings)
