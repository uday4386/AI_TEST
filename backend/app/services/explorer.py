"""Exploration pipeline service (module 4, milestone 5).

Pipeline:

1. ``start_exploration`` validates the config (URL policy + app scope +
   budgets), creates the ``Exploration`` row and queues a ``explore`` task
   for a runner.
2. The runner crawls within scope, uploads one DOM-snapshot artifact per
   page and completes with a page list (see ``app/runner/tasks.py``).
3. ``synthesize_exploration`` (run as a FastAPI background task when the
   explore task completes) analyses each snapshot with the versioned
   explorer prompt, validates the strict-JSON output (bounded self-healing
   via the repair prompt) and persists the app map (``pages`` +
   ``features``) plus token-usage stats.

Guardrails (docs/SECURITY.md §5, docs/ARCHITECTURE.md §10): snapshots never
contain input values; page/token budgets come from the exploration config;
a cancelled exploration is never synthesized.
"""

from __future__ import annotations

import asyncio
import json
import logging
import uuid
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.db.base import utcnow
from app.models import Artifact, AuthProfile, Exploration, Feature, Page, RunnerTask
from app.services import runner_queue
from app.services.ai.client import (
    AIChatResult,
    AIClient,
    AIConfigError,
    AIProviderError,
    AIUsage,
    extract_json,
)
from app.services.ai.prompts import (
    EXPLORER_SYSTEM_V1,
    PROMPT_VERSIONS,
    render_explorer_user_v1,
    render_repair_user_v1,
)
from app.services.ai.schemas import AIPageAnalysis
from app.services.artifact_store import resolve_path
from app.services.url_policy import is_in_scope, validate_target_url

logger = logging.getLogger(__name__)

TERMINAL_STATUSES = frozenset({"completed", "failed", "cancelled"})

DEFAULT_CONFIG: dict[str, Any] = {
    "max_pages": 25,
    "depth": 3,
    "max_tokens": 200_000,
    "path_filters": [],
}


class ExplorationConfigError(Exception):
    """Invalid exploration config (bad URL, scope violation, bad budgets)."""


async def normalize_config(
    session: AsyncSession, *, application: Any, raw: dict[str, Any] | None
) -> dict[str, Any]:
    """Validate + bound an exploration config against the application."""
    raw = raw or {}
    known = {"start_url", "max_pages", "depth", "max_tokens", "path_filters", "auth_profile_id"}
    unknown = set(raw) - known
    if unknown:
        raise ExplorationConfigError(f"unknown config keys: {sorted(unknown)}")

    start_url = str(raw.get("start_url") or application.base_url).strip()
    try:
        validate_target_url(start_url)
    except Exception as exc:  # noqa: BLE001 - policy raises its own type
        raise ExplorationConfigError(str(exc)) from exc
    if not is_in_scope(start_url, application.scope, base_url=application.base_url):
        raise ExplorationConfigError(
            f"start_url {start_url!r} is outside the application scope"
        )

    def _bounded_int(key: str, low: int, high: int) -> int:
        value = raw.get(key, DEFAULT_CONFIG[key])
        if not isinstance(value, int) or isinstance(value, bool):
            raise ExplorationConfigError(f"{key} must be an integer")
        if not low <= value <= high:
            raise ExplorationConfigError(f"{key} must be between {low} and {high}")
        return value

    path_filters = raw.get("path_filters", [])
    if not isinstance(path_filters, list) or len(path_filters) > 20:
        raise ExplorationConfigError("path_filters must be a list of at most 20 entries")
    for entry in path_filters:
        if not isinstance(entry, str) or not entry.startswith("/") or len(entry) > 200:
            raise ExplorationConfigError(
                "path_filters entries must be absolute paths starting with '/'"
            )

    auth_profile_id = raw.get("auth_profile_id")
    if auth_profile_id is not None:
        try:
            auth_profile_id = str(uuid.UUID(str(auth_profile_id)))
        except ValueError as exc:
            raise ExplorationConfigError("auth_profile_id must be a uuid") from exc
        profile = await session.get(AuthProfile, uuid.UUID(auth_profile_id))
        if profile is None or profile.application_id != application.id:
            raise ExplorationConfigError(
                f"auth profile {auth_profile_id} does not exist for this application"
            )

    return {
        "start_url": start_url,
        "max_pages": _bounded_int("max_pages", 1, 200),
        "depth": _bounded_int("depth", 0, 6),
        "max_tokens": _bounded_int("max_tokens", 1_000, 5_000_000),
        "path_filters": list(path_filters),
        "auth_profile_id": auth_profile_id,
    }


