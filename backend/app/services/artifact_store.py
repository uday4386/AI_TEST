"""Artifact store (module 8: results and reporting).

Files live on local disk under the configured artifact root
(``ATP_ARTIFACT_DIR``, default ``backend/artifacts/``, gitignored); rows
in the ``artifacts`` table hold metadata for listing/serving. Screenshots
and traces may contain session material and are handled as secrets
(docs/SECURITY.md §4).

M4 scope: the runner uploads screenshots/traces/logs for standalone tasks
(``verify_login``, ``scenario``) via multipart; M6 adds run-scoped serving
and pruning policies.
"""

from __future__ import annotations

import logging
import re
import uuid
from pathlib import Path

from app.core.errors import AppError

logger = logging.getLogger(__name__)

#: Artifact types the protocol accepts (subset of the model's enum).
ARTIFACT_TYPES = frozenset({"screenshot", "trace", "video", "log", "snapshot", "report"})

#: Uploads are capped to keep a misbehaving runner from filling the disk.
MAX_ARTIFACT_BYTES = 64 * 1024 * 1024  # 64 MiB

_SAFE_NAME = re.compile(r"[^A-Za-z0-9._-]+")


def sanitize_name(name: str | None) -> str | None:
    """Reduce a client-provided file name to something path-safe."""
    if not name:
        return None
    cleaned = _SAFE_NAME.sub("_", name.strip()).strip("._")[:200]
    return cleaned or None


def store_upload(
    *,
    root: Path,
    task_id: uuid.UUID,
    type_: str,
    filename: str | None,
    content: bytes,
    content_type: str | None,
) -> Path:
    """Write an uploaded artifact to ``root/<task_id>/<uuid><ext>``.

    Returns the path relative to the artifact root (stored in the DB row's
    ``path`` column). Raises :class:`AppError` for unknown types or
    oversize payloads.
    """
    if type_ not in ARTIFACT_TYPES:
        raise AppError(
            422,
            "invalid_artifact_type",
            f"artifact type must be one of {sorted(ARTIFACT_TYPES)}",
        )
    if len(content) > MAX_ARTIFACT_BYTES:
        raise AppError(
            413,
            "artifact_too_large",
            f"artifact exceeds the {MAX_ARTIFACT_BYTES // (1024 * 1024)} MiB limit",
        )
    extension = Path(filename).suffix.lower() if filename else ""
    if not extension:
        extension = {
            "screenshot": ".png",
            "trace": ".zip",
            "video": ".webm",
            "log": ".txt",
            "snapshot": ".json",
            "report": ".html",
        }[type_]
    target_dir = root / str(task_id)
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / f"{uuid.uuid4().hex}{extension}"
    target.write_bytes(content)
    logger.info("stored artifact for task %s (%s, %d bytes)", task_id, type_, len(content))
    return target.relative_to(root)


def resolve_path(root: Path, relative: str) -> Path:
    """Resolve a stored relative path, refusing traversal outside the root."""
    candidate = (root / relative).resolve()
    root_resolved = root.resolve()
    if not candidate.is_relative_to(root_resolved):
        raise AppError(400, "invalid_artifact_path", "artifact path escapes the store root")
    return candidate