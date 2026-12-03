"""Runner main-loop orchestration tests (app.runner.main).

The lease/heartbeat loops talk to a stub client; task execution is
monkeypatched so no browser is needed. These cover the reporting
semantics: complete+artifacts on success, fail(retryable) on
infrastructure errors, and graceful-stop helpers.
"""

from __future__ import annotations

import asyncio
import uuid

from app.runner import main as runner_main
from app.runner.client import LeasedTask, RunnerAPIError
from app.runner.tasks import ArtifactBlob, TaskExecution, TaskFailed


class StubClient:
    def __init__(self, *, fail_with: Exception | None = None, one_shot: bool = False) -> None:
        self.heartbeats: list[list[str]] = []
        self.leases = 0
        self.lease_result: LeasedTask | None = None
        self.one_shot = one_shot  # serve the lease once, then idle
        self.progresses: list[tuple] = []
        self.completions: list[tuple[uuid.UUID, dict]] = []
        self.fails: list[tuple[uuid.UUID, str, bool]] = []
        self.uploads: list[tuple] = []
        self.fail_with = fail_with

    async def heartbeat(self, capabilities):
        self.heartbeats.append(capabilities)
        if self.fail_with:
            raise self.fail_with
        return {"runner_id": "r", "refreshed": 0, "server_time": "t"}

    async def lease(self):
        self.leases += 1
        result = self.lease_result
        if self.one_shot:
            self.lease_result = None
        return result

    async def progress(self, task_id, steps, *, message=None):
        self.progresses.append((task_id, steps, message))

    async def complete(self, task_id, summary):
        self.completions.append((task_id, summary))

    async def fail(self, task_id, error, *, retryable=True):
        self.fails.append((task_id, error, retryable))

    async def upload_artifact(self, task_id, *, type_, filename, content, content_type):
        self.uploads.append((task_id, type_, filename, len(content)))
        return {"id": str(uuid.uuid4()), "type": type_, "size_bytes": len(content)}


def _lease(kind: str = "scenario") -> LeasedTask:
    return LeasedTask(
        id=uuid.uuid4(),
        kind=kind,
        application_id=uuid.uuid4(),
        payload={},
        attempts=1,
        lease_expires_at=None,
    )


class StubEngine:
    started = True


# ------------------------------------------------- _execute_with_reporting


async def test_success_uploads_artifacts_then_completes(monkeypatch) -> None:
    client = StubClient()
    lease = _lease()

    async def fake_execute(task, engine, client_):
        return TaskExecution(
            summary={"success": True},
            artifacts=[
                ArtifactBlob("screenshot", "a.png", b"png", "image/png"),
                ArtifactBlob("trace", "t.zip", b"zip", "application/zip"),
            ],
        )

    monkeypatch.setattr(runner_main, "execute_task", fake_execute)
    await runner_main._execute_with_reporting(lease, StubEngine(), client)  # noqa: SLF001
    assert [u[1] for u in client.uploads] == ["screenshot", "trace"]
    assert client.completions == [(lease.id, {"success": True})]
    assert client.fails == []
    # The first call marks the task running (empty progress batch).
    assert client.progresses[0] == (lease.id, [], "task started")


async def test_task_failed_reports_fail_with_retryability(monkeypatch) -> None:
    client = StubClient()
    lease = _lease()

    async def fake_execute(task, engine, client_):
        raise TaskFailed("browser died", retryable=True)

    monkeypatch.setattr(runner_main, "execute_task", fake_execute)
    await runner_main._execute_with_reporting(lease, StubEngine(), client)  # noqa: SLF001
    assert client.fails == [(lease.id, "browser died", True)]
    assert client.completions == []


async def test_unexpected_exception_reports_retryable_fail(monkeypatch) -> None:
    client = StubClient()
    lease = _lease()

    async def fake_execute(task, engine, client_):
        raise RuntimeError("boom")

    monkeypatch.setattr(runner_main, "execute_task", fake_execute)
    await runner_main._execute_with_reporting(lease, StubEngine(), client)  # noqa: SLF001
    assert len(client.fails) == 1
    assert "RuntimeError: boom" in client.fails[0][1]
    assert client.fails[0][2] is True


