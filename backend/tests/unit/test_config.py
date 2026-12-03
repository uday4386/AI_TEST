"""Tests for configuration management (app.core.config)."""

from __future__ import annotations

import pytest
from pydantic import SecretStr, ValidationError

from app.core.config import Settings

_ALL_ATP_VARS = (
    "ATP_APP_NAME",
    "ATP_ENVIRONMENT",
    "ATP_DEBUG",
    "ATP_HOST",
    "ATP_PORT",
    "ATP_CORS_ORIGINS",
    "ATP_LOG_LEVEL",
    "ATP_LOG_FILE",
    "ATP_LOG_JSON",
    "ATP_DATABASE_URL",
    "ATP_DATABASE_ECHO",
    "ATP_AI_BASE_URL",
    "ATP_AI_API_KEY",
    "ATP_AI_MODEL",
    "ATP_AI_REQUEST_TIMEOUT_SECONDS",
    "ATP_AI_MAX_RETRIES",
    "ATP_MASTER_KEY",
    "ATP_RUNNER_TOKEN",
)


@pytest.fixture()
def clean_env(monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    """Remove every ATP_ variable so tests only see what they set."""
    for name in _ALL_ATP_VARS:
        monkeypatch.delenv(name, raising=False)
    return monkeypatch


def test_defaults_without_env_file(clean_env: pytest.MonkeyPatch) -> None:
    settings = Settings(_env_file=None)

    assert settings.environment == "development"
    assert settings.debug is False
    assert settings.port == 8000
    assert settings.cors_origins == ["http://localhost:5173", "http://localhost:4173"]
    assert settings.log_level == "INFO"
    assert settings.database_url is None
    assert settings.ai_api_key is None
    assert settings.ai_model is None
    assert settings.master_key is None
    assert settings.runner_token is None


def test_environment_variable_overrides(clean_env: pytest.MonkeyPatch) -> None:
    clean_env.setenv("ATP_ENVIRONMENT", "production")
    clean_env.setenv("ATP_PORT", "9001")
    clean_env.setenv("ATP_DEBUG", "true")
    clean_env.setenv("ATP_LOG_LEVEL", "debug")
    clean_env.setenv("ATP_CORS_ORIGINS", "http://a.example, http://b.example")

    settings = Settings(_env_file=None)

    assert settings.environment == "production"
    assert settings.port == 9001
    assert settings.debug is True
    assert settings.log_level == "DEBUG"
    assert settings.cors_origins == ["http://a.example", "http://b.example"]


def test_invalid_environment_is_rejected() -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, environment="banana")


def test_invalid_log_level_is_rejected() -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, log_level="LOUD")


def test_invalid_port_is_rejected() -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, port=0)


def test_cors_origins_accepts_json_list() -> None:
    settings = Settings(_env_file=None, cors_origins='["http://a.example"]')

    assert settings.cors_origins == ["http://a.example"]


def test_cors_origins_empty_string_becomes_empty_list() -> None:
    settings = Settings(_env_file=None, cors_origins="")

    assert settings.cors_origins == []


def test_dotenv_file_is_read_from_working_directory(
    clean_env: pytest.MonkeyPatch, tmp_path
) -> None:
    """The real .env flow: file in cwd + ATP_ vars, no explicit kwargs."""
    (tmp_path / ".env").write_text(
        "ATP_ENVIRONMENT=staging\n"
        "ATP_CORS_ORIGINS=http://x.example,http://y.example\n",
        encoding="utf-8",
    )
    clean_env.chdir(tmp_path)

    settings = Settings()  # type: ignore[call-arg]  # reads .env from cwd

    assert settings.environment == "staging"
    assert settings.cors_origins == ["http://x.example", "http://y.example"]


def test_secrets_are_masked_in_repr() -> None:
    settings = Settings(
        _env_file=None,
        ai_api_key=SecretStr("sk-or-v1-supersecret"),
        master_key=SecretStr("fernet-master-secret"),
        runner_token=SecretStr("runner-shared-secret"),
    )

    rendered = repr(settings)
    assert "supersecret" not in rendered
    assert "fernet-master-secret" not in rendered
    assert "runner-shared-secret" not in rendered


def test_public_summary_masks_secrets() -> None:
    settings = Settings(_env_file=None, ai_api_key=SecretStr("sk-or-v1-abcdef123456"))

    summary = settings.public_summary()

    assert summary["ai_api_key"].startswith("set")
    assert "abcdef123456" not in str(summary)
    assert summary["master_key"] == "not set"
    assert summary["database_url"] == "not set"
