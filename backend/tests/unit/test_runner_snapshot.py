"""Runner explore-task handler unit tests (milestone 5, mocked browser)."""

from __future__ import annotations

import uuid
from typing import Any
from unittest.mock import AsyncMock

import pytest

from app.runner import tasks as runner_tasks
from app.runner.client import LeasedTask


class FakeResponse:
    def __init__(self, status: int) -> None:
        self.status = status


class FakePage:
    """Minimal Playwright-page double for the explore crawl."""

    def __init__(self, pages: dict[str, dict[str, Any]]) -> None:
        self._pages = pages
        self._current = ""
        self.goto = AsyncMock(side_effect=self._goto)
        self.screenshot = AsyncMock(return_value=b"png")

    async def _goto(self, url: str, **kwargs: Any) -> FakeResponse:
        entry = self._pages.get(url)
        if entry is None:
            raise RuntimeError("net::ERR_NAME_NOT_RESOLVED")
        self._current = url
        return FakeResponse(entry.get("status", 200))

    @property
    def url(self) -> str:
        return self._current

    async def evaluate(self, script: str) -> dict[str, Any]:
        entry = self._pages.get(self._current) or {}
        if entry.get("snapshot_error"):
            raise ValueError(entry["snapshot_error"])
        return dict(entry.get("snapshot") or _default_snapshot(self._current))


def _default_snapshot(url: str) -> dict[str, Any]:
    from urllib.parse import urlsplit

    path = urlsplit(url).path or "/"
    return {
        "url": url,
        "title": f"Page {path}",
        "headings": [],
        "links": [
            {"text": "home", "href": "http://t.test/"},
            {"text": "profile", "href": "http://t.test/profile"},
            {"text": "out", "href": "http://evil.test/x"},
        ],
        "buttons": [],
        "inputs": [],
        "selects": [],
    }


class _FakeTracePath:
    """Stands in for the Playwright trace file path."""

    def read_bytes(self) -> bytes:
        return b""

    def unlink(self, missing_ok: bool = False) -> None:
        return None


class FakeEngine:
    started = False

    def __init__(self, page: FakePage | None = None) -> None:
        self.page = page or FakePage({})
        self.trace_path = _FakeTracePath()

    def task_context(self, **kwargs: Any):
        engine = self

        class _CM:
            async def __aenter__(self):
                return {"page": engine.page, "trace_path": engine.trace_path}

            async def __aexit__(self, *exc: object) -> None:
                return None

        return _CM()


@pytest.fixture()
def fake_client() -> AsyncMock:
    client = AsyncMock()
    counter = {"n": 0}

    async def _upload(task_id: Any, **kwargs: Any) -> dict[str, Any]:
        counter["n"] += 1
        return {"id": f"artifact-{counter['n']}", "type": kwargs.get("type_")}

    client.upload_artifact = AsyncMock(side_effect=_upload)
    client.progress = AsyncMock(return_value={"task_id": "t", "accepted": 1})
    return client


def _task(payload: dict[str, Any]) -> LeasedTask:
    return LeasedTask(
        id=uuid.uuid4(),
        kind="explore",
        application_id=uuid.uuid4(),
        payload=payload,
        attempts=1,
        lease_expires_at=None,
    )


async def test_explore_crawls_in_scope_and_uploads_snapshots(fake_client) -> None:
    pages = {
        "http://t.test/": {"snapshot": _default_snapshot("http://t.test/")},
        "http://t.test/profile": {"snapshot": _default_snapshot("http://t.test/profile")},
    }
    engine = FakeEngine()
    engine.page = FakePage(pages)

    task = _task({"start_url": "http://t.test/", "max_pages": 5, "depth": 2})
    execution = await runner_tasks.run_explore(task, engine, fake_client)

    summary = execution.summary
    assert summary["success"] is True
    urls = [page["url"] for page in summary["pages"]]
    assert "http://t.test/" in urls
    assert "http://t.test/profile" in urls
    assert all("evil.test" not in url for url in urls)
    assert summary["visited"] == len(summary["pages"])
    # every visited page uploaded a snapshot artifact
    assert fake_client.upload_artifact.await_count == len(summary["pages"])
    types = [
        call.kwargs.get("type_") for call in fake_client.upload_artifact.await_args_list
    ]
    assert set(types) == {"snapshot"}


async def test_explore_respects_max_pages(fake_client) -> None:
    pages = {
        f"http://t.test/p{i}": {"snapshot": _default_snapshot(f"http://t.test/p{i}")}
        for i in range(10)
    }
    engine = FakeEngine()
    engine.page = FakePage(pages)

    task = _task({"start_url": "http://t.test/p0", "max_pages": 2, "depth": 5})
    execution = await runner_tasks.run_explore(task, engine, fake_client)
    assert len(execution.summary["pages"]) <= 2


async def test_explore_path_filters_limit_scope(fake_client) -> None:
    pages = {
        "http://t.test/admin": {"snapshot": _default_snapshot("http://t.test/admin")},
    }
    engine = FakeEngine()
    engine.page = FakePage(pages)

    task = _task(
        {
            "start_url": "http://t.test/",
            "max_pages": 10,
            "depth": 2,
            "path_filters": ["/admin"],
        }
    )
    execution = await runner_tasks.run_explore(task, engine, fake_client)
    urls = [page["url"] for page in execution.summary["pages"]]
    # the filter seeds the crawl at /admin; off-filter pages are never crawled
    assert urls == ["http://t.test/admin"]


async def test_explore_records_page_errors(fake_client) -> None:
    engine = FakeEngine()
    engine.page = FakePage({})  # nothing loads
    task = _task({"start_url": "http://t.test/", "max_pages": 3})
    execution = await runner_tasks.run_explore(task, engine, fake_client)
    assert execution.summary["pages"][0]["error"].startswith("RuntimeError")


async def test_explore_requires_start_url(fake_client) -> None:
    with pytest.raises(runner_tasks.TaskFailed):
        await runner_tasks.run_explore(_task({}), FakeEngine(), fake_client)