async def start_exploration(
    session: AsyncSession,
    *,
    application: Any,
    config: dict[str, Any] | None,
    ai_model: str | None,
) -> tuple[Exploration, RunnerTask]:
    """Create the exploration + queue its runner task."""
    normalized = await normalize_config(session, application=application, raw=config)
    exploration_id = uuid.uuid4()
    task = await runner_queue.enqueue_task(
        session,
        kind="explore",
        application_id=application.id,
        payload={
            "exploration_id": str(exploration_id),
            **normalized,
        },
    )
    exploration = Exploration(
        id=exploration_id,
        application_id=application.id,
        status="queued",
        ai_model=ai_model,
        config={**normalized, "task_id": str(task.id)},
        stats={},
    )
    session.add(exploration)
    # Login context for authenticated exploration rides in the task payload.
    if normalized["auth_profile_id"]:
        profile = await session.get(AuthProfile, uuid.UUID(normalized["auth_profile_id"]))
        if profile is not None:
            task.payload.update(
                {
                    "login_url": profile.login_url,
                    "login_method": profile.method,
                    "login_config": profile.config,
                }
            )
            if profile.credential_id is not None:
                task.payload["credential_id"] = str(profile.credential_id)
            await session.commit()
    await session.commit()
    logger.info(
        "exploration %s queued for application %s (task %s)",
        exploration_id,
        application.id,
        task.id,
    )
    return exploration, task


async def mark_running_for_task(session: AsyncSession, task: RunnerTask) -> None:
    """Hook after a lease: exploration queued -> running."""
    if task.kind != "explore":
        return
    exploration_id = task.payload.get("exploration_id")
    if not exploration_id:
        return
    exploration = await session.get(Exploration, uuid.UUID(str(exploration_id)))
    if exploration is not None and exploration.status == "queued":
        exploration.status = "running"
        exploration.started_at = utcnow()
        await session.commit()


async def mark_failed_for_task(session: AsyncSession, task: RunnerTask, error: str) -> None:
    """Hook when an explore task ends in final ``failed`` status."""
    if task.kind != "explore":
        return
    exploration_id = task.payload.get("exploration_id")
    if not exploration_id:
        return
    exploration = await session.get(Exploration, uuid.UUID(str(exploration_id)))
    if exploration is not None and exploration.status not in TERMINAL_STATUSES:
        exploration.status = "failed"
        exploration.finished_at = utcnow()
        exploration.stats = {**(exploration.stats or {}), "error": error[:2000]}
        await session.commit()


# ---------------------------------------------------------------- synthesis


