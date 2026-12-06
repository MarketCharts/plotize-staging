"""HTTP adapters for durable, renderer-independent project export jobs."""

from __future__ import annotations

import re
from typing import Annotated, cast

from fastapi import APIRouter, Depends, Request, status
from fastapi.responses import FileResponse, Response, StreamingResponse

from .dependencies import get_export_job_runner, get_project_repository
from .errors import DataReelApiError
from .export_jobs import ExportJobRunner
from .persistence import (
    ArtifactRepository,
    ExportJobRepository,
    ProjectConflictError,
    ProjectNotFoundError,
    ProjectRepository,
    ProjectRepositoryError,
    StoredExportJob,
    find_project_metadata,
)
from .schemas import ArtifactResponse, ExportCreateRequest, ExportJobResponse

router = APIRouter(tags=["exports"])
RepositoryDependency = Annotated[ProjectRepository, Depends(get_project_repository)]
RunnerDependency = Annotated[ExportJobRunner, Depends(get_export_job_runner)]


@router.post(
    "/v1/projects/{project_id}/exports",
    response_model=ExportJobResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
def create_export_job(
    project_id: str,
    payload: ExportCreateRequest,
    repository: RepositoryDependency,
    runner: RunnerDependency,
    request: Request,
) -> ExportJobResponse:
    """Persist an export request and submit its job ID to the configured runner."""
    _ensure_revision(repository, project_id, payload.expected_revision)
    from .postgres import PostgresProjectRepository

    if (
        isinstance(repository, PostgresProjectRepository)
        and not request.app.state.settings.hosted_render_enabled
    ):
        raise DataReelApiError(
            status=503,
            code="hosted_exports_unavailable",
            title="Rendering disabled",
            detail="Enable hosted rendering after configuring private storage "
            "and dedicated workers.",
        )
    _ensure_exportable(
        repository, project_id, payload.expected_revision, payload.format,
    )
    job_repository = _job_repository(repository)
    try:
        job, created = job_repository.create_or_get_export_job(
            project_id=project_id,
            project_revision=payload.expected_revision,
            export_format=payload.format,
        )
    except ProjectNotFoundError as error:
        raise _api_not_found(str(error)) from error
    except ProjectRepositoryError as error:
        if "capacity" in str(error).lower():
            raise DataReelApiError(
                status=429,
                code="render_queue_full",
                title="Render queue full",
                detail="Wait for an existing export to finish before trying again.",
            ) from None
        raise DataReelApiError(
            status=422,
            code="export_request_invalid",
            title="Export request invalid",
            detail=str(error),
        ) from error
    if created:
        runner.submit(job.job_id)
    return _response(job)


@router.get("/v1/jobs/{job_id}", response_model=ExportJobResponse)
def inspect_export_job(
    job_id: str,
    repository: RepositoryDependency,
) -> ExportJobResponse:
    """Return durable job state for frontend polling."""
    try:
        return _response(_job_repository(repository).get_export_job(job_id))
    except ProjectNotFoundError as error:
        raise _api_not_found(str(error)) from error


@router.post("/v1/jobs/{job_id}:cancel", response_model=ExportJobResponse)
def cancel_export_job(
    job_id: str,
    repository: RepositoryDependency,
) -> ExportJobResponse:
    """Cancel a queued export before a worker claims it."""
    try:
        return _response(_job_repository(repository).cancel_export_job(job_id))
    except ProjectNotFoundError as error:
        raise _api_not_found(str(error)) from error
    except ProjectConflictError as error:
        raise DataReelApiError(
            status=409,
            code="export_job_not_cancellable",
            title="Export job cannot be cancelled",
            detail=str(error),
        ) from error


@router.get(
    "/v1/projects/{project_id}/artifacts", response_model=list[ArtifactResponse]
)
def list_project_artifacts(
    project_id: str,
    repository: RepositoryDependency,
) -> list[ArtifactResponse]:
    """List registered output metadata for one project without storage paths."""
    try:
        artifacts = _artifact_repository(repository).list_artifacts(project_id)
        return [_artifact_response(item) for item in artifacts]
    except ProjectNotFoundError as error:
        raise _api_not_found(str(error), code="project_not_found") from error


@router.get("/v1/artifacts/{artifact_id}", response_model=ArtifactResponse)
def inspect_artifact(
    artifact_id: str,
    repository: RepositoryDependency,
) -> ArtifactResponse:
    """Return one artifact's safe metadata for preview or download UI."""
    try:
        artifact = _artifact_repository(repository).get_artifact(artifact_id)
        return _artifact_response(artifact)
    except ProjectNotFoundError as error:
        raise _api_not_found(str(error), code="artifact_not_found") from error


@router.get("/v1/artifacts/{artifact_id}/content")
def read_artifact_content(
    artifact_id: str,
    repository: RepositoryDependency,
    request: Request,
) -> Response:
    """Stream a registered generated artifact by opaque ID."""
    try:
        artifact = _artifact_repository(repository).get_artifact(artifact_id)
    except ProjectNotFoundError as error:
        raise _api_not_found(str(error), code="artifact_not_found") from error
    if artifact.object_key:
        from .durable_imports import objects

        adapter = objects(request)
        byte_range = None
        if artifact.format == "mp4" and not request.headers.get("if-range"):
            byte_range = requested_range(
                request.headers.get("range"), artifact.size_bytes
            )
        if byte_range:
            start, end = byte_range
            return StreamingResponse(
                adapter.read_range(
                    artifact.object_key, start, end, artifact.size_bytes
                ),
                status_code=206,
                media_type=artifact.content_type,
                headers={
                    "Cache-Control": "private, no-store",
                    "X-Content-Type-Options": "nosniff",
                    "Accept-Ranges": "bytes",
                    "Content-Range": f"bytes {start}-{end}/{artifact.size_bytes}",
                    "Content-Length": str(end - start + 1),
                },
            )
        return StreamingResponse(
            adapter.read(artifact.object_key, artifact.size_bytes),
            media_type=artifact.content_type,
            headers={
                "Cache-Control": "private, no-store",
                "X-Content-Type-Options": "nosniff",
                "Content-Security-Policy": "sandbox",
                **(
                    {"Content-Disposition": 'attachment; filename="plotize-chart.html"'}
                    if artifact.format == "html"
                    else {}
                ),
                "Content-Length": str(artifact.size_bytes),
                "X-Content-SHA256": artifact.sha256,
                **({"Accept-Ranges": "bytes"} if artifact.format == "mp4" else {}),
            },
        )
    if not artifact.path.is_file():
        raise _api_not_found(
            "The generated artifact is no longer available",
            code="artifact_not_found",
        )
    if (
        request.app.state.settings.runtime_mode == "hosted"
        and artifact.content_type.split(";", 1)[0] == "text/html"
    ):
        return FileResponse(
            artifact.path,
            media_type=artifact.content_type,
            filename="plotize-chart.html",
            content_disposition_type="attachment",
            headers={
                "Content-Security-Policy": "sandbox",
                "X-Content-Type-Options": "nosniff",
            },
        )
    return FileResponse(artifact.path, media_type=artifact.content_type)


def requested_range(value: str | None, size: int) -> tuple[int, int] | None:
    """Accept one bounded, open-ended or suffix HTTP byte range."""
    if value is None:
        return None
    match = re.fullmatch(r"bytes=(\d*)-(\d*)", value) if len(value) <= 80 else None
    if match and (match[1] or match[2]):
        if match[1]:
            start = int(match[1])
            end = min(int(match[2]), size - 1) if match[2] else size - 1
        else:
            start, end = max(0, size - int(match[2])), size - 1
        if 0 <= start <= end < size:
            return start, end
    raise DataReelApiError(
        status=416,
        code="invalid_range",
        title="Invalid video range",
        detail="Request a single byte range within the video.",
    )


def _ensure_revision(
    repository: ProjectRepository, project_id: str, expected_revision: int
) -> None:
    metadata = find_project_metadata(repository, project_id)
    if metadata is None:
        raise _api_not_found(f"Project '{project_id}' was not found")
    if metadata.revision != expected_revision:
        raise DataReelApiError(
            status=409,
            code="project_revision_conflict",
            title="Project revision conflict",
            detail=(
                f"Project '{project_id}' is at revision {metadata.revision}, "
                f"not {expected_revision}."
            ),
        )


def _ensure_exportable(
    repository: ProjectRepository, project_id: str, revision: int, export_format: str
) -> None:
    """Reject unsupported requests before reserving or queueing an export."""
    try:
        project = _job_repository(repository).load_project_revision(
            project_id, revision
        )
    except (ProjectNotFoundError, ProjectRepositoryError) as error:
        raise DataReelApiError(
            status=422,
            code="export_request_invalid",
            title="Export request invalid",
            detail=str(error),
        ) from error
    if project.chart_spec is None:
        raise DataReelApiError(
            status=422,
            code="export_request_invalid",
            title="Export request invalid",
            detail="Select a chart before exporting the project.",
        )
    if export_format == "mp4" and project.design_profile.transparent_background:
        raise DataReelApiError(
            status=422,
            code="mp4_transparency_unsupported",
            title="MP4 needs a solid background",
            detail="Turn off transparency or choose PNG or HTML.",
        )


def _job_repository(repository: ProjectRepository) -> ExportJobRepository:
    return cast(ExportJobRepository, repository)


def _artifact_repository(repository: ProjectRepository) -> ArtifactRepository:
    return cast(ArtifactRepository, repository)


def _api_not_found(
    detail: str, *, code: str = "export_job_not_found"
) -> DataReelApiError:
    return DataReelApiError(
        status=404,
        code=code,
        title=code.replace("_", " ").title(),
        detail=detail,
    )


def _response(job: StoredExportJob) -> ExportJobResponse:
    return ExportJobResponse(
        job_id=job.job_id,
        project_id=job.project_id,
        project_revision=job.project_revision,
        format=job.export_format,
        status=job.status,
        created_at=job.created_at,
        started_at=job.started_at,
        finished_at=job.finished_at,
        stdout=job.stdout,
        stderr=job.stderr,
        exit_code=job.exit_code,
        duration_seconds=job.duration_seconds,
        artifact_id=job.artifact_id,
        error_code=job.error_code,
        error_message=job.error_message,
    )


def _artifact_response(artifact) -> ArtifactResponse:
    return ArtifactResponse(
        artifact_id=artifact.artifact_id,
        project_id=artifact.project_id,
        project_revision=artifact.project_revision,
        kind=artifact.kind,
        format=artifact.format,
        content_type=artifact.content_type,
        size_bytes=artifact.size_bytes,
        sha256=artifact.sha256,
        created_at=artifact.created_at,
        current_renderer=artifact.current_renderer,
    )
