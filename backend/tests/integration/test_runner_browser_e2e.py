"""Real-browser E2E for the runner task handlers (gated, milestone 4).

These tests drive :func:`app.runner.tasks.execute_task` against a real
Chromium and a real local HTTP target. They are **skipped by default**
because CI/most dev machines should not need browser binaries for the
regular suite. Enable with:

    ATP_E2E_BROWSER=1 pytest tests/integration/test_runner_browser_e2e.py

Optionally point at a specific binary / args (used in restricted sandboxes
where ``playwright install chromium`` cannot download):

    ATP_CHROMIUM_EXECUTABLE=/path/to/chrome
    ATP_CHROMIUM_ARGS=--no-sandbox,--disable-gpu

On a normal machine (Windows/macOS/Linux desktop) plain
``playwright install chromium`` + ``ATP_E2E_BROWSER=1`` is enough.
"""

from __future__ import annotations

import os
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from app.runner.client import LeasedTask
from app.runner.config import RunnerConfig
from app.runner.engine import BrowserEngine
from app.runner.tasks import execute_task

pytestmark = pytest.mark.skipif(
    not os.environ.get("ATP_E2E_BROWSER"),
    reason="set ATP_E2E_BROWSER=1 to run real-browser E2E tests",
)

USERNAME = "demo@acme.local"
PASSWORD = "DemoPass!23"

LOGIN_PAGE = """<!doctype html>
<html><head><title>Acme Demo - Sign in</title></head>
<body>
  <h1>Sign in</h1>
  <a id="home-link" href="/">Home</a>
  <form method="post" action="/login">
    <input id="username" name="username" type="text">
    <input id="password" name="password" type="password">
    <button id="login-submit" type="submit">Sign in</button>
  </form>
  <div id="login-error" style="display:none">Invalid credentials</div>
</body></html>
"""

ERROR_PAGE = """<!doctype html>
<html><head><title>Acme Demo - Sign in</title></head>
<body>
  <h1>Sign in</h1>
  <form method="post" action="/login">
    <input id="username" name="username" type="text">
    <input id="password" name="password" type="password">
    <button id="login-submit" type="submit">Sign in</button>
  </form>
  <div id="login-error">Invalid credentials</div>
</body></html>
"""

WELCOME_PAGE = f"""<!doctype html>
<html><head><title>Acme Demo</title></head>
<body>
  <h1>Welcome</h1>
  <p id="who">{USERNAME}</p>
  <a id="login-link" href="/login">Sign in</a>
</body></html>
"""


class _TargetHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802
        if self.path == "/login":
            self._send(200, LOGIN_PAGE)
        elif self.path == "/":
            self._send(200, WELCOME_PAGE)
        else:
            self._send(404, "<html><body>not found</body></html>")

    def do_POST(self) -> None:  # noqa: N802
        if self.path != "/login":
            self._send(404, "<html><body>not found</body></html>")
            return
        length = int(self.headers.get("Content-Length") or 0)
        form = urllib.parse.parse_qs(self.rfile.read(length).decode())
        if (
            form.get("username", [""])[0] == USERNAME
            and form.get("password", [""])[0] == PASSWORD
        ):
            self.send_response(303)
            self.send_header("Location", "/")
            self.end_headers()
        else:
            self._send(401, ERROR_PAGE)

    def _send(self, code: int, body: str) -> None:
        payload = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *args: object) -> None:
        return  # silence request logging


