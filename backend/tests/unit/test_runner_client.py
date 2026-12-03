"""Runner protocol client tests (app.runner.client) with MockTransport."""

from __future__ import annotations

import json
import uuid

import httpx
import pytest

from app.runner import client as client_module
from app.runner.client import LeasedTask, RunnerAPIError, RunnerClient

TASK_ID = uuid.UUID("11111111-2222-3333-4444-555555555555")
APP_ID = uuid.UUID("aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee")


@pytest.fixture(autouse=True)
def _no_backoff(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(client_module, "BACKOFF_SECONDS", (0.0, 0.0, 0.0))


def _client(handler) -> tuple[RunnerClient, httpx.AsyncClient]:
    transport = httpx.MockTransport(handler)
    http = httpx.AsyncClient(
        transport=transport,
        base_url="http://backend.test/api/v1",
        headers={"X-Runner-Token": "tok"},
    )
    return RunnerClient("http://backend.test", "tok", "runner-1", client=http), http


async def test_heartbeat_sends_token_and_body() -> None:
    seen: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["path"] = request.url.path
        seen["token"] = request.headers.get("x-runner-token")
        seen["body"] = json.loads(request.content)
        return httpx.Response(
            200, json={"runner_id": "runner-1", "refreshed": 2, "server_time": "x"}
        )

    client, http = _client(handler)
    try:
        result = await client.heartbeat(["verify_login"])
    finally:
        await http.aclose()
    assert seen["path"] == "/api/v1/runner/heartbeat"
    assert seen["token"] == "tok"
    assert seen["body"] == {"runner_id": "runner-1", "capabilities": ["verify_login"]}
    assert result["refreshed"] == 2


async def test_lease_none_on_204() -> None:
    client, http = _client(lambda request: httpx.Response(204))
    try:
        assert await client.lease() is None
    finally:
        await http.aclose()


async def test_lease_parses_task() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "id": str(TASK_ID),
                "kind": "verify_login",
                "application_id": str(APP_ID),
                "payload": {"login_url": "http://x/login"},
                "attempts": 2,
                "lease_expires_at": "2026-12-04T00:00:00Z",
            },
        )

    client, http = _client(handler)
    try:
        task = await client.lease()
    finally:
        await http.aclose()
    assert isinstance(task, LeasedTask)
    assert task.id == TASK_ID
    assert task.kind == "verify_login"
    assert task.application_id == APP_ID
    assert task.payload == {"login_url": "http://x/login"}
    assert task.attempts == 2


async def test_progress_complete_fail_bodies() -> None:
    bodies: list[dict] = []
    paths: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        paths.append(request.url.path)
        bodies.append(json.loads(request.content))
        return httpx.Response(200, json={"ok": True})

    client, http = _client(handler)
    try:
        await client.progress(
            TASK_ID,
            [{"step_index": 0, "action": "goto", "status": "passed"}],
            message="step 1/1",
        )
        await client.complete(TASK_ID, {"success": True})
        await client.fail(TASK_ID, "boom", retryable=False)
    finally:
        await http.aclose()
    assert paths == [
        f"/api/v1/runner/tasks/{TASK_ID}/progress",
        f"/api/v1/runner/tasks/{TASK_ID}/complete",
        f"/api/v1/runner/tasks/{TASK_ID}/fail",
    ]
    assert bodies[0]["steps"][0]["action"] == "goto"
    assert bodies[0]["message"] == "step 1/1"
    assert bodies[1] == {"runner_id": "runner-1", "summary": {"success": True}}
    assert bodies[2] == {"runner_id": "runner-1", "error": "boom", "retryable": False}


async def test_artifact_upload_is_multipart() -> None:
    seen: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["content_type"] = request.headers.get("content-type", "")
        seen["body"] = request.content
        return httpx.Response(
            201,
            json={"id": str(uuid.uuid4()), "type": "screenshot", "size_bytes": 3},
        )

    client, http = _client(handler)
    try:
        result = await client.upload_artifact(
            TASK_ID, type_="screenshot", filename="a.png", content=b"abc", content_type="image/png"
        )
    finally:
        await http.aclose()
    assert seen["content_type"].startswith("multipart/form-data")
    assert b"image/png" in seen["body"]
    assert b"screenshot" in seen["body"]
    assert str(TASK_ID).encode() in seen["body"]
    assert result["size_bytes"] == 3


async def test_error_envelope_raises_runner_api_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            409, json={"error": {"code": "task_not_owned", "message": "not yours"}}
        )

    client, http = _client(handler)
    try:
        with pytest.raises(RunnerAPIError) as excinfo:
            await client.complete(TASK_ID, {})
    finally:
        await http.aclose()
    assert excinfo.value.status_code == 409
    assert excinfo.value.code == "task_not_owned"


async def test_retry_on_503_then_success() -> None:
    attempts = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        attempts["count"] += 1
        if attempts["count"] < 3:
            return httpx.Response(
                503, json={"error": {"code": "unavailable", "message": "x"}}
            )
        return httpx.Response(
            200,
            json={"runner_id": "runner-1", "refreshed": 0, "server_time": "t"},
        )

    client, http = _client(handler)
    try:
        result = await client.heartbeat([])
    finally:
        await http.aclose()
    assert attempts["count"] == 3
    assert result["refreshed"] == 0


async def test_exhausted_retries_raise_unreachable() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused")

    client, http = _client(handler)
    try:
        with pytest.raises(RunnerAPIError) as excinfo:
            await client.heartbeat([])
    finally:
        await http.aclose()
    assert excinfo.value.code == "backend_unreachable"