"""Runner configuration from environment variables.

The runner is a standalone process (``python -m app.runner``) and must
never import API internals (docs/ARCHITECTURE.md §8), so it parses its own
environment instead of reusing ``app.core.config``.

Recognised variables (all optional except ``ATP_RUNNER_TOKEN``):

=============================== =========================================
``ATP_BACKEND_URL``             Backend base URL, default
                                ``http://127.0.0.1:8000``.
``ATP_RUNNER_TOKEN``            Shared secret, must equal the backend's
                                ``ATP_RUNNER_TOKEN`` (required).
``ATP_RUNNER_ID``               Stable id for this runner; defaults to
                                ``runner-<hostname>-<pid>``.
``ATP_RUNNER_CONCURRENCY``      Max tasks executing in parallel (default
                                1; one Chromium process per runner).
``ATP_HEADLESS``                ``true``/``false`` (default ``true``).
``ATP_RUNNER_POLL_INTERVAL``    Seconds between lease polls (default 2).
``ATP_RUNNER_HEARTBEAT_INTERVAL``
                                Seconds between heartbeats (default 15).
``ATP_CHROMIUM_EXECUTABLE``     Optional explicit Chromium binary. When
                                unset, Playwright's own installed browser
                                is used (``playwright install chromium``).
``ATP_CHROMIUM_ARGS``           Comma-separated extra browser args.
=============================== =========================================
"""

from __future__ import annotations

import os
import socket
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse


class ConfigError(Exception):
    """Invalid runner configuration; the process exits with code 2."""


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    value = raw.strip().lower()
    if value in ("1", "true", "yes", "on"):
        return True
    if value in ("0", "false", "no", "off"):
        return False
    raise ConfigError(f"{name} must be a boolean (true/false), got {raw!r}")


def _env_float(name: str, default: float, *, minimum: float) -> float:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    try:
        value = float(raw)
    except ValueError as exc:
        raise ConfigError(f"{name} must be a number, got {raw!r}") from exc
    if value < minimum:
        raise ConfigError(f"{name} must be >= {minimum}, got {value}")
    return value


def _env_int(name: str, default: int, *, minimum: int, maximum: int) -> int:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ConfigError(f"{name} must be an integer, got {raw!r}") from exc
    if not minimum <= value <= maximum:
        raise ConfigError(f"{name} must be between {minimum} and {maximum}, got {value}")
    return value


@dataclass(frozen=True)
class RunnerConfig:
    backend_url: str
    runner_token: str
    runner_id: str
    concurrency: int
    headless: bool
    poll_interval_seconds: float
    heartbeat_interval_seconds: float
    chromium_executable: str | None
    chromium_args: tuple[str, ...]

    @classmethod
    def from_env(cls) -> RunnerConfig:
        backend_url = (os.environ.get("ATP_BACKEND_URL") or "http://127.0.0.1:8000").strip()
        parsed = urlparse(backend_url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise ConfigError(
                f"ATP_BACKEND_URL must be an http(s) URL, got {backend_url!r}"
            )
        token = (os.environ.get("ATP_RUNNER_TOKEN") or "").strip()
        if not token:
            raise ConfigError(
                "ATP_RUNNER_TOKEN is required and must match the backend's "
                "ATP_RUNNER_TOKEN (see backend/.env.example)."
            )
        runner_id = (os.environ.get("ATP_RUNNER_ID") or "").strip() or (
            f"runner-{socket.gethostname()}-{os.getpid()}"
        )
        extra_args = tuple(
            part.strip()
            for part in (os.environ.get("ATP_CHROMIUM_ARGS") or "").split(",")
            if part.strip()
        )
        executable = (os.environ.get("ATP_CHROMIUM_EXECUTABLE") or "").strip() or None
        if executable and not Path(executable).exists():
            raise ConfigError(
                f"ATP_CHROMIUM_EXECUTABLE points at a missing file: {executable}"
            )
        return cls(
            backend_url=backend_url.rstrip("/"),
            runner_token=token,
            runner_id=runner_id,
            concurrency=_env_int("ATP_RUNNER_CONCURRENCY", 1, minimum=1, maximum=8),
            headless=_env_bool("ATP_HEADLESS", True),
            poll_interval_seconds=_env_float(
                "ATP_RUNNER_POLL_INTERVAL", 2.0, minimum=0.1
            ),
            heartbeat_interval_seconds=_env_float(
                "ATP_RUNNER_HEARTBEAT_INTERVAL", 15.0, minimum=1.0
            ),
            chromium_executable=executable,
            chromium_args=extra_args,
        )