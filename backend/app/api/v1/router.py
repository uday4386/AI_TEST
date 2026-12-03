"""Aggregate router for API v1.

Mounted routers (docs/API.md for the full catalogue):

* ``health``         - liveness/readiness, open (probes and docs).
* ``applications``   - module 1: registry, connectivity verification.
* ``credentials``    - module 2: encrypted credential vault.
* ``auth_profiles``  - module 2: login strategy definitions.

Planned additions: explorations + scenarios (M5), test runs/reports/
history (M6), and the token-guarded ``runner`` protocol (M4). UI-facing
routers are wrapped with the optional platform-token guard; the runner
protocol will use its own ``X-Runner-Token`` instead.
"""

from fastapi import APIRouter, Depends

from app.api.deps import require_platform_auth
from app.api.v1.endpoints import applications, auth_profiles, credentials, health

api_router = APIRouter()

# Health stays open: it is used by probes, docs and unauthenticated tooling.
api_router.include_router(health.router)

_platform_guard = [Depends(require_platform_auth)]
api_router.include_router(applications.router, dependencies=_platform_guard)
api_router.include_router(credentials.router, dependencies=_platform_guard)
api_router.include_router(auth_profiles.router, dependencies=_platform_guard)
