"""Runner configuration parsing (app.runner.config)."""

from __future__ import annotations

import pytest

from app.runner.config import ConfigError, RunnerConfig

BASE_ENV = {
    "ATP_BACKEND_URL": "http://127.0.0.1:8000",
    "ATP_RUNNER_TOKEN": "secret-token",
}


def _config(monkeypatch: pytest.MonkeyPatch, **extra: str) -> RunnerConfig:
    for key in (
        "ATP_BACKEND_URL",
        "ATP_RUNNER_TOKEN",
        "ATP_RUNNER_ID",
        "ATP_RUNNER_CONCURRENCY",
        "ATP_HEADLESS",
        "ATP_RUNNER_POLL_INTERVAL",
        "ATP_RUNNER_HEARTBEAT_INTERVAL",
        "ATP_CHROMIUM_EXECUTABLE",
        "ATP_CHROMIUM_ARGS",
    ):
        monkeypatch.delenv(key, raising=False)
    for key, value in {**BASE_ENV, **extra}.items():
        monkeypatch.setenv(key, value)
    return RunnerConfig.from_env()


def test_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    config = _config(monkeypatch)
    assert config.backend_url == "http://127.0.0.1:8000"
    assert config.runner_token == "secret-token"
    assert config.runner_id.startswith("runner-")
    assert config.concurrency == 1
    assert config.headless is True
    assert config.poll_interval_seconds == 2.0
    assert config.heartbeat_interval_seconds == 15.0
    assert config.chromium_executable is None
    assert config.chromium_args == ()


def test_missing_token_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ATP_RUNNER_TOKEN", raising=False)
    monkeypatch.setenv("ATP_BACKEND_URL", "http://127.0.0.1:8000")
    with pytest.raises(ConfigError, match="ATP_RUNNER_TOKEN"):
        RunnerConfig.from_env()


def test_blank_token_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(ConfigError, match="ATP_RUNNER_TOKEN"):
        _config(monkeypatch, ATP_RUNNER_TOKEN="   ")


@pytest.mark.parametrize(
    "url", ["ftp://example.com", "not-a-url", "localhost:8000"]
)
def test_bad_backend_url_is_rejected(
    monkeypatch: pytest.MonkeyPatch, url: str
) -> None:
    with pytest.raises(ConfigError, match="ATP_BACKEND_URL"):
        _config(monkeypatch, ATP_BACKEND_URL=url)


def test_trailing_slash_stripped(monkeypatch: pytest.MonkeyPatch) -> None:
    config = _config(monkeypatch, ATP_BACKEND_URL="http://127.0.0.1:8000/")
    assert config.backend_url == "http://127.0.0.1:8000"


def test_explicit_runner_id_and_booleans(monkeypatch: pytest.MonkeyPatch) -> None:
    config = _config(
        monkeypatch,
        ATP_RUNNER_ID="win-box-1",
        ATP_HEADLESS="false",
        ATP_RUNNER_CONCURRENCY="4",
    )
    assert config.runner_id == "win-box-1"
    assert config.headless is False
    assert config.concurrency == 4


def test_out_of_range_concurrency(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(ConfigError, match="ATP_RUNNER_CONCURRENCY"):
        _config(monkeypatch, ATP_RUNNER_CONCURRENCY="99")
    with pytest.raises(ConfigError, match="ATP_RUNNER_CONCURRENCY"):
        _config(monkeypatch, ATP_RUNNER_CONCURRENCY="abc")


def test_bad_boolean(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(ConfigError, match="ATP_HEADLESS"):
        _config(monkeypatch, ATP_HEADLESS="sometimes")


def test_chromium_args_split_on_commas(monkeypatch: pytest.MonkeyPatch) -> None:
    config = _config(
        monkeypatch, ATP_CHROMIUM_ARGS="--no-sandbox, --disable-gpu ,--foo=1"
    )
    assert config.chromium_args == ("--no-sandbox", "--disable-gpu", "--foo=1")


def test_missing_executable_file_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(ConfigError, match="missing file"):
        _config(monkeypatch, ATP_CHROMIUM_EXECUTABLE="/nonexistent/chrome")


def test_existing_executable_accepted(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    fake = tmp_path / "chrome"
    fake.write_bytes(b"")
    config = _config(monkeypatch, ATP_CHROMIUM_EXECUTABLE=str(fake))
    assert config.chromium_executable == str(fake)