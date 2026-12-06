"""HTTP orchestration for explicit project imports using the local core workflow."""

from __future__ import annotations

import tempfile
from collections.abc import Callable, Sequence
from pathlib import Path
from time import monotonic
from typing import Annotated
from uuid import NAMESPACE_URL, uuid4, uuid5

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile, status
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool

from datareel.dataset import Dataset, DatasetInference
from datareel.dataset_inference import infer_dataset_columns
from datareel.dataset_review import create_import_review
from datareel.models import PolymarketEventPreview, TimeSeries
from datareel.polymarket_client import PolymarketApiError
from datareel.project import ProjectSpec
from datareel.project_workflow import (
    ProjectWorkflowError,
    create_csv_files_project,
    create_csv_project,
    create_polymarket_project,
    create_table_project,
    preview_polymarket_event,
    shared_polymarket_time_range,
)
from datareel.public_templates import build_template_project
from datareel.table_interpretation import interpret_table
from datareel.tabular import (
    CsvImportError,
    PastedTableError,
    TableParseOptions,
    decode_table_bytes,
    import_csv,
    parse_pasted_table,
)
from datareel.url_parser import InvalidPolymarketUrl

from .auth import PrincipalDependency
from .config import ApiSettings
from .dependencies import get_project_repository, get_settings
from .durable_imports import persist_review
from .entitlements import require_pro
from .errors import DataReelApiError, ErrorDetail
from .persistence import ProjectConflictError, ProjectRepository, find_project_metadata
from .schemas import (
    AmbiguousInterpretation,
    CsvFilesSelectionRequest,
    ImportReviewResponse,
    ImportSelectionRequest,
    PastedTableReviewRequest,
    PolymarketPreviewRequest,
    PolymarketPreviewResponse,
    PolymarketProjectRequest,
    PolymarketRangeRequest,
    PolymarketRangeResponse,
    ProjectCreationResponse,
    SeriesSuggestion,
    TableParsingRequest,
    TableProjectRequest,
    TemplateProjectRequest,
    TemplateProjectResponse,
)

router = APIRouter(prefix="/v1/projects", tags=["projects"])
review_router = APIRouter(prefix="/v1/import-reviews", tags=["imports"])
preview_router = APIRouter(prefix="/v1/imports", tags=["imports"])

PREVIEW_TTL_SECONDS = 10 * 60.0
PREVIEW_CACHE_VERSION = 2

ALLOWED_CSV_CONTENT_TYPES = {
    "application/csv",
    "application/octet-stream",
    "application/vnd.ms-excel",
    "text/csv",
    "text/plain",
    "text/tab-separated-values",
}
SUPPORTED_TABLE_EXTENSIONS = {".csv", ".tsv", ".txt"}
AMBIGUOUS_FINDING_TYPES = {
    "ambiguous_type",
    "ambiguous_currency",
    "inconsistent_unit",
    "invalid_datetime",
    "mixed_format",
    "mixed_type",
}

SettingsDependency = Annotated[ApiSettings, Depends(get_settings)]
RepositoryDependency = Annotated[ProjectRepository, Depends(get_project_repository)]


def _require_polymarket_pro(
    request: Request, repository: RepositoryDependency,
) -> None:
    require_pro(
        repository, hosted=request.app.state.settings.runtime_mode == "hosted",
        feature="polymarket",
    )


POLYMARKET_PRO = [Depends(_require_polymarket_pro)]


