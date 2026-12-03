"""Scenario CRUD + selection-manager service (module 5, milestone 5).

The Scenario Selection Manager lifecycle: ``draft -> approved | rejected ->
archived`` with ``selected`` marking inclusion in the next test run
(M6). All mutations re-validate against the shared step schema so hand
edits stay as executable as generated steps.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.db.base import utcnow
from app.models import Scenario
from app.schemas.steps import StepSchemaError, validate_steps

TRANSITIONS: dict[str, frozenset[str]] = {
    "draft": frozenset({"approved", "rejected", "archived"}),
    "approved": frozenset({"draft", "rejected", "archived"}),
    "rejected": frozenset({"draft", "approved", "archived"}),
    "archived": frozenset({"draft"}),
}


class InvalidTransition(AppError):
    def __init__(self, message: str) -> None:
        super().__init__(409, "invalid_transition", message)


class InvalidSteps(AppError):
    def __init__(self, message: str) -> None:
        super().__init__(422, "invalid_steps", message)


async def get_scenario_or_404(session: AsyncSession, scenario_id: uuid.UUID) -> Scenario:
    scenario = await session.get(Scenario, scenario_id)
    if scenario is None:
        raise AppError(404, "not_found", f"scenario {scenario_id} not found")
    return scenario


async def list_scenarios(
    session: AsyncSession,
    *,
    application_id: uuid.UUID,
    status: str | None = None,
    category: str | None = None,
    selected: bool | None = None,
    exploration_id: uuid.UUID | None = None,
    limit: int = 100,
    offset: int = 0,
) -> tuple[list[Scenario], int]:
    stmt = select(Scenario).where(Scenario.application_id == application_id)
    if status is not None:
        stmt = stmt.where(Scenario.status == status)
    if category is not None:
        stmt = stmt.where(Scenario.category == category)
    if selected is not None:
        stmt = stmt.where(Scenario.selected == selected)
    if exploration_id is not None:
        stmt = stmt.where(Scenario.exploration_id == exploration_id)
    total = len((await session.scalars(stmt)).all())
    rows = (
        await session.scalars(
            stmt.order_by(Scenario.created_at, Scenario.id).offset(offset).limit(limit)
        )
    ).all()
    return list(rows), total


def _validate_steps_or_raise(steps: list[dict[str, Any]]) -> list[dict[str, Any]]:
    try:
        return validate_steps(steps)
    except StepSchemaError as exc:
        raise InvalidSteps(str(exc)) from exc


#: Fields a manual edit may set (``None`` values are ignored).
EDITABLE_FIELDS = ("title", "category", "priority", "rationale", "selected", "steps", "status")


async def update_scenario(
    session: AsyncSession,
    scenario: Scenario,
    *,
    fields: dict[str, Any],
) -> Scenario:
    """Apply a partial update; validates steps + status transitions.

    Unknown keys are rejected; ``None`` values (absent in the PATCH body)
    are ignored, ``selected=False`` and ``status`` are applied as given.
    """
    unknown = set(fields) - set(EDITABLE_FIELDS)
    if unknown:
        raise AppError(422, "unknown_fields", f"unknown fields: {sorted(unknown)}")
    changed = False
    for key in EDITABLE_FIELDS:
        if key not in fields or fields[key] is None:
            continue
        value = fields[key]
        if key == "steps":
            value = _validate_steps_or_raise(value)
        if key == "status" and value != scenario.status:
            if value not in TRANSITIONS.get(scenario.status, frozenset()):
                raise InvalidTransition(
                    f"cannot move a {scenario.status} scenario to {value}"
                )
        setattr(scenario, key, value)
        changed = True
    if changed:
        scenario.updated_at = utcnow()
    await session.commit()
    return scenario


async def set_status(
    session: AsyncSession, scenario: Scenario, *, status: str
) -> Scenario:
    """approve / reject / archive convenience (same lifecycle rules)."""
    if status == scenario.status:
        return scenario
    return await update_scenario(session, scenario, fields={"status": status})


async def select_scenarios(
    session: AsyncSession,
    *,
    application_id: uuid.UUID,
    scenario_ids: list[uuid.UUID],
) -> tuple[list[Scenario], int, int]:
    """Bulk mark scenarios selected; archived scenarios stay unselected.

    Returns ``(scenarios, selected, deselected_others)`` - selecting new
    scenarios deselects the rest of the application's selection set.
    """
    rows = (
        await session.scalars(
            select(Scenario).where(
                Scenario.application_id == application_id,
                Scenario.id.in_(scenario_ids),
            )
        )
    ).all()
    found_ids = {row.id for row in rows}
    missing = set(scenario_ids) - found_ids
    if missing:
        raise AppError(
            404,
            "not_found",
            f"scenarios not found for this application: {sorted(str(item) for item in missing)}",
        )
    deselected = 0
    for row in rows:
        if row.status == "archived":
            continue
        if not row.selected:
            row.selected = True
            row.updated_at = utcnow()
    others = (
        await session.scalars(
            select(Scenario).where(
                Scenario.application_id == application_id,
                Scenario.selected == True,  # noqa: E712
                Scenario.id.notin_(scenario_ids),
            )
        )
    ).all()
    for row in others:
        row.selected = False
        row.updated_at = utcnow()
        deselected += 1
    await session.commit()
    return list(rows), len([row for row in rows if row.selected]), deselected