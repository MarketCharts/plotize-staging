"""Owner-scoped application repository facade over replaceable storage.

Raw stores are trusted local/worker capabilities. Request handlers receive this
facade in hosted contract mode; PostgreSQL/RLS and real auth remain later work.
"""

from __future__ import annotations

from pathlib import Path
from typing import Protocol, runtime_checkable

from datareel.project import ProjectSpec

from .auth import LOCAL_PRINCIPAL, Principal
from .persistence import (
    ArtifactRepository,
    ExportFormat,
    ExportJobRepository,
    ProjectNotFoundError,
    ProjectRepository,
    StoredArtifact,
    StoredExportJob,
    StoredProject,
)


@runtime_checkable
class OwnershipStore(
    ProjectRepository, ArtifactRepository, ExportJobRepository, Protocol,
):
    """Server-owned ownership metadata, separate from portable ProjectSpec."""

    def get_project_owner(self, project_id: str) -> str | None: ...

    def create_owned_project(
        self, project: ProjectSpec, *, owner_id: str
    ) -> StoredProject: ...

    def list_owned_projects(self, owner_id: str) -> list[StoredProject]: ...


class OwnerScopedRepository:
    """Apply one trusted principal to every request-side resource lookup."""

    def __init__(self, store: OwnershipStore, principal: Principal) -> None:
        if not isinstance(principal, Principal) or principal == LOCAL_PRINCIPAL:
            raise ValueError("Owner scope requires a trusted non-local Principal")
        self._store = store
        self._principal = principal

    @property
    def root(self) -> Path | None:
        """Retain bounded local upload staging without exposing store methods."""
        return getattr(self._store, "root", None)

    def require_project(self, project_id: str) -> None:
        """Missing, legacy-unowned and foreign projects are equally inaccessible."""
        if self._store.get_project_owner(project_id) != self._principal.user_id:
            raise ProjectNotFoundError("Resource not found")

    def create_project(self, project: ProjectSpec) -> StoredProject:
        return self._store.create_owned_project(
            project, owner_id=self._principal.user_id
        )

    def list_projects(self) -> list[StoredProject]:
        return self._store.list_owned_projects(self._principal.user_id)

    def load_project(self, project_id: str) -> ProjectSpec:
        self.require_project(project_id)
        return self._store.load_project(project_id)

    def load_project_revision(self, project_id: str, revision: int) -> ProjectSpec:
        self.require_project(project_id)
        return self._store.load_project_revision(project_id, revision)

    def update_project(
        self, project: ProjectSpec, *, expected_revision: int
    ) -> StoredProject:
        self.require_project(project.project_id)
        return self._store.update_project(project, expected_revision=expected_revision)

    def delete_project(
        self, project_id: str, *, expected_revision: int | None = None,
    ) -> None:
        self.require_project(project_id)
        self._store.delete_project(project_id, expected_revision=expected_revision)

    def list_artifacts(self, project_id: str) -> list[StoredArtifact]:
        self.require_project(project_id)
        return self._store.list_artifacts(project_id)

    def register_artifact(
        self, *, project_id: str, project_revision: int, kind: str,
        content_type: str, source_path: Path, artifact_id: str | None = None,
    ) -> StoredArtifact:
        self.require_project(project_id)
        return self._store.register_artifact(
            project_id=project_id, project_revision=project_revision, kind=kind,
            content_type=content_type, source_path=source_path, artifact_id=artifact_id,
        )

    def get_artifact(self, artifact_id: str) -> StoredArtifact:
        try:
            artifact = self._store.get_artifact(artifact_id)
        except ProjectNotFoundError:
            raise ProjectNotFoundError("Resource not found") from None
        self.require_project(artifact.project_id)
        return artifact

    def create_or_get_export_job(
        self, *, project_id: str, project_revision: int, export_format: ExportFormat,
    ) -> tuple[StoredExportJob, bool]:
        self.require_project(project_id)
        return self._store.create_or_get_export_job(
            project_id=project_id, project_revision=project_revision,
            export_format=export_format,
        )

    def get_export_job(self, job_id: str) -> StoredExportJob:
        try:
            job = self._store.get_export_job(job_id)
        except ProjectNotFoundError:
            raise ProjectNotFoundError("Resource not found") from None
        self.require_project(job.project_id)
        return job

    def cancel_export_job(self, job_id: str) -> StoredExportJob:
        self.get_export_job(job_id)
        return self._store.cancel_export_job(job_id)
