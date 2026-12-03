"""Step executor unit tests (app.runner.steps) with a recording fake page.

These run without a browser: the executor only touches a small Playwright
``Page`` surface, so a stub is enough to prove the action language,
retries and error handling. Real-browser behaviour is covered by the
gated E2E suite (``tests/integration/test_runner_browser_e2e.py``).
"""

from __future__ import annotations

import pytest

from app.runner.steps import (
    SUPPORTED_ACTIONS,
    StepError,
    execute_step,
)


class FakePage:
    """Records calls; ``fail_times`` makes an action raise N times first."""

    def __init__(self, url: str = "http://target.test/start") -> None:
        self.url = url
        self.calls: list[tuple[str, tuple, dict]] = []
        self.fail_times: dict[str, int] = {}
        self.goto_response_status: int | None = 200

    def _record(self, name: str, *args, **kwargs) -> None:
        self.calls.append((name, args, kwargs))
        remaining = self.fail_times.get(name, 0)
        if remaining > 0:
            self.fail_times[name] = remaining - 1
            raise TimeoutError(f"fake timeout in {name}")

    async def goto(self, url, **kwargs):
        self._record("goto", url, **kwargs)
        self.url = url
        status = self.goto_response_status

        class _Response:
            pass

        response = _Response()
        response.status = status
        return response

    async def click(self, selector, **kwargs):
        self._record("click", selector, **kwargs)

    async def fill(self, selector, value, **kwargs):
        self._record("fill", selector, value, **kwargs)

    async def select_option(self, selector, **kwargs):
        self._record("select_option", selector, **kwargs)

    async def check(self, selector, **kwargs):
        self._record("check", selector, **kwargs)

    async def uncheck(self, selector, **kwargs):
        self._record("uncheck", selector, **kwargs)

    async def wait_for_selector(self, selector, **kwargs):
        self._record("wait_for_selector", selector, **kwargs)

    async def wait_for_function(self, script, arg=None, **kwargs):
        self._record("wait_for_function", arg, **kwargs)

    async def wait_for_url(self, pattern, **kwargs):
        self._record("wait_for_url", pattern, **kwargs)

    async def wait_for_load_state(self, state="load", **kwargs):
        self._record("wait_for_load_state", state, **kwargs)

    def names(self) -> list[str]:
        return [call[0] for call in self.calls]


async def _run(page: FakePage, step: dict, index: int = 0):
    return await execute_step(page, step, index=index)


# ---------------------------------------------------------------- happy paths


async def test_goto() -> None:
    page = FakePage()
    outcome = await _run(page, {"action": "goto", "url": "http://target.test/x"})
    assert outcome.status == "passed"
    assert outcome.action == "goto"
    assert page.names() == ["goto"]
    assert page.url == "http://target.test/x"
    assert outcome.actual["status"] == 200


async def test_click_fill_select_check() -> None:
    page = FakePage()
    for step, expected_call in (
        ({"action": "click", "selector": "#go"}, ("click", ("#go",))),
        ({"action": "fill", "selector": "#user", "value": "ada"}, ("fill", ("#user", "ada"))),
        (
            {"action": "select", "selector": "#kind", "value": "a"},
            ("select_option", ("#kind",)),
        ),
        ({"action": "check", "selector": "#agree"}, ("check", ("#agree",))),
        (
            {"action": "check", "selector": "#agree", "checked": False},
            ("uncheck", ("#agree",)),
        ),
    ):
        await _run(page, step)
        assert page.calls[-1][0] == expected_call[0]
        assert page.calls[-1][1][: len(expected_call[1])] == expected_call[1]


async def test_expect_visible() -> None:
    page = FakePage()
    outcome = await _run(page, {"action": "expect_visible", "selector": "#done"})
    assert outcome.status == "passed"
    assert page.calls[-1][0] == "wait_for_selector"
    assert page.calls[-1][2]["state"] == "visible"


async def test_expect_text_uses_wait_for_function() -> None:
    page = FakePage()
    outcome = await _run(
        page, {"action": "expect_text", "selector": "#msg", "text": "hello"}
    )
    assert outcome.status == "passed"
    assert page.calls[-1][0] == "wait_for_function"
    assert page.calls[-1][1][0] == ["#msg", "hello", False]


