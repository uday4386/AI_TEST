"""Runner protocol API tests (module 3/7, milestone 4).

Exercises the full lease/heartbeat/progress/complete/fail/artifacts cycle
over HTTP (httpx ASGITransport) against the real app + database, plus the
auth-profile ``/test`` queueing endpoint. Runs on SQLite by default and on
PostgreSQL when ``ATP_TEST_DATABASE_URL`` is set (where ``FOR UPDATE SKIP
LOCKED`` is genuinely rendered).
"""

from __future__ import annotations

import asyncio
import uuid
from typing import Any

import pytest
from pydantic import SecretStr
from sqlalchemy import select

from app.models import Application, Artifact, RunnerTask, StepResult
from app.services import runner_queue

RUNNER_TOKEN = "test-runner-token"
RUNNER_A = "runner-a"
RUNNER_B = "runner-b"


def _headers(runner_id: str = RUNNER_A, *, token: str | None = RUNNER_TOKEN) -> dict:
    headers = {"X-Runner-Token": token} if token is not None else {}
    return {**headers, "content-type": "application/json"}


def _lease_body(runner_id: str = RUNNER_A) -> dict:
    return {"runner_id": runner_id, "capabilities": ["verify_login"]}


@pytest.fixture()
async def harness(api_factory, tmp_path):
    """App with a runner token configured and an isolated artifact dir."""
    return await api_factory(
        runner_token=SecretStr(RUNNER_TOKEN),
        artifact_dir=tmp_path / "artifacts",
        task_lease_seconds=30.0,
        task_max_attempts=3,
    )


async def _enqueue(harness, kind: str = "verify_login", payload: dict | None = None):
    async with harness.session() as session:
        # Need an application row (FK); create a minimal one.
        app_row = Application(
            name=f"app-{uuid.uuid4().hex[:8]}", base_url="http://localhost:9"
        )
        session.add(app_row)
        await session.flush()
        task = await runner_queue.enqueue_task(
            session,
            kind=kind,
            application_id=app_row.id,
            payload=payload if payload is not None else {"login_url": "http://localhost:9/login"},
        )
        return str(task.id), app_row.id


# ------------------------------------------------------------------- guarding


async def test_runner_endpoints_without_token_config_return_503(api_factory) -> None:
    bare = await api_factory(runner_token=None)
    response = await bare.client.post("/api/v1/runner/heartbeat", json=_lease_body())
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "runner_not_configured"


async def test_runner_endpoints_reject_missing_and_wrong_token(harness) -> None:
    for headers in (_headers(token=None), _headers(token="wrong")):
        response = await harness.client.post(
            "/api/v1/runner/heartbeat", json=_lease_body(), headers=headers
        )
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "unauthorized"


async def test_runner_and_platform_guards_are_independent(api_factory, tmp_path) -> None:
    both = await api_factory(
        runner_token=SecretStr(RUNNER_TOKEN),
        platform_token=SecretStr("platform-token"),
        artifact_dir=tmp_path / "artifacts",
    )
    # Runner endpoints: X-Runner-Token alone is enough (no Bearer needed).
    response = await both.client.post(
        "/api/v1/runner/heartbeat", json=_lease_body(), headers=_headers()
    )
    assert response.status_code == 200
    # Platform endpoints still demand the platform token.
    response = await both.client.get("/api/v1/applications")
    assert response.status_code == 401
    response = await both.client.get(
        "/api/v1/applications", headers={"Authorization": "Bearer platform-token"}
    )
    assert response.status_code == 200


# --------------------------------------------------------------------- lease


async def test_lease_empty_queue_returns_204(harness) -> None:
    response = await harness.client.post(
        "/api/v1/runner/tasks/lease", json=_lease_body(), headers=_headers()
    )
    assert response.status_code == 204


