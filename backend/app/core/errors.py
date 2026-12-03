"""Application-level error type shared across layers.

Services raise :class:`AppError` (or domain-specific exceptions translated by
the API layer); :mod:`app.api.errors` maps it onto the documented JSON error
envelope (docs/API.md).
"""

from __future__ import annotations

from typing import Any


class AppError(Exception):
    """An error with an HTTP status and a stable machine-readable code.

    Args:
        status_code: HTTP status to render.
        code: Stable snake_case identifier (e.g. ``"not_found"``) that
            clients can branch on without parsing the message.
        message: Human-readable description (safe to show in the UI).
        details: Optional structured context (validation hints, etc.).
    """

    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        details: Any = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details
