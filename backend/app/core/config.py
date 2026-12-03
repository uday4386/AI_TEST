"""Application configuration management.

Settings are resolved with the following precedence (highest first):

1. Environment variables with the ``ATP_`` prefix (e.g. ``ATP_ENVIRONMENT``).
2. Values passed explicitly to :class:`Settings` (used mainly in tests).
3. A local ``.env`` file in the backend working directory.
4. The field defaults declared below.

Never commit a real ``.env`` file. See ``backend/.env.example`` for the full
documented list of supported variables and ``docs/SECURITY.md`` for how
secrets are handled.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

from app import __version__

_LOG_LEVELS = {"CRITICAL", "ERROR", "WARNING", "INFO", "DEBUG"}


class Settings(BaseSettings):
    """Runtime configuration for the backend service."""

    model_config = SettingsConfigDict(
        env_prefix="ATP_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # ------------------------------------------------------------- application
    app_name: str = "AI Autonomous Testing Platform"
    app_version: str = __version__
    environment: Literal["development", "staging", "production"] = "development"
    debug: bool = False

    # ------------------------------------------------------------------ server
    host: str = "127.0.0.1"
    port: int = Field(default=8000, ge=1, le=65535)

    # ----------------------------------------------------------------- network
    connectivity_timeout_seconds: float = Field(
        default=10.0,
        gt=0,
        description="Timeout for target connectivity probes (module 1 verify).",
    )

    # -------------------------------------------------------------------- cors
    # NoDecode disables pydantic-settings' JSON-only parsing of complex fields
    # so the validator below can accept both comma-separated strings (the
    # friendly .env form) and JSON lists.
    cors_origins: Annotated[list[str], NoDecode] = [
        "http://localhost:5173",
        "http://localhost:4173",
    ]

    # ----------------------------------------------------------------- logging
    log_level: str = "INFO"
    log_file: Path | None = None
    log_json: bool = False

    # ---------------------------------------------- database (milestone 2)
    database_url: str | None = None
    database_echo: bool = False

    # ------------------------------- AI provider, OpenRouter-compatible (M5)
    ai_base_url: str = "https://openrouter.ai/api/v1"
    ai_api_key: SecretStr | None = None
    ai_model: str | None = None
    ai_request_timeout_seconds: float = Field(default=120.0, gt=0)
    ai_max_retries: int = Field(default=3, ge=0, le=10)

    # ---------------------------------- security (milestone 2 / milestone 4)
    master_key: SecretStr | None = None
    runner_token: SecretStr | None = None
    platform_token: SecretStr | None = None

    # ------------------------------ runner task queue & artifacts (milestone 4)
    task_lease_seconds: float = Field(
        default=120.0,
        gt=0,
        description=(
            "How long a leased runner task stays leased without a heartbeat "
            "before it returns to pending (docs/ARCHITECTURE.md section 8)."
        ),
    )
    task_max_attempts: int = Field(
        default=3,
        ge=1,
        description="Attempts before a failed task is marked failed instead of retried.",
    )
    artifact_dir: Path = Field(
        default=Path("artifacts"),
        description="Root of the artifact store; uploaded files live underneath.",
    )

    # ------------------------------------------------------------- validators
    @field_validator("log_level", mode="before")
    @classmethod
    def _normalise_log_level(cls, value: object) -> object:
        """Accept any common casing, reject unknown levels early."""
        if isinstance(value, str):
            upper = value.strip().upper()
            if upper not in _LOG_LEVELS:
                raise ValueError(f"log level must be one of {sorted(_LOG_LEVELS)}")
            return upper
        return value

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _parse_cors_origins(cls, value: object) -> object:
        """Accept a JSON list or a comma-separated string of origins."""
        if isinstance(value, str):
            text = value.strip()
            if not text:
                return []
            if text.startswith("["):
                return json.loads(text)
            return [item.strip() for item in text.split(",") if item.strip()]
        return value

    # ----------------------------------------------------------------- helpers
    def public_summary(self) -> dict[str, object]:
        """Return a log-safe snapshot of the effective configuration.

        Secret values are reduced to "set (n chars)" / "not set" so the
        summary can be written to the startup log without leaking material.
        """

        def masked(secret: SecretStr | None) -> str:
            if secret is None:
                return "not set"
            value = secret.get_secret_value()
            return f"set ({len(value)} chars)" if value else "empty"

        return {
            "app_name": self.app_name,
            "app_version": self.app_version,
            "environment": self.environment,
            "debug": self.debug,
            "host": self.host,
            "port": self.port,
            "cors_origins": self.cors_origins,
            "log_level": self.log_level,
            "log_file": str(self.log_file) if self.log_file else None,
            "log_json": self.log_json,
            "database_url": "set" if self.database_url else "not set",
            "ai_base_url": self.ai_base_url,
            "ai_model": self.ai_model or "not set",
            "ai_api_key": masked(self.ai_api_key),
            "master_key": masked(self.master_key),
            "runner_token": masked(self.runner_token),
            "platform_token": masked(self.platform_token),
        }


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the process-wide settings instance (cached after first call)."""
    return Settings()
