"""AI client + prompt/schema unit tests (milestone 5, no live provider)."""

from __future__ import annotations

import json

import httpx
import pytest
from pydantic import SecretStr

from app.core.config import Settings
from app.runner.steps import SUPPORTED_ACTIONS
from app.schemas import steps as step_schema
from app.services.ai import client as client_module
from app.services.ai.client import (
    AIChatResult,
    AIClient,
    AIConfigError,
    AIProviderError,
    AIUsage,
    extract_json,
)
from app.services.ai.prompts import PROMPT_VERSIONS
from app.services.ai.prompts.explorer import (
    EXPLORER_SYSTEM_V1,
    render_explorer_user_v1,
)
from app.services.ai.prompts.repair import render_repair_user_v1
from app.services.ai.prompts.scenarios import (
    SCENARIOS_SYSTEM_V1,
    render_scenarios_user_v1,
)
from app.services.ai.schemas import AIPageAnalysis, AIScenarioBatch

OPENAI_BODY = {
    "choices": [
        {"message": {"role": "assistant", "content": '{"ok": true}'}, "finish_reason": "stop"}
    ],
    "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
    "model": "test/model",
}


@pytest.fixture(autouse=True)
def _no_backoff(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(client_module, "BACKOFF_SECONDS", (0.0, 0.0, 0.0, 0.0))


def _client(handler) -> tuple[AIClient, httpx.AsyncClient]:
    transport = httpx.MockTransport(handler)
    http = httpx.AsyncClient(transport=transport, timeout=5)
    return AIClient(
        base_url="https://ai.test/api/v1",
        api_key="k",
        model="test/model",
        timeout_seconds=5,
        max_retries=2,
        client=http,
    ), http


# ------------------------------------------------------------------ extract


def test_extract_json_variants() -> None:
    assert extract_json('{"a": 1}') == {"a": 1}
    assert extract_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert extract_json('Sure! Here you go:\n{"a": [1, 2]}\nHope that helps') == {
        "a": [1, 2]
    }
    assert extract_json("[1, 2, 3]") == [1, 2, 3]
    assert extract_json("no json here") is None
    assert extract_json("") is None


# -------------------------------------------------------------------- chat


async def test_chat_parses_content_and_usage() -> None:
    seen: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["body"] = json.loads(request.content)
        seen["auth"] = request.headers.get("authorization")
        return httpx.Response(200, json=OPENAI_BODY)

    ai, http = _client(handler)
    try:
        result = await ai.chat([{"role": "user", "content": "hi"}])
    finally:
        await http.aclose()
    assert isinstance(result, AIChatResult)
    assert json.loads(result.content) == {"ok": True}
    assert result.usage == AIUsage(10, 5, 15)
    assert result.model == "test/model"
    assert seen["auth"] == "Bearer k"
    assert seen["body"]["response_format"] == {"type": "json_object"}
    assert seen["body"]["model"] == "test/model"


async def test_chat_retries_on_503_then_succeeds() -> None:
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] < 3:
            return httpx.Response(503, json={"error": {"message": "busy"}})
        return httpx.Response(200, json=OPENAI_BODY)

    ai, http = _client(handler)
    try:
        result = await ai.chat([])
    finally:
        await http.aclose()
    assert calls["n"] == 3
    assert json.loads(result.content) == {"ok": True}


async def test_chat_falls_back_without_json_mode_on_400() -> None:
    bodies: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(request.content))
        if "response_format" in bodies[-1]:
            return httpx.Response(
                400,
                json={"error": {"code": "bad_request", "message": "response_format not supported"}},
            )
        return httpx.Response(200, json=OPENAI_BODY)

    ai, http = _client(handler)
    try:
        result = await ai.chat([])
    finally:
        await http.aclose()
    assert "response_format" in bodies[0]
    assert "response_format" not in bodies[1]
    assert json.loads(result.content) == {"ok": True}


async def test_chat_raises_provider_error_with_code() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            401, json={"error": {"code": "invalid_key", "message": "bad key"}}
        )

    ai, http = _client(handler)
    try:
        with pytest.raises(AIProviderError) as excinfo:
            await ai.chat([])
    finally:
        await http.aclose()
    assert excinfo.value.status_code == 401
    assert excinfo.value.code == "invalid_key"


async def test_chat_timeout_maps_to_504() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("too slow")

    ai, http = _client(handler)
    try:
        with pytest.raises(AIProviderError) as excinfo:
            await ai.chat([])
    finally:
        await http.aclose()
    assert excinfo.value.status_code == 504
    assert excinfo.value.code == "ai_timeout"


async def test_chat_transport_error_maps_to_unreachable() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no route")

    ai, http = _client(handler)
    try:
        with pytest.raises(AIProviderError) as excinfo:
            await ai.chat([])
    finally:
        await http.aclose()
    assert excinfo.value.status_code == 0
    assert excinfo.value.code == "ai_unreachable"


