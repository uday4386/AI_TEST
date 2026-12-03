"""Declarative step executor (docs/ARCHITECTURE.md §8).

Scenario steps are a small declarative action language executed against a
Playwright ``Page``:

================= ==============================================================
``goto``          Navigate (``url``).
``click``         Click (``selector``).
``fill``          Type into a field (``selector``, ``value``).
``select``        Choose an option (``selector``, ``value`` | ``label`` |
                  ``index``).
``check``         Check/uncheck (``selector``, optional ``checked``, default
                  ``true``).
``expect_visible``
                  Assert a selector is visible (``selector``).
``expect_text``   Assert text (``selector``, ``text``, optional ``exact``).
``expect_url``    Assert the URL (``pattern`` glob or ``url`` exact/contains).
``wait_for``      Wait (``selector`` + ``state``, or ``url_pattern``, or
                  ``load``, or plain ``timeout_ms``).
================= ==============================================================

Common optional keys per step: ``timeout_ms`` (default 15000) and
``retries`` (default 0; the step is retried with a short pause between
attempts). Unknown actions **fail the scenario** with a clear error - they
are never silently skipped.

The executor only touches the small ``page`` surface it needs, so unit
tests can drive it with a recording stub instead of a real browser.
"""

from __future__ import annotations

import asyncio
import fnmatch
import time
from dataclasses import dataclass, field
from typing import Any

DEFAULT_TIMEOUT_MS = 15_000
RETRY_PAUSE_SECONDS = 0.5

SUPPORTED_ACTIONS = (
    "goto",
    "click",
    "fill",
    "select",
    "check",
    "expect_visible",
    "expect_text",
    "expect_url",
    "wait_for",
)


class StepError(Exception):
    """A step failed permanently (after retries) or was invalid."""

    def __init__(self, message: str, *, retryable: bool = False) -> None:
        super().__init__(message)
        self.message = message
        self.retryable = retryable


@dataclass
class StepOutcome:
    """Result of one step, shaped for the runner progress protocol."""

    step_index: int
    action: str
    status: str  # passed | failed
    duration_ms: int | None = None
    target: dict[str, Any] = field(default_factory=dict)
    expected: dict[str, Any] = field(default_factory=dict)
    actual: dict[str, Any] = field(default_factory=dict)
    log: str | None = None

    def as_progress(self) -> dict[str, Any]:
        return {
            "step_index": self.step_index,
            "action": self.action,
            "status": self.status,
            "duration_ms": self.duration_ms,
            "target": self.target or None,
            "expected": self.expected or None,
            "actual": self.actual or None,
            "log": self.log,
        }


def _require(step: dict[str, Any], key: str) -> Any:
    value = step.get(key)
    if value is None or (isinstance(value, str) and not value.strip()):
        raise StepError(f"step {step.get('action')!r} is missing required key {key!r}")
    return value


def _timeout(step: dict[str, Any]) -> int:
    return int(step.get("timeout_ms") or DEFAULT_TIMEOUT_MS)


def _retries(step: dict[str, Any]) -> int:
    return max(0, int(step.get("retries") or 0))


