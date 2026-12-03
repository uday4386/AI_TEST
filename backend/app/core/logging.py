"""Logging configuration for the backend.

Provides:

* :func:`setup_logging` - idempotent handler/formatter setup (console and
  optional rotating file handler, plain-text or single-line JSON format).
* A request-id correlation context (:func:`set_request_id` /
  :func:`reset_request_id` / :func:`get_request_id`) surfaced on every log
  record via :class:`RequestIdFilter`, so all lines emitted while serving one
  HTTP request can be correlated.

The ``app`` logger keeps ``propagate=True`` so tools such as ``pytest``'s
``caplog`` fixture can capture records in tests; in production the root
logger has no handlers, so nothing is emitted twice.
"""

from __future__ import annotations

import contextvars
import json
import logging
import logging.handlers
import sys
from datetime import UTC, datetime
from typing import Any

from app.core.config import Settings

_REQUEST_ID: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "request_id", default=None
)


def set_request_id(request_id: str | None) -> contextvars.Token[str | None]:
    """Activate ``request_id`` for the current context; returns a reset token."""
    return _REQUEST_ID.set(request_id)


def reset_request_id(token: contextvars.Token[str | None]) -> None:
    """Restore the previous request-id context (pair with :func:`set_request_id`)."""
    _REQUEST_ID.reset(token)


def get_request_id() -> str | None:
    """Return the active request id, if any."""
    return _REQUEST_ID.get()


class RequestIdFilter(logging.Filter):
    """Attach the active request id (or ``"-"``) to every log record."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = _REQUEST_ID.get() or "-"
        return True


class JsonFormatter(logging.Formatter):
    """Render log records as single-line JSON (for log shipping/production)."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "request_id": getattr(record, "request_id", "-"),
        }
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


def setup_logging(settings: Settings) -> None:
    """Configure the ``app`` logger tree. Safe to call multiple times.

    Existing handlers installed by previous calls are removed first, so
    repeatedly building apps (e.g. in tests) never duplicates output.
    """
    level = getattr(logging, settings.log_level, logging.INFO)
    app_logger = logging.getLogger("app")
    app_logger.setLevel(level)

    for handler in list(app_logger.handlers):
        app_logger.removeHandler(handler)
        handler.close()

    formatter: logging.Formatter = (
        JsonFormatter()
        if settings.log_json
        else logging.Formatter(
            "%(asctime)s %(levelname)-8s %(name)s [request_id=%(request_id)s] %(message)s"
        )
    )
    request_id_filter = RequestIdFilter()

    console = logging.StreamHandler(sys.stdout)
    console.setFormatter(formatter)
    console.addFilter(request_id_filter)
    app_logger.addHandler(console)

    if settings.log_file is not None:
        settings.log_file.parent.mkdir(parents=True, exist_ok=True)
        file_handler = logging.handlers.RotatingFileHandler(
            settings.log_file,
            maxBytes=5 * 1024 * 1024,
            backupCount=3,
            encoding="utf-8",
        )
        file_handler.setFormatter(formatter)
        file_handler.addFilter(request_id_filter)
        app_logger.addHandler(file_handler)

    # The request-logging middleware emits one structured line per request;
    # silence uvicorn's duplicate access log.
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