async def test_lease_claims_oldest_task_and_marks_it_leased(harness) -> None:
    first_id, _ = await _enqueue(harness)
    await asyncio.sleep(0.01)
    second_id, _ = await _enqueue(harness)

    response = await harness.client.post(
        "/api/v1/runner/tasks/lease", json=_lease_body(), headers=_headers()
    )
    assert response.status_code == 200
    body = response.json()
    assert body["id"] == str(first_id)  # oldest first
    assert body["kind"] == "verify_login"
    assert body["attempts"] == 1
    assert body["lease_expires_at"] is not None

    async with harness.session() as session:
        task = await session.get(RunnerTask, uuid.UUID(first_id))
        assert task.status == "leased"
        assert task.runner_id == RUNNER_A
        assert task.attempts == 1
        assert task.started_at is not None

    # The second task is still pending; the third lease (by runner B) gets it.
    response = await harness.client.post(
        "/api/v1/runner/tasks/lease", json=_lease_body(RUNNER_B), headers=_headers(RUNNER_B)
    )
    assert response.json()["id"] == str(second_id)


async def test_lease_injects_vault_credential_without_persisting_it(harness) -> None:
    # Create an application + credential through the real API.
    created = await harness.client.post(
        "/api/v1/applications",
        json={"name": "cred-app", "base_url": "http://localhost:9"},
    )
    assert created.status_code == 201
    app_id = created.json()["id"]
    credential = await harness.client.post(
        f"/api/v1/applications/{app_id}/credentials",
        json={"label": "login", "username": "demo@acme.local", "password": "s3cret"},
    )
    assert credential.status_code == 201
    credential_id = credential.json()["id"]

    task_id, _ = await _enqueue(
        harness,
        payload={
            "login_url": "http://localhost:9/login",
            "credential_id": credential_id,
        },
    )
    response = await harness.client.post(
        "/api/v1/runner/tasks/lease", json=_lease_body(), headers=_headers()
    )
    body = response.json()
    # Plaintext is present in the lease response ...
    assert body["payload"]["credential"] == {
        "username": "demo@acme.local",
        "secret": "s3cret",
        "auth_type": "password",
    }
    # ... but never persisted into runner_tasks.payload.
    async with harness.session() as session:
        task = await session.get(RunnerTask, uuid.UUID(task_id))
        assert "credential" not in task.payload
        assert task.payload["credential_id"] == credential_id


