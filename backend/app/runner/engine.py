"""Browser engine lifecycle (docs/ARCHITECTURE.md §8).

One Chromium browser instance per runner process; one browser *context*
per task (isolated cookies/storage). Tracing is always on and a failure
screenshot is always taken; contexts are created from an auth profile's
``storageState`` when the task supplies one.

Playwright is imported lazily inside :meth:`BrowserEngine.start` so the
module can be imported (and unit-tested for configuration handling) on
machines without browsers installed.
"""

from __future__ import annotations

import logging
import tempfile
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from app.runner.config import RunnerConfig

logger = logging.getLogger(__name__)

#: Baseline args for unattended operation. ``--no-sandbox`` is only added
#: when requested via ATP_CHROMIUM_ARGS (containers/CI); desktop Windows/
#: macOS runs do not need it and are safer without.
BASE_ARGS: tuple[str, ...] = ("--disable-gpu", "--disable-dev-shm-usage")


class EngineError(Exception):
    """The browser could not be started or a context could not be created."""


class BrowserEngine:
    def __init__(self, config: RunnerConfig) -> None:
        self._config = config
        self._playwright: Any = None
        self._browser: Any = None

    @property
    def started(self) -> bool:
        return self._browser is not None

    async def start(self) -> None:
        if self._browser is not None:
            return
        try:
            from playwright.async_api import async_playwright
        except ImportError as exc:  # pragma: no cover - depends on environment
            raise EngineError(
                "Playwright is not installed. Run: pip install playwright && "
                "playwright install chromium"
            ) from exc
        self._playwright = await async_playwright().start()
        launch_kwargs: dict[str, Any] = {
            "headless": self._config.headless,
            "args": [*BASE_ARGS, *self._config.chromium_args],
        }
        if self._config.chromium_executable:
            launch_kwargs["executable_path"] = self._config.chromium_executable
        try:
            self._browser = await self._playwright.chromium.launch(**launch_kwargs)
        except Exception as exc:
            await self.stop()
            raise EngineError(
                f"could not launch Chromium ({exc}). On a fresh machine run: "
                "playwright install chromium"
            ) from exc
        logger.info(
            "Chromium launched (headless=%s, executable=%s)",
            self._config.headless,
            self._config.chromium_executable or "playwright default",
        )

    async def stop(self) -> None:
        if self._browser is not None:
            try:
                await self._browser.close()
            except Exception:  # noqa: BLE001 - best effort shutdown
                logger.warning("browser close raised; continuing shutdown", exc_info=True)
            self._browser = None
        if self._playwright is not None:
            try:
                await self._playwright.stop()
            except Exception:  # noqa: BLE001 - best effort shutdown
                logger.warning("playwright stop raised; continuing", exc_info=True)
            self._playwright = None

    @asynccontextmanager
    async def task_context(
        self,
        *,
        storage_state: dict[str, Any] | None = None,
        http_credentials: dict[str, str] | None = None,
        extra_http_headers: dict[str, str] | None = None,
    ) -> AsyncIterator[dict[str, Any]]:
        """Yield an isolated browser context with tracing enabled.

        The dict handed to the caller carries ``context``, ``page`` and a
        ``trace_path``; on exit the trace is always stopped and written to
        ``trace_path`` (an empty trace when nothing was recorded).
        """
        if self._browser is None:
            raise EngineError("browser engine is not started")
        context_kwargs: dict[str, Any] = {"ignore_https_errors": True}
        if storage_state:
            context_kwargs["storage_state"] = storage_state
        if http_credentials:
            context_kwargs["http_credentials"] = http_credentials
        if extra_http_headers:
            context_kwargs["extra_http_headers"] = extra_http_headers
        context = await self._browser.new_context(**context_kwargs)
        trace_file = tempfile.NamedTemporaryFile(
            prefix="atp-trace-", suffix=".zip", delete=False
        )
        trace_file.close()
        trace_path = Path(trace_file.name)
        await context.tracing.start(screenshots=True, snapshots=True, sources=False)
        page = await context.new_page()
        try:
            yield {"context": context, "page": page, "trace_path": trace_path}
        finally:
            try:
                await context.tracing.stop(path=str(trace_path))
            except Exception:  # noqa: BLE001 - tracing must not mask task errors
                logger.warning("failed to stop tracing", exc_info=True)
            await context.close()