"""HTTP client for the backend runner protocol.

Standalone (no API imports): talks to ``/api/v1/runner/*`` with the
``X-Runner-Token`` header using httpx. Transient network errors are
retried a bounded number of times with backoff; 4xx responses (except 404
on lease idle) are raised as :class:`RunnerAPIError` so the main loop can
log and continue.
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from dataclasses import dataclass
from typing import Any

import httpx

logger = logging.getLogger(__name__)

RETRY_STATUSES = frozenset({502, 503, 504})
MAX_RETRIES = 3
BACKOFF_SECONDS = (1.0, 3.0, 7.0)


class RunnerAPIError(Exception):
    """The backend rejected or failed a protocol call."""

    def __init__(self, status_code: int, code: str, message: str) -> None:
        super().__init__(f"{status_code} {code}: {message}")
        self.status_code = status_code
        self.code = code
        self.message = message


@dataclass(frozen=True)
class LeasedTask:
    id: uuid.UUID
    kind: str
    application_id: uuid.UUID
    payload: dict[str, Any]
    attempts: int
    lease_expires_at: str | None


class RunnerClient:
    def __init__(
        self,
        backend_url: str,
        runner_token: str,
        runner_id: str,
        *,
        client: httpx.AsyncClient | None = None,
        timeout_seconds: float = 30.0,
    ) -> None:
        self._backend_url = backend_url.rstrip("/")
        self._runner_id = runner_id
        self._client = client or httpx.AsyncClient(
            base_url=f"{self._backend_url}/api/v1",
            headers={"X-Runner-Token": runner_token},
            timeout=timeout_seconds,
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    async def _request(
        self, method: str, path: str, *, json_body: Any = None, files: Any = None,
        data: Any = None,
    ) -> httpx.Response:
        last_error: Exception | None = None
        for attempt in range(MAX_RETRIES + 1):
            try:
                response = await self._client.request(
                    method, path, json=json_body, files=files, data=data
                )
            except httpx.TransportError as exc:
                last_error = exc
                if attempt < MAX_RETRIES:
                    delay = BACKOFF_SECONDS[min(attempt, len(BACKOFF_SECONDS) - 1)]
                    logger.warning(
                        "backend unreachable (%s); retrying in %.0fs", exc, delay
                    )
                    await asyncio.sleep(delay)
                    continue
                raise RunnerAPIError(0, "backend_unreachable", str(exc)) from exc
            if response.status_code in RETRY_STATUSES and attempt < MAX_RETRIES:
                delay = BACKOFF_SECONDS[min(attempt, len(BACKOFF_SECONDS) - 1)]
                logger.warning(
                    "backend returned %d; retrying in %.0fs", response.status_code, delay
                )
                await asyncio.sleep(delay)
                continue
            return response
        raise RunnerAPIError(0, "backend_unreachable", str(last_error))  # pragma: no cover

    def _ensure_ok(self, response: httpx.Response) -> httpx.Response:
        if response.status_code >= 400:
            try:
                error = response.json().get("error", {})
            except Exception:  # noqa: BLE001 - non-JSON error body
                error = {}
            raise RunnerAPIError(
                response.status_code,
                error.get("code", "http_error"),
                error.get("message", response.text[:500]),
            )
        return response

    # ------------------------------------------------------------- protocol

    async def heartbeat(self, capabilities: list[str]) -> dict[str, Any]:
        response = await self._request(
            "POST",
            "/runner/heartbeat",
            json_body={"runner_id": self._runner_id, "capabilities": capabilities},
        )
        return self._ensure_ok(response).json()

    async def lease(self) -> LeasedTask | None:
        """Claim the next task; ``None`` when the queue is empty (204)."""
        response = await self._request(
            "POST",
            "/runner/tasks/lease",
            json_body={"runner_id": self._runner_id, "capabilities": []},
        )
        if response.status_code == 204:
            return None
        body = self._ensure_ok(response).json()
        return LeasedTask(
            id=uuid.UUID(body["id"]),
            kind=body["kind"],
            application_id=uuid.UUID(body["application_id"]),
            payload=body.get("payload") or {},
            attempts=int(body.get("attempts", 0)),
            lease_expires_at=body.get("lease_expires_at"),
        )

    async def progress(
        self,
        task_id: uuid.UUID,
        steps: list[dict[str, Any]],
        *,
        message: str | None = None,
    ) -> None:
        body: dict[str, Any] = {"runner_id": self._runner_id, "steps": steps}
        if message:
            body["message"] = message
        response = await self._request(
            "POST", f"/runner/tasks/{task_id}/progress", json_body=body
        )
        self._ensure_ok(response)

    async def complete(self, task_id: uuid.UUID, summary: dict[str, Any]) -> None:
        response = await self._request(
            "POST",
            f"/runner/tasks/{task_id}/complete",
            json_body={"runner_id": self._runner_id, "summary": summary},
        )
        self._ensure_ok(response)

    async def fail(
        self, task_id: uuid.UUID, error: str, *, retryable: bool = True
    ) -> None:
        response = await self._request(
            "POST",
            f"/runner/tasks/{task_id}/fail",
            json_body={
                "runner_id": self._runner_id,
                "error": error,
                "retryable": retryable,
            },
        )
        self._ensure_ok(response)

    async def upload_artifact(
        self,
        task_id: uuid.UUID,
        *,
        type_: str,
        filename: str,
        content: bytes,
        content_type: str = "application/octet-stream",
    ) -> dict[str, Any]:
        response = await self._request(
            "POST",
            "/runner/artifacts",
            data={"task_id": str(task_id), "type": type_},
            files={"file": (filename, content, content_type)},
        )
        return self._ensure_ok(response).json()