"""Tests for the replaceable SQLite and filesystem project repository."""

import hashlib
from datetime import UTC, datetime
from pathlib import Path

import pytest

from datareel.api.persistence import (
    ProjectConflictError,
    ProjectNotFoundError,
    ProjectRepositoryError,
    SqliteFilesystemRepository,
)
from datareel.dataset import Cell, Column, DataRow, Dataset, SourceMetadata
from datareel.models import TimeSeries, TimeSeriesPoint
from datareel.project import (
    DesignProfile,
    ProjectProvenance,
    ProjectSelection,
    ProjectSourceReference,
    ProjectSpec,
)


def _project(title: str = "Example project") -> ProjectSpec:
    timestamp = datetime(2026, 1, 1, tzinfo=UTC)
    dataset = Dataset(
        dataset_id="dataset-1",
        title="Example",
        source=SourceMetadata(type="csv", locator="input.csv"),
        columns=[Column(id="value", name="value", primitive_type="number")],
        rows=[
            DataRow(
                id="row-1",
                values={"value": Cell(raw="1", value=1.0, state="valid")},
            )
        ],
    )
    return ProjectSpec(
        project_id="project-1",
        title=title,
        sources=[
            ProjectSourceReference(
                type="csv", locator="input.csv", imported_at=timestamp
            )
        ],
        datasets=[dataset],
        selection=ProjectSelection(
            input_format="single",
            time_column="timestamp",
            value_columns=["value"],
            unit="number",
        ),
        selected_series=[
            TimeSeries(
                source="series-1",
                label="Example",
                unit="number",
                points=[TimeSeriesPoint(timestamp=timestamp, value=1.0)],
            )
        ],
        design_profile=DesignProfile(
            name="clean",
            background="#ffffff",
            foreground="#162126",
            accent="#075b63",
            muted="#657271",
            font_family="Arial",
        ),
        provenance=ProjectProvenance(datareel_version="0.1.0"),
        created_at=timestamp,
        updated_at=timestamp,
    )


def test_migrations_create_metadata_tables_once(tmp_path: Path) -> None:
    repository = SqliteFilesystemRepository(tmp_path / "storage")

    assert repository.applied_migrations() == [1, 2, 3, 4]
    assert (tmp_path / "storage" / "datareel.sqlite3").is_file()

    repeated = SqliteFilesystemRepository(tmp_path / "storage")

    assert repeated.applied_migrations() == [1, 2, 3, 4]


def test_projects_are_versioned_loaded_listed_and_deleted(tmp_path: Path) -> None:
    repository = SqliteFilesystemRepository(tmp_path / "storage")
    created = repository.create_project(_project())

    assert created.revision == 1
    assert repository.load_project("project-1") == _project()
    assert [item.project_id for item in repository.list_projects()] == ["project-1"]
    assert (
        tmp_path / "storage" / "projects" / "project-1" / "revisions" / "1.json"
    ).is_file()

    updated_project = _project("Updated project").model_copy(
        update={"updated_at": datetime(2026, 1, 2, tzinfo=UTC)}
    )
    updated = repository.update_project(updated_project, expected_revision=1)

    assert updated.revision == 2
    assert repository.load_project("project-1") == updated_project
    assert (
        tmp_path / "storage" / "projects" / "project-1" / "revisions" / "1.json"
    ).is_file()
    assert (
        tmp_path / "storage" / "projects" / "project-1" / "revisions" / "2.json"
    ).is_file()

    repository.delete_project("project-1")

    assert repository.list_projects() == []
    assert not (tmp_path / "storage" / "projects" / "project-1").exists()
    with pytest.raises(ProjectNotFoundError):
        repository.load_project("project-1")


def test_stale_updates_and_failed_document_writes_leave_current_revision_intact(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repository = SqliteFilesystemRepository(tmp_path / "storage")
    repository.create_project(_project())
    updated = _project("Updated").model_copy(
        update={"updated_at": datetime(2026, 1, 2, tzinfo=UTC)}
    )

    with pytest.raises(ProjectConflictError, match="revision 1"):
        repository.update_project(updated, expected_revision=2)

    original_write = repository._write_project_document

    def fail_after_write(project: ProjectSpec, path: Path) -> None:
        original_write(project, path)
        raise OSError("disk failure")

    monkeypatch.setattr(repository, "_write_project_document", fail_after_write)
    with pytest.raises(OSError, match="disk failure"):
        repository.update_project(updated, expected_revision=1)

    assert repository.load_project("project-1") == _project()
    assert not (
        tmp_path / "storage" / "projects" / "project-1" / "revisions" / "2.json"
    ).exists()


def test_artifacts_are_copied_registered_and_removed_with_the_project(
    tmp_path: Path,
) -> None:
    repository = SqliteFilesystemRepository(tmp_path / "storage")
    repository.create_project(_project())
    generated = tmp_path / "chart.png"
    generated.write_bytes(b"generated-png")

    artifact = repository.register_artifact(
        project_id="project-1",
        project_revision=1,
        kind="chart_png",
        content_type="image/png",
        source_path=generated,
        artifact_id="artifact-1",
    )

    assert artifact.path.read_bytes() == b"generated-png"
    assert artifact.sha256 == hashlib.sha256(b"generated-png").hexdigest()
    assert artifact.size_bytes == len(b"generated-png")
    assert repository.list_artifacts("project-1") == [artifact]

    repository.delete_project("project-1")

    assert not artifact.path.exists()


def test_artifact_failures_do_not_register_partial_metadata(
    tmp_path: Path,
) -> None:
    repository = SqliteFilesystemRepository(tmp_path / "storage")
    repository.create_project(_project())

    with pytest.raises(ProjectRepositoryError, match="does not exist"):
        repository.register_artifact(
            project_id="project-1",
            project_revision=1,
            kind="chart_png",
            content_type="image/png",
            source_path=tmp_path / "missing.png",
        )
    generated = tmp_path / "chart.png"
    generated.write_bytes(b"generated-png")
    with pytest.raises(ProjectRepositoryError, match="no revision 2"):
        repository.register_artifact(
            project_id="project-1",
            project_revision=2,
            kind="chart_png",
            content_type="image/png",
            source_path=generated,
        )

    assert repository.list_artifacts("project-1") == []


def test_loader_rejects_corrupted_current_document(tmp_path: Path) -> None:
    repository = SqliteFilesystemRepository(tmp_path / "storage")
    repository.create_project(_project())
    path = tmp_path / "storage" / "projects" / "project-1" / "revisions" / "1.json"
    path.write_text("not-json", encoding="utf-8")

    with pytest.raises(ProjectRepositoryError, match="could not be loaded safely"):
        repository.load_project("project-1")
