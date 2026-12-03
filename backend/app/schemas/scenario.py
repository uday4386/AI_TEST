"""Request/response models for the Scenario endpoints (module 5, M5)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.schemas.steps import StepSpec

ScenarioCategory = Literal[
    "smoke", "navigation", "form_validation", "edge_case", "regression"
]
ScenarioPriority = Literal["P0", "P1", "P2", "P3"]
ScenarioStatus = Literal["draft", "approved", "rejected", "archived"]


class ScenarioRead(BaseModel):
    id: uuid.UUID
    application_id: uuid.UUID
    exploration_id: uuid.UUID | None = None
    feature_id: uuid.UUID | None = None
    title: str
    category: ScenarioCategory
    priority: ScenarioPriority
    status: ScenarioStatus
    selected: bool
    steps: list[dict[str, Any]]
    rationale: str | None = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class ScenarioUpdate(BaseModel):
    """Manual edit; step lists are validated against the runner action language."""

    title: str | None = Field(default=None, min_length=1, max_length=300)
    category: ScenarioCategory | None = None
    priority: ScenarioPriority | None = None
    status: ScenarioStatus | None = None
    selected: bool | None = None
    rationale: str | None = Field(default=None, max_length=4000)
    steps: list[StepSpec] | None = Field(
        default=None,
        min_length=1,
        max_length=40,
        description="Full replacement list; validated like AI output",
    )


class GenerateScenariosRequest(BaseModel):
    exploration_id: uuid.UUID
    category: ScenarioCategory | None = Field(
        default=None, description="Only generate scenarios of this category"
    )


class ScenarioGenerationResult(BaseModel):
    created: list[ScenarioRead]
    quarantined: list[dict[str, Any]] = Field(
        default_factory=list, description="Specs that failed validation/dedupe"
    )
    usage: dict[str, int]
    model: str
    prompt_version: str


class ScenarioSelectRequest(BaseModel):
    scenario_ids: list[uuid.UUID] = Field(min_length=1, max_length=500)


class ScenarioSelectionResult(BaseModel):
    selected: int
    deselected: int
    scenarios: list[ScenarioRead]