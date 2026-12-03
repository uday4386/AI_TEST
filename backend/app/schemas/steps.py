"""Structured scenario-step schema (modules 5 & 6).

One validation surface for the declarative action language implemented by
the runner (``app/runner/steps.py``):

* AI-generated scenarios are validated **before** persistence
  (docs/ARCHITECTURE.md §10 - strict JSON, bounded self-healing);
* manual scenario edits (``PATCH /scenarios/{id}``) go through the same
  schema, so hand-edited steps stay executable;
* the runner rejects unknown actions at execution time - this schema is the
  early gate that keeps bad steps out of the queue.

Kept in sync with ``SUPPORTED_ACTIONS`` in the runner; a unit test asserts
the two lists match.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, TypeAdapter, ValidationError, model_validator


class GotoStep(BaseModel):
    action: Literal["goto"]
    url: str = Field(min_length=1, max_length=2048)


class ClickStep(BaseModel):
    action: Literal["click"]
    selector: str = Field(min_length=1, max_length=500)
    timeout_ms: int | None = Field(default=None, gt=0)
    retries: int | None = Field(default=None, ge=0, le=5)


class FillStep(BaseModel):
    action: Literal["fill"]
    selector: str = Field(min_length=1, max_length=500)
    value: str = Field(max_length=4096)
    timeout_ms: int | None = Field(default=None, gt=0)
    retries: int | None = Field(default=None, ge=0, le=5)


class SelectStep(BaseModel):
    action: Literal["select"]
    selector: str = Field(min_length=1, max_length=500)
    value: str | None = None
    label: str | None = None
    index: int | None = None
    timeout_ms: int | None = Field(default=None, gt=0)

    @model_validator(mode="after")
    def _needs_one_option(self) -> SelectStep:
        if self.value is None and self.label is None and self.index is None:
            raise ValueError("select step needs one of: value, label, index")
        return self


class CheckStep(BaseModel):
    action: Literal["check"]
    selector: str = Field(min_length=1, max_length=500)
    checked: bool = True
    timeout_ms: int | None = Field(default=None, gt=0)


class ExpectVisibleStep(BaseModel):
    action: Literal["expect_visible"]
    selector: str = Field(min_length=1, max_length=500)
    timeout_ms: int | None = Field(default=None, gt=0)


class ExpectTextStep(BaseModel):
    action: Literal["expect_text"]
    selector: str = Field(min_length=1, max_length=500)
    text: str = Field(min_length=1, max_length=2000)
    exact: bool = False
    timeout_ms: int | None = Field(default=None, gt=0)


class ExpectUrlStep(BaseModel):
    action: Literal["expect_url"]
    pattern: str | None = Field(default=None, max_length=2048)
    url: str | None = Field(default=None, max_length=2048)
    timeout_ms: int | None = Field(default=None, gt=0)

    @model_validator(mode="after")
    def _needs_one_target(self) -> ExpectUrlStep:
        if not self.pattern and not self.url:
            raise ValueError("expect_url step needs 'pattern' (glob) or 'url'")
        return self


class WaitForStep(BaseModel):
    action: Literal["wait_for"]
    selector: str | None = Field(default=None, max_length=500)
    state: Literal["visible", "hidden", "attached", "detached"] = "visible"
    url_pattern: str | None = Field(default=None, max_length=2048)
    load: bool = False
    timeout_ms: int | None = Field(default=None, gt=0)

    @model_validator(mode="after")
    def _needs_one_condition(self) -> WaitForStep:
        if not self.selector and not self.url_pattern and not self.load and self.timeout_ms is None:
            raise ValueError("wait_for step needs one of: selector, url_pattern, load, timeout_ms")
        return self


StepSpec = Annotated[
    (
        GotoStep
        | ClickStep
        | FillStep
        | SelectStep
        | CheckStep
        | ExpectVisibleStep
        | ExpectTextStep
        | ExpectUrlStep
        | WaitForStep
    ),
    Field(discriminator="action"),
]

_STEP_ADAPTER: TypeAdapter[list[StepSpec]] = TypeAdapter(list[StepSpec])


class StepSchemaError(Exception):
    """One or more steps failed schema validation.

    ``errors`` is a flat list of human-readable messages (path + reason)
    suitable for feeding back into the AI self-healing loop.
    """

    def __init__(self, errors: list[str]) -> None:
        super().__init__("; ".join(errors))
        self.errors = errors


def validate_steps(steps: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Validate a step list; returns the parsed steps as plain dicts.

    Raises:
        StepSchemaError: with every violation found (not just the first),
            so the self-healing loop can fix all problems in one round.
    """
    if not isinstance(steps, list):
        raise StepSchemaError(["steps must be a list"])
    try:
        parsed = _STEP_ADAPTER.validate_python(steps)
    except ValidationError as exc:
        errors = []
        for item in exc.errors():
            loc = ".".join(str(part) for part in item["loc"]) or "step"
            errors.append(f"{loc}: {item['msg']}")
        raise StepSchemaError(errors) from exc
    return [step.model_dump(exclude_none=True) for step in parsed]