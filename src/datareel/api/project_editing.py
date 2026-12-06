"""HTTP adapters for validated edits to persisted ProjectSpec snapshots."""

from __future__ import annotations

from collections.abc import Callable
from typing import Annotated

from fastapi import APIRouter, Body, Depends, Path, Query, Response, status

from datareel.project import ProjectSpec
from datareel.project_highlights import (
    ProjectHighlightError,
    add_manual_highlight,
    delete_highlight,
    edit_story_moment_presentation,
    movement_presentation,
    reorder_highlights,
    save_custom_highlight,
    select_detected_highlight,
    set_primary_highlight,
    update_highlight,
)
from datareel.project_research import (
    discover_research_highlights,
    set_research_highlight_selected,
)
from datareel.project_text import (
    ProjectTextError,
    add_project_research,
    generate_project_text,
    generate_story_moment_ai,
    override_project_text,
    override_story_moment_copy,
    reject_project_text,
    restore_project_text_fallback,
    select_project_text_option,
    select_story_moment_copy,
)
from datareel.project_workflow import (
    ProjectWorkflowError,
    copy_project_design,
    recommend_charts,
    select_project_series,
    set_project_ai_context,
    set_project_chart,
    set_project_design,
)
from datareel.text_generation import (
    AiGenerationError,
    ResearchProvider,
    TextGenerationProvider,
    configured_research_text_provider,
)

from .config import ApiSettings
from .dependencies import (
    get_project_repository,
    get_research_provider,
    get_settings,
    get_text_provider,
)
from .entitlements import meter_provider, require_pro
from .errors import DataReelApiError
from .persistence import (
    ProjectConflictError,
    ProjectNotFoundError,
    ProjectRepository,
    ProjectRepositoryError,
    find_project_metadata,
)
from .postgres import PostgresProjectRepository
from .schemas import (
    AiContextRequest,
    ChartSelectionRequest,
    CopyDesignRequest,
    CustomHighlightRequest,
    DesignProfileRequest,
    DetectedHighlightRequest,
    HighlightOrderRequest,
    HighlightUpdateRequest,
    ManualHighlightRequest,
    MovementListResponse,
    PrimaryHighlightRequest,
    ProjectMutationRequest,
    ProjectReadResponse,
    ProjectSaveRequest,
    ProjectSummaryResponse,
    ResearchCapabilityResponse,
    ResearchDiscoveryRequest,
    ResearchHighlightListResponse,
    ResearchHighlightSelectionRequest,
    ResearchRequest,
    SeriesSelectionRequest,
    StoryMomentCopyOverrideRequest,
    StoryMomentCopySelectionRequest,
    StoryMomentPresentationRequest,
    TextGenerationRequest,
    TextOptionSelectionRequest,
    TextOverrideRequest,
)

router = APIRouter(prefix="/v1/projects", tags=["projects"])
RepositoryDependency = Annotated[ProjectRepository, Depends(get_project_repository)]
SettingsDependency = Annotated[ApiSettings, Depends(get_settings)]
ResearchProviderDependency = Annotated[
    ResearchProvider | None, Depends(get_research_provider)
]
TextProviderDependency = Annotated[
    TextGenerationProvider | None, Depends(get_text_provider)
]
ProjectMutation = Callable[[ProjectSpec], ProjectSpec]


@router.get("", response_model=list[ProjectSummaryResponse])
def list_saved_projects(repository: RepositoryDependency):
    """List only projects accessible to the request's trusted principal."""
    return [
        ProjectSummaryResponse(
            project_id=item.project_id,
            title=item.title,
            revision=item.revision,
            created_at=item.created_at,
            updated_at=item.updated_at,
        )
        for item in repository.list_projects()
    ]


@router.put("/{project_id}", response_model=ProjectReadResponse)
def save_project(
    project_id: str,
    payload: ProjectSaveRequest,
    repository: RepositoryDependency,
) -> ProjectReadResponse:
    original = _load_project(repository, project_id)
    if (
        payload.project.project_id != project_id
        or payload.project.created_at != original.created_at
    ):
        raise _api_error(
            status_code=422,
            code="invalid_project_identity",
            title="Invalid project",
            detail="Project ID and creation date cannot be changed.",
        )
    image = payload.project.design_profile.background_image
    if image is not None:
        from .durable_imports import require_design_image

        require_design_image(repository, project_id, image.asset)
    for style in payload.project.design_profile.series_styles.values():
        if style.icon is not None:
            from .durable_imports import require_design_image

            require_design_image(repository, project_id, style.icon.asset)
    return _mutate_project(
        repository,
        project_id,
        payload.expected_revision,
        lambda _: payload.project,
    )


