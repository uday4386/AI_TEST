"""Versioned prompt library (docs/ARCHITECTURE.md §10).

Every prompt carries an explicit version so changes are reviewable and
reproducible: the model + prompt version pair is stored on exploration
stats. Bump the version (and add a new constant) whenever wording changes;
never edit a shipped version in place.

* :mod:`app.services.ai.prompts.explorer`  - page analysis / feature extraction
* :mod:`app.services.ai.prompts.scenarios` - scenario generation (few-shot)
* :mod:`app.services.ai.prompts.repair`    - self-healing retry for invalid JSON
"""

from app.services.ai.prompts.explorer import (
    EXPLORER_SYSTEM_V1,
    render_explorer_user_v1,
)
from app.services.ai.prompts.repair import (
    REPAIR_SYSTEM_V1,
    render_repair_user_v1,
)
from app.services.ai.prompts.scenarios import (
    SCENARIOS_SYSTEM_V1,
    render_scenarios_user_v1,
)

#: Current prompt versions - persisted with exploration stats.
PROMPT_VERSIONS = {
    "explorer": "v1",
    "scenarios": "v1",
    "repair": "v1",
}

__all__ = [
    "PROMPT_VERSIONS",
    "EXPLORER_SYSTEM_V1",
    "render_explorer_user_v1",
    "SCENARIOS_SYSTEM_V1",
    "render_scenarios_user_v1",
    "REPAIR_SYSTEM_V1",
    "render_repair_user_v1",
]