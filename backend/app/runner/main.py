"""Runner main loop: heartbeat + lease + execute (docs/ARCHITECTURE.md §8).

One Chromium per runner process (started lazily on the first task), one
browser context per task. Heartbeats extend leases every
``ATP_RUNNER_HEARTBEAT_INTERVAL`` seconds; the lease loop polls
``ATP_RUNNER_POLL_INTERVAL`` seconds and respects
``ATP_RUNNER_CONCURRENCY``. Shutdown is graceful: stop leasing, let
running tasks finish, close the browser.

Signal handling note for Windows: ``loop.add_signal_handler`` is not
supported there, so the loop falls back to ``signal.signal`` (which covers
Ctrl+C / ``SIGTERM``-style delivery on the default Windows console).
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import signal
import sys
from typing import Any

from app.runner.client import LeasedTask, RunnerAPIError, RunnerClient
from app.runner.config import RunnerConfig
from app.runner.engine import BrowserEngine, EngineError
from app.runner.tasks import TaskFailed, execute_task

logger = logging.getLogger("app.runner")

CAPABILITIES = ["verify_login", "scenario", "verify_connectivity", "chromium"]


async def _sleep_or_stop(stop: asyncio.Event, seconds: float) -> bool:
    """Sleep up to ``seconds``; returns True if the stop event fired first."""
    try:
        await asyncio.wait_for(stop.wait(), timeout=seconds)
        return True
    except TimeoutError:
        return False


async def _execute_with_reporting(
    lease: LeasedTask,
    engine: BrowserEngine,
    client: RunnerClient,
) -> None:
    """Run one task and report the outcome (complete / fail / artifacts)."""
    with contextlib.suppress(RunnerAPIError):
        # Transitions the task leased -> running (see record_progress).
        await client.progress(lease.id, [], message="task started")
    try:
        execution = await execute_task(lease, engine, client)
    except TaskFailed as exc:
        logger.warning("task %s failed: %s", lease.id, exc.message)
        with contextlib.suppress(RunnerAPIError):
            await client.fail(lease.id, exc.message, retryable=exc.retryable)
        return
    except EngineError as exc:
        logger.error("task %s could not run: %s", lease.id, exc)
        with contextlib.suppress(RunnerAPIError):
            await client.fail(lease.id, str(exc), retryable=True)
        return
    except Exception as exc:  # noqa: BLE001 - never kill the runner loop
        logger.exception("task %s crashed", lease.id)
        with contextlib.suppress(RunnerAPIError):
            await client.fail(
                lease.id, f"runner error: {type(exc).__name__}: {exc}", retryable=True
            )
        return

    for blob in execution.artifacts:
        try:
            await client.upload_artifact(
                lease.id,
                type_=blob.type,
                filename=blob.filename,
                content=blob.content,
                content_type=blob.content_type,
            )
        except RunnerAPIError as exc:
            logger.warning("artifact upload failed for task %s: %s", lease.id, exc)
    try:
        await client.complete(lease.id, execution.summary)
        logger.info("task %s completed", lease.id)
    except RunnerAPIError as exc:
        logger.error("could not report completion for task %s: %s", lease.id, exc)


async def _heartbeat_loop(
    stop: asyncio.Event, client: RunnerClient, interval: float
) -> None:
    while not stop.is_set():
        if await _sleep_or_stop(stop, interval):
            return
        try:
            await client.heartbeat(CAPABILITIES)
        except RunnerAPIError as exc:
            if exc.status_code == 401:
                logger.error(
                    "backend rejected the runner token (401). Check that "
                    "ATP_RUNNER_TOKEN matches on the backend and the runner."
                )
                stop.set()
                return
            logger.warning("heartbeat failed: %s", exc)


async def _lease_loop(
    stop: asyncio.Event,
    client: RunnerClient,
    engine: BrowserEngine,
    config: RunnerConfig,
) -> None:
    running: set[asyncio.Task[None]] = set()
    while not stop.is_set():
        if len(running) >= config.concurrency:
            if await _sleep_or_stop(stop, config.poll_interval_seconds):
                break
            continue
        try:
            lease = await client.lease()
        except RunnerAPIError as exc:
            if exc.status_code == 401:
                logger.error("backend rejected the runner token (401); stopping.")
                stop.set()
                break
            logger.warning("lease request failed: %s", exc)
            if await _sleep_or_stop(stop, config.poll_interval_seconds):
                break
            continue
        if lease is None:
            if await _sleep_or_stop(stop, config.poll_interval_seconds):
                break
            continue
        logger.info("leased task %s (kind=%s)", lease.id, lease.kind)
        task = asyncio.create_task(_execute_with_reporting(lease, engine, client))
        running.add(task)
        task.add_done_callback(running.discard)
    # Let in-flight tasks finish (graceful shutdown).
    if running:
        logger.info("waiting for %d running task(s) to finish", len(running))
        await asyncio.gather(*running, return_exceptions=True)


def _install_signal_handlers(stop: asyncio.Event) -> None:
    def _request_stop(*_: Any) -> None:
        if not stop.is_set():
            logger.info("shutdown requested")
            stop.set()

    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, _request_stop)
        except (NotImplementedError, RuntimeError):
            # Windows (Proactor loop) and non-main-thread contexts.
            with contextlib.suppress(Exception):
                signal.signal(sig, _request_stop)


async def run(config: RunnerConfig) -> None:
    logger.info(
        "runner %s starting (backend=%s, concurrency=%d, headless=%s)",
        config.runner_id,
        config.backend_url,
        config.concurrency,
        config.headless,
    )
    client = RunnerClient(config.backend_url, config.runner_token, config.runner_id)
    engine = BrowserEngine(config)
    stop = asyncio.Event()
    _install_signal_handlers(stop)

    heartbeat_task = asyncio.create_task(
        _heartbeat_loop(stop, client, config.heartbeat_interval_seconds)
    )
    lease_task = asyncio.create_task(_lease_loop(stop, client, engine, config))
    try:
        # The lease loop returns after ``stop`` is set *and* in-flight tasks
        # have drained, so awaiting it here is the graceful shutdown path.
        await lease_task
    finally:
        stop.set()
        heartbeat_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await heartbeat_task
        await engine.stop()
        await client.aclose()
        logger.info("runner %s stopped", config.runner_id)


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)-7s runner: %(message)s",
        stream=sys.stderr,
    )
    # The lease poll runs every second; httpx's per-request INFO line would
    # drown the runner's own log. Errors still surface via RunnerAPIError.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    try:
        config = RunnerConfig.from_env()
    except Exception as exc:  # noqa: BLE001 - ConfigError and friends
        print(f"runner: configuration error: {exc}", file=sys.stderr)
        raise SystemExit(2) from exc
    try:
        asyncio.run(run(config))
    except KeyboardInterrupt:
        pass