async def _analyze_page(
    client: AIClient,
    snapshot: dict[str, Any],
    *,
    max_retries: int,
    cancel_signal: Any | None = None,
) -> tuple[AIPageAnalysis | None, AIUsage, list[str], str]:
    """One page analysis with bounded self-healing.

    Returns ``(analysis_or_none, usage, errors, raw_last)``. A cancelled
    exploration (``cancel_signal`` set) ends the loop immediately.
    """
    usage = AIUsage()
    errors: list[str] = []
    messages: list[dict[str, str]] = [
        {"role": "system", "content": EXPLORER_SYSTEM_V1},
        {"role": "user", "content": render_explorer_user_v1(snapshot)},
    ]
    last_raw = ""
    for attempt in range(max_retries + 1):
        if cancel_signal is not None and cancel_signal.is_set():
            errors.append("cancelled")
            return None, usage, errors, last_raw
        result: AIChatResult = await client.chat(
            messages, temperature=0.1, max_tokens=1200, signal=cancel_signal
        )
        usage = usage.merged(result.usage)
        last_raw = result.content
        parsed = extract_json(result.content)
        if parsed is None:
            errors.append("response did not contain parseable JSON")
        else:
            try:
                analysis = AIPageAnalysis.model_validate(parsed)
                return analysis, usage, errors, last_raw
            except ValidationError as exc:
                errors.extend(
                    f"{'.'.join(str(part) for part in item['loc'])}: {item['msg']}"
                    for item in exc.errors()[:10]
                )
        if attempt < max_retries:
            messages = messages + [
                {"role": "assistant", "content": last_raw},
                {
                    "role": "user",
                    "content": render_repair_user_v1(
                        last_raw, errors, render_explorer_user_v1(snapshot)
                    ),
                },
            ]
    return None, usage, errors, last_raw


async def synthesize_exploration(
    *,
    session_factory: async_sessionmaker[AsyncSession],
    artifact_root: Path,
    settings: Settings,
    task_id: uuid.UUID,
    summary: dict[str, Any],
    cancel_signal: asyncio.Event | None = None,
) -> None:
    """Persist the app map from a completed explore task (background).

    ``cancel_signal`` (from :mod:`app.services.ai.cancellation`) lets the
    cancel endpoint interrupt a running synthesis loop.
    """
    async with session_factory() as session:
        task = await session.get(RunnerTask, task_id)
        if task is None:
            return
        exploration_id = task.payload.get("exploration_id")
        if not exploration_id:
            return
        exploration = await session.get(Exploration, uuid.UUID(str(exploration_id)))
        if exploration is None or exploration.status == "cancelled":
            return
        exploration_id = uuid.UUID(str(exploration_id))

        try:
            client = AIClient.from_settings(settings)
        except AIConfigError as exc:
            exploration.status = "failed"
            exploration.finished_at = utcnow()
            exploration.stats = {**(exploration.stats or {}), "error": str(exc)}
            await session.commit()
            return

        config = exploration.config or {}
        max_tokens = int(config.get("max_tokens") or DEFAULT_CONFIG["max_tokens"])
        usage = AIUsage()
        errors: list[str] = []
        page_rows: list[Page] = []
        url_to_id: dict[str, uuid.UUID] = {}
        feature_count = 0

        for entry in summary.get("pages") or []:
            if cancel_signal is not None and cancel_signal.is_set():
                break
            url = str(entry.get("url") or "")
            page = Page(
                exploration_id=exploration.id,
                url=url[:2048],
                title=(entry.get("title") or None),
            )
            from_url = entry.get("from_url")
            if from_url and from_url in url_to_id:
                page.discovered_from_id = url_to_id[from_url]
            snapshot_id = entry.get("snapshot_artifact_id")
            snapshot: dict[str, Any] | None = None
            if snapshot_id:
                artifact = await session.get(Artifact, uuid.UUID(str(snapshot_id)))
                if artifact is not None:
                    page.dom_snapshot_path = str(artifact.path)
                    try:
                        path = resolve_path(artifact_root, artifact.path)
                        snapshot = json.loads(path.read_text())
                    except (OSError, ValueError) as exc:
                        errors.append(f"{url}: snapshot unreadable: {exc}")
            session.add(page)
            page_rows.append(page)
            await session.flush()  # assigns the uuid default
            url_to_id[url] = page.id

            if usage.total_tokens >= max_tokens:
                errors.append(f"{url}: token budget exhausted; AI analysis skipped")
                continue
            if snapshot is None:
                errors.append(f"{url}: no snapshot available; AI analysis skipped")
                continue
            try:
                analysis, page_usage, page_errors, _ = await _analyze_page(
                    client, snapshot, max_retries=settings.ai_max_retries
                )
            except AIProviderError as exc:
                errors.append(f"{url}: provider error: {exc.message}")
                exploration.status = "failed"
                exploration.finished_at = utcnow()
                exploration.stats = {
                    **(exploration.stats or {}),
                    "error": exc.message,
                    "pages_persisted": len(page_rows),
                    "tokens": _usage_dict(usage.merged(page_usage)),
                }
                await session.commit()
                return
            usage = usage.merged(page_usage)
            errors.extend(f"{url}: {item}" for item in page_errors)
            if analysis is None:
                if cancel_signal is not None and cancel_signal.is_set():
                    break
                continue
            # the model's title wins when present (it normalises/cleans it)
            if analysis.title:
                page.title = analysis.title[:500]
            for feature in analysis.features:
                session.add(
                    Feature(
                        exploration_id=exploration.id,
                        page_id=page.id,
                        name=feature.name[:200],
                        kind=feature.kind,
                        location=feature.location.model_dump(exclude_none=True)
                        if feature.location
                        else None,
                        description=feature.description,
                    )
                )
                feature_count += 1

        exploration.status = "completed"
        exploration.finished_at = utcnow()
        exploration.stats = {
            **(exploration.stats or {}),
            "pages": len(page_rows),
            "features": feature_count,
            "ai_calls": 1 if page_rows else 0,
            "tokens": _usage_dict(usage),
            "prompt_versions": PROMPT_VERSIONS,
            "ai_model": client.model,
            "errors": errors[:50],
        }
        await session.commit()
        logger.info(
            "exploration %s synthesized: %d pages, %d features",
            exploration.id,
            len(page_rows),
            feature_count,
        )


