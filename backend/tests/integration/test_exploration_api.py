"""AI explorer + scenario generation API tests (module 4/5, milestone 5).

Every AI call goes to a local mock OpenRouter-compatible server (the
``fake_ai_server`` fixture), so the whole path - queue, snapshot artifacts,
self-healing JSON, strict-schema validation, persistence, SSE - is
exercised without a live provider. Runs on SQLite by default and on
PostgreSQL when ``ATP_TEST_DATABASE_URL`` is set.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from typing import Any

import pytest
from pydantic import SecretStr
from sqlalchemy import select

from app.models import Application, Artifact, Exploration, Feature, Page, RunnerTask, Scenario
from app.services import explorer, generator, runner_queue
from app.services.artifact_store import store_upload

AI_KEY = "sk-or-test-key"
AI_MODEL = "test/explorer-model"


def _ai_settings(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "ai_api_key": SecretStr(AI_KEY),
        "ai_model": AI_MODEL,
        "ai_request_timeout_seconds": 10.0,
        "ai_max_retries": 1,
    }
    base.update(overrides)
    return base


def _chat_body(content: str, *, finish: str = "stop") -> dict[str, Any]:
    return {
        "choices": [
            {
                "message": {"role": "assistant", "content": content},
                "finish_reason": finish,
            }
        ],
        "usage": {"prompt_tokens": 100, "completion_tokens": 50, "total_tokens": 150},
        "model": AI_MODEL,
    }


PAGE_ANALYSIS = {
    "title": "Sign in",
    "kind": "login",
    "summary": "Login page with email + password.",
    "features": [
        {
            "name": "login form",
            "kind": "form",
            "description": "Submits credentials",
            "location": {"selector": "#login-submit"},
        }
    ],
    "links": [{"text": "home", "href": "http://target.test/"}],
}


SCENARIO_BATCH = {
    "scenarios": [
        {
            "title": "Login with valid credentials",
            "category": "smoke",
            "priority": "P0",
            "rationale": "Core happy path.",
            "steps": [
                {"action": "goto", "url": "http://target.test/login"},
                {"action": "fill", "selector": "#username", "value": "<CREDENTIAL>"},
                {"action": "click", "selector": "#login-submit"},
                {"action": "expect_url", "pattern": "http://target.test/"},
            ],
        },
        {
            "title": "Login shows an error for a bad password",
            "category": "form_validation",
            "priority": "P1",
            "steps": [
                {"action": "goto", "url": "http://target.test/login"},
                {"action": "fill", "selector": "#username", "value": "a@b.c"},
                {"action": "fill", "selector": "#password", "value": "wrong"},
                {"action": "click", "selector": "#login-submit"},
                {"action": "expect_visible", "selector": "#login-error"},
            ],
        },
    ]
}


@pytest.fixture()
async def explorer_app(api_factory, fake_ai_server, tmp_path):
    """App with AI configured against the mock provider + runner token."""
    handler_state = {"responses": [PAGE_ANALYSIS, SCENARIO_BATCH]}

    def handler(body: dict[str, Any], call_number: int):
        content = handler_state["responses"].pop(0)
        if isinstance(content, str):
            return 200, _chat_body(content)
        return 200, _chat_body(json.dumps(content))

    state = fake_ai_server(handler)
    harness = await api_factory(
        runner_token=SecretStr("runner-token"),
        platform_token=SecretStr("platform-token"),
        artifact_dir=tmp_path / "artifacts",
        **_ai_settings(ai_base_url=state["url"]),
    )
    harness.ai_state = state
    harness.ai_handler_state = handler_state
    harness.headers = {"Authorization": "Bearer platform-token"}
    return harness


async def _create_app(harness, base_url: str = "http://target.test") -> Application:
    async with harness.session() as session:
        application = Application(name="Target", base_url=base_url)
        session.add(application)
        await session.commit()
        await session.refresh(application)
        return application


# ------------------------------------------------------------ exploration API


async def test_start_exploration_queues_task(explorer_app) -> None:
    application = await _create_app(explorer_app)
    response = await explorer_app.client.post(
        f"/api/v1/applications/{application.id}/explorations",
        json={"max_pages": 5, "depth": 2},
        headers=explorer_app.headers,
    )
    assert response.status_code == 202
    body = response.json()
    assert body["exploration"]["status"] == "queued"
    assert body["task_id"]
    async with explorer_app.session() as session:
        task = await session.get(RunnerTask, uuid.UUID(body["task_id"]))
        assert task is not None and task.kind == "explore"
        assert task.payload["max_pages"] == 5
        assert task.payload["start_url"] == "http://target.test"
        exploration = await session.get(Exploration, uuid.UUID(body["exploration"]["id"]))
        assert exploration is not None
        assert exploration.ai_model == AI_MODEL


async def test_exploration_config_validation(explorer_app) -> None:
    application = await _create_app(explorer_app)
    # Pydantic-level violations -> validation_error
    for payload in ({"max_pages": 0}, {"depth": 99}, {"bogus": 1}):
        response = await explorer_app.client.post(
            f"/api/v1/applications/{application.id}/explorations",
            json=payload,
            headers=explorer_app.headers,
        )
        assert response.status_code == 422, payload
        assert response.json()["error"]["code"] == "validation_error"
    # service-level violations (scope, path format) -> domain code
    for payload in ({"start_url": "http://evil.test/"}, {"path_filters": ["admin"]}):
        response = await explorer_app.client.post(
            f"/api/v1/applications/{application.id}/explorations",
            json=payload,
            headers=explorer_app.headers,
        )
        assert response.status_code == 422, payload
        assert response.json()["error"]["code"] == "invalid_exploration_config"


async def test_exploration_endpoints_guarded(explorer_app) -> None:
    response = await explorer_app.client.get(
        "/api/v1/applications", headers={"Authorization": "Bearer wrong"}
    )
    assert response.status_code == 401


async def test_exploration_list_and_detail(explorer_app) -> None:
    application = await _create_app(explorer_app)
    for _ in range(2):
        await explorer_app.client.post(
            f"/api/v1/applications/{application.id}/explorations",
            json={},
            headers=explorer_app.headers,
        )
    response = await explorer_app.client.get(
        f"/api/v1/applications/{application.id}/explorations",
        headers=explorer_app.headers,
    )
    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 2
    exploration_id = body["items"][0]["id"]
    detail = await explorer_app.client.get(
        f"/api/v1/explorations/{exploration_id}", headers=explorer_app.headers
    )
    assert detail.status_code == 200
    assert detail.json()["id"] == exploration_id
    missing = await explorer_app.client.get(
        f"/api/v1/explorations/{uuid.uuid4()}", headers=explorer_app.headers
    )
    assert missing.status_code == 404


async def test_cancel_exploration(explorer_app) -> None:
    application = await _create_app(explorer_app)
    create = await explorer_app.client.post(
        f"/api/v1/applications/{application.id}/explorations",
        json={},
        headers=explorer_app.headers,
    )
    exploration_id = create.json()["exploration"]["id"]
    cancel = await explorer_app.client.post(
        f"/api/v1/explorations/{exploration_id}/cancel", headers=explorer_app.headers
    )
    assert cancel.status_code == 200
    assert cancel.json()["status"] == "cancelled"
    # idempotent
    again = await explorer_app.client.post(
        f"/api/v1/explorations/{exploration_id}/cancel", headers=explorer_app.headers
    )
    assert again.json()["status"] == "cancelled"
    # the queued runner task was cancelled too
    lease = await explorer_app.client.post(
        "/api/v1/runner/tasks/lease",
        json={"runner_id": "r1", "capabilities": []},
        headers={"X-Runner-Token": "runner-token"},
    )
    assert lease.status_code == 204  # nothing left to lease


# ------------------------------------------------------- exploration synthesis


async def _seed_exploration_with_snapshots(
    harness,
    application: Application,
    *,
    config: dict[str, Any] | None = None,
    pages: list[dict[str, Any]] | None = None,
) -> tuple[Exploration, uuid.UUID]:
    """Persist an exploration + runner task + snapshot artifacts.

    ``pages`` entries: ``{"url": ..., "snapshot": dict | None}``. Snapshots
    are stored through the artifact store exactly like runner uploads.
    """
    pages = pages or []
    async with harness.session() as session:
        exploration = Exploration(
            application_id=application.id,
            status="running",
            ai_model=AI_MODEL,
            config=config or {"start_url": application.base_url, "max_tokens": 100_000},
            stats={},
        )
        session.add(exploration)
        await session.flush()
        task = RunnerTask(
            kind="explore",
            application_id=application.id,
            payload={"exploration_id": str(exploration.id)},
            status="completed",
            summary={"pages": []},
        )
        session.add(task)
        await session.flush()
        settings = harness.app.state.settings
        summary_pages: list[dict[str, Any]] = []
        for entry in pages:
            page = Page(
                exploration_id=exploration.id, url=entry["url"], title=entry.get("title")
            )
            session.add(page)
            await session.flush()
            snapshot = entry.get("snapshot")
            snapshot_artifact_id = None
            if snapshot is not None:
                content = json.dumps(snapshot).encode()
                relative = store_upload(
                    root=settings.artifact_dir,
                    task_id=task.id,
                    type_="snapshot",
                    filename=f"{page.id}.json",
                    content=content,
                    content_type="application/json",
                )
                artifact = Artifact(
                    task_id=task.id,
                    name=f"{page.id}.json",
                    type="snapshot",
                    path=str(relative),
                    size_bytes=len(content),
                    content_type="application/json",
                )
                session.add(artifact)
                await session.flush()
                snapshot_artifact_id = str(artifact.id)
                page.dom_snapshot_path = str(relative)
            summary_pages.append(
                {
                    "url": entry["url"],
                    "title": entry.get("title"),
                    "snapshot_artifact_id": snapshot_artifact_id,
                }
            )
        task.summary = {"pages": summary_pages}
        await session.commit()
        return exploration, task.id


async def test_synthesize_builds_app_map(explorer_app) -> None:
    application = await _create_app(explorer_app)
    snapshot = {
        "url": "http://target.test/login",
        "title": "Sign in",
        "headings": [],
        "links": [],
        "buttons": [],
        "inputs": [],
        "selects": [],
    }
    exploration, task_id = await _seed_exploration_with_snapshots(
        explorer_app,
        application,
        pages=[
            {
                "url": "http://target.test/login",
                "snapshot": snapshot,
                "title": None,
            }
        ],
    )
    settings = explorer_app.app.state.settings
    async with explorer_app.session_factory() as session:
        task = await session.get(RunnerTask, task_id)
        await explorer.synthesize_exploration(
            session_factory=explorer_app.session_factory,
            artifact_root=settings.artifact_dir,
            settings=settings,
            task_id=task_id,
            summary=task.summary or {},
        )
    async with explorer_app.session() as session:
        refreshed = await session.get(Exploration, exploration.id)
        assert refreshed.status == "completed", refreshed.stats
        assert refreshed.stats["pages"] == 1
        assert refreshed.stats["tokens"]["total_tokens"] == 150
        features = (
            await session.scalars(
                select(Feature).where(Feature.exploration_id == exploration.id)
            )
        ).all()
        assert [feature.name for feature in features] == ["login form"]
        assert features[0].location == {"selector": "#login-submit"}
        page = (
            await session.scalars(
                select(Page).where(Page.exploration_id == exploration.id)
            )
        ).first()
        assert refreshed.stats.get("errors") == [], refreshed.stats
        assert page.dom_snapshot_path  # snapshot artifact link persisted
        # synthesis created its own page rows from the runner summary
        assert page.url == "http://target.test/login"


async def test_synthesize_token_budget_stops_ai_calls(explorer_app) -> None:
    application = await _create_app(explorer_app)
    snapshot = {"url": "http://target.test/", "title": "x"}
    exploration, task_id = await _seed_exploration_with_snapshots(
        explorer_app,
        application,
        config={"start_url": "http://target.test/", "max_tokens": 150},
        pages=[
            {"url": "http://target.test/", "snapshot": snapshot},
            {"url": "http://target.test/2", "snapshot": snapshot},
        ],
    )
    settings = explorer_app.app.state.settings
    async with explorer_app.session_factory() as session:
        task = await session.get(RunnerTask, task_id)
        await explorer.synthesize_exploration(
            session_factory=explorer_app.session_factory,
            artifact_root=settings.artifact_dir,
            settings=settings,
            task_id=task_id,
            summary=task.summary or {},
        )
    # first page consumed the whole 150-token budget -> second page skipped
    assert len(explorer_app.ai_state["calls"]) == 1
    async with explorer_app.session() as session:
        refreshed = await session.get(Exploration, exploration.id)
        assert refreshed.status == "completed"
        assert any("token budget" in error for error in refreshed.stats.get("errors", []))


async def test_synthesize_self_heals_invalid_json(explorer_app) -> None:
    application = await _create_app(explorer_app)
    snapshot = {"url": "http://target.test/", "title": "x"}
    exploration, task_id = await _seed_exploration_with_snapshots(
        explorer_app,
        application,
        pages=[{"url": "http://target.test/", "snapshot": snapshot}],
    )
    # first reply is garbage, second is valid -> self-healing retry
    explorer_app.ai_handler_state["responses"] = ["not json at all", PAGE_ANALYSIS]
    settings = explorer_app.app.state.settings
    async with explorer_app.session_factory() as session:
        task = await session.get(RunnerTask, task_id)
        await explorer.synthesize_exploration(
            session_factory=explorer_app.session_factory,
            artifact_root=settings.artifact_dir,
            settings=settings,
            task_id=task_id,
            summary=task.summary or {},
        )
    async with explorer_app.session() as session:
        refreshed = await session.get(Exploration, exploration.id)
        assert refreshed.status == "completed"
        assert refreshed.stats["pages"] == 1
        errors = refreshed.stats.get("errors") or []
        assert any("parseable JSON" in error for error in errors)
        assert len(explorer_app.ai_state["calls"]) == 2


async def test_synthesize_ai_not_configured(explorer_app) -> None:
    application = await _create_app(explorer_app)
    exploration, task_id = await _seed_exploration_with_snapshots(
        explorer_app, application, pages=[]
    )
    settings = explorer_app.app.state.settings.model_copy(
        update={"ai_api_key": None, "ai_model": None}
    )
    async with explorer_app.session_factory() as session:
        await explorer.synthesize_exploration(
            session_factory=explorer_app.session_factory,
            artifact_root=settings.artifact_dir,
            settings=settings,
            task_id=task_id,
            summary={"pages": []},
        )
    async with explorer_app.session() as session:
        refreshed = await session.get(Exploration, exploration.id)
        assert refreshed.status == "failed"
        assert "ATP_AI_API_KEY" in (refreshed.stats or {}).get("error", "")


async def test_synthesize_skips_cancelled(explorer_app) -> None:
    application = await _create_app(explorer_app)
    exploration, task_id = await _seed_exploration_with_snapshots(
        explorer_app, application, pages=[]
    )
    async with explorer_app.session() as session:
        refreshed = await session.get(Exploration, exploration.id)
        refreshed.status = "cancelled"
        await session.commit()
    settings = explorer_app.app.state.settings
    async with explorer_app.session_factory() as session:
        await explorer.synthesize_exploration(
            session_factory=explorer_app.session_factory,
            artifact_root=settings.artifact_dir,
            settings=settings,
            task_id=task_id,
            summary={"pages": []},
        )
    async with explorer_app.session() as session:
        refreshed = await session.get(Exploration, exploration.id)
        assert refreshed.status == "cancelled"  # untouched


async def test_sse_events_stream_reports_progress(explorer_app) -> None:
    application = await _create_app(explorer_app)
    create = await explorer_app.client.post(
        f"/api/v1/applications/{application.id}/explorations",
        json={},
        headers=explorer_app.headers,
    )
    exploration_id = create.json()["exploration"]["id"]

    events: list[dict[str, Any]] = []
    stream = explorer.sse_exploration_events(
        explorer_app.session_factory,
        uuid.UUID(exploration_id),
        poll_interval=0.05,
        max_seconds=2.0,
    )
    async for chunk in stream:
        events.append(json.loads(chunk.removeprefix("data: ")))
        if events[0]["type"] == "done":
            break
    assert events[0]["type"] == "progress"
    assert events[0]["status"] == "queued"


# ---------------------------------------------------------------- scenarios


async def test_generate_end_to_end_with_mock_provider(explorer_app) -> None:
    application = await _create_app(explorer_app)
    # completed exploration with an app map
    async with explorer_app.session() as session:
        exploration = Exploration(
            application_id=application.id,
            status="completed",
            ai_model=AI_MODEL,
            config={"start_url": "http://target.test/login"},
            stats={},
        )
        session.add(exploration)
        await session.flush()
        page = Page(exploration_id=exploration.id, url="http://target.test/login")
        session.add(page)
        await session.flush()
        feature = Feature(
            exploration_id=exploration.id,
            page_id=page.id,
            name="login form",
            kind="form",
            location={"selector": "#login-submit"},
            description="Login",
        )
        session.add(feature)
        await session.commit()
        exploration_id = exploration.id

    generate = await explorer_app.client.post(
        f"/api/v1/applications/{application.id}/scenarios/generate",
        json={"exploration_id": str(exploration_id)},
        headers=explorer_app.headers,
    )
    assert generate.status_code == 202
    task_id = generate.json()["task_id"]

    # runner leases + completes the generation task via the service hook
    async with explorer_app.session_factory() as session:
        task = await session.get(RunnerTask, uuid.UUID(task_id))
        summary = await generator.generate_for_task(
            session=session,
            settings=explorer_app.app.state.settings,
            task_id=task.id,
            task=task,
        )
    assert summary["created"]
    assert len(summary["created"]) == 2

    listed = await explorer_app.client.get(
        f"/api/v1/applications/{application.id}/scenarios", headers=explorer_app.headers
    )
    assert listed.status_code == 200
    body = listed.json()
    assert body["total"] == 2
    titles = {item["title"] for item in body["items"]}
    assert titles == {"Login with valid credentials", "Login shows an error for a bad password"}
    for item in body["items"]:
        assert item["status"] == "draft"
        assert item["selected"] is False
        # steps came back through the shared schema validation
        assert item["steps"][0]["action"] == "goto"

    detail = await explorer_app.client.get(
        f"/api/v1/scenarios/{body['items'][0]['id']}", headers=explorer_app.headers
    )
    assert detail.status_code == 200


async def test_generation_requires_completed_exploration(explorer_app) -> None:
    application = await _create_app(explorer_app)
    async with explorer_app.session() as session:
        exploration = Exploration(
            application_id=application.id, status="running", config={}, stats={}
        )
        session.add(exploration)
        await session.commit()
        exploration_id = exploration.id
    response = await explorer_app.client.post(
        f"/api/v1/applications/{application.id}/scenarios/generate",
        json={"exploration_id": str(exploration_id)},
        headers=explorer_app.headers,
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "exploration_not_completed"


async def test_generation_dedupes_existing(explorer_app) -> None:
    application = await _create_app(explorer_app)
    async with explorer_app.session() as session:
        exploration = Exploration(
            application_id=application.id, status="completed", config={}, stats={}
        )
        session.add(exploration)
        await session.flush()
        duplicate = Scenario(
            application_id=application.id,
            title="Login with valid credentials",
            category="smoke",
            priority="P0",
            status="draft",
            steps=[{"action": "goto", "url": "http://target.test/login"}],
        )
        session.add(duplicate)
        await session.commit()
        exploration_id = exploration.id

    async with explorer_app.session_factory() as session:
        result = await generator.generate_scenarios(
            session=session,
            settings=explorer_app.app.state.settings,
            exploration_id=exploration_id,
        )
    assert len(result.created) == 1
    assert result.created[0].title != "Login with valid credentials"
    assert any(
        item.get("reason", "").startswith("duplicate") for item in result.quarantined
    )


async def test_generation_self_heals_invalid_steps(explorer_app) -> None:
    application = await _create_app(explorer_app)
    async with explorer_app.session() as session:
        exploration = Exploration(
            application_id=application.id, status="completed", config={}, stats={}
        )
        session.add(exploration)
        await session.commit()
        exploration_id = exploration.id

    # first batch has an unknown action; the repair reply is valid
    bad_batch = {
        "scenarios": [
            {
                "title": "broken",
                "steps": [{"action": "goto"}, {"action": "teleport", "selector": "#x"}],
            }
        ]
    }
    explorer_app.ai_handler_state["responses"] = [bad_batch, SCENARIO_BATCH]
    async with explorer_app.session_factory() as session:
        result = await generator.generate_scenarios(
            session=session,
            settings=explorer_app.app.state.settings,
            exploration_id=exploration_id,
        )
    assert len(result.created) == 2  # the repaired batch persisted
    assert len(explorer_app.ai_state["calls"]) == 2


async def test_generation_quarantines_after_retries(explorer_app) -> None:
    application = await _create_app(explorer_app)
    async with explorer_app.session() as session:
        exploration = Exploration(
            application_id=application.id, status="completed", config={}, stats={}
        )
        session.add(exploration)
        await session.commit()
        exploration_id = exploration.id

    explorer_app.ai_handler_state["responses"] = ["nope", "still nope"]
    async with explorer_app.session_factory() as session:
        with pytest.raises(generator.GeneratorError) as excinfo:
            await generator.generate_scenarios(
                session=session,
                settings=explorer_app.app.state.settings,
                exploration_id=exploration_id,
            )
    assert excinfo.value.code == "generation_failed"


async def test_generation_cancelled(explorer_app) -> None:
    application = await _create_app(explorer_app)
    async with explorer_app.session() as session:
        exploration = Exploration(
            application_id=application.id, status="completed", config={}, stats={}
        )
        session.add(exploration)
        await session.commit()
        exploration_id = exploration.id

    signal = asyncio.Event()
    signal.set()
    async with explorer_app.session_factory() as session:
        with pytest.raises(generator.GeneratorError) as excinfo:
            await generator.generate_scenarios(
                session=session,
                settings=explorer_app.app.state.settings,
                exploration_id=exploration_id,
                cancel_signal=signal,
            )
    assert excinfo.value.code == "generation_cancelled"


# ------------------------------------------------------- selection manager


async def test_scenario_lifecycle_and_selection(explorer_app) -> None:
    application = await _create_app(explorer_app)
    async with explorer_app.session() as session:
        first = Scenario(
            application_id=application.id, title="one", category="smoke", status="draft"
        )
        second = Scenario(
            application_id=application.id, title="two", category="smoke", status="draft"
        )
        session.add_all([first, second])
        await session.commit()
        first_id, second_id = first.id, second.id

    approve = await explorer_app.client.post(
        f"/api/v1/scenarios/{first_id}/approve", headers=explorer_app.headers
    )
    assert approve.status_code == 200
    assert approve.json()["status"] == "approved"

    # archived scenarios cannot be approved again... wait: archived -> draft only
    archive = await explorer_app.client.delete(
        f"/api/v1/scenarios/{second_id}", headers=explorer_app.headers
    )
    assert archive.json()["status"] == "archived"

    # bulk select
    select = await explorer_app.client.post(
        f"/api/v1/applications/{application.id}/scenarios/select",
        json={"scenario_ids": [str(first_id)]},
        headers=explorer_app.headers,
    )
    assert select.status_code == 200
    assert select.json()["selected"] == 1

    # invalid status filter -> 422
    bad_filter = await explorer_app.client.get(
        f"/api/v1/applications/{application.id}/scenarios",
        params={"status": "nope"},
        headers=explorer_app.headers,
    )
    assert bad_filter.status_code == 422

    # PATCH with unknown action -> rejected (schema-level validation_error);
    # service-level invalid_steps stays reachable for direct callers.
    patch = await explorer_app.client.patch(
        f"/api/v1/scenarios/{first_id}",
        json={"steps": [{"action": "explode"}]},
        headers=explorer_app.headers,
    )
    assert patch.status_code == 422
    assert patch.json()["error"]["code"] == "validation_error"

    # valid patch works
    patch_ok = await explorer_app.client.patch(
        f"/api/v1/scenarios/{first_id}",
        json={"title": "renamed", "steps": [{"action": "goto", "url": "http://x/"}]},
        headers=explorer_app.headers,
    )
    assert patch_ok.status_code == 200
    assert patch_ok.json()["title"] == "renamed"


async def test_scenario_filters(explorer_app) -> None:
    application = await _create_app(explorer_app)
    async with explorer_app.session() as session:
        session.add_all(
            [
                Scenario(
                    application_id=application.id,
                    title="a",
                    category="smoke",
                    status="approved",
                    selected=True,
                ),
                Scenario(
                    application_id=application.id,
                    title="b",
                    category="edge_case",
                    status="draft",
                ),
            ]
        )
        await session.commit()
    approved = await explorer_app.client.get(
        f"/api/v1/applications/{application.id}/scenarios",
        params={"status": "approved"},
        headers=explorer_app.headers,
    )
    assert approved.json()["total"] == 1
    selected = await explorer_app.client.get(
        f"/api/v1/applications/{application.id}/scenarios",
        params={"selected": "true"},
        headers=explorer_app.headers,
    )
    assert selected.json()["total"] == 1
    edge = await explorer_app.client.get(
        f"/api/v1/applications/{application.id}/scenarios",
        params={"category": "edge_case"},
        headers=explorer_app.headers,
    )
    assert edge.json()["total"] == 1


# ------------------------------------------------------------- task surface


async def test_generation_task_status_and_cancel(explorer_app) -> None:
    application = await _create_app(explorer_app)
    async with explorer_app.session() as session:
        exploration = Exploration(
            application_id=application.id, status="completed", config={}, stats={}
        )
        session.add(exploration)
        await session.flush()
        task = await runner_queue.enqueue_task(
            session,
            kind="generate_scenarios",
            application_id=application.id,
            payload={"exploration_id": str(exploration.id)},
        )
        await session.commit()
        task_id = str(task.id)

    status = await explorer_app.client.get(
        f"/api/v1/scenarios/tasks/{task_id}", headers=explorer_app.headers
    )
    assert status.status_code == 200
    assert status.json()["status"] == "pending"

    cancel = await explorer_app.client.post(
        f"/api/v1/scenarios/tasks/{task_id}/cancel", headers=explorer_app.headers
    )
    assert cancel.status_code == 200
    assert cancel.json()["status"] == "cancelled"

    # unknown task -> 404
    missing = await explorer_app.client.get(
        f"/api/v1/scenarios/tasks/{uuid.uuid4()}", headers=explorer_app.headers
    )
    assert missing.status_code == 404


async def test_lease_marks_exploration_running(explorer_app) -> None:
    application = await _create_app(explorer_app)
    create = await explorer_app.client.post(
        f"/api/v1/applications/{application.id}/explorations",
        json={},
        headers=explorer_app.headers,
    )
    exploration_id = create.json()["exploration"]["id"]
    lease = await explorer_app.client.post(
        "/api/v1/runner/tasks/lease",
        json={"runner_id": "r1", "capabilities": ["explore"]},
        headers={"X-Runner-Token": "runner-token"},
    )
    assert lease.status_code == 200
    leased = lease.json()
    assert leased["kind"] == "explore"
    assert "credential" not in leased["payload"]  # no credential configured
    async with explorer_app.session() as session:
        exploration = await session.get(Exploration, uuid.UUID(exploration_id))
        assert exploration.status == "running"
        assert exploration.started_at is not None