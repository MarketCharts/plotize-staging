"""Non-destructive legacy audit and explicit local compatibility contracts."""

import hashlib
from uuid import uuid4

import pytest
from test_api_persistence import _project

from datareel.api.legacy_audit import audit_legacy
from datareel.api.persistence import SqliteFilesystemRepository


def fingerprint(root):
    return {
        str(path.relative_to(root)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in root.rglob("*")
        if path.is_file()
    }


def test_dry_run_preserves_every_byte_and_validates_revisions_and_owners(tmp_path):
    repository = SqliteFilesystemRepository(tmp_path)
    project = _project()
    repository.create_project(project)
    repository.update_project(
        project.model_copy(update={"title": "Edited"}), expected_revision=1
    )
    before = fingerprint(tmp_path)
    owner = str(uuid4())
    report = audit_legacy(tmp_path, {project.project_id: owner})
    assert report["writes_performed"] == 0
    assert report["projects"][0]["owner_id"] == owner
    assert [r["revision"] for r in report["projects"][0]["revisions"]] == [1, 2]
    assert fingerprint(tmp_path) == before
    with pytest.raises(ValueError, match="explicit owner"):
        audit_legacy(tmp_path, {})
    with pytest.raises(ValueError):
        audit_legacy(tmp_path, {project.project_id: "first-signed-up-user"})
    assert fingerprint(tmp_path) == before


def test_dry_run_rejects_conflicting_owner_and_missing_revision(tmp_path):
    repository = SqliteFilesystemRepository(tmp_path)
    project = _project()
    owner = str(uuid4())
    repository.create_owned_project(project, owner_id=owner)
    with pytest.raises(ValueError, match="owner conflicts"):
        audit_legacy(tmp_path, {project.project_id: str(uuid4())})
    (tmp_path / "projects" / project.project_id / "revisions" / "1.json").rename(
        tmp_path / "saved-revision.json",
    )
    before = fingerprint(tmp_path)
    with pytest.raises(FileNotFoundError):
        audit_legacy(tmp_path, {project.project_id: owner})
    assert fingerprint(tmp_path) == before