@pytest.fixture()
def target_url():
    server = HTTPServer(("127.0.0.1", 0), _TargetHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        thread.join(timeout=5)
        server.server_close()


def _engine_config() -> RunnerConfig:
    args_raw = os.environ.get("ATP_CHROMIUM_ARGS") or ""
    return RunnerConfig(
        backend_url="http://127.0.0.1:8000",  # unused by execute_task
        runner_token="unused",
        runner_id="e2e-test-runner",
        concurrency=1,
        headless=True,
        poll_interval_seconds=1.0,
        heartbeat_interval_seconds=15.0,
        chromium_executable=os.environ.get("ATP_CHROMIUM_EXECUTABLE") or None,
        chromium_args=tuple(a.strip() for a in args_raw.split(",") if a.strip()),
    )


@pytest.fixture()
async def engine():
    instance = BrowserEngine(_engine_config())
    await instance.start()
    try:
        yield instance
    finally:
        await instance.stop()


class StubClient:
    """Records progress reports + snapshot uploads; never calls complete/fail."""

    def __init__(self) -> None:
        self.progress_batches: list[list[dict]] = []
        self.uploads: list[dict] = []
        self._next_id = 0

    async def progress(self, task_id, steps, *, message=None) -> None:
        self.progress_batches.append(steps)

    async def upload_artifact(
        self, task_id, *, type_, filename, content, content_type="application/octet-stream"
    ) -> dict:
        self._next_id += 1
        record = {
            "id": f"stub-artifact-{self._next_id}",
            "type": type_,
            "filename": filename,
            "content": content,
            "content_type": content_type,
        }
        self.uploads.append(record)
        return {"id": record["id"], "type": type_, "size_bytes": len(content)}


def _task(kind: str, payload: dict) -> LeasedTask:
    import uuid

    return LeasedTask(
        id=uuid.uuid4(),
        kind=kind,
        application_id=uuid.uuid4(),
        payload=payload,
        attempts=1,
        lease_expires_at=None,
    )


# ---------------------------------------------------------------- verify_login


async def test_verify_login_success_with_real_browser(engine, target_url) -> None:
    task = _task(
        "verify_login",
        {
            "login_url": f"{target_url}/login",
            "method": "form",
            "config": {
                "username_selector": "#username",
                "password_selector": "#password",
                "submit_selector": "#login-submit",
                "error_selector": "#login-error",
            },
            "credential": {"username": USERNAME, "secret": PASSWORD, "auth_type": "password"},
        },
    )
    execution = await execute_task(task, engine, StubClient())
    assert execution.summary["success"] is True
    assert execution.summary["final_url"].rstrip("/") == target_url
    # Screenshot + trace artifacts are always produced.
    types = {blob.type for blob in execution.artifacts}
    assert "screenshot" in types
    assert "trace" in types
    shot = next(b for b in execution.artifacts if b.type == "screenshot")
    assert shot.content.startswith(b"\x89PNG")


async def test_verify_login_failure_reports_unsuccessful(engine, target_url) -> None:
    task = _task(
        "verify_login",
        {
            "login_url": f"{target_url}/login",
            "method": "form",
            "config": {"error_selector": "#login-error"},
            "credential": {"username": USERNAME, "secret": "wrong", "auth_type": "password"},
        },
    )
    execution = await execute_task(task, engine, StubClient())
    assert execution.summary["success"] is False
    # A failure still produces the screenshot artifact (per docs/API.md).
    assert any(b.type == "screenshot" for b in execution.artifacts)


async def test_verify_login_without_credential_fails_fast(engine, target_url) -> None:
    from app.runner.tasks import TaskFailed

    task = _task(
        "verify_login",
        {"login_url": f"{target_url}/login", "method": "form", "config": {}},
    )
    with pytest.raises(TaskFailed, match="no credential"):
        await execute_task(task, engine, StubClient())


# -------------------------------------------------------------------- scenario


async def test_scenario_steps_run_end_to_end(engine, target_url) -> None:
    task = _task(
        "scenario",
        {
            "steps": [
                {"action": "goto", "url": f"{target_url}/login"},
                {"action": "fill", "selector": "#username", "value": USERNAME},
                {"action": "fill", "selector": "#password", "value": PASSWORD},
                {"action": "click", "selector": "#login-submit"},
                {"action": "expect_url", "pattern": f"{target_url}/"},
                {"action": "expect_text", "selector": "h1", "text": "Welcome"},
                {"action": "expect_text", "selector": "#who", "text": USERNAME},
            ]
        },
    )
    client = StubClient()
    execution = await execute_task(task, engine, client)
    assert execution.summary["success"] is True
    assert execution.summary["steps_passed"] == 7
    assert execution.summary["steps_failed"] == 0
    # Every step was streamed as its own progress batch.
    assert len(client.progress_batches) == 7


async def test_scenario_unknown_action_fails_without_silent_skip(engine, target_url) -> None:
    task = _task(
        "scenario",
        {
            "steps": [
                {"action": "goto", "url": f"{target_url}/login"},
                {"action": "teleport", "destination": "mars"},
                {"action": "expect_visible", "selector": "#nope"},
            ]
        },
    )
    client = StubClient()
    execution = await execute_task(task, engine, client)
    assert execution.summary["success"] is False
    assert execution.summary["failed_step"] == 1
    assert execution.summary["steps_skipped"] == 1  # step 2 marked skipped
    assert "unknown action" in execution.summary["error"]
    # Failure screenshot captured.
    assert any(b.type == "screenshot" for b in execution.artifacts)


async def test_scenario_without_steps_fails_as_non_retryable(engine) -> None:
    from app.runner.tasks import TaskFailed

    task = _task("scenario", {"steps": []})
    with pytest.raises(TaskFailed):
        await execute_task(task, engine, StubClient())


# --------------------------------------------------------------------- explore


async def test_explore_crawls_target_and_uploads_snapshots(engine, target_url) -> None:
    task = _task(
        "explore",
        {"start_url": f"{target_url}/", "max_pages": 5, "depth": 2},
    )
    client = StubClient()
    execution = await execute_task(task, engine, client)

    summary = execution.summary
    assert summary["success"] is True
    visited = {page["url"].rstrip("/") for page in summary["pages"]}
    # the crawl follows the welcome -> login link
    assert target_url.rstrip("/") in visited
    assert f"{target_url}/login" in visited
    # one snapshot artifact uploaded per visited page, all JSON
    snapshots = [upload for upload in client.uploads if upload["type"] == "snapshot"]
    assert len(snapshots) == len(summary["pages"])
    assert all(s["content_type"] == "application/json" for s in snapshots)
    # SECURITY: no input values leak into any snapshot
    for snapshot in snapshots:
        assert b"DemoPass" not in snapshot["content"]
        assert b'"value"' not in snapshot["content"]
    # a trace artifact is always produced
    assert any(blob.type == "trace" for blob in execution.artifacts)
    # progress was streamed per visited page
    assert len(client.progress_batches) == len(summary["pages"])


async def test_explore_respects_max_pages(engine, target_url) -> None:
    task = _task(
        "explore",
        {"start_url": f"{target_url}/", "max_pages": 1, "depth": 3},
    )
    execution = await execute_task(task, engine, StubClient())
    assert len(execution.summary["pages"]) <= 1


async def test_explore_requires_start_url(engine) -> None:
    from app.runner.tasks import TaskFailed

    task = _task("explore", {"depth": 2})
    with pytest.raises(TaskFailed, match="no start_url"):
        await execute_task(task, engine, StubClient())