@router.get("/{project_id}/revisions/{revision}", response_model=ProjectReadResponse)
def read_project_revision(
    project_id: str,
    revision: Annotated[int, Path(ge=1)],
    repository: RepositoryDependency,
) -> ProjectReadResponse:
    try:
        project = repository.load_project_revision(project_id, revision)
    except ProjectNotFoundError:
        raise _api_error(
            status_code=404,
            code="project_not_found",
            title="Project not found",
            detail="The requested project revision does not exist.",
        ) from None
    return ProjectReadResponse(
        project_id=project_id,
        revision=revision,
        project=project,
    )


@router.delete("/{project_id}", status_code=204)
def delete_saved_project(
    project_id: str,
    repository: RepositoryDependency,
    expected_revision: Annotated[int, Query(gt=0)],
) -> Response:
    _load_project(repository, project_id)
    try:
        repository.delete_project(project_id, expected_revision=expected_revision)
    except ProjectConflictError:
        raise _api_error(
            status_code=409,
            code="project_revision_conflict",
            title="Project changed",
            detail="Reload the project list before deleting this project.",
        ) from None
    except ProjectNotFoundError:
        raise _api_error(
            status_code=404,
            code="project_not_found",
            title="Project not found",
            detail="The requested project does not exist.",
        ) from None
    return Response(status_code=204)


@router.get("/{project_id}", response_model=ProjectReadResponse)
def inspect_project(
    project_id: str,
    repository: RepositoryDependency,
) -> ProjectReadResponse:
    """Return the current immutable project snapshot and revision."""
    metadata = find_project_metadata(repository, project_id)
    if metadata is None:
        raise _api_error(
            status_code=404,
            code="project_not_found",
            title="Project not found",
            detail="The requested project does not exist.",
        )
    # Load the exact immutable revision represented by the response metadata,
    # even if another request saves a newer revision in between these reads.
    project = read_project_revision(project_id, metadata.revision, repository).project
    return ProjectReadResponse(
        project_id=project_id,
        revision=metadata.revision,
        project=project,
    )


@router.get("/{project_id}/files")
def list_original_files(project_id: str, repository: RepositoryDependency):
    from .postgres import PostgresProjectRepository

    _load_project(repository, project_id)
    if not isinstance(repository, PostgresProjectRepository):
        return []
    with repository._transaction() as connection:
        return connection.execute(
            """SELECT f.file_id,f.session_id,f.filename,
            f.size_bytes,f.sha256,f.content_type FROM plotize.uploaded_files f
            JOIN plotize.import_sessions s USING(session_id,owner_id)
            WHERE s.project_id=%s AND f.status='ready' ORDER BY f.ordinal""",
            (project_id,),
        ).fetchall()


@router.put("/{project_id}/ai-context", response_model=ProjectReadResponse)
def update_ai_context(
    project_id: str,
    payload: AiContextRequest,
    repository: RepositoryDependency,
) -> ProjectReadResponse:
    """Persist one optional user-confirmed description for semantic AI actions."""
    return _mutate_project(
        repository,
        project_id,
        payload.expected_revision,
        lambda project: set_project_ai_context(project, payload.ai_context),
    )


@router.post(
    "/{project_id}/recommendations:refresh", response_model=ProjectReadResponse
)
def refresh_recommendations(
    project_id: str,
    payload: ProjectMutationRequest,
    repository: RepositoryDependency,
) -> ProjectReadResponse:
    """Recalculate deterministic chart compatibility for the stored project."""
    return _mutate_project(
        repository, project_id, payload.expected_revision, recommend_charts
    )


@router.put("/{project_id}/chart", response_model=ProjectReadResponse)
def select_chart(
    project_id: str,
    payload: ChartSelectionRequest,
    repository: RepositoryDependency,
) -> ProjectReadResponse:
    """Select one verified compatible chart type."""
    return _mutate_project(
        repository,
        project_id,
        payload.expected_revision,
        lambda project: set_project_chart(project, payload.chart_type),
    )


