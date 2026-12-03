"""Task handlers: what a runner does with each leased task kind.

Handlers return a :class:`TaskExecution` (summary + artifact blobs) or
raise :class:`TaskFailed` for infrastructure errors. Semantics chosen for
the queue protocol:

* A task that *ran* and produced a result - including a failed login or a
  scenario with failing steps - is reported via ``complete`` with
  ``summary["success"]``; the queue must not retry a deterministic result.
* A task that could not run at all (browser crash, unknown task kind,
  missing credentials) is reported via ``fail``; ``retryable`` decides
  whether the backend re-queues it.

Artifacts: tracing is always on and its zip is uploaded for every task;
screenshots are taken on every ``verify_login`` (per docs/API.md) and on
every failed scenario step.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Any

from app.runner.client import LeasedTask, RunnerClient
from app.runner.engine import BrowserEngine
from app.runner.steps import StepError, StepOutcome, execute_step

logger = logging.getLogger(__name__)

DEFAULT_FORM_SELECTORS = {
    "username": (
        'input[type="email"], input[name="username"], input[name="email"], #username'
    ),
    "password": 'input[type="password"], #password',
    "submit": (
        'button[type="submit"], input[type="submit"], #login-submit, '
        'button:has-text("Sign in")'
    ),
}


class TaskFailed(Exception):
    """The task could not be executed (infrastructure error)."""

    def __init__(self, message: str, *, retryable: bool = True) -> None:
        super().__init__(message)
        self.message = message
        self.retryable = retryable


@dataclass
class ArtifactBlob:
    type: str
    filename: str
    content: bytes
    content_type: str


@dataclass
class TaskExecution:
    summary: dict[str, Any] = field(default_factory=dict)
    artifacts: list[ArtifactBlob] = field(default_factory=list)


async def _screenshot(page: Any, name: str) -> ArtifactBlob | None:
    try:
        content = await page.screenshot(full_page=False)
    except Exception:  # noqa: BLE001 - a dead page must not mask the result
        logger.warning("screenshot failed", exc_info=True)
        return None
    return ArtifactBlob(
        type="screenshot", filename=name, content=content, content_type="image/png"
    )


async def _trace_artifact(trace_path: Any, task_id: Any) -> ArtifactBlob | None:
    try:
        content = trace_path.read_bytes()
    except OSError:
        logger.warning("trace file missing for task %s", task_id)
        return None
    finally:
        try:
            trace_path.unlink(missing_ok=True)
        except OSError:
            pass
    if not content:
        return None
    return ArtifactBlob(
        type="trace", filename=f"trace-{task_id}.zip", content=content,
        content_type="application/zip",
    )


# ---------------------------------------------------------------- verify_login


async def run_verify_login(
    task: LeasedTask, engine: BrowserEngine, client: RunnerClient
) -> TaskExecution:
    """Attempt a real login for an auth profile and report success/failure."""
    payload = task.payload
    login_url = payload.get("login_url")
    method = payload.get("method") or "form"
    config = payload.get("config") or {}
    credential = payload.get("credential")
    if not login_url:
        raise TaskFailed("verify_login payload has no login_url", retryable=False)
    if method == "form" and not credential:
        raise TaskFailed(
            "auth profile references no credential (or the credential is missing); "
            "add one before testing this profile",
            retryable=False,
        )

    context_kwargs: dict[str, Any] = {}
    if method == "basic":
        context_kwargs["http_credentials"] = {
            "username": credential["username"],
            "password": credential["secret"],
        }
    elif method == "token":
        header = config.get("header_name") or "Authorization"
        scheme = config.get("header_scheme") or "Bearer"
        value = (
            f"{scheme} {credential['secret']}" if scheme else credential["secret"]
        )
        context_kwargs["extra_http_headers"] = {header: value}
    elif storage_state := config.get("storage_state"):
        context_kwargs["storage_state"] = storage_state

    async with engine.task_context(**context_kwargs) as ctx:
        page = ctx["page"]
        started = time.monotonic()
        error: str | None = None
        success = False
        try:
            response = await page.goto(login_url, wait_until="load", timeout=30_000)
            if method == "form":
                success = await _form_login(
                    page, config, credential, login_url
                )
            else:
                # basic/token: credentials travel with the request itself.
                status = getattr(response, "status", None)
                success = status is not None and status < 400
                if not success:
                    error = f"server responded HTTP {status}"
        except Exception as exc:  # noqa: BLE001 - report, don't crash the runner
            error = f"{type(exc).__name__}: {exc}"
            success = False
        shot = await _screenshot(page, f"verify-login-{task.id}.png")
    # The trace zip is written when the context closes (tracing.stop), so
    # read it only after the ``async with`` block has exited.
    trace = await _trace_artifact(ctx["trace_path"], task.id)
    artifacts = [blob for blob in (shot, trace) if blob]
    summary: dict[str, Any] = {
        "success": success,
        "method": method,
        "final_url": page.url,
        "duration_ms": int((time.monotonic() - started) * 1000),
    }
    if error:
        summary["error"] = error
    logger.info(
        "verify_login task %s finished (success=%s, method=%s)",
        task.id,
        success,
        method,
    )
    return TaskExecution(summary=summary, artifacts=artifacts)


async def _form_login(
    page: Any, config: dict[str, Any], credential: dict[str, str], login_url: str
) -> bool:
    """Fill + submit a form login; returns whether it succeeded."""
    username_sel = config.get("username_selector") or DEFAULT_FORM_SELECTORS["username"]
    password_sel = config.get("password_selector") or DEFAULT_FORM_SELECTORS["password"]
    submit_sel = config.get("submit_selector") or DEFAULT_FORM_SELECTORS["submit"]
    error_sel = config.get("error_selector")
    success_url = config.get("success_url_pattern")
    success_sel = config.get("success_selector")

    await page.fill(username_sel, credential["username"], timeout=15_000)
    await page.fill(password_sel, credential["secret"], timeout=15_000)
    await page.click(submit_sel, timeout=15_000)
    try:
        await page.wait_for_load_state("load", timeout=15_000)
    except Exception:  # noqa: BLE001 - some SPAs never fire load again
        pass
    wait_ms = int(config.get("post_login_wait_ms") or 0)
    if wait_ms > 0:
        import asyncio

        await asyncio.sleep(wait_ms / 1000)

    if success_url:
        try:
            await page.wait_for_url(success_url, timeout=10_000)
            return True
        except Exception:  # noqa: BLE001 - timeout means "not there yet"
            return False
    if success_sel:
        try:
            await page.wait_for_selector(success_sel, state="visible", timeout=10_000)
            return True
        except Exception:  # noqa: BLE001
            return False
    if error_sel:
        try:
            await page.wait_for_selector(error_sel, state="visible", timeout=5_000)
            return False  # an error message appeared
        except Exception:  # noqa: BLE001 - no error element: treat as success
            return True
    # Default heuristic: a successful login navigates away from the login URL.
    return page.url.rstrip("/") != login_url.rstrip("/")


# -------------------------------------------------------------------- scenario


async def run_scenario(
    task: LeasedTask, engine: BrowserEngine, client: RunnerClient
) -> TaskExecution:
    """Execute declarative scenario steps, streaming progress per step."""
    steps = task.payload.get("steps")
    if not isinstance(steps, list) or not steps:
        raise TaskFailed("scenario payload has no steps", retryable=False)
    storage_state = task.payload.get("storage_state") or (
        task.payload.get("config") or {}
    ).get("storage_state")

    artifacts: list[ArtifactBlob] = []
    outcomes: list[StepOutcome] = []
    success = True
    failed_step: int | None = None
    failure_log: str | None = None

    async with engine.task_context(storage_state=storage_state) as ctx:
        page = ctx["page"]
        started = time.monotonic()
        for index, step in enumerate(steps):
            action = step.get("action") if isinstance(step, dict) else None
            step_started = time.monotonic()
            try:
                outcome = await execute_step(page, step, index=index)
            except StepError as exc:
                outcome = StepOutcome(
                    step_index=index,
                    action=str(action or "unknown"),
                    status="failed",
                    duration_ms=int((time.monotonic() - step_started) * 1000),
                    log=str(exc.message),
                )
                success = False
                failed_step = index
                failure_log = exc.message
            outcomes.append(outcome)
            await client.progress(
                task.id,
                [outcome.as_progress()],
                message=f"step {index + 1}/{len(steps)}",
            )
            if not success:
                for skip_index in range(index + 1, len(steps)):
                    skipped = StepOutcome(
                        step_index=skip_index,
                        action=str(
                            (steps[skip_index] or {}).get("action", "unknown")
                            if isinstance(steps[skip_index], dict)
                            else "unknown"
                        ),
                        status="skipped",
                        log="not executed: a previous step failed",
                    )
                    outcomes.append(skipped)
                    await client.progress(task.id, [skipped.as_progress()])
                break

        if not success:
            shot = await _screenshot(page, f"scenario-failure-{task.id}.png")
            if shot:
                artifacts.append(shot)
    # Trace zip materialises on context close - collect it afterwards.
    trace = await _trace_artifact(ctx["trace_path"], task.id)
    if trace:
        artifacts.append(trace)

    passed = sum(1 for o in outcomes if o.status == "passed")
    summary: dict[str, Any] = {
        "success": success,
        "steps_total": len(steps),
        "steps_passed": passed,
        "steps_failed": sum(1 for o in outcomes if o.status == "failed"),
        "steps_skipped": sum(1 for o in outcomes if o.status == "skipped"),
        "duration_ms": int((time.monotonic() - started) * 1000),
    }
    if failed_step is not None:
        summary["failed_step"] = failed_step
        summary["error"] = failure_log
    logger.info(
        "scenario task %s finished (success=%s, %d/%d steps passed)",
        task.id,
        success,
        passed,
        len(steps),
    )
    return TaskExecution(summary=summary, artifacts=artifacts)


# ----------------------------------------------------------- verify_connectivity


async def run_verify_connectivity(
    task: LeasedTask, engine: BrowserEngine, client: RunnerClient
) -> TaskExecution:
    """Runner-side connectivity probe (useful for targets the backend cannot
    reach, e.g. when the API runs in a container and the target is on the
    user's LAN)."""
    import httpx

    url = task.payload.get("url")
    if not url:
        raise TaskFailed("verify_connectivity payload has no url", retryable=False)
    timeout_seconds = float(task.payload.get("timeout_seconds") or 10.0)
    started = time.monotonic()
    error: str | None = None
    status_code: int | None = None
    reachable = False
    try:
        async with httpx.AsyncClient(
            timeout=timeout_seconds, follow_redirects=True
        ) as http:
            response = await http.get(url)
            status_code = response.status_code
            reachable = True
    except Exception as exc:  # noqa: BLE001 - the error *is* the result
        error = f"{type(exc).__name__}: {exc}"
    summary = {
        "success": reachable,
        "url": url,
        "reachable": reachable,
        "status_code": status_code,
        "latency_ms": int((time.monotonic() - started) * 1000),
    }
    if error:
        summary["error"] = error
    return TaskExecution(summary=summary, artifacts=[])


# ------------------------------------------------------------------- dispatch


HANDLERS = {
    "verify_login": run_verify_login,
    "scenario": run_scenario,
    "verify_connectivity": run_verify_connectivity,
}

#: Kinds the M4 runner deliberately does not execute yet (M5/M6 producers).
NOT_IMPLEMENTED = {"explore", "execute_run"}


async def execute_task(
    task: LeasedTask, engine: BrowserEngine, client: RunnerClient
) -> TaskExecution:
    """Dispatch a leased task to its handler.

    Raises:
        TaskFailed: infrastructure-level failure (retryable or not).
        EngineError: the browser could not be started.
    """
    if task.kind in NOT_IMPLEMENTED:
        raise TaskFailed(
            f"task kind {task.kind!r} is not executed by this runner version "
            "(scheduled for a later milestone)",
            retryable=False,
        )
    handler = HANDLERS.get(task.kind)
    if handler is None:
        raise TaskFailed(f"unknown task kind {task.kind!r}", retryable=False)
    if not engine.started:
        await engine.start()
    return await handler(task, engine, client)