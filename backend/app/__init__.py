"""AI Autonomous Testing Platform - backend application package.

The backend is the control plane of the platform: it owns the REST API,
configuration, persistence, and the orchestration of AI-driven application
exploration, scenario generation and test execution. The Playwright-based
local test runner lives in :mod:`app.runner` and talks to this API over HTTP
(see ``docs/ARCHITECTURE.md``).
"""

__version__ = "0.1.0"