@router.put("/{project_id}/series", response_model=ProjectReadResponse)
def select_series(
    project_id: str,
    payload: SeriesSelectionRequest,
    repository: RepositoryDependency,
) -> ProjectReadResponse:
    """Select explicit project series and rebuild dependent verified state."""
    return _mutate_project(
        repository,
        project_id,
        payload.expected_revision,
        lambda project: select_project_series(project, payload.series_ids),
    )


@router.get("/{project_id}/movements", response_model=MovementListResponse)
def list_detected_movements(
    project_id: str,
    repository: RepositoryDependency,
) -> MovementListResponse:
    """Return read-only deterministic movement candidates in stored rank order."""
    project = _load_project(repository, project_id)
    metadata = next(
        item for item in repository.list_projects() if item.project_id == project_id
    )
    return MovementListResponse(
        project_id=project_id,
        revision=metadata.revision,
        movements=project.movement_candidates,
        presentations=[
            movement_presentation(project, movement)
            for movement in project.movement_candidates
        ],
    )


@router.get(
    "/{project_id}/research-highlights",
    response_model=ResearchHighlightListResponse,
)
def list_research_highlights(
    project_id: str,
    repository: RepositoryDependency,
    settings: SettingsDependency,
    provider: ResearchProviderDependency,
) -> ResearchHighlightListResponse:
    """Return independent cited events and the local Premium capability state."""
    project = _load_project(repository, project_id)
    metadata = next(
        item for item in repository.list_projects() if item.project_id == project_id
    )
    capability = _research_capability(settings, provider)
    return ResearchHighlightListResponse(
        project_id=project_id,
        revision=metadata.revision,
        capability=capability,
        events=[
            item
            for item in project.research_highlights
            if item.validation_status == "validated"
        ],
    )


@router.post(
    "/{project_id}/research-highlights:discover",
    response_model=ProjectReadResponse,
)
def discover_research_events(
    project_id: str,
    payload: ResearchDiscoveryRequest,
    repository: RepositoryDependency,
    settings: SettingsDependency,
    provider: ResearchProviderDependency,
) -> ProjectReadResponse:
    """Discover clustered external events independently from movement analysis."""
    def discover(project: ProjectSpec) -> ProjectSpec:
        require_pro(
            repository, hosted=settings.runtime_mode == "hosted", feature="research",
        )
        _require_research_capability(settings, provider)
        return discover_research_highlights(
            project,
            scope=payload.scope,
            provider=meter_provider(
                repository,
                provider,
                project_id,
                payload.expected_revision,
                f"research:{payload.scope}:{payload.max_results}:{payload.refresh}",
            ),
            max_results=payload.max_results,
            refresh=payload.refresh,
        )

    return _mutate_project(repository, project_id, payload.expected_revision, discover)


@router.patch(
    "/{project_id}/research-highlights/{research_id}",
    response_model=ProjectReadResponse,
)
def select_research_event(
    project_id: str,
    research_id: str,
    payload: ResearchHighlightSelectionRequest,
    repository: RepositoryDependency,
) -> ProjectReadResponse:
    """Add or remove a saved cited event without running new research."""
    return _mutate_project(
        repository,
        project_id,
        payload.expected_revision,
        lambda project: set_research_highlight_selected(
            project, research_id, selected=payload.selected
        ),
    )