async def test_artifact_upload_failure_does_not_block_completion(monkeypatch) -> None:
    client = StubClient()
    lease = _lease()

    async def fake_execute(task, engine, client_):
        return TaskExecution(
            summary={"success": True},
            artifacts=[ArtifactBlob("screenshot", "a.png", b"png", "image/png")],
        )

    monkeypatch.setattr(runner_main, "execute_task", fake_execute)

    async def broken_upload(*args, **kwargs):
        raise RunnerAPIError(500, "disk_full", "no space")

    client.upload_artifact = broken_upload  # type: ignore[method-assign]
    await runner_main._execute_with_reporting(lease, StubEngine(), client)  # noqa: SLF001
    assert client.completions == [(lease.id, {"success": True})]


# ------------------------------------------------------------- loop helpers


async def test_sleep_or_stop_times_out() -> None:
    stop = asyncio.Event()
    started = asyncio.get_running_loop().time()
    assert await runner_main._sleep_or_stop(stop, 0.05) is False  # noqa: SLF001
    assert asyncio.get_running_loop().time() - started >= 0.04


async def test_sleep_or_stop_returns_early_on_stop() -> None:
    stop = asyncio.Event()

    async def set_it() -> None:
        await asyncio.sleep(0.02)
        stop.set()

    task = asyncio.create_task(set_it())
    assert await runner_main._sleep_or_stop(stop, 5.0) is True  # noqa: SLF001
    await task


async def test_heartbeat_loop_stops_on_rejected_token() -> None:
    client = StubClient(fail_with=RunnerAPIError(401, "unauthorized", "bad token"))
    stop = asyncio.Event()
    await asyncio.wait_for(
        runner_main._heartbeat_loop(stop, client, 0.01),  # noqa: SLF001
        timeout=2.0,
    )
    assert stop.is_set()
    assert len(client.heartbeats) >= 1


async def test_lease_loop_stops_when_queue_empty_and_stop_set() -> None:
    client = StubClient()
    client.lease_result = None
    stop = asyncio.Event()
    loop = asyncio.create_task(
        runner_main._lease_loop(stop, client, StubEngine(), _config())  # noqa: SLF001
    )
    await asyncio.sleep(0.05)
    stop.set()
    await asyncio.wait_for(loop, timeout=2.0)
    assert client.leases >= 1


def _config():
    from app.runner.config import RunnerConfig

    return RunnerConfig(
        backend_url="http://x",
        runner_token="t",
        runner_id="r",
        concurrency=1,
        headless=True,
        poll_interval_seconds=0.01,
        heartbeat_interval_seconds=0.01,
        chromium_executable=None,
        chromium_args=(),
    )


async def test_lease_loop_executes_leased_task(monkeypatch) -> None:
    client = StubClient(one_shot=True)
    lease = _lease()
    client.lease_result = lease
    executed: list[LeasedTask] = []

    async def fake_execute(task, engine, client_):
        executed.append(task)
        await asyncio.sleep(0)
        return TaskExecution(summary={"success": True}, artifacts=[])

    monkeypatch.setattr(runner_main, "execute_task", fake_execute)
    stop = asyncio.Event()

    async def stop_soon() -> None:
        await asyncio.sleep(0.05)
        stop.set()

    feeder = asyncio.create_task(stop_soon())
    loop = asyncio.create_task(
        runner_main._lease_loop(stop, client, StubEngine(), _config())  # noqa: SLF001
    )
    await asyncio.wait_for(feeder, timeout=2.0)
    await asyncio.wait_for(loop, timeout=2.0)
    assert executed == [lease]  # leased exactly once despite the fast poll
    assert client.completions == [(lease.id, {"success": True})]