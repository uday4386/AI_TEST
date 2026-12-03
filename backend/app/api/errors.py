"""Error envelope and FastAPI exception handlers (docs/API.md conventions).

Every error response - domain, HTTP, validation or unhandled - uses the
same JSON envelope::

    {"error": {"code": "...", "message": "...", "details": {...}, "request_id": "..."}}

Validation errors never echo submitted input back (payloads may contain
secrets); only location, message and type are exposed.
"""

from __future__ import annotations

import logging

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.errors import AppError
from app.core.logging import get_request_id

logger = logging.getLogger(__name__)

_STATUS_CODES = {
    400: "bad_request",
    401: "unauthorized",
    403: "forbidden",
    404: "not_found",
    405: "method_not_allowed",
    409: "conflict",
    415: "unsupported_media_type",
    422: "unprocessable_entity",
    429: "too_many_requests",
    500: "internal_error",
    503: "service_unavailable",
}


def error_envelope(code: str, message: str, details: object = None) -> dict[str, object]:
    """Build the documented error envelope (with request correlation id)."""
    return {
        "error": {
            "code": code,
            "message": message,
            "details": details,
            "request_id": get_request_id(),
        }
    }


def _json(status_code: int, code: str, message: str, details: object = None) -> JSONResponse:
    return JSONResponse(status_code=status_code, content=error_envelope(code, message, details))


async def app_error_handler(request: Request, exc: AppError) -> JSONResponse:
    return _json(exc.status_code, exc.code, exc.message, exc.details)


async def http_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    code = _STATUS_CODES.get(exc.status_code, f"http_error_{exc.status_code}")
    message = exc.detail if isinstance(exc.detail, str) else str(exc.detail)
    return _json(exc.status_code, code, message)


async def validation_exception_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    details = [
        {
            "loc": [str(part) for part in err.get("loc", ())],
            "msg": err.get("msg", ""),
            "type": err.get("type", ""),
        }
        for err in exc.errors()
    ]
    return _json(422, "validation_error", "Request payload failed validation.", details)


async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.exception("unhandled exception while serving %s %s", request.method, request.url.path)
    # Full traceback goes to the logs (with request id); clients get a
    # generic 500 without internal details.
    return _json(500, "internal_error", "Internal server error.")
