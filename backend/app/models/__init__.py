"""SQLAlchemy ORM models - one module per aggregate.

Importing this package registers every mapper (required before any query or
``Base.metadata`` operation). Table design rationale:
``docs/ARCHITECTURE.md`` §6.

Implemented in Milestone 2 (baseline migration covers all tables; the M2
APIs exercise ``applications``, ``credentials`` and ``auth_profiles`` -
the remaining aggregates are consumed by Milestones 4-6).
"""

from app.models.application import Application
from app.models.artifact import Artifact
from app.models.auth_profile import AuthProfile
from app.models.credential import Credential
from app.models.exploration import Exploration, Feature, Page
from app.models.runner_task import RunnerTask
from app.models.scenario import Scenario
from app.models.test_run import StepResult, TestResult, TestRun, run_scenarios

__all__ = [
    "Application",
    "Artifact",
    "AuthProfile",
    "Credential",
    "Exploration",
    "Feature",
    "Page",
    "RunnerTask",
    "Scenario",
    "StepResult",
    "TestResult",
    "TestRun",
    "run_scenarios",
]
