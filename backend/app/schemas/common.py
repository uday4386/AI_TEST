"""Shared response schemas."""

from __future__ import annotations

from typing import Generic, TypeVar

from pydantic import BaseModel

T = TypeVar("T")


class Page(BaseModel, Generic[T]):  # noqa: UP046 - PEP 695 syntax needs 3.12; Generic[T] keeps the sandbox (3.11) toolchain runnable
    """Pagination envelope for collection endpoints (docs/API.md)."""

    items: list[T]
    total: int
