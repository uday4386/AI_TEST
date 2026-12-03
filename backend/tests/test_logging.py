"""Tests for logging setup and the request-logging middleware."""

from __future__ import annotations

import json
import logging
import sys

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.logging import JsonFormatter, setup_logging


def test_requests_are_logged(client: TestClient, caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.INFO, logger="app.main"):
        response = client.get("/api/v1/health", headers={"X-Request-ID": "req-42"})

    assert response.status_code == 200
    messages = [record.getMessage() for record in caplog.records]
    assert any("GET /api/v1/health -> 200" in message for message in messages)


def test_json_formatter_renders_single_line_json() -> None:
    record = logging.LogRecord(
        name="app.test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="hello %s",
        args=("world",),
        exc_info=None,
    )
    record.request_id = "req-7"

    payload = json.loads(JsonFormatter().format(record))

    assert payload["message"] == "hello world"
    assert payload["level"] == "INFO"
    assert payload["logger"] == "app.test"
    assert payload["request_id"] == "req-7"
    assert "timestamp" in payload


def test_json_formatter_includes_exceptions() -> None:
    try:
        raise ValueError("boom")
    except ValueError:
        exc_info = sys.exc_info()  # real (type, value, traceback) tuple

    record = logging.LogRecord(
        name="app.test",
        level=logging.ERROR,
        pathname=__file__,
        lineno=1,
        msg="failed",
        args=(),
        exc_info=exc_info,
    )
    record.request_id = "-"

    payload = json.loads(JsonFormatter().format(record))

    assert "ValueError: boom" in payload["exception"]


def test_setup_logging_is_idempotent(settings: Settings) -> None:
    setup_logging(settings)
    setup_logging(settings)

    app_logger = logging.getLogger("app")
    # Console handler only (no log_file configured): repeated calls must not
    # stack duplicate handlers.
    assert len(app_logger.handlers) == 1
    assert app_logger.level == logging.INFO