async def test_lease_fails_task_when_credential_is_revoked(harness) -> None:
    created = await harness.client.post(
        "/api/v1/applications",
        json={"name": "revoked-app", "base_url": "http://localhost:9"},
    )
    app_id = created.json()["id"]
    credential = await harness.client.post(
        f"/api/v1/applications/{app_id}/credentials",
        json={"label": "login", "username": "u", "password": "p"},
    )
    credential_id = credential.json()["id"]
    # DELETE revokes (soft delete) via the application-scoped route.
    revoked = await harness.client.delete(
        f"/api/v1/applications/{app_id}/credentials/{credential_id}"
    )
    assert revoked.status_code == 204

    task_id, _ = await _enqueue(
        harness, payload={"login_url": "http://x/", "credential_id": credential_id}
    )
    response = await harness.client.post(
        "/api/v1/runner/tasks/lease", json=_lease_body(), headers=_headers()
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "credential_revoked"
    async with harness.session() as session:
        task = await session.get(RunnerTask, uuid.UUID(task_id))
        assert task.status == "failed"
        assert "revoked" in (task.error or "")


# ------------------------------------------------------- heartbeat/expiry


async def test_heartbeat_extends_lease(harness) -> None:
    task_id, _ = await _enqueue(harness)
    await harness.client.post(
        "/api/v1/runner/tasks/lease", json=_lease_body(), headers=_headers()
    )
    async with harness.session() as session:
        before = (await session.get(RunnerTask, uuid.UUID(task_id))).lease_expires_at

    response = await harness.client.post(
        "/api/v1/runner/heartbeat", json=_lease_body(), headers=_headers()
    )
    assert response.status_code == 200
    assert response.json()["refreshed"] == 1
    async with harness.session() as session:
        after = (await session.get(RunnerTask, uuid.UUID(task_id))).lease_expires_at
    assert after > before


async def test_expired_lease_returns_to_pending_then_fails_at_max_attempts(
    api_factory, tmp_path
) -> None:
    fast = await api_factory(
        runner_token=SecretStr(RUNNER_TOKEN),
        artifact_dir=tmp_path / "artifacts",
        task_lease_seconds=0.05,  # lease expires almost immediately
        task_max_attempts=2,
    )
    task_id, _ = await _enqueue(fast)
    # Lease #1 (attempt 1), then let the lease lapse.
    response = await fast.client.post(
        "/api/v1/runner/tasks/lease", json=_lease_body(), headers=_headers()
    )
    assert response.json()["attempts"] == 1
    await asyncio.sleep(0.15)
    # Lease #2 re-claims the expired task (attempt 2).
    response = await fast.client.post(
        "/api/v1/runner/tasks/lease", json=_lease_body(RUNNER_B), headers=_headers(RUNNER_B)
    )
    assert response.json()["attempts"] == 2
    await asyncio.sleep(0.15)
    # Attempts exhausted: the sweep marks it failed; nobody can lease it.
    response = await fast.client.post(
        "/api/v1/runner/tasks/lease", json=_lease_body(RUNNER_B), headers=_headers(RUNNER_B)
    )
    assert response.status_code == 204
    async with fast.session() as session:
        task = await session.get(RunnerTask, uuid.UUID(task_id))
        assert task.status == "failed"
        assert "max attempts" in (task.error or "")


# ------------------------------------------------- progress/complete/fail


async def _lease_one(harness, runner: str = RUNNER_A) -> str:
    task_id, _ = await _enqueue(harness)
    response = await harness.client.post(
        "/api/v1/runner/tasks/lease", json=_lease_body(runner), headers=_headers(runner)
    )
    assert response.status_code == 200
    return task_id


async def test_progress_records_steps_and_transitions_to_running(harness) -> None:
    task_id = await _lease_one(harness)
    response = await harness.client.post(
        f"/api/v1/runner/tasks/{task_id}/progress",
        json={
            "runner_id": RUNNER_A,
            "message": "step 1/2",
            "steps": [
                {
                    "step_index": 0,
                    "action": "goto",
                    "status": "passed",
                    "duration_ms": 120,
                    "actual": {"url": "http://x/"},
                },
                {
                    "step_index": 1,
                    "action": "expect_url",
                    "status": "failed",
                    "log": "URL mismatch",
                },
            ],
        },
        headers=_headers(),
    )
    assert response.status_code == 200
    assert response.json() == {"task_id": str(task_id), "accepted": 2}

    async with harness.session() as session:
        task = await session.get(RunnerTask, uuid.UUID(task_id))
        assert task.status == "running"
        assert task.payload["last_message"] == "step 1/2"
        steps = (
            await session.scalars(
                select(StepResult).where(StepResult.task_id == uuid.UUID(task_id))
            )
        ).all()
        observed = {s.step_index: (s.status, s.duration_ms) for s in steps}
    assert len(observed) == 2
    assert observed == {0: ("passed", 120), 1: ("failed", None)}


async def test_progress_upserts_same_step_index(harness) -> None:
    task_id = await _lease_one(harness)
    for status in ("passed", "failed"):  # a retry of the same step replaces it
        await harness.client.post(
            f"/api/v1/runner/tasks/{task_id}/progress",
            json={
                "runner_id": RUNNER_A,
                "steps": [{"step_index": 0, "action": "click", "status": status}],
            },
            headers=_headers(),
        )
    async with harness.session() as session:
        steps = (
            await session.scalars(
                select(StepResult).where(StepResult.task_id == uuid.UUID(task_id))
            )
        ).all()
    assert len(steps) == 1
    assert steps[0].status == "failed"


@pytest.mark.parametrize("endpoint", ["progress", "complete", "fail"])
async def test_reporting_from_wrong_runner_is_409(harness, endpoint: str) -> None:
    task_id = await _lease_one(harness, runner=RUNNER_A)
    body: dict[str, Any] = {"runner_id": RUNNER_B}
    if endpoint == "progress":
        body["steps"] = []
    elif endpoint == "fail":
        body["error"] = "nope"
    else:
        body["summary"] = {}
    response = await harness.client.post(
        f"/api/v1/runner/tasks/{task_id}/{endpoint}", json=body, headers=_headers(RUNNER_B)
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "task_not_owned"


async def test_complete_stores_summary(harness) -> None:
    task_id = await _lease_one(harness)
    response = await harness.client.post(
        f"/api/v1/runner/tasks/{task_id}/complete",
        json={"runner_id": RUNNER_A, "summary": {"success": True, "steps_passed": 3}},
        headers=_headers(),
    )
    assert response.status_code == 200
    assert response.json() == {"task_id": str(task_id), "status": "completed"}
    async with harness.session() as session:
        task = await session.get(RunnerTask, uuid.UUID(task_id))
        assert task.status == "completed"
        assert task.summary == {"success": True, "steps_passed": 3}
        assert task.finished_at is not None
        assert task.lease_expires_at is None


async def test_fail_retryable_requeues_and_non_retryable_fails(harness) -> None:
    task_id = await _lease_one(harness)
    response = await harness.client.post(
        f"/api/v1/runner/tasks/{task_id}/fail",
        json={"runner_id": RUNNER_A, "error": "browser crashed", "retryable": True},
        headers=_headers(),
    )
    assert response.json() == {
        "task_id": str(task_id),
        "status": "pending",
        "attempts": 1,
    }
    # It can be leased again (by anyone).
    response = await harness.client.post(
        "/api/v1/runner/tasks/lease", json=_lease_body(RUNNER_B), headers=_headers(RUNNER_B)
    )
    assert response.json()["id"] == str(task_id)
    assert response.json()["attempts"] == 2

    response = await harness.client.post(
        f"/api/v1/runner/tasks/{task_id}/fail",
        json={"runner_id": RUNNER_B, "error": "permanent", "retryable": False},
        headers=_headers(RUNNER_B),
    )
    assert response.json()["status"] == "failed"
    async with harness.session() as session:
        task = await session.get(RunnerTask, uuid.UUID(task_id))
        assert task.status == "failed"
        assert task.error == "permanent"
        assert task.finished_at is not None


async def test_cancel_task_is_idempotent_and_stops_requeue(harness) -> None:
    from app.services import runner_queue as queue

    task_id, _ = await _enqueue(harness)
    async with harness.session() as session:
        cancelled = await queue.cancel_task(session, task_id=uuid.UUID(task_id))
        assert cancelled is not None and cancelled.status == "cancelled"
        # Cancelling twice is a no-op, and a cancelled task is not leased.
        again = await queue.cancel_task(session, task_id=uuid.UUID(task_id))
        assert again is not None and again.status == "cancelled"
    response = await harness.client.post(
        "/api/v1/runner/tasks/lease", json=_lease_body(), headers=_headers()
    )
    assert response.status_code == 204


# ---------------------------------------------------------------- artifacts


async def test_artifact_upload_round_trip(harness, tmp_path) -> None:
    task_id = await _lease_one(harness)
    png = b"\x89PNG\r\n\x1a\n" + b"0" * 64
    response = await harness.client.post(
        "/api/v1/runner/artifacts",
        headers={"X-Runner-Token": RUNNER_TOKEN},  # multipart: no JSON content-type
        data={"task_id": task_id, "type": "screenshot"},
        files={"file": ("login.png", png, "image/png")},
    )
    assert response.status_code == 201
    body = response.json()
    assert body["type"] == "screenshot"
    assert body["size_bytes"] == len(png)

    artifact_id = uuid.UUID(body["id"])
    async with harness.session() as session:
        artifact = await session.get(Artifact, artifact_id)
        assert artifact is not None
        assert artifact.task_id == uuid.UUID(task_id)
        assert artifact.name == "login.png"
        stored = tmp_path / "artifacts" / artifact.path
        assert stored.exists()
        assert stored.read_bytes() == png


async def test_artifact_upload_rejects_bad_type_and_unknown_task(harness) -> None:
    task_id, _ = await _enqueue(harness)
    response = await harness.client.post(
        "/api/v1/runner/artifacts",
        headers={"X-Runner-Token": RUNNER_TOKEN},
        data={"task_id": task_id, "type": "exe"},
        files={"file": ("x.exe", b"MZ", "application/octet-stream")},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_artifact_type"

    response = await harness.client.post(
        "/api/v1/runner/artifacts",
        headers={"X-Runner-Token": RUNNER_TOKEN},
        data={"task_id": str(uuid.uuid4()), "type": "log"},
        files={"file": ("x.log", b"hi", "text/plain")},
    )
    assert response.status_code == 404


async def test_artifact_upload_requires_runner_token(harness) -> None:
    response = await harness.client.post(
        "/api/v1/runner/artifacts",
        data={"task_id": str(uuid.uuid4()), "type": "log"},
        files={"file": ("x.log", b"hi", "text/plain")},
    )
    assert response.status_code == 401


# ------------------------------------------------- auth profile /test (M2+M4)


async def test_auth_profile_test_queues_verify_login(harness) -> None:
    created = await harness.client.post(
        "/api/v1/applications",
        json={"name": "profile-app", "base_url": "http://localhost:9"},
    )
    app_id = created.json()["id"]
    profile = await harness.client.post(
        f"/api/v1/applications/{app_id}/auth-profiles",
        json={
            "name": "acme login",
            "login_url": "http://localhost:9/login",
            "method": "form",
            "config": {"username_selector": "#username"},
        },
    )
    assert profile.status_code == 201
    profile_id = profile.json()["id"]

    response = await harness.client.post(
        f"/api/v1/applications/{app_id}/auth-profiles/{profile_id}/test"
    )
    assert response.status_code == 202
    body = response.json()
    assert body["kind"] == "verify_login"
    assert body["status"] == "pending"

    async with harness.session() as session:
        task = (
            await session.scalars(
                select(RunnerTask).where(RunnerTask.id == uuid.UUID(body["task_id"]))
            )
        ).one()
        assert task.kind == "verify_login"
        assert task.payload["login_url"] == "http://localhost:9/login"
        assert task.payload["method"] == "form"
        assert task.payload["config"] == {"username_selector": "#username"}
        assert "credential_id" not in task.payload


async def test_auth_profile_test_includes_credential_id(harness) -> None:
    created = await harness.client.post(
        "/api/v1/applications",
        json={"name": "profile-app-2", "base_url": "http://localhost:9"},
    )
    app_id = created.json()["id"]
    credential = await harness.client.post(
        f"/api/v1/applications/{app_id}/credentials",
        json={"label": "login", "username": "u", "password": "p"},
    )
    profile = await harness.client.post(
        f"/api/v1/applications/{app_id}/auth-profiles",
        json={
            "name": "p",
            "login_url": "http://localhost:9/login",
            "method": "form",
            "config": {},
            "credential_id": credential.json()["id"],
        },
    )
    response = await harness.client.post(
        f"/api/v1/applications/{app_id}/auth-profiles/{profile.json()['id']}/test"
    )
    assert response.status_code == 202
    async with harness.session() as session:
        task = (
            await session.scalars(
                select(RunnerTask).where(
                    RunnerTask.id == uuid.UUID(response.json()["task_id"])
                )
            )
        ).one()
        assert task.payload["credential_id"] == credential.json()["id"]


async def test_runner_tasks_list_and_detail(harness) -> None:
    task_id, app_id = await _enqueue(harness)
    response = await harness.client.get(
        "/api/v1/runner-tasks", params={"application_id": app_id}
    )
    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 1
    assert body["items"][0]["id"] == task_id
    assert body["items"][0]["status"] == "pending"

    detail = await harness.client.get(f"/api/v1/runner-tasks/{task_id}")
    assert detail.status_code == 200
    assert detail.json()["kind"] == "verify_login"

    missing = await harness.client.get(f"/api/v1/runner-tasks/{uuid.uuid4()}")
    assert missing.status_code == 404

    bad = await harness.client.get(
        "/api/v1/runner-tasks", params={"status": "nope"}
    )
    assert bad.status_code == 422
    assert bad.json()["error"]["code"] == "invalid_status"


async def test_runner_tasks_read_is_platform_guarded(api_factory, tmp_path) -> None:
    guarded = await api_factory(
        runner_token=SecretStr(RUNNER_TOKEN),
        platform_token=SecretStr("platform-token"),
        artifact_dir=tmp_path / "artifacts",
    )
    response = await guarded.client.get("/api/v1/runner-tasks")
    assert response.status_code == 401
    response = await guarded.client.get(
        "/api/v1/runner-tasks", headers={"Authorization": "Bearer platform-token"}
    )
    assert response.status_code == 200


async def test_auth_profile_test_unknown_profile_404(harness) -> None:
    created = await harness.client.post(
        "/api/v1/applications",
        json={"name": "profile-app-3", "base_url": "http://localhost:9"},
    )
    response = await harness.client.post(
        f"/api/v1/applications/{created.json()['id']}/auth-profiles/{uuid.uuid4()}/test"
    )
    assert response.status_code == 404