@router.post("/from-template", response_model=TemplateProjectResponse)
def create_template_project_endpoint(
    payload: TemplateProjectRequest,
    principal: PrincipalDependency,
    repository: RepositoryDependency,
) -> TemplateProjectResponse:
    """Copy reviewed bundled data once per explicit owner-bound save intent."""
    intent = f"plotize:template:v1:{principal.user_id}:{payload.intent}"
    project_id = str(uuid5(NAMESPACE_URL, intent))
    if find_project_metadata(repository, project_id) is not None:
        return TemplateProjectResponse(project_id=project_id, reused=True)
    project = build_template_project(
        payload.template,
        project_id=project_id,
        title=payload.title,
        style=payload.style,
        accent=payload.accent,
        highlights=payload.highlights,
    )
    try:
        create = getattr(repository, "create_import_project", repository.create_project)
        create(project)
    except (ProjectConflictError, DataReelApiError):
        # A concurrent replay can hit either the unique ID or the full last-slot quota.
        if find_project_metadata(repository, project_id) is None:
            raise
        return TemplateProjectResponse(project_id=project_id, reused=True)
    return TemplateProjectResponse(project_id=project_id, reused=False)


@review_router.post("/csv", response_model=ImportReviewResponse)
async def review_csv_import_endpoint(
    file: Annotated[UploadFile, File()],
    settings: SettingsDependency,
    repository: RepositoryDependency,
    options: Annotated[str | None, Form()] = None,
    request: Request = None,
) -> ImportReviewResponse:
    """Parse one CSV without persisting a project or choosing its interpretation."""
    with _temporary_upload_directory(repository) as temporary_directory:
        paths, names = await _stage_csv_uploads(
            [file],
            directory=Path(temporary_directory),
            settings=settings,
            minimum_count=1,
        )
        parsing = _parse_optional_table_options(options)
        datasets = [
            _with_upload_name(
                _run_dataset_import(
                    lambda: import_csv(paths[0], options=_table_parse_options(parsing))
                ),
                names[0],
            )
        ]
        return await run_in_threadpool(
            persist_review,
            request,
            repository,
            paths,
            names,
            _review_imported_datasets(datasets, locators=names),
            "csv",
        )


@review_router.post("/csv-files", response_model=ImportReviewResponse)
async def review_csv_files_import_endpoint(
    files: Annotated[list[UploadFile], File()],
    settings: SettingsDependency,
    repository: RepositoryDependency,
    options: Annotated[str | None, Form()] = None,
    request: Request = None,
) -> ImportReviewResponse:
    """Parse several CSVs without creating a project or inferring one selection."""
    with _temporary_upload_directory(repository) as temporary_directory:
        paths, names = await _stage_csv_uploads(
            files,
            directory=Path(temporary_directory),
            settings=settings,
            minimum_count=2,
        )
        parsing = _parse_optional_table_options(options)
        datasets = [
            _with_upload_name(
                _run_dataset_import(
                    lambda path=path: import_csv(
                        path, options=_table_parse_options(parsing)
                    )
                ),
                name,
            )
            for path, name in zip(paths, names, strict=True)
        ]
        return await run_in_threadpool(
            persist_review,
            request,
            repository,
            paths,
            names,
            _review_imported_datasets(datasets, locators=names),
            "csv-files",
        )


@review_router.post("/table", response_model=ImportReviewResponse)
def review_table_import_endpoint(
    payload: PastedTableReviewRequest,
    settings: SettingsDependency,
    repository: RepositoryDependency,
    request: Request,
) -> ImportReviewResponse:
    """Parse pasted text without creating a project or applying any transformation."""
    _validate_table_size(payload.text, settings)
    dataset = _run_dataset_import(
        lambda: parse_pasted_table(
            payload.text,
            options=TableParseOptions(
                delimiter=payload.delimiter,
                header_row=payload.header_row,
                date_format=payload.date_format,
            ),
        )
    )
    response = _review_imported_datasets([dataset], locators=["inline://pasted-table"])
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "pasted.txt"
        path.write_bytes(payload.text.encode("utf-8"))
        return persist_review(
            request, repository, [path], ["pasted.txt"], response, "table"
        )