async def _run_action(page: Any, action: str, step: dict[str, Any]) -> dict[str, Any]:
    """Execute one action attempt; returns an ``actual`` snapshot."""
    if action == "goto":
        url = str(_require(step, "url"))
        response = await page.goto(url, timeout=_timeout(step))
        status = getattr(response, "status", None)
        return {"url": page.url, "status": status}
    if action == "click":
        selector = str(_require(step, "selector"))
        await page.click(selector, timeout=_timeout(step))
        return {"selector": selector, "clicked": True}
    if action == "fill":
        selector = str(_require(step, "selector"))
        value = _require(step, "value")
        await page.fill(selector, str(value), timeout=_timeout(step))
        return {"selector": selector, "filled": True}
    if action == "select":
        selector = str(_require(step, "selector"))
        options: dict[str, Any] = {}
        if step.get("value") is not None:
            options["value"] = str(step["value"])
        if step.get("label") is not None:
            options["label"] = str(step["label"])
        if step.get("index") is not None:
            options["index"] = int(step["index"])
        if not options:
            raise StepError("select step needs one of: value, label, index")
        await page.select_option(selector, timeout=_timeout(step), **options)
        return {"selector": selector, **options}
    if action == "check":
        selector = str(_require(step, "selector"))
        checked = bool(step.get("checked", True))
        if checked:
            await page.check(selector, timeout=_timeout(step))
        else:
            await page.uncheck(selector, timeout=_timeout(step))
        return {"selector": selector, "checked": checked}
    if action == "expect_visible":
        selector = str(_require(step, "selector"))
        await page.wait_for_selector(selector, state="visible", timeout=_timeout(step))
        return {"selector": selector, "visible": True}
    if action == "expect_text":
        selector = str(_require(step, "selector"))
        text = str(_require(step, "text"))
        exact = bool(step.get("exact", False))
        await page.wait_for_function(
            """([sel, text, exact]) => {
                const el = document.querySelector(sel);
                if (!el) return false;
                const content = el.textContent || '';
                return exact ? content.trim() === text : content.includes(text);
            }""",
            arg=[selector, text, exact],
            timeout=_timeout(step),
        )
        return {"selector": selector, "text": text, "exact": exact}
    if action == "expect_url":
        pattern = step.get("pattern") or step.get("url")
        if pattern is None:
            raise StepError("expect_url step needs 'pattern' (glob) or 'url'")
        current = page.url
        expected = str(pattern)
        if expected.startswith("http") and "*" not in expected:
            matches = current == expected or current.rstrip("/") == expected.rstrip("/")
        else:
            matches = fnmatch.fnmatch(current, expected)
        if not matches:
            # Give the page a moment (redirects), then re-check before failing.
            deadline = time.monotonic() + _timeout(step) / 1000
            while time.monotonic() < deadline:
                await asyncio.sleep(0.25)
                current = page.url
                if fnmatch.fnmatch(current, expected) or (
                    expected.startswith("http") and "*" not in expected
                    and (current == expected or current.rstrip("/") == expected.rstrip("/"))
                ):
                    matches = True
                    break
        if not matches:
            raise StepError(f"URL {current!r} does not match {expected!r}")
        return {"url": current, "pattern": expected}
    if action == "wait_for":
        if step.get("selector"):
            state = str(step.get("state") or "visible")
            await page.wait_for_selector(
                str(step["selector"]), state=state, timeout=_timeout(step)
            )
            return {"selector": step["selector"], "state": state}
        if step.get("url_pattern"):
            await page.wait_for_url(str(step["url_pattern"]), timeout=_timeout(step))
            return {"url_pattern": step["url_pattern"]}
        if step.get("load"):
            await page.wait_for_load_state("load", timeout=_timeout(step))
            return {"load": True}
        if step.get("timeout_ms") is not None and "selector" not in step:
            await asyncio.sleep(float(step["timeout_ms"]) / 1000)
            return {"slept_ms": step["timeout_ms"]}
        raise StepError(
            "wait_for step needs one of: selector, url_pattern, load, timeout_ms"
        )
    raise StepError(  # pragma: no cover - guarded by execute_step
        f"unknown action {action!r}; supported: {', '.join(SUPPORTED_ACTIONS)}"
    )


async def execute_step(
    page: Any, step: dict[str, Any], *, index: int
) -> StepOutcome:
    """Execute one declarative step with per-step timeout and retries.

    Raises:
        StepError: invalid step, unknown action, or permanent failure after
            retries. The caller turns this into a scenario failure.
    """
    if not isinstance(step, dict):
        raise StepError(f"step {index} must be an object, got {type(step).__name__}")
    action = step.get("action")
    if not isinstance(action, str) or not action.strip():
        raise StepError(f"step {index} is missing an 'action'")
    action = action.strip()
    if action not in SUPPORTED_ACTIONS:
        raise StepError(
            f"unknown action {action!r} in step {index}; "
            f"supported actions: {', '.join(SUPPORTED_ACTIONS)}"
        )

    attempts = _retries(step) + 1
    started = time.monotonic()
    last_error: StepError | Exception | None = None
    actual: dict[str, Any] = {}
    for attempt in range(1, attempts + 1):
        try:
            actual = await _run_action(page, action, step)
            duration_ms = int((time.monotonic() - started) * 1000)
            return StepOutcome(
                step_index=index,
                action=action,
                status="passed",
                duration_ms=duration_ms,
                target={
                    key: step[key]
                    for key in ("selector", "url", "state")
                    if key in step
                },
                expected={
                    key: step[key]
                    for key in ("text", "pattern", "url", "value", "exact")
                    if key in step
                },
                actual=actual,
                log=(
                    f"attempt {attempt}/{attempts} passed"
                    if attempt > 1
                    else None
                ),
            )
        except StepError:
            raise  # step-shape errors are never retryable
        except Exception as exc:  # noqa: BLE001 - Playwright errors vary by op
            last_error = exc
            if attempt < attempts:
                await asyncio.sleep(RETRY_PAUSE_SECONDS)
    duration_ms = int((time.monotonic() - started) * 1000)
    raise StepError(
        f"step {index} ({action}) failed after {attempts} attempt(s): {last_error}"
    )