"""Replaceable local execution of persistent PNG, HTML, and MP4 export jobs."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from typing import Protocol

from datareel.design_images import design_asset_refs, design_image_scope
from datareel.project import ProjectSpec
from datareel.project_exports import (
    ProjectExportError,
    export_project,
    render_project_mp4,
)

from .persistence import (
    ArtifactRepository,
    ExportJobRepository,
    ProjectRepositoryError,
    StoredExportJob,
)


class ExportJobStore(ExportJobRepository, ArtifactRepository, Protocol):
    """The storage capabilities needed by a job runner, not an implementation."""

    def load_design_image(self, project_id: str, asset_id: str) -> bytes: ...


def load_local_design_images(
    repository: ExportJobStore, project: ProjectSpec,
) -> dict[str, bytes]:
    chart_type = project.chart_spec.chart_type if project.chart_spec else None
    return {
        identifier: repository.load_design_image(project.project_id, identifier)
        for identifier in dict.fromkeys(
            ref.asset_id for ref in design_asset_refs(
                project.design_profile, chart_type
            )
        )
    }


class ExportJobRunner(Protocol):
    """Submission boundary that can later target an external worker queue."""

    def submit(self, job_id: str) -> None:
        """Request eventual processing of a persisted job ID."""


class DeferredExportJobRunner:
    """Leave durable jobs queued for a separately deployed local worker."""

    def submit(self, job_id: str) -> None:
        """Jobs are claimed by the worker polling the shared repository."""
        del job_id


class LocalExportJobRunner:
    """Small in-process worker; durable claiming prevents duplicate execution."""

    def __init__(
        self, repository: ExportJobStore, *, stale_after_seconds: int = 20 * 60
    ) -> None:
        self.repository = repository
        self.stale_after_seconds = stale_after_seconds
        self._executor = ThreadPoolExecutor(
            max_workers=1, thread_name_prefix="datareel-export"
        )

    def submit(self, job_id: str) -> None:
        """Schedule a persisted job; duplicate submissions are harmless claims."""
        self._executor.submit(self.run, job_id)

    def run(self, job_id: str) -> None:
        """Claim and execute one job synchronously for tests or a local worker."""
        self._recover_stale_jobs()
        job = self.repository.claim_export_job(job_id)
        if job is None:
            return
        self._run_claimed(job)

    def run_next(self) -> bool:
        """Claim and execute the next queued job, returning whether work existed."""
        self._recover_stale_jobs()
        job = self.repository.claim_next_export_job()
        if job is None:
            return False
        self._run_claimed(job)
        return True

    def _recover_stale_jobs(self) -> None:
        self.repository.recover_stale_export_jobs(
            datetime.now(UTC) - timedelta(seconds=self.stale_after_seconds)
        )

    def _run_claimed(self, job: StoredExportJob) -> None:
        """Execute an already-claimed job without a second state transition."""
        started = perf_counter()
        stdout = ""
        stderr = ""
        exit_code = 0
        try:
            with TemporaryDirectory(prefix="datareel-export-") as temporary_directory:
                output_path = _output_path(Path(temporary_directory), job)
                project = self.repository.load_project_revision(
                    job.project_id, job.project_revision
                )
                images = load_local_design_images(self.repository, project)
                with design_image_scope(images):
                    if job.export_format == "mp4":
                        result = render_project_mp4(project, output_path)
                        stdout = result.stdout
                        stderr = result.stderr
                        exit_code = result.exit_code
                    else:
                        export_project(
                            project,
                            output_path=output_path,
                            export_format=job.export_format,
                        )
                artifact = self.repository.register_artifact(
                    project_id=job.project_id,
                    project_revision=job.project_revision,
                    kind=_artifact_kind(job.export_format),
                    content_type=_content_type(job.export_format),
                    source_path=output_path,
                )
            self.repository.complete_export_job(
                job.job_id,
                artifact_id=artifact.artifact_id,
                artifact_path=artifact.path,
                stdout=stdout,
                stderr=stderr,
                exit_code=exit_code,
                duration_seconds=perf_counter() - started,
            )
        except ProjectExportError as error:
            self.repository.fail_export_job(
                job.job_id,
                stdout=error.stdout,
                stderr=error.stderr,
                exit_code=error.exit_code,
                duration_seconds=perf_counter() - started,
                error_code="export_failed",
                error_message=str(error),
            )
        except (OSError, ProjectRepositoryError, ValueError) as error:
            self.repository.fail_export_job(
                job.job_id,
                stdout=stdout,
                stderr=stderr,
                exit_code=exit_code,
                duration_seconds=perf_counter() - started,
                error_code="export_execution_failed",
                error_message=str(error),
            )


def _output_path(directory: Path, job: StoredExportJob) -> Path:
    return directory / f"chart.{job.export_format}"


def _artifact_kind(export_format: str) -> str:
    return {"png": "chart_png", "html": "chart_html", "mp4": "video_mp4"}[export_format]


def _content_type(export_format: str) -> str:
    return {"png": "image/png", "html": "text/html", "mp4": "video/mp4"}[export_format]