@review_router.post(
    "/polymarket", response_model=ImportReviewResponse, dependencies=POLYMARKET_PRO,
)
async def review_polymarket_import_endpoint(
    payload: PolymarketProjectRequest,
    request: Request,
) -> ImportReviewResponse:
    """Fetch verified Polymarket evidence before the user persists a project."""
    project = await _run_polymarket_import(payload, request)
    return _review_imported_datasets(
        project.datasets,
        locators=None,
        detected_series=project.selected_series,
    )


@preview_router.post(
    "/polymarket/preview", response_model=PolymarketPreviewResponse,
    dependencies=POLYMARKET_PRO,
)
async def preview_polymarket_event_endpoint(
    payload: PolymarketPreviewRequest,
    request: Request,
) -> PolymarketPreviewResponse:
    """Resolve selectable event markets and their actual observed availability."""
    preview = await _run_polymarket_preview(payload.url, request)
    preview_id = f"pmp_{uuid4().hex}"
    _preview_cache(request)[preview_id] = (
        monotonic() + PREVIEW_TTL_SECONDS,
        preview,
    )
    return PolymarketPreviewResponse(**preview.model_dump(), preview_id=preview_id)


@preview_router.post(
    "/polymarket/range", response_model=PolymarketRangeResponse,
    dependencies=POLYMARKET_PRO,
)
def preview_polymarket_range_endpoint(
    payload: PolymarketRangeRequest,
    request: Request,
) -> PolymarketRangeResponse:
    """Calculate one selection's shared observed time range without refetching."""
    preview = _cached_preview(request, payload.preview_id)
    try:
        earliest, latest = shared_polymarket_time_range(
            preview,
            market_ids=payload.selected_market_ids,
            outcome=payload.outcome,
        )
    except ProjectWorkflowError as error:
        raise _api_error(
            status_code=422,
            code="invalid_market_selection",
            title="Selected markets do not share usable history",
            detail=str(error),
        ) from error
    return PolymarketRangeResponse(
        earliest_timestamp=earliest,
        latest_timestamp=latest,
        selected_market_ids=payload.selected_market_ids,
        outcome=payload.outcome,
    )


