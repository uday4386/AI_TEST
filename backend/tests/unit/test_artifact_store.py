"""Artifact store unit tests (app.services.artifact_store)."""

from __future__ import annotations

import uuid

import pytest

from app.core.errors import AppError
from app.services import artifact_store


@pytest.fixture()
def root(tmp_path):
    return tmp_path / "artifacts"


def test_store_upload_writes_file_and_returns_relative_path(root) -> None:
    task_id = uuid.uuid4()
    relative = artifact_store.store_upload(
        root=root,
        task_id=task_id,
        type_="screenshot",
        filename="login result.png",
        content=b"PNGDATA",
        content_type="image/png",
    )
    path = root / relative
    assert path.exists()
    assert path.read_bytes() == b"PNGDATA"
    # Path is scoped under the task id and uses a sanitized uuid name.
    assert relative.parts[0] == str(task_id)
    assert relative.parts[1].endswith(".png")
    assert " " not in relative.parts[1]


def test_store_upload_infers_extension_from_type(root) -> None:
    relative = artifact_store.store_upload(
        root=root,
        task_id=uuid.uuid4(),
        type_="trace",
        filename=None,
        content=b"ZIP",
        content_type=None,
    )
    assert relative.name.endswith(".zip")


@pytest.mark.parametrize("type_", ["exe", "screenshot.exe", "", "../etc"])
def test_store_upload_rejects_unknown_types(root, type_) -> None:
    with pytest.raises(AppError) as excinfo:
        artifact_store.store_upload(
            root=root, task_id=uuid.uuid4(), type_=type_, filename=None,
            content=b"x", content_type=None,
        )
    assert excinfo.value.status_code == 422
    assert excinfo.value.code == "invalid_artifact_type"


def test_store_upload_enforces_size_limit(root, monkeypatch) -> None:
    monkeypatch.setattr(artifact_store, "MAX_ARTIFACT_BYTES", 10)
    with pytest.raises(AppError) as excinfo:
        artifact_store.store_upload(
            root=root, task_id=uuid.uuid4(), type_="log", filename=None,
            content=b"0123456789abc", content_type=None,
        )
    assert excinfo.value.status_code == 413
    assert excinfo.value.code == "artifact_too_large"


def test_sanitize_name() -> None:
    assert artifact_store.sanitize_name(None) is None
    assert artifact_store.sanitize_name("") is None
    assert artifact_store.sanitize_name("...") is None
    assert artifact_store.sanitize_name("my shot 01.png") == "my_shot_01.png"
    assert artifact_store.sanitize_name("../../etc/passwd") == "etc_passwd"


def test_resolve_path_blocks_traversal(root) -> None:
    root.mkdir(parents=True)
    good = artifact_store.resolve_path(root, "abc/def.png")
    assert good.is_relative_to(root.resolve())
    with pytest.raises(AppError) as excinfo:
        artifact_store.resolve_path(root, "../../etc/passwd")
    assert excinfo.value.status_code == 400
    with pytest.raises(AppError):
        artifact_store.resolve_path(root, "/etc/passwd")