async def test_chat_malformed_body() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"choices": []})

    ai, http = _client(handler)
    try:
        with pytest.raises(AIProviderError) as excinfo:
            await ai.chat([])
    finally:
        await http.aclose()
    assert excinfo.value.code == "ai_malformed_response"


def test_from_settings_requires_key_and_model() -> None:
    base = Settings(_env_file=None, database_url=None)
    with pytest.raises(AIConfigError, match="ATP_AI_API_KEY"):
        AIClient.from_settings(base)
    with pytest.raises(AIConfigError, match="ATP_AI_MODEL"):
        AIClient.from_settings(
            base.model_copy(update={"ai_api_key": SecretStr("sk-or-test")})
        )
    client = AIClient.from_settings(
        base.model_copy(
            update={"ai_api_key": SecretStr("sk-or-test"), "ai_model": "test/model"}
        )
    )
    assert client.model == "test/model"


# ------------------------------------------------------------------ prompts


def test_prompt_versions_are_declared() -> None:
    assert PROMPT_VERSIONS == {"explorer": "v1", "scenarios": "v1", "repair": "v1"}
    assert "STRICT JSON" in EXPLORER_SYSTEM_V1
    assert "STRICT JSON" in SCENARIOS_SYSTEM_V1


def test_prompt_renderers_embed_payloads() -> None:
    snapshot = {"url": "http://x/login", "title": "Sign in", "inputs": []}
    user = render_explorer_user_v1(snapshot)
    assert "http://x/login" in user
    app_map = {"pages": [{"url": "http://x/", "features": [{"name": "form"}]}]}
    user2 = render_scenarios_user_v1(app_map)
    assert '"pages"' in user2
    user3 = render_repair_user_v1("broken{", ["steps[0]: unknown action"], "orig")
    assert "broken{" in user3
    assert "unknown action" in user3


# ------------------------------------------------------------------ schemas


def test_page_analysis_schema() -> None:
    analysis = AIPageAnalysis.model_validate(
        {
            "title": "Dashboard",
            "kind": "dashboard",
            "features": [{"name": "sign out", "kind": "button", "location": {"selector": "#out"}}],
            "links": [{"text": "Profile", "href": "/profile"}],
        }
    )
    assert analysis.kind == "dashboard"
    assert analysis.features[0].location.selector == "#out"


def test_scenario_batch_validates_steps_against_runner_language() -> None:
    batch = AIScenarioBatch.model_validate(
        {
            "scenarios": [
                {
                    "title": "login works",
                    "category": "smoke",
                    "priority": "P0",
                    "steps": [
                        {"action": "goto", "url": "http://x/login"},
                        {"action": "fill", "selector": "#u", "value": "a"},
                        {"action": "expect_url", "pattern": "http://x/"},
                    ],
                }
            ]
        }
    )
    assert batch.scenarios[0].steps[0].action == "goto"


def test_scenario_batch_rejects_unknown_step_action() -> None:
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        AIScenarioBatch.model_validate(
            {"scenarios": [{"title": "t", "steps": [{"action": "teleport"}]}]}
        )


def test_step_schema_action_set_matches_runner() -> None:
    """The early-validation gate and the runner must agree on actions."""
    from typing import get_args

    from app.schemas.steps import (
        CheckStep,
        ClickStep,
        ExpectTextStep,
        ExpectUrlStep,
        ExpectVisibleStep,
        FillStep,
        GotoStep,
        SelectStep,
        WaitForStep,
    )

    schema_actions = {
        get_args(model.model_fields["action"].annotation)[0]
        for model in (
            GotoStep,
            ClickStep,
            FillStep,
            SelectStep,
            CheckStep,
            ExpectVisibleStep,
            ExpectTextStep,
            ExpectUrlStep,
            WaitForStep,
        )
    }
    assert schema_actions == set(SUPPORTED_ACTIONS)


def test_validate_steps_reports_every_violation() -> None:
    good = [{"action": "goto", "url": "http://x/"}]
    assert step_schema.validate_steps(good) == good

    with pytest.raises(step_schema.StepSchemaError) as excinfo:
        step_schema.validate_steps(
            [
                {"action": "goto"},  # missing url
                {"action": "select", "selector": "#s"},  # no value/label/index
                {"action": "expect_url"},  # no pattern/url
                {"action": "wait_for"},  # no condition
                {"action": "fly"},  # unknown
            ]
        )
    assert len(excinfo.value.errors) >= 5


def test_validate_steps_rejects_non_list() -> None:
    with pytest.raises(step_schema.StepSchemaError):
        step_schema.validate_steps("goto")  # type: ignore[arg-type]