@router.post(
    "/{project_id}/custom-highlights",
    response_model=ProjectReadResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_custom_highlight(
    project_id: str,
    payload: CustomHighlightRequest,
    repository: RepositoryDependency,
) -> ProjectReadResponse:
    """Save user-owned text/time range without inventing movement facts."""
    return _mutate_project(
        repository,
        project_id,
        payload.expected_revision,
        lambda project: save_custom_highlight(
            project, **payload.model_dump(exclude={"expected_revision"})
        ),
    )


@router.put(
    "/{project_id}/story-moments/{story_moment_id}/presentation",
    response_model=ProjectReadResponse,
)
def edit_story_presentation(
    project_id: str,
    story_moment_id: str,
    payload: StoryMomentPresentationRequest,
    repository: RepositoryDependency,
) -> ProjectReadResponse:
    """Change display timing/text/targets without editing source-backed evidence."""
    return _mutate_project(
        repository,
        project_id,
        payload.expected_revision,
        lambda project: edit_story_moment_presentation(
            project,
            story_moment_id,
            **payload.model_dump(exclude={"expected_revision"}),
        ),
    )


@router.delete(
    "/{project_id}/story-moments/{story_moment_id}/presentation",
    response_model=ProjectReadResponse,
)
def restore_story_presentation(
    project_id: str,
    story_moment_id: str,
    payload: Annotated[ProjectMutationRequest, Body()],
    repository: RepositoryDependency,
) -> ProjectReadResponse:
    """Restore original timing/targets, retaining the chosen title."""
    return _mutate_project(
        repository,
        project_id,
        payload.expected_revision,
        lambda project: edit_story_moment_presentation(
            project, story_moment_id, restore=True
        ),
    )


@router.put(
    "/{project_id}/custom-highlights/{highlight_id}",
    response_model=ProjectReadResponse,
)
def edit_custom_highlight(
    project_id: str,
    highlight_id: str,
    payload: CustomHighlightRequest,
    repository: RepositoryDependency,
) -> ProjectReadResponse:
    """Replace custom annotation details under the existing revision guard."""
    return _mutate_project(
        repository,
        project_id,
        payload.expected_revision,
        lambda project: save_custom_highlight(
            project,
            highlight_id=highlight_id,
            **payload.model_dump(exclude={"expected_revision"}),
        ),
    )


@router.post(
    "/{project_id}/highlights",
    response_model=ProjectReadResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_manual_highlight(
    project_id: str,
    payload: ManualHighlightRequest,
    repository: RepositoryDependency,
) -> ProjectReadResponse:
    """Create one exact-observation manual highlight."""
    return _mutate_project(
        repository,
        project_id,
        payload.expected_revision,
        lambda project: add_manual_highlight(
            project,
            series_id=payload.series_id,
            start_timestamp=payload.start_timestamp,
            end_timestamp=payload.end_timestamp,
            highlight_id=payload.highlight_id,
            title=payload.title,
            annotation=payload.annotation,
        ),
    )


@router.post(
    "/{project_id}/highlights:select-detected",
    response_model=ProjectReadResponse,
)
def select_detected_movement(
    project_id: str,
    payload: DetectedHighlightRequest,
    repository: RepositoryDependency,
) -> ProjectReadResponse:
    """Materialize a detected movement as an editable primary highlight."""
    return _mutate_project(
        repository,
        project_id,
        payload.expected_revision,
        lambda project: select_detected_highlight(
            project,
            movement_id=payload.movement_id,
            rank=payload.rank,
            highlight_id=payload.highlight_id,
        ),
    )


@router.patch(
    "/{project_id}/highlights/{highlight_id}", response_model=ProjectReadResponse
)
def edit_highlight(
    project_id: str,
    highlight_id: str,
    payload: HighlightUpdateRequest,
    repository: RepositoryDependency,
) -> ProjectReadResponse:
    """Edit a highlight and recalculate facts from exact stored observations."""
    return _mutate_project(
        repository,
        project_id,
        payload.expected_revision,
        lambda project: update_highlight(
            project,
            highlight_id,
            series_id=payload.series_id,
            start_timestamp=payload.start_timestamp,
            end_timestamp=payload.end_timestamp,
            enabled=payload.enabled,
            overlay_enabled=payload.overlay_enabled,
            highlight_text=payload.highlight_text,
            title=payload.title,
            annotation=payload.annotation,
        ),
    )


@router.delete(
    "/{project_id}/highlights/{highlight_id}", response_model=ProjectReadResponse
)
def remove_highlight(
    project_id: str,
    highlight_id: str,
    payload: Annotated[ProjectMutationRequest, Body()],
    repository: RepositoryDependency,
) -> ProjectReadResponse:
    """Delete one editable highlight without changing detected candidates."""
    return _mutate_project(
        repository,
        project_id,
        payload.expected_revision,
        lambda project: delete_highlight(project, highlight_id),
    )


@router.post(
    "/{project_id}/highlights/{highlight_id}:enable", response_model=ProjectReadResponse
)
def enable_highlight(
    project_id: str,
    highlight_id: str,
    payload: ProjectMutationRequest,
    repository: RepositoryDependency,
) -> ProjectReadResponse:
    """Enable one saved highlight."""
    return _set_highlight_enabled(repository, project_id, highlight_id, payload, True)


@router.post(
    "/{project_id}/highlights/{highlight_id}:disable",
    response_model=ProjectReadResponse,
)
def disable_highlight(
    project_id: str,
    highlight_id: str,
    payload: ProjectMutationRequest,
    repository: RepositoryDependency,
) -> ProjectReadResponse:
    """Disable one saved highlight and clear it if it was primary."""
    return _set_highlight_enabled(repository, project_id, highlight_id, payload, False)


@router.put("/{project_id}/highlights:order", response_model=ProjectReadResponse)
def set_highlight_order(
    project_id: str,
    payload: HighlightOrderRequest,
    repository: RepositoryDependency,
) -> ProjectReadResponse:
    """Set a complete deterministic display order for all highlights."""
    return _mutate_project(
        repository,
        project_id,
        payload.expected_revision,
        lambda project: reorder_highlights(project, payload.highlight_ids),
    )


@router.put("/{project_id}/highlights:primary", response_model=ProjectReadResponse)
def choose_primary_highlight(
    project_id: str,
    payload: PrimaryHighlightRequest,
    repository: RepositoryDependency,
) -> ProjectReadResponse:
    """Choose one enabled highlight as the primary presentation focus."""
    return _mutate_project(
        repository,
        project_id,
        payload.expected_revision,
        lambda project: set_primary_highlight(project, payload.highlight_id),
    )


@router.post("/{project_id}/research", response_model=ProjectReadResponse)
def add_research(
    project_id: str,
    payload: ResearchRequest,
    repository: RepositoryDependency,
) -> ProjectReadResponse:
    """Attach user-reviewed cited context without claiming causation."""
    return _mutate_project(
        repository,
        project_id,
        payload.expected_revision,
        lambda project: add_project_research(
            project,
            highlight_id=payload.highlight_id,
            title=payload.title,
            source=payload.source,
            source_url=payload.source_url,
            publication_date=payload.publication_date,
            event_date=payload.event_date,
            summary=payload.summary,
            confidence=payload.confidence,
            relationship=payload.relationship,
        ),
    )


@router.post(
    "/{project_id}/story-moments/{story_moment_id}/copy:generate-ai",
    response_model=ProjectReadResponse,
)
def generate_story_moment_copy(
    project_id: str,
    story_moment_id: str,
    payload: ProjectMutationRequest,
    repository: RepositoryDependency,
    settings: SettingsDependency,
    research_provider: ResearchProviderDependency,
    text_provider: TextProviderDependency,
) -> ProjectReadResponse:
    """Explicitly append grounded AI alternatives without changing active copy."""
    current = _load_project(repository, project_id)
    is_research = any(
        item.id == story_moment_id for item in current.research_highlights
    )
    if is_research:
        require_pro(
            repository, hosted=settings.runtime_mode == "hosted", feature="research",
        )
        _require_research_capability(settings, research_provider)
    if isinstance(repository, PostgresProjectRepository) and text_provider is None:
        text_provider = configured_research_text_provider() if is_research else None
        if text_provider is None:
            raise _api_error(
                status_code=503,
                code="ai_configuration_failed",
                title="AI unavailable",
                detail="No title provider is configured.",
            )
    return _mutate_project(
        repository,
        project_id,
        payload.expected_revision,
        lambda project: generate_story_moment_ai(
            project,
            story_moment_id=story_moment_id,
            provider=meter_provider(
                repository,
                text_provider,
                project_id,
                payload.expected_revision,
                f"copy:{story_moment_id}",
            ),
        ),
    )


@router.put(
    "/{project_id}/story-moments/{story_moment_id}/copy:select",
    response_model=ProjectReadResponse,
)
def choose_story_moment_copy(
    project_id: str,
    story_moment_id: str,
    payload: StoryMomentCopySelectionRequest,
    repository: RepositoryDependency,
) -> ProjectReadResponse:
    """Make one saved Default or AI option the active renderer wording."""
    return _mutate_project(
        repository,
        project_id,
        payload.expected_revision,
        lambda project: select_story_moment_copy(
            project, story_moment_id=story_moment_id, option_id=payload.option_id
        ),
    )


@router.put(
    "/{project_id}/story-moments/{story_moment_id}/copy",
    response_model=ProjectReadResponse,
)
def edit_story_moment_copy(
    project_id: str,
    story_moment_id: str,
    payload: StoryMomentCopyOverrideRequest,
    repository: RepositoryDependency,
) -> ProjectReadResponse:
    """Persist manual multiline wording as the canonical active copy."""
    return _mutate_project(
        repository,
        project_id,
        payload.expected_revision,
        lambda project: override_story_moment_copy(
            project, story_moment_id=story_moment_id, text=payload.text
        ),
    )


@router.post("/{project_id}/text-generations", response_model=ProjectReadResponse)
def generate_text(
    project_id: str,
    payload: TextGenerationRequest,
    repository: RepositoryDependency,
    text_provider: TextProviderDependency,
) -> ProjectReadResponse:
    """Generate verified Fact or Story wording for a movement highlight."""
    hosted = isinstance(repository, PostgresProjectRepository)
    return _mutate_project(
        repository,
        project_id,
        payload.expected_revision,
        lambda project: generate_project_text(
            project,
            mode=payload.mode,
            highlight_id=payload.highlight_id,
            provider=meter_provider(
                repository,
                text_provider,
                project_id,
                payload.expected_revision,
                f"text:{payload.mode}:{payload.highlight_id}",
            ),
            allow_environment_provider=not hosted,
        ),
    )


@router.put(
    "/{project_id}/text-generations/{generation_index}",
    response_model=ProjectReadResponse,
)
def override_text(
    project_id: str,
    generation_index: int,
    payload: TextOverrideRequest,
    repository: RepositoryDependency,
) -> ProjectReadResponse:
    """Replace saved highlight text only if it preserves verified facts."""
    return _mutate_project(
        repository,
        project_id,
        payload.expected_revision,
        lambda project: override_project_text(
            project,
            generation_index=generation_index,
            highlight_text=payload.highlight_text,
        ),
    )


@router.post(
    "/{project_id}/text-generations/{generation_index}:select-option",
    response_model=ProjectReadResponse,
)
def select_text_option(
    project_id: str,
    generation_index: int,
    payload: TextOptionSelectionRequest,
    repository: RepositoryDependency,
) -> ProjectReadResponse:
    """Select one persisted, validated option as the export-active text."""
    return _mutate_project(
        repository,
        project_id,
        payload.expected_revision,
        lambda project: select_project_text_option(
            project, generation_index=generation_index, option_id=payload.option_id
        ),
    )


@router.delete(
    "/{project_id}/text-generations/{generation_index}",
    response_model=ProjectReadResponse,
)
def reject_text(
    project_id: str,
    generation_index: int,
    payload: Annotated[ProjectMutationRequest, Body()],
    repository: RepositoryDependency,
) -> ProjectReadResponse:
    """Reject and remove one saved generation without changing its source facts."""
    return _mutate_project(
        repository,
        project_id,
        payload.expected_revision,
        lambda project: reject_project_text(project, generation_index=generation_index),
    )


@router.post(
    "/{project_id}/text-generations/{generation_index}:restore-fallback",
    response_model=ProjectReadResponse,
)
def restore_text_fallback(
    project_id: str,
    generation_index: int,
    payload: ProjectMutationRequest,
    repository: RepositoryDependency,
) -> ProjectReadResponse:
    """Replace one generation with deterministic text from its persisted facts."""
    return _mutate_project(
        repository,
        project_id,
        payload.expected_revision,
        lambda project: restore_project_text_fallback(
            project, generation_index=generation_index
        ),
    )


@router.put("/{project_id}/design", response_model=ProjectReadResponse)
def select_design_profile(
    project_id: str,
    payload: DesignProfileRequest,
    repository: RepositoryDependency,
) -> ProjectReadResponse:
    """Select one constrained renderer-independent design profile."""
    from .durable_imports import require_design_image

    if payload.background_image is not None or payload.series_icons:
        _load_project(repository, project_id)
    if payload.background_image is not None:
        require_design_image(repository, project_id, payload.background_image.asset)
    for icon in (payload.series_icons or {}).values():
        if icon is not None:
            require_design_image(repository, project_id, icon.asset)
    return _mutate_project(
        repository,
        project_id,
        payload.expected_revision,
        lambda project: set_project_design(
            project,
            payload.profile,
            aspect_ratio=payload.aspect_ratio,
            video_short_edge=payload.video_short_edge,
            video_duration_seconds=payload.video_duration_seconds,
            apply_template_typography=payload.apply_template_typography or False,
            fps=payload.fps,
            line_animation_mode=payload.line_animation_mode,
            dynamic_axis_scaling=payload.dynamic_axis_scaling,
            **(
                {"axis_minimum": payload.axis_minimum}
                if "axis_minimum" in payload.model_fields_set
                else {}
            ),
            follow_threshold=payload.follow_threshold,
            show_grid=payload.show_grid,
            show_axis_titles=payload.show_axis_titles,
            chart_title=payload.chart_title,
            show_chart_title=payload.show_chart_title,
            background_color=payload.background_color,
            time_axis_mode=payload.time_axis_mode,
            **(
                {"background_image": payload.background_image}
                if "background_image" in payload.model_fields_set
                else {}
            ),
            **(
                {"background_gradient": payload.background_gradient}
                if "background_gradient" in payload.model_fields_set
                else {}
            ),
            font_family=payload.font_family,
            text_weight=payload.text_weight,
            title_size=payload.title_size,
            title_color=payload.title_color,
            title_weight=payload.title_weight,
            title_stroke_size=payload.title_stroke_size,
            title_stroke_color=payload.title_stroke_color,
            transparent_background=payload.transparent_background,
            axis_label_size=payload.axis_label_size,
            axis_title_size=payload.axis_title_size,
            axis_label_color=payload.axis_label_color,
            show_highlight_details=payload.show_highlight_details,
            highlight_enabled=payload.highlight_enabled,
            highlight_text_placement=payload.highlight_text_placement,
            highlight_opacity=payload.highlight_opacity,
            highlight_zone_color=payload.highlight_zone_color,
            highlight_text_color=payload.highlight_text_color,
            non_highlighted_opacity=payload.non_highlighted_opacity,
            highlight_fade_in_seconds=payload.highlight_fade_in_seconds,
            highlight_fade_out_seconds=payload.highlight_fade_out_seconds,
            highlight_minimum_hold_seconds=payload.highlight_minimum_hold_seconds,
            highlight_animation_seconds=payload.highlight_animation_seconds,
            series_colors=payload.series_colors,
            series_labels=payload.series_labels,
            series_icons=payload.series_icons,
            line_thickness=payload.line_thickness,
            line_label_size=payload.line_label_size,
            line_label_color_mode=payload.line_label_color_mode,
            line_label_color=payload.line_label_color,
            bar_corner_radius=payload.bar_corner_radius,
            bar_orientation=payload.bar_orientation,
            show_bar_axes=payload.show_bar_axes,
            bar_race_enabled=payload.bar_race_enabled,
            bar_race_top_n=payload.bar_race_top_n,
            pie_spacing=payload.pie_spacing,
            donut_inner_radius=payload.donut_inner_radius,
            **(
                {"data_scale_start": payload.data_scale_start}
                if "data_scale_start" in payload.model_fields_set
                else {}
            ),
            decimal_places=payload.decimal_places,
            custom_prefix=payload.custom_prefix,
            custom_suffix=payload.custom_suffix,
        ),
    )


@router.put("/{project_id}/design:copy", response_model=ProjectReadResponse)
def apply_saved_design(
    project_id: str,
    payload: CopyDesignRequest,
    repository: RepositoryDependency,
) -> ProjectReadResponse:
    """Copy presentation settings between projects owned by the caller."""
    source = _load_project(repository, payload.source_project_id)
    return _mutate_project(
        repository,
        project_id,
        payload.expected_revision,
        lambda target: copy_project_design(
            target, source, include_video_settings=payload.include_video_settings,
        ),
    )


def _set_highlight_enabled(
    repository: ProjectRepository,
    project_id: str,
    highlight_id: str,
    payload: ProjectMutationRequest,
    enabled: bool,
) -> ProjectReadResponse:
    return _mutate_project(
        repository,
        project_id,
        payload.expected_revision,
        lambda project: update_highlight(project, highlight_id, enabled=enabled),
    )


def _research_capability(
    settings: ApiSettings, provider: ResearchProvider | None
) -> ResearchCapabilityResponse:
    configured = provider is not None
    enabled = settings.premium_research_enabled and configured
    reason = (
        "Premium research discovery is ready."
        if enabled
        else "Configure a research provider to test Premium discovery."
        if not configured
        else "Premium research discovery is disabled for this deployment."
    )
    return ResearchCapabilityResponse(
        enabled=enabled,
        provider_configured=configured,
        reason=reason,
    )


def _require_research_capability(
    settings: ApiSettings, provider: ResearchProvider | None
) -> None:
    capability = _research_capability(settings, provider)
    if not capability.enabled:
        raise _api_error(
            status_code=403,
            code="premium_feature_required",
            title="Premium feature required",
            detail=capability.reason,
        )


def _load_project(repository: ProjectRepository, project_id: str) -> ProjectSpec:
    try:
        return repository.load_project(project_id)
    except ProjectNotFoundError as error:
        raise _api_error(
            status_code=404,
            code="project_not_found",
            title="Project not found",
            detail="The requested project does not exist.",
        ) from error
    except ProjectRepositoryError as error:
        raise _api_error(
            status_code=500,
            code="project_persistence_failed",
            title="Project persistence failed",
            detail="The stored project could not be loaded safely.",
        ) from error


def _mutate_project(
    repository: ProjectRepository,
    project_id: str,
    expected_revision: int,
    operation: ProjectMutation,
) -> ProjectReadResponse:
    project = _load_project(repository, project_id)
    if isinstance(repository, PostgresProjectRepository):
        metadata = repository.find_project_metadata(project_id)
        if (
            metadata is None
            or metadata.revision != expected_revision
            or (metadata.updated_at != project.updated_at)
        ):
            raise _api_error(
                status_code=409,
                code="project_revision_conflict",
                title="Project revision conflict",
                detail="Reload the project before applying this change.",
            )
    try:
        updated = operation(project)
    except AiGenerationError as error:
        raise _api_error(
            status_code=502,
            code="ai_generation_failed",
            title="AI generation failed",
            detail=str(error),
        ) from error
    except (
        ProjectHighlightError,
        ProjectTextError,
        ProjectWorkflowError,
        ValueError,
    ) as error:
        raise _api_error(
            status_code=422,
            code="invalid_project_mutation",
            title="Project mutation is invalid",
            detail=str(error),
        ) from error
    try:
        if updated is project:
            # An unchanged compatibility refresh must not invalidate PNG caches.
            metadata = find_project_metadata(repository, project_id)
            if metadata is None:
                raise ProjectNotFoundError(f"Project '{project_id}' was not found")
            if (
                metadata.revision != expected_revision
                or metadata.updated_at != project.updated_at
            ):
                raise ProjectConflictError("Project revision changed")
            return ProjectReadResponse(
                project_id=project_id, revision=metadata.revision, project=project
            )
        stored = repository.update_project(updated, expected_revision=expected_revision)
    except ProjectNotFoundError as error:
        raise _api_error(
            status_code=404,
            code="project_not_found",
            title="Project not found",
            detail="The requested project does not exist.",
        ) from error
    except ProjectConflictError as error:
        raise _api_error(
            status_code=409,
            code="project_revision_conflict",
            title="Project revision conflict",
            detail="Reload the project before applying this change.",
        ) from error
    except ProjectRepositoryError as error:
        raise _api_error(
            status_code=500,
            code="project_persistence_failed",
            title="Project persistence failed",
            detail="The project change could not be saved.",
        ) from error
    return ProjectReadResponse(
        project_id=stored.project_id,
        revision=stored.revision,
        project=updated,
    )


def _api_error(
    *, status_code: int, code: str, title: str, detail: str
) -> DataReelApiError:
    return DataReelApiError(
        status=status_code,
        code=code,
        title=title,
        detail=detail,
    )
