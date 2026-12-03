"""Aggregate router for API v1.

Mounted routers (docs/API.md for the full catalogue):

* ``health``         - liveness/readiness, open (probes and docs).
* ``applications``   - module 1: registry, connectivity verification.
* ``credentials``    - module 2: encrypted credential vault.
* ``auth_profiles``  - module 2: login strategy definitions.
* ``runner_tasks``   - read-only runner task queue surface (M4).
* ``explorations``   - module 4: AI exploration (M5).
* ``scenarios``      - module 5: scenario generation + selection (M5).

Planned additions: test runs/reports/history (M6). UI-facing routers are
wrapped with the optional platform-token guard; the runner protocol (M4)
uses its own ``X-Runner-Token`` guard instead and is never platform-guarded.
"""

from fastapi import APIRouter, Depends

from app.api.deps import require_platform_auth
from app.api.v1.endpoints import (
    applications,
    auth_profiles,
    credentials,
    explorations,
    health,
    runner,
    runner_tasks,
    scenarios,
)

api_router = APIRouter()

# Health stays open: it is used by probes, docs and unauthenticated tooling.
api_router.include_router(health.router)

_platform_guard = [Depends(require_platform_auth)]
api_router.include_router(applications.router, dependencies=_platform_guard)
api_router.include_router(credentials.router, dependencies=_platform_guard)
api_router.include_router(auth_profiles.router, dependencies=_platform_guard)
api_router.include_router(runner_tasks.router, dependencies=_platform_guard)
api_router.include_router(explorations.router, dependencies=_platform_guard)
api_router.include_router(scenarios.router, dependencies=_platform_guard)

# Runner protocol: guarded by X-Runner-Token inside the router itself
# (no open mode - see app.api.deps.require_runner_auth).
api_router.include_router(runner.router)