@router.post(
    "/csv",
    response_model=ProjectCreationResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_csv_project_endpoint(
    options: Annotated[str, Form()],
    file: Annotated[UploadFile, File()],
    settings: SettingsDependency,
    repository: RepositoryDependency,
    request: Request = None,
) -> ProjectCreationResponse:
    """Create a project from one bounded UTF-8 CSV upload and explicit choices."""
    selection = _parse_options(options, ImportSelectionRequest)
    with _temporary_upload_directory(repository) as temporary_directory:
        paths, names = await _stage_csv_uploads(
            [file],
            directory=Path(temporary_directory),
            settings=settings,
            minimum_count=1,
        )
        project = _run_import(
            lambda: create_csv_project(
                path=paths[0],
                title=selection.title,
                input_format=selection.input_format,
                time_column=selection.time_column,
                category_column=selection.category_column,
                value_columns=selection.value_columns,
                series_labels=selection.series_labels,
                unit=selection.unit,
                unit_metadata=selection.unit_metadata,
                max_candidates=selection.max_candidates,
                parse_options=TableParseOptions(
                    delimiter=selection.delimiter,
                    header_row=selection.header_row,
                    date_format=selection.date_format,
                ),
                source_name=names[0],
            )
        )
        retained = await run_in_threadpool(
            persist_review,
            request,
            repository,
            paths,
            names,
            _review_imported_datasets(project.datasets, locators=names),
            "csv",
        )
    result = _persist_imported_project(project, repository, locators=names)
    return _link_originals(repository, retained.review_id, result)


@router.post(
    "/csv-files",
    response_model=ProjectCreationResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_csv_files_project_endpoint(
    options: Annotated[str, Form()],
    files: Annotated[list[UploadFile], File()],
    settings: SettingsDependency,
    repository: RepositoryDependency,
    request: Request = None,
) -> ProjectCreationResponse:
    """Create one multi-series project from bounded UTF-8 CSV uploads."""
    selection = _parse_options(options, CsvFilesSelectionRequest)
    with _temporary_upload_directory(repository) as temporary_directory:
        paths, names = await _stage_csv_uploads(
            files,
            directory=Path(temporary_directory),
            settings=settings,
            minimum_count=2,
        )
        project = _run_import(
            lambda: create_csv_files_project(
                paths=paths,
                title=selection.title,
                time_column=selection.time_column,
                value_column=selection.value_column,
                labels=selection.labels or [Path(name).stem for name in names],
                unit=selection.unit,
                unit_metadata=selection.unit_metadata,
                max_candidates=selection.max_candidates,
                parse_options=TableParseOptions(
                    delimiter=selection.delimiter,
                    header_row=selection.header_row,
                    date_format=selection.date_format,
                ),
                source_names=names,
            )
        )
        retained = await run_in_threadpool(
            persist_review,
            request,
            repository,
            paths,
            names,
            _review_imported_datasets(project.datasets, locators=names),
            "csv-files",
        )
    result = _persist_imported_project(project, repository, locators=names)
    return _link_originals(repository, retained.review_id, result)


@router.post(
    "/table",
    response_model=ProjectCreationResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_table_project_endpoint(
    payload: TableProjectRequest,
    settings: SettingsDependency,
    repository: RepositoryDependency,
    request: Request = None,
) -> ProjectCreationResponse:
    """Create a project from bounded pasted text and explicit interpretation."""
    _validate_table_size(payload.text, settings)
    project = _run_import(
        lambda: create_table_project(
            text=payload.text,
            locator="inline://pasted-table",
            title=payload.title,
            input_format=payload.input_format,
            time_column=payload.time_column,
            category_column=payload.category_column,
            value_columns=payload.value_columns,
            series_labels=payload.series_labels,
            unit=payload.unit,
            unit_metadata=payload.unit_metadata,
            max_candidates=payload.max_candidates,
            parse_options=TableParseOptions(
                delimiter=payload.delimiter,
                header_row=payload.header_row,
                date_format=payload.date_format,
            ),
        )
    )
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "pasted.txt"
        path.write_bytes(payload.text.encode("utf-8"))
        retained = persist_review(
            request,
            repository,
            [path],
            ["pasted.txt"],
            _review_imported_datasets(project.datasets, locators=None),
            "table",
        )
    result = _persist_imported_project(
        project,
        repository,
        locators=["inline://pasted-table"],
    )
    return _link_originals(repository, retained.review_id, result)


def _link_originals(repository, review_id, result):
    if review_id:
        with repository._transaction() as connection:
            connection.execute(
                "UPDATE plotize.import_sessions SET status='completed',project_id=%s "
                "WHERE session_id=%s",
                (result.project_id, review_id),
            )
    return result


@router.post(
    "/polymarket",
    response_model=ProjectCreationResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=POLYMARKET_PRO,
)
async def create_polymarket_project_endpoint(
    payload: PolymarketProjectRequest,
    request: Request,
    repository: RepositoryDependency,
) -> ProjectCreationResponse:
    """Fetch an explicit Polymarket event selection through the core connector."""
    project = await _run_polymarket_import(payload, request)
    return _persist_imported_project(project, repository, locators=None)


async def _run_polymarket_import(
    payload: PolymarketProjectRequest, request: Request
) -> ProjectSpec:
    url = payload.url
    cached_preview: PolymarketEventPreview | None = None
    if payload.preview_id:
        cached_entry = _preview_cache(request).get(payload.preview_id)
        if cached_entry is not None:
            cached_preview = cached_entry[1]
    if url is None and cached_preview is not None:
        url = cached_preview.url
    if url is None and payload.event_id:
        url = f"https://polymarket.com/event/{payload.event_id}"
    if url is None:
        raise _api_error(
            status_code=422,
            code="validation_failed",
            title="Validation failed",
            detail="A Polymarket URL or an active preview is required.",
        )
    if cached_preview is not None:
        if payload.event_id is not None and payload.event_id != cached_preview.event_id:
            raise _api_error(
                status_code=409,
                code="stale_preview",
                title="Event preview is no longer current",
                detail="The selected event does not match the current preview.",
            )
    if payload.selected_market_ids:
        fresh_preview = await _run_polymarket_preview(
            url,
            request,
            market_ids=payload.selected_market_ids,
            outcome=payload.outcome,
        )
        if payload.event_id is not None and fresh_preview.event_id != payload.event_id:
            raise _api_error(
                status_code=409,
                code="stale_preview",
                title="Event preview is no longer current",
                detail="The selected event changed while availability was refreshed.",
            )
        try:
            earliest, latest = shared_polymarket_time_range(
                fresh_preview,
                market_ids=payload.selected_market_ids,
                outcome=payload.outcome,
            )
        except ProjectWorkflowError as error:
            raise _api_error(
                status_code=409,
                code="stale_preview",
                title="Event availability changed",
                detail=str(error),
            ) from error
        if payload.start < earliest or payload.end > latest:
            raise _api_error(
                status_code=409,
                code="stale_preview",
                title="Selected time range is no longer available",
                detail="The selected time range is no longer available.",
            )
    try:
        return await create_polymarket_project(
            url=url,
            title=payload.title,
            markets=payload.markets or "all",
            market_ids=payload.selected_market_ids or None,
            outcome=payload.outcome,
            start=payload.start,
            end=payload.end,
            max_candidates=payload.max_candidates,
            client=request.app.state.polymarket_client,
        )
    except (
        InvalidPolymarketUrl,
        PolymarketApiError,
        ProjectWorkflowError,
        ValueError,
    ) as error:
        raise _api_error(
            status_code=422,
            code="source_import_failed",
            title="Polymarket import failed",
            detail=str(error),
        ) from error


async def _run_polymarket_preview(
    url: str,
    request: Request,
    *,
    market_ids: list[str] | None = None,
    outcome: str | None = None,
) -> PolymarketEventPreview:
    try:
        return await preview_polymarket_event(
            url=url,
            client=request.app.state.polymarket_client,
            market_ids=market_ids,
            outcome=outcome,
        )
    except (
        InvalidPolymarketUrl,
        PolymarketApiError,
        ProjectWorkflowError,
        ValueError,
    ) as error:
        raise _api_error(
            status_code=422,
            code="source_import_failed",
            title="Polymarket event could not be loaded",
            detail=str(error),
        ) from error


def _preview_cache(request: Request) -> dict[str, tuple[float, PolymarketEventPreview]]:
    app = request.app
    if (
        getattr(app.state, "polymarket_preview_cache_version", None)
        != PREVIEW_CACHE_VERSION
    ):
        app.state.polymarket_preview_cache = {}
        app.state.owned_polymarket_preview_caches = {}
        app.state.polymarket_preview_cache_version = PREVIEW_CACHE_VERSION
    if app.state.settings.runtime_mode == "hosted":
        caches = getattr(app.state, "owned_polymarket_preview_caches", None)
        if caches is None:
            caches = {}
            app.state.owned_polymarket_preview_caches = caches
        cache = caches.setdefault(request.state.principal.user_id, {})
    else:
        cache = getattr(app.state, "polymarket_preview_cache", None)
    if cache is None:
        cache = {}
        app.state.polymarket_preview_cache = cache
    now = monotonic()
    for preview_id, (expires_at, _) in list(cache.items()):
        if expires_at <= now:
            del cache[preview_id]
    return cache


def _cached_preview(request: Request, preview_id: str) -> PolymarketEventPreview:
    cached = _preview_cache(request).get(preview_id)
    if cached is None:
        raise _api_error(
            status_code=409,
            code="stale_preview",
            title="Event preview expired",
            detail="Reload the event before continuing.",
        )
    return cached[1]


def _parse_options[T: ImportSelectionRequest | CsvFilesSelectionRequest](
    value: str, model: type[T]
) -> T:
    try:
        return model.model_validate_json(value)
    except ValidationError as error:
        raise _api_error(
            status_code=422,
            code="validation_failed",
            title="Validation failed",
            detail="CSV import options are invalid.",
            errors=[
                ErrorDetail(
                    path=list(item["loc"]),
                    code=str(item["type"]),
                    message=str(item["msg"]),
                )
                for item in error.errors()
            ],
        ) from error


def _parse_optional_table_options(value: str | None) -> TableParsingRequest:
    if value is None:
        return TableParsingRequest()
    try:
        return TableParsingRequest.model_validate_json(value)
    except ValidationError as error:
        raise _api_error(
            status_code=422,
            code="validation_failed",
            title="Validation failed",
            detail="Table parsing options are invalid.",
        ) from error


def _table_parse_options(options: TableParsingRequest) -> TableParseOptions:
    return TableParseOptions(
        delimiter=options.delimiter,
        header_row=options.header_row,
        date_format=options.date_format,
    )


async def _stage_csv_uploads(
    uploads: Sequence[UploadFile],
    *,
    directory: Path,
    settings: ApiSettings,
    minimum_count: int,
) -> tuple[list[Path], list[str]]:
    if not minimum_count <= len(uploads) <= settings.max_upload_files:
        raise _api_error(
            status_code=422,
            code="invalid_file_count",
            title="Invalid CSV upload count",
            detail=(
                f"Provide between {minimum_count} and {settings.max_upload_files} "
                "CSV files."
            ),
        )
    paths: list[Path] = []
    names: list[str] = []
    total_size = 0
    for index, upload in enumerate(uploads):
        filename = _safe_csv_filename(upload)
        contents, size = await _read_utf8_upload(upload, settings.max_upload_bytes)
        total_size += size
        if total_size > settings.max_total_upload_bytes:
            raise _api_error(
                status_code=413,
                code="upload_batch_too_large",
                title="CSV upload batch is too large",
                detail=(
                    "All CSV uploads in one request may contain at most "
                    f"{settings.max_total_upload_bytes} bytes."
                ),
            )
        extension = Path(filename).suffix.casefold()
        destination = directory / f"{index:03d}-{uuid4().hex}{extension}"
        destination.write_bytes(contents)
        paths.append(destination)
        names.append(filename)
    return paths, names


def _safe_csv_filename(upload: UploadFile) -> str:
    filename = upload.filename or ""
    if (
        not filename
        or "/" in filename
        or "\\" in filename
        or Path(filename).name != filename
        or Path(filename).suffix.casefold() not in SUPPORTED_TABLE_EXTENSIONS
    ):
        raise _api_error(
            status_code=415,
            code="unsupported_filename",
            title="Unsupported upload filename",
            detail=(
                "Choose a CSV, TSV, or TXT file. Folder paths are not allowed "
                "in upload names."
            ),
        )
    if upload.content_type and upload.content_type not in ALLOWED_CSV_CONTENT_TYPES:
        raise _api_error(
            status_code=415,
            code="unsupported_media_type",
            title="Unsupported upload type",
            detail="Only CSV, TSV, and plain-text table uploads are supported.",
        )
    return filename


async def _read_utf8_upload(upload: UploadFile, maximum_size: int) -> tuple[bytes, int]:
    chunks: list[bytes] = []
    size = 0
    while chunk := await upload.read(1024 * 1024):
        size += len(chunk)
        if size > maximum_size:
            raise _api_error(
                status_code=413,
                code="upload_too_large",
                title="CSV upload is too large",
                detail=f"Each CSV upload may contain at most {maximum_size} bytes.",
            )
        chunks.append(chunk)
    contents = b"".join(chunks)
    try:
        decode_table_bytes(contents)
    except UnicodeDecodeError as error:
        raise _api_error(
            status_code=422,
            code="invalid_encoding",
            title="Unsupported text encoding",
            detail="Save the table as UTF-8 or BOM-marked Unicode text.",
        ) from error
    return contents, size


def _with_upload_name(dataset: Dataset, filename: str) -> Dataset:
    """Expose the original upload name without using it as a filesystem path."""
    return dataset.model_copy(
        update={
            "title": Path(filename).stem,
            "source": dataset.source.model_copy(update={"name": filename}),
        }
    )


def _run_import(factory: Callable[[], ProjectSpec]) -> ProjectSpec:
    try:
        return factory()
    except (
        CsvImportError,
        PastedTableError,
        ProjectWorkflowError,
        ValueError,
    ) as error:
        raise _api_error(
            status_code=422,
            code="source_import_failed",
            title="Data import failed",
            detail=str(error),
        ) from error


def _run_dataset_import(factory: Callable[[], Dataset]) -> Dataset:
    try:
        return factory()
    except (CsvImportError, PastedTableError, ValueError) as error:
        raise _api_error(
            status_code=422,
            code="source_import_failed",
            title="Data import failed",
            detail=str(error),
        ) from error


def _validate_table_size(text: str, settings: ApiSettings) -> None:
    if len(text) > settings.max_table_characters:
        raise _api_error(
            status_code=413,
            code="table_too_large",
            title="Pasted table is too large",
            detail=(
                f"Pasted tables may contain at most {settings.max_table_characters} "
                "characters."
            ),
        )


def _review_imported_datasets(
    datasets: list[Dataset],
    *,
    locators: list[str] | None,
    detected_series: list[TimeSeries] | None = None,
) -> ImportReviewResponse:
    safe_datasets = _replace_dataset_locators(datasets, locators)
    reviews = [create_import_review(dataset) for dataset in safe_datasets]
    inferences = [
        infer_dataset_columns(dataset, quality_findings=review.findings)
        for dataset, review in zip(safe_datasets, reviews, strict=True)
    ]
    return ImportReviewResponse(
        datasets=safe_datasets,
        reviews=reviews,
        inferences=inferences,
        ambiguous_interpretations=_ambiguous_interpretations(inferences),
        detected_series=detected_series or [],
        series_suggestions=_series_suggestions(safe_datasets, inferences),
        interpretations=[interpret_table(dataset) for dataset in safe_datasets],
    )


def _series_suggestions(
    datasets: list[Dataset], inferences: list[DatasetInference]
) -> list[SeriesSuggestion]:
    columns_by_dataset = {
        dataset.dataset_id: {column.id: column for column in dataset.columns}
        for dataset in datasets
    }
    suggestions: list[SeriesSuggestion] = []
    for inference in inferences:
        columns = columns_by_dataset[inference.dataset_id]
        for column_inference in inference.columns:
            measure = next(
                (
                    suggestion
                    for suggestion in column_inference.role_suggestions
                    if suggestion.role == "measure"
                ),
                None,
            )
            if measure is None:
                continue
            column = columns[column_inference.column_id]
            suggestions.append(
                SeriesSuggestion(
                    dataset_id=inference.dataset_id,
                    column_id=column.id,
                    label=column.name,
                    reasons=measure.reasons,
                )
            )
    return suggestions


def _persist_imported_project(
    project: ProjectSpec,
    repository: ProjectRepository,
    *,
    locators: list[str] | None,
) -> ProjectCreationResponse:
    safe_project = _replace_temporary_locators(project, locators)
    import_project_id = getattr(repository, "import_project_id", None)
    if import_project_id is not None:
        safe_project = safe_project.model_copy(update={"project_id": import_project_id})
    try:
        create = getattr(repository, "create_import_project", None)
        stored = (create or repository.create_project)(safe_project)
    except ValueError as error:
        raise _api_error(
            status_code=500,
            code="project_persistence_failed",
            title="Project persistence failed",
            detail="The imported project could not be saved.",
        ) from error
    if create is not None or import_project_id is not None:
        safe_project = repository.load_project(stored.project_id)
    reviews = [create_import_review(dataset) for dataset in safe_project.datasets]
    inferences = [
        infer_dataset_columns(dataset, quality_findings=review.findings)
        for dataset, review in zip(safe_project.datasets, reviews, strict=True)
    ]
    return ProjectCreationResponse(
        project_id=stored.project_id,
        revision=stored.revision,
        project=safe_project,
        reviews=reviews,
        inferences=inferences,
        ambiguous_interpretations=_ambiguous_interpretations(inferences),
        interpretations=[interpret_table(dataset) for dataset in safe_project.datasets],
    )


def _replace_temporary_locators(
    project: ProjectSpec, locators: list[str] | None
) -> ProjectSpec:
    if locators is None:
        return project
    virtual_locators = [
        locator if locator.startswith("inline://") else f"upload://{locator}"
        for locator in locators
    ]
    datasets = _replace_dataset_locators(project.datasets, locators)
    sources = [
        source.model_copy(update={"locator": virtual_locators[index]})
        for index, source in enumerate(project.sources)
    ]
    return project.model_copy(update={"datasets": datasets, "sources": sources})


def _replace_dataset_locators(
    datasets: list[Dataset], locators: list[str] | None
) -> list[Dataset]:
    if locators is None:
        return datasets
    virtual_locators = [
        locator if locator.startswith("inline://") else f"upload://{locator}"
        for locator in locators
    ]
    if len(datasets) != len(virtual_locators):
        raise ValueError("dataset locators must match the imported datasets")
    return [
        dataset.model_copy(
            update={
                "source": dataset.source.model_copy(
                    update={
                        "locator": virtual_locators[index],
                        "snapshot_ref": virtual_locators[index],
                    }
                )
            }
        )
        for index, dataset in enumerate(datasets)
    ]


def _ambiguous_interpretations(
    inferences: list[DatasetInference],
) -> list[AmbiguousInterpretation]:
    results: list[AmbiguousInterpretation] = []
    for inference in inferences:
        findings_by_column: dict[str, list[str]] = {}
        for finding in inference.quality_findings:
            if finding.type not in AMBIGUOUS_FINDING_TYPES:
                continue
            for column_id in finding.column_ids:
                findings_by_column.setdefault(column_id, []).append(finding.message)
        for column in inference.columns:
            role_tie = _has_close_candidates(column.role_suggestions)
            unit_tie = _has_close_candidates(column.unit_suggestions)
            reasons = findings_by_column.get(column.column_id, [])
            if role_tie:
                reasons.append(
                    "Several semantic role suggestions have similar confidence."
                )
            if unit_tie:
                reasons.append("Several unit suggestions have similar confidence.")
            if reasons:
                results.append(
                    AmbiguousInterpretation(
                        dataset_id=inference.dataset_id,
                        column_id=column.column_id,
                        reasons=sorted(set(reasons)),
                    )
                )
    return results


def _has_close_candidates(candidates: Sequence[object]) -> bool:
    if len(candidates) < 2:
        return False
    first = candidates[0].confidence  # type: ignore[attr-defined]
    second = candidates[1].confidence  # type: ignore[attr-defined]
    return abs(first - second) <= 0.1


def _temporary_upload_directory(repository: ProjectRepository):
    root = getattr(repository, "root", None)
    if not isinstance(root, Path):
        return tempfile.TemporaryDirectory()
    temporary_root = root / "temporary-imports"
    temporary_root.mkdir(parents=True, exist_ok=True)
    return tempfile.TemporaryDirectory(dir=temporary_root)


def _api_error(
    *,
    status_code: int,
    code: str,
    title: str,
    detail: str,
    errors: list[ErrorDetail] | None = None,
) -> DataReelApiError:
    return DataReelApiError(
        status=status_code,
        code=code,
        title=title,
        detail=detail,
        errors=errors,
    )
