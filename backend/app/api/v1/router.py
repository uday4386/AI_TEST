"""Aggregate router for API v1.

Milestone 1 mounts the health endpoint only. The routers for applications,
credentials, explorations, scenarios, test runs, reports and the runner task
protocol are added in later milestones - see ``docs/API.md`` for the full
planned endpoint surface and milestone mapping.
"""

from fastapi import APIRouter

from app.api.v1.endpoints import health

api_router = APIRouter()
api_router.include_router(health.router)
