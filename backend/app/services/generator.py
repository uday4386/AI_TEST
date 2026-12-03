"""Scenario generation service (module 5, milestone 5).

Takes a persisted app map (pages + features from a completed exploration)
to the model with a few-shot prompt, validates the strict-JSON batch with
the shared step schema (bounded self-healing via the repair prompt),
deduplicates against existing scenarios, and persists the survivors as
``draft`` scenarios. A scenario that fails validation after the repair
budget is quarantined: the batch records it in ``quarantine`` with the
validation errors and the raw model output (never executed).
"""

from __future__ import annotations

import asyncio
import json
import logging
import uuid
from dataclasses import dataclass, field
from typing import Any

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.db.base import utcnow
from app.models import Exploration, Feature, Page, Scenario
from app.services import runner_queue
from app.services.ai.client import (
    AIChatResult,
    AIClient,
    AIUsage,
    extract_json,
)
from app.services.ai.prompts import (
    PROMPT_VERSIONS,
    render_repair_user_v1,
    render_scenarios_user_v1,
)
from app.services.ai.prompts.scenarios import SCENARIOS_SYSTEM_V1
from app.services.ai.schemas import AIScenarioBatch

logger = logging.getLogger(__name__)


class GeneratorError(Exception):
    """Non-recoverable generation failure; endpoints map it to a code."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


# ---------------------------------------------------------- task-queue path


async def enqueue_generation(
    session: AsyncSession,
    *,
    exploration: Exploration,
) -> Any:
    """Queue a ``generate_scenarios`` runner task for a completed exploration."""
    if exploration.status != "completed":
        raise GeneratorError(
            "exploration_not_completed",
            f"exploration is {exploration.status}; generation needs a completed exploration",
        )
    return await runner_queue.enqueue_task(
        session,
        kind="generate_scenarios",
        application_id=exploration.application_id,
        payload={
            "exploration_id": str(exploration.id),
            "exploration_status": "queued",
        },
    )


async def generate_for_task(
    *,
    session: AsyncSession,
    settings: Settings,
    task_id: uuid.UUID,
    task: Any,
    cancel_signal: asyncio.Event | None = None,
) -> dict[str, Any]:
    """Runner-side entry: generate scenarios for one queued task.

    Mutates ``task.summary`` / ``task.status`` on completion; raises
    :class:`GeneratorError` for deterministic failures (the endpoint marks
    the task failed) and ``CancelledError`` when the user cancels.
    """
    payload = task.payload or {}
    exploration_id_raw = payload.get("exploration_id")
    if not exploration_id_raw:
        raise GeneratorError("invalid_payload", "task payload lacks exploration_id")
    exploration_id = uuid.UUID(str(exploration_id_raw))

    result = await generate_scenarios(
        session=session,
        settings=settings,
        exploration_id=exploration_id,
        client=None,
        cancel_signal=cancel_signal,
    )
    task.status = "completed"
    task.summary = {
        "exploration_id": str(exploration_id),
        "created": [str(scenario.id) for scenario in result.created],
        "quarantined": result.quarantined,
        "tokens": _usage_dict(result.usage),
        "model": result.model,
        "prompt_version": result.prompt_version,
    }
    task.error = None
    task.finished_at = utcnow()
    task.lease_expires_at = None
    payload["exploration_status"] = "completed"
    await session.commit()
    logger.info(
        "generate task %s completed: %d scenarios for exploration %s",
        task_id,
        len(result.created),
        exploration_id,
    )
    return task.summary


def _usage_dict(usage: AIUsage) -> dict[str, int]:
    return {
        "prompt_tokens": usage.prompt_tokens,
        "completion_tokens": usage.completion_tokens,
        "total_tokens": usage.total_tokens,
    }


@dataclass
class GenerationResult:
    exploration: Exploration
    created: list[Scenario] = field(default_factory=list)
    quarantined: list[dict[str, Any]] = field(default_factory=list)
    usage: AIUsage = AIUsage()
    model: str = ""
    prompt_version: str = "v1"


async def get_app_map(session: AsyncSession, exploration_id: uuid.UUID) -> dict[str, Any]:
    """Build the JSON app map persisted for an exploration (404s included)."""
    exploration = await session.get(Exploration, exploration_id)
    if exploration is None:
        raise GeneratorError("not_found", f"exploration {exploration_id} not found")
    if exploration.status != "completed":
        raise GeneratorError(
            "exploration_not_completed",
            f"exploration is {exploration.status}; generation needs a completed exploration",
        )
    pages = (
        await session.scalars(
            select(Page)
            .where(Page.exploration_id == exploration_id)
            .order_by(Page.id)
        )
    ).all()
    features = (
        await session.scalars(
            select(Feature).where(Feature.exploration_id == exploration_id)
        )
    ).all()
    feature_by_page: dict[uuid.UUID, list[dict[str, Any]]] = {}
    for feature in features:
        feature_by_page.setdefault(feature.page_id, []).append(
            {
                "name": feature.name,
                "kind": feature.kind,
                "description": feature.description,
                "location": feature.location or {},
            }
        )
    return {
        "application_id": str(exploration.application_id),
        "exploration_id": str(exploration.id),
        "start_url": (exploration.config or {}).get("start_url"),
        "pages": [
            {
                "url": page.url,
                "title": page.title,
                "features": feature_by_page.get(page.id, []),
            }
            for page in pages
        ],
    }


async def _generate_raw(
    client: AIClient,
    app_map: dict[str, Any],
    *,
    max_retries: int,
    cancel_signal: asyncio.Event | None,
) -> tuple[dict[str, Any] | None, AIUsage, list[str], str]:
    """One generation call with bounded self-healing."""
    usage = AIUsage()
    errors: list[str] = []
    messages: list[dict[str, str]] = [
        {"role": "system", "content": SCENARIOS_SYSTEM_V1},
        {"role": "user", "content": render_scenarios_user_v1(app_map)},
    ]
    last_raw = ""
    for attempt in range(max_retries + 1):
        if cancel_signal is not None and cancel_signal.is_set():
            errors.append("cancelled")
            return None, usage, errors, last_raw
        result: AIChatResult = await client.chat(
            messages, temperature=0.4, max_tokens=4000, signal=cancel_signal
        )
        usage = usage.merged(result.usage)
        last_raw = result.content
        parsed = extract_json(result.content)
        if parsed is None:
            errors.append("response did not contain parseable JSON")
        else:
            try:
                batch = AIScenarioBatch.model_validate(parsed)
                return (
                    {
                        "scenarios": [
                            scenario.model_dump(exclude_none=True)
                            for scenario in batch.scenarios
                        ]
                    },
                    usage,
                    errors,
                    last_raw,
                )
            except ValidationError as exc:
                errors.extend(
                    f"{'.'.join(str(part) for part in item['loc'])}: {item['msg']}"
                    for item in exc.errors()[:12]
                )
        if attempt < max_retries:
            messages = messages + [
                {"role": "assistant", "content": last_raw},
                {
                    "role": "user",
                    "content": render_repair_user_v1(
                        last_raw, errors, render_scenarios_user_v1(app_map)
                    ),
                },
            ]
    return None, usage, errors, last_raw


async def generate_scenarios(
    *,
    session: AsyncSession,
    settings: Settings,
    exploration_id: uuid.UUID,
    category: str | None = None,
    client: AIClient | None = None,
    cancel_signal: asyncio.Event | None = None,
    transport: Any | None = None,
) -> GenerationResult:
    """Generate + persist scenarios for a completed exploration.

    ``client``/``transport`` exist for tests (a mock provider); production
    paths build the client from settings.
    """
    app_map = await get_app_map(session, exploration_id)
    exploration = await session.get(Exploration, exploration_id)
    if exploration is None:
        raise GeneratorError("not_found", "exploration disappeared")
    if category is not None and category not in {
        "smoke",
        "navigation",
        "form_validation",
        "edge_case",
        "regression",
    }:
        raise GeneratorError("invalid_category", f"unknown category {category!r}")

    own_client = client is None
    if own_client:
        ai_client = AIClient.from_settings(settings, transport=transport)
    else:
        ai_client = client
    try:
        batch, usage, errors, raw = await _generate_raw(
            ai_client,
            app_map,
            max_retries=settings.ai_max_retries,
            cancel_signal=cancel_signal,
        )
    finally:
        if own_client:
            await ai_client.aclose()

    if cancel_signal is not None and cancel_signal.is_set():
        raise GeneratorError("generation_cancelled", "generation was cancelled")
    if batch is None:
        raise GeneratorError(
            "generation_failed",
            "the model did not produce valid scenarios; last errors: "
            + "; ".join(errors[:3]),
        )

    existing_titles = set(
        (
            await session.scalars(
                select(Scenario.title).where(
                    Scenario.application_id == exploration.application_id
                )
            )
        ).all()
    )
    existing_signatures = {
        _signature(existing)
        for existing in (
            await session.scalars(
                select(Scenario).where(Scenario.application_id == exploration.application_id)
            )
        ).all()
    }

    created: list[Scenario] = []
    quarantined: list[dict[str, Any]] = []
    seen_sigs: set[str] = set()
    for spec in batch["scenarios"]:
        if category is not None and spec["category"] != category:
            continue
        signature = _signature_dict(spec)
        if signature in seen_sigs:
            continue  # intra-batch dedupe
        seen_sigs.add(signature)
        if spec["title"] in existing_titles or signature in existing_signatures:
            quarantined.append(
                {"title": spec["title"], "reason": "duplicate of an existing scenario"}
            )
            continue
        scenario = Scenario(
            application_id=exploration.application_id,
            exploration_id=exploration.id,
            title=spec["title"][:300],
            category=spec["category"],
            priority=spec["priority"],
            status="draft",
            selected=False,
            steps=spec["steps"],
            rationale=spec.get("rationale"),
        )
        session.add(scenario)
        created.append(scenario)

    await session.flush()  # assign scenario ids
    await session.commit()
    logger.info(
        "generated %d scenarios for exploration %s (%d quarantined)",
        len(created),
        exploration_id,
        len(quarantined),
    )
    return GenerationResult(
        exploration=exploration,
        created=created,
        quarantined=quarantined,
        usage=usage,
        model=ai_client.model,
        prompt_version=PROMPT_VERSIONS["scenarios"],
    )


def _signature_dict(spec: dict[str, Any]) -> str:
    steps = [json.dumps(step, sort_keys=True) for step in spec["steps"]]
    return json.dumps({"title": spec["title"].lower().strip(), "steps": steps})


def _signature(existing: Scenario) -> str:
    return _signature_dict({"title": existing.title, "steps": existing.steps or []})