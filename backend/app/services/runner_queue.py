"""Runner task queue service (module 3/7: browser execution).

Work queue between the backend API and standalone runner processes
(``python -m app.runner``). The lease protocol is specified in
docs/ARCHITECTURE.md §8:

* ``lease_next_task`` claims the oldest ``pending`` task with
  ``SELECT ... FOR UPDATE SKIP LOCKED`` (PostgreSQL; silently ignored on
  SQLite, where tests run single-process), marks it ``leased`` and sets
  ``lease_expires_at = now + lease_seconds``. Each claim increments
  ``attempts`` - one lease is one execution attempt.
* ``heartbeat`` extends the lease of every task owned by the runner.
* ``expire_stale_leases`` returns tasks whose lease lapsed to ``pending``;
  tasks that already reached ``max_attempts`` become ``failed``. Called
  opportunistically from heartbeat/lease so no background worker is needed.
* ``complete_task`` / ``fail_task`` finalise execution; a retryable failure
  re-queues the task unless the attempt budget is exhausted.

Step results streamed via ``record_progress`` are stored as
``step_results`` rows with ``task_id`` set (standalone tasks have no test
run; run-based steps arrive in M6).
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.db.base import utcnow
from app.models import RunnerTask, StepResult

logger = logging.getLogger(__name__)

#: Task kinds the queue accepts (module 3/7 + M5/M6 producers).
TASK_KINDS = frozenset(
    {
        "explore",
        "execute_run",
        "verify_login",
        "verify_connectivity",
        "scenario",
    }
)

#: Kinds the platform queues *for itself* (no runner needed): the backend
#: executes them as background tasks. They are rejected by ``lease_next_task``
#: (runners never see them) but accepted by :func:`enqueue_task`.
PLATFORM_TASK_KINDS = frozenset({"generate_scenarios"})


class TaskNotOwned(Exception):
    """Raised when a runner reports on a task it does not own."""


async def expire_stale_leases(
    session: AsyncSession, *, max_attempts: int, now: datetime | None = None
) -> int:
    """Return lapsed leases to the queue; fail tasks over the attempt budget.

    Returns the number of tasks swept. Safe to call frequently (it is a
    single indexed UPDATE); invoked from heartbeat/lease requests.
    """
    now = now or utcnow()
    stale = select(RunnerTask).where(
        RunnerTask.status.in_(["leased", "running"]),
        RunnerTask.lease_expires_at.is_not(None),
        RunnerTask.lease_expires_at < now,
    )
    tasks = (await session.scalars(stale)).all()
    if not tasks:
        return 0
    requeued = 0
    for task in tasks:
        if task.attempts >= max_attempts:
            task.status = "failed"
            task.error = (
                f"lease expired after {task.attempts} attempt(s); "
                "max attempts reached"
            )
            task.finished_at = now
            task.lease_expires_at = None
            logger.warning("task %s failed: lease expired, attempts exhausted", task.id)
        else:
            task.status = "pending"
            task.runner_id = None
            task.lease_expires_at = None
            requeued += 1
    await session.commit()
    if requeued:
        logger.info("requeued %d task(s) after lease expiry", requeued)
    return requeued


async def enqueue_task(
    session: AsyncSession,
    *,
    kind: str,
    application_id: uuid.UUID,
    payload: dict[str, Any] | None = None,
    run_id: uuid.UUID | None = None,
) -> RunnerTask:
    """Create a ``pending`` task (runner-leased, or platform-executed)."""
    if kind not in TASK_KINDS and kind not in PLATFORM_TASK_KINDS:
        raise AppError(422, "invalid_task_kind", f"unknown task kind {kind!r}")
    task = RunnerTask(
        kind=kind,
        application_id=application_id,
        payload=payload or {},
        run_id=run_id,
        status="pending",
    )
    session.add(task)
    await session.commit()
    logger.info("enqueued %s task %s (application=%s)", kind, task.id, application_id)
    return task


async def lease_next_task(
    session: AsyncSession,
    *,
    runner_id: str,
    lease_seconds: float,
    max_attempts: int,
) -> RunnerTask | None:
    """Claim the oldest claimable ``pending`` task, or ``None`` when idle.

    Tasks that already burned ``max_attempts`` attempts are failed on the
    spot rather than leased again.
    """
    await expire_stale_leases(session, max_attempts=max_attempts)

    stmt = (
        select(RunnerTask)
        .where(
            RunnerTask.status == "pending",
            RunnerTask.kind.notin_(PLATFORM_TASK_KINDS),
        )
        .order_by(RunnerTask.created_at, RunnerTask.id)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    task = await session.scalar(stmt)
    if task is None:
        return None
    if task.attempts >= max_attempts:  # pragma: no cover - swept above; defensive
        task.status = "failed"
        task.error = "max attempts reached"
        task.finished_at = utcnow()
        await session.commit()
        return None

    now = utcnow()
    task.status = "leased"
    task.runner_id = runner_id
    task.attempts += 1
    task.lease_expires_at = now + timedelta(seconds=lease_seconds)
    if task.started_at is None:
        task.started_at = now
    await session.commit()
    logger.info(
        "leased task %s (kind=%s, attempt=%d) to runner %s",
        task.id,
        task.kind,
        task.attempts,
        runner_id,
    )
    return task


async def heartbeat(
    session: AsyncSession,
    *,
    runner_id: str,
    lease_seconds: float,
    max_attempts: int,
) -> int:
    """Extend leases of all tasks owned by ``runner_id``; return count."""
    await expire_stale_leases(session, max_attempts=max_attempts)
    now = utcnow()
    result = await session.execute(
        update(RunnerTask)
        .where(
            RunnerTask.runner_id == runner_id,
            RunnerTask.status.in_(["leased", "running"]),
        )
        .values(lease_expires_at=now + timedelta(seconds=lease_seconds))
    )
    await session.commit()
    return int(result.rowcount or 0)


async def _owned_task(
    session: AsyncSession, *, task_id: uuid.UUID, runner_id: str
) -> RunnerTask:
    task = await session.get(RunnerTask, task_id)
    if task is None:
        raise AppError(404, "not_found", f"task {task_id} not found")
    if task.runner_id != runner_id or task.status not in ("leased", "running"):
        raise TaskNotOwned(
            f"task {task_id} is not leased to runner {runner_id!r} "
            f"(status={task.status!r})"
        )
    return task


async def record_progress(
    session: AsyncSession,
    *,
    task_id: uuid.UUID,
    runner_id: str,
    steps: list[dict[str, Any]],
    message: str | None = None,
) -> int:
    """Persist streamed step results for a running task.

    Steps are upserted by ``step_index`` so a retry of the same step (or a
    re-delivered progress batch after a network hiccup) does not duplicate
    rows. Returns the number of steps accepted.
    """
    task = await _owned_task(session, task_id=task_id, runner_id=runner_id)
    if task.status == "leased":
        task.status = "running"
    accepted = 0
    for step in steps:
        index = step.get("step_index")
        if not isinstance(index, int) or index < 0:
            continue
        existing = await session.scalar(
            select(StepResult).where(
                StepResult.task_id == task_id, StepResult.step_index == index
            )
        )
        values = {
            "action": str(step.get("action") or "unknown")[:60],
            "status": step.get("status") or "passed",
            "duration_ms": step.get("duration_ms"),
            "target": step.get("target"),
            "expected": step.get("expected"),
            "actual": step.get("actual"),
            "log": (step.get("log") or None),
        }
        if existing is not None:
            for key, value in values.items():
                setattr(existing, key, value)
        else:
            session.add(StepResult(task_id=task_id, step_index=index, **values))
        accepted += 1
    if message:
        task.payload = {**task.payload, "last_message": message[:2000]}
    await session.commit()
    return accepted


async def complete_task(
    session: AsyncSession,
    *,
    task_id: uuid.UUID,
    runner_id: str,
    summary: dict[str, Any],
) -> RunnerTask:
    task = await _owned_task(session, task_id=task_id, runner_id=runner_id)
    task.status = "completed"
    task.summary = summary
    task.error = None
    task.finished_at = utcnow()
    task.lease_expires_at = None
    await session.commit()
    logger.info("task %s completed by runner %s", task_id, runner_id)
    return task


async def fail_task(
    session: AsyncSession,
    *,
    task_id: uuid.UUID,
    runner_id: str,
    error: str,
    retryable: bool,
    max_attempts: int,
) -> RunnerTask:
    """Finalise a failed task; re-queue when retryable and budget remains."""
    task = await _owned_task(session, task_id=task_id, runner_id=runner_id)
    task.error = error[:10_000]
    if retryable and task.attempts < max_attempts:
        task.status = "pending"
        task.runner_id = None
        task.lease_expires_at = None
        logger.warning("task %s re-queued after failure (attempt %d)", task_id, task.attempts)
    else:
        task.status = "failed"
        task.finished_at = utcnow()
        task.lease_expires_at = None
        logger.warning(
            "task %s failed (attempt %d, retryable=%s)",
            task_id,
            task.attempts,
            retryable,
        )
    await session.commit()
    return task


async def cancel_task(
    session: AsyncSession, *, task_id: uuid.UUID
) -> RunnerTask | None:
    """Cancel a queued/leased task (used by run cancellation in M6)."""
    task = await session.get(RunnerTask, task_id)
    if task is None:
        return None
    if task.status in ("completed", "failed", "cancelled"):
        return task
    task.status = "cancelled"
    task.lease_expires_at = None
    await session.commit()
    return task


async def list_tasks(
    session: AsyncSession,
    *,
    application_id: uuid.UUID | None = None,
    status: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> tuple[Sequence[RunnerTask], int]:
    """List tasks (newest first) with a total count."""
    conditions = []
    if application_id is not None:
        conditions.append(RunnerTask.application_id == application_id)
    if status is not None:
        conditions.append(RunnerTask.status == status)
    total = await session.scalar(
        select(func.count()).select_from(RunnerTask).where(*conditions)
    )
    stmt = select(RunnerTask).where(*conditions).order_by(RunnerTask.created_at.desc())
    stmt = stmt.offset(offset).limit(limit)
    items = list((await session.scalars(stmt)).all())
    return items, int(total or 0)


async def get_task(session: AsyncSession, task_id: uuid.UUID) -> RunnerTask | None:
    return await session.get(RunnerTask, task_id)