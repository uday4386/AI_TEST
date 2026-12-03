"""Cancellable AI-service runs (exploration synthesis, generation tasks).

One in-process registry of ``asyncio.Event``s. Keys are:

* exploration ids - for the AI synthesis background task;
* scenario-task ids - for ``generate_scenarios`` runner tasks (the task
  row is the queue handle, so the cancel endpoint keys off ``task_id``).

Endpoints register a signal before starting work; the cancel endpoints set
it; generation loops poll it between AI calls and pages. Per-process by
design: the platform is a single-instance local tool (ARCHITECTURE.md §2).
"""

from __future__ import annotations

import asyncio
import uuid

_cancel_signals: dict[uuid.UUID, asyncio.Event] = {}


def register(run_id: uuid.UUID) -> asyncio.Event:
    """Create + register a fresh cancel signal for ``run_id``."""
    event = asyncio.Event()
    _cancel_signals[run_id] = event
    return event


def set_event(run_id: uuid.UUID) -> bool:
    """Signal a run; returns False when nothing is registered."""
    event = _cancel_signals.get(run_id)
    if event is None:
        return False
    event.set()
    return True


def is_set(run_id: uuid.UUID) -> bool:
    event = _cancel_signals.get(run_id)
    return event is not None and event.is_set()


def forget(run_id: uuid.UUID) -> None:
    _cancel_signals.pop(run_id, None)


def clear() -> None:
    """Drop every signal (tests)."""
    _cancel_signals.clear()


def snapshot() -> dict[uuid.UUID, bool]:
    """For tests: run_id -> set flag."""
    return {run_id: event.is_set() for run_id, event in _cancel_signals.items()}