def _usage_dict(usage: AIUsage) -> dict[str, int]:
    return {
        "prompt_tokens": usage.prompt_tokens,
        "completion_tokens": usage.completion_tokens,
        "total_tokens": usage.total_tokens,
    }


# ------------------------------------------------------------------- SSE


async def sse_exploration_events(
    session_factory: async_sessionmaker[AsyncSession],
    exploration_id: uuid.UUID,
    *,
    poll_interval: float = 1.0,
    max_seconds: float = 1800.0,
) -> AsyncIterator[str]:
    """Yield Server-Sent Events while an exploration progresses.

    Polls the database (single-user local tool; no bus needed) and emits an
    event whenever the page/feature counts, status or token usage change.
    Terminates on a terminal status or after ``max_seconds``.
    """

    elapsed = 0.0
    last_state: tuple | None = None
    while elapsed <= max_seconds:
        async with session_factory() as session:
            exploration = await session.get(Exploration, exploration_id)
            if exploration is None:
                yield _sse_event({"type": "error", "message": "exploration not found"})
                return
            page_count = len(
                (
                    await session.scalars(
                        select(Page).where(Page.exploration_id == exploration_id)
                    )
                ).all()
            )
            feature_count = len(
                (
                    await session.scalars(
                        select(Feature).where(Feature.exploration_id == exploration_id)
                    )
                ).all()
            )
            tokens = int(
                ((exploration.stats or {}).get("tokens") or {}).get("total_tokens") or 0
            )
        state = (exploration.status, page_count, feature_count, tokens)
        if state != last_state:
            last_state = state
            yield _sse_event(
                {
                    "type": "progress",
                    "status": exploration.status,
                    "pages": page_count,
                    "features": feature_count,
                    "total_tokens": tokens,
                }
            )
        if exploration.status in TERMINAL_STATUSES:
            yield _sse_event({"type": "done", "status": exploration.status})
            return
        await asyncio.sleep(poll_interval)
        elapsed += poll_interval
    yield _sse_event({"type": "timeout", "message": "event stream window closed"})


def _sse_event(data: dict[str, Any]) -> str:
    return f"data: {json.dumps(data)}\n\n"