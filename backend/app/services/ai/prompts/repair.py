"""Self-healing prompt: fix invalid JSON output (bounded loop)."""

from __future__ import annotations

REPAIR_SYSTEM_V1 = """\
Your previous reply was not valid output for the task. You will receive
your previous reply and the list of validation errors it produced.

Reply again with the CORRECTED output only: STRICT JSON, same shape as
originally requested, no prose, no markdown fences. Fix every listed
error. Do not add explanations.
"""


def render_repair_user_v1(broken: str, errors: list[str], original_request: str) -> str:
    """Render the repair prompt body."""
    error_list = "\n".join(f"- {item}" for item in errors[:20])
    return (
        f"Previous reply:\n\n{broken[:8_000]}\n\n"
        f"Validation errors:\n{error_list}\n\n"
        f"Original request (for the required shape):\n{original_request[:4_000]}"
    )