async def test_expect_url_exact_and_glob() -> None:
    page = FakePage(url="http://target.test/dashboard")
    await _run(page, {"action": "expect_url", "url": "http://target.test/dashboard"})
    await _run(page, {"action": "expect_url", "pattern": "http://target.test/**"})
    # trailing-slash tolerance
    page2 = FakePage(url="http://target.test/dashboard/")
    await _run(page2, {"action": "expect_url", "url": "http://target.test/dashboard"})


async def test_expect_url_mismatch_fails_fast_with_small_timeout() -> None:
    page = FakePage(url="http://target.test/other")
    with pytest.raises(StepError, match="does not match"):
        await _run(page, {"action": "expect_url", "url": "http://target.test/x", "timeout_ms": 60})


async def test_wait_for_variants() -> None:
    page = FakePage()
    await _run(page, {"action": "wait_for", "selector": "#x", "state": "hidden"})
    assert page.calls[-1][2]["state"] == "hidden"
    await _run(page, {"action": "wait_for", "url_pattern": "**/done"})
    assert page.calls[-1][0] == "wait_for_url"
    await _run(page, {"action": "wait_for", "load": True})
    assert page.calls[-1][0] == "wait_for_load_state"
    calls_before = len(page.calls)
    outcome = await _run(page, {"action": "wait_for", "timeout_ms": 1})
    assert outcome.status == "passed"
    assert len(page.calls) == calls_before  # pure sleep, no page interaction


# ------------------------------------------------------------------ failures


async def test_unknown_action_fails_with_clear_error() -> None:
    page = FakePage()
    with pytest.raises(StepError, match="unknown action 'teleport'"):
        await _run(page, {"action": "teleport"})
    assert page.calls == []  # nothing was executed


def test_supported_actions_match_the_documented_language() -> None:
    # docs/ARCHITECTURE.md §8 lists exactly these actions.
    assert SUPPORTED_ACTIONS == (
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


async def test_missing_required_key() -> None:
    page = FakePage()
    with pytest.raises(StepError, match="missing required key 'url'"):
        await _run(page, {"action": "goto"})
    with pytest.raises(StepError, match="missing required key 'selector'"):
        await _run(page, {"action": "click"})


async def test_missing_action() -> None:
    page = FakePage()
    with pytest.raises(StepError, match="missing an 'action'"):
        await _run(page, {"selector": "#x"})


async def test_non_dict_step() -> None:
    page = FakePage()
    with pytest.raises(StepError, match="must be an object"):
        await _run(page, "goto http://x")  # type: ignore[arg-type]


async def test_select_requires_value_label_or_index() -> None:
    page = FakePage()
    with pytest.raises(StepError, match="value, label, index"):
        await _run(page, {"action": "select", "selector": "#s"})


async def test_wait_for_requires_a_condition() -> None:
    page = FakePage()
    with pytest.raises(StepError, match="needs one of"):
        await _run(page, {"action": "wait_for"})


# -------------------------------------------------------------------- retries


async def test_retries_then_pass() -> None:
    page = FakePage()
    page.fail_times["click"] = 2
    outcome = await _run(page, {"action": "click", "selector": "#go", "retries": 2})
    assert outcome.status == "passed"
    assert outcome.log == "attempt 3/3 passed"
    assert page.names().count("click") == 3


async def test_retries_exhausted() -> None:
    page = FakePage()
    page.fail_times["click"] = 5
    with pytest.raises(StepError, match="failed after 2 attempt"):
        await _run(page, {"action": "click", "selector": "#go", "retries": 1})
    assert page.names().count("click") == 2


async def test_no_retries_by_default() -> None:
    page = FakePage()
    page.fail_times["goto"] = 1
    with pytest.raises(StepError, match="failed after 1 attempt"):
        await _run(page, {"action": "goto", "url": "http://x/"})


async def test_step_shape_errors_are_not_retried() -> None:
    page = FakePage()
    page.fail_times["click"] = 3
    # Missing selector is a shape error: raised immediately, no retries.
    with pytest.raises(StepError, match="missing required key"):
        await _run(page, {"action": "click", "retries": 3})


# ------------------------------------------------------------------ progress


async def test_outcome_progress_payload_shape() -> None:
    page = FakePage()
    outcome = await _run(
        page,
        {"action": "fill", "selector": "#user", "value": "ada", "timeout_ms": 1234},
        index=4,
    )
    payload = outcome.as_progress()
    assert payload["step_index"] == 4
    assert payload["action"] == "fill"
    assert payload["status"] == "passed"
    assert payload["target"] == {"selector": "#user"}
    assert payload["expected"] == {"value": "ada"}
    assert payload["duration_ms"] is not None