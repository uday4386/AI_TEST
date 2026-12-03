"""Strict-JSON output models for AI generations (docs/ARCHITECTURE.md §10).

Model output is validated against these models before anything is
persisted. Scenario steps reuse :data:`app.schemas.steps.StepSpec`, so a
generated step list is validated against the same action language the
runner executes - invalid generations never reach the queue.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

from app.schemas.steps import StepSpec

FeatureKind = Literal[
    "form", "link", "button", "api", "auth", "navigation", "other"
]
PageKind = Literal["login", "dashboard", "form", "content", "error", "other"]
ScenarioCategory = Literal[
    "smoke", "navigation", "form_validation", "edge_case", "regression"
]
ScenarioPriority = Literal["P0", "P1", "P2", "P3"]


class AIFeatureLocation(BaseModel):
    selector: str | None = Field(default=None, max_length=500)
    url: str | None = Field(default=None, max_length=2048)


class AIFeature(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    kind: FeatureKind = "other"
    description: str | None = Field(default=None, max_length=2000)
    location: AIFeatureLocation | None = None


class AIPageLink(BaseModel):
    text: str | None = Field(default=None, max_length=300)
    href: str = Field(min_length=1, max_length=2048)


class AIPageAnalysis(BaseModel):
    """One page's analysis: the explorer's per-page output."""

    title: str | None = Field(default=None, max_length=500)
    kind: PageKind = "other"
    summary: str | None = Field(default=None, max_length=2000)
    features: list[AIFeature] = Field(default_factory=list, max_length=60)
    links: list[AIPageLink] = Field(default_factory=list, max_length=120)


class AIScenarioSpec(BaseModel):
    """One generated scenario; steps validated by the shared step schema."""

    title: str = Field(min_length=1, max_length=300)
    category: ScenarioCategory = "smoke"
    priority: ScenarioPriority = "P2"
    rationale: str | None = Field(default=None, max_length=4000)
    steps: list[StepSpec] = Field(min_length=1, max_length=40)


class AIScenarioBatch(BaseModel):
    scenarios: list[AIScenarioSpec] = Field(min_length=1, max_length=40)


class AIGenerationUsage(BaseModel):
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    calls: int = 0


def usage_to_dict(usage: AIGenerationUsage) -> dict[str, Any]:
    return usage.model_dump()