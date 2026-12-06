"""Versioned request and response schemas for the Plotize API."""

from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    computed_field,
    field_validator,
    model_validator,
)

from datareel.dataset import Dataset, DatasetInference
from datareel.dataset_review import ImportReview
from datareel.models import (
    Movement,
    PolymarketEventPreview,
    SeriesUnit,
    TimeSeries,
    UnitMetadata,
)
from datareel.project import (
    BackgroundGradient,
    BackgroundImage,
    ProjectSpec,
    ResearchHighlightSpec,
    SeriesIcon,
)
from datareel.public_templates import TemplateAccent, TemplateId, TemplateStyle
from datareel.research_events import DEFAULT_RESEARCH_MAX_EVENTS
from datareel.table_interpretation import TableInterpretation
from datareel.temporal_axis import TimeAxisMode, recommend_adaptive_axis


class HealthResponse(BaseModel):
    """Liveness response for the API and its in-process core boundary."""

    status: str
    service: str
    environment: str
    datareel_version: str
    contract_catalog_version: str


class VersionResponse(BaseModel):
    """Version identifiers required to diagnose client compatibility."""

    api_version: str
    datareel_version: str
    contract_catalog_version: str


class TemplateProjectRequest(BaseModel):
    """The only client-controlled fields in a public template conversion."""

    model_config = ConfigDict(extra="forbid")

    template: TemplateId
    intent: UUID
    title: str | None = Field(default=None, max_length=56)
    style: TemplateStyle = "original"
    accent: TemplateAccent = "original"
    highlights: StrictBool = True

    @field_validator("title")
    @classmethod
    def printable_title(cls, value: str | None) -> str | None:
        if value is not None and value and not value.isprintable():
            raise ValueError("Use a single line of printable text")
        return value.strip() or None if value else None


class TemplateProjectResponse(BaseModel):
    project_id: str
    reused: bool


class ImportSelectionRequest(BaseModel):
    """Explicit, non-binding-free interpretation used for CSV/table creation."""

    title: str = Field(min_length=1, max_length=200)
    input_format: Literal["single", "wide", "long", "static"]
    time_column: str | None = None
    category_column: str | None = None
    value_columns: list[str] = Field(min_length=1)
    series_labels: list[str] = Field(default_factory=list)
    unit: SeriesUnit
    unit_metadata: UnitMetadata = Field(default_factory=UnitMetadata)
    max_candidates: int = Field(default=12, ge=1, le=20)
    delimiter: str | None = None
    header_row: int | None = Field(default=None, ge=0)
    date_format: Literal["mdy", "dmy"] | None = None

    @model_validator(mode="after")
    def require_explicit_shape(self) -> "ImportSelectionRequest":
        if self.input_format != "static" and not self.time_column:
            raise ValueError("temporal imports require an explicit time_column")
        if self.input_format in {"long", "static"} and not self.category_column:
            raise ValueError(
                f"{self.input_format} imports require an explicit category_column"
            )
        if (
            self.input_format in {"single", "long", "static"}
            and len(self.value_columns) != 1
        ):
            raise ValueError(
                f"{self.input_format} imports require exactly one value column"
            )
        return self


class CsvFilesSelectionRequest(BaseModel):
    """Explicit shared timestamp/value interpretation for several CSV uploads."""

    title: str = Field(min_length=1, max_length=200)
    time_column: str = Field(min_length=1)
    value_column: str = Field(min_length=1)
    labels: list[str] = Field(default_factory=list)
    unit: SeriesUnit
    unit_metadata: UnitMetadata = Field(default_factory=UnitMetadata)
    max_candidates: int = Field(default=12, ge=1, le=20)
    delimiter: str | None = None
    header_row: int | None = Field(default=None, ge=0)
    date_format: Literal["mdy", "dmy"] | None = None


class TableProjectRequest(ImportSelectionRequest):
    """Pasted table source and its explicit selected interpretation."""

    text: str = Field(min_length=1)


class PastedTableReviewRequest(BaseModel):
    """Raw pasted text for a non-persistent import review."""

    text: str = Field(min_length=1)
    delimiter: str | None = None
    header_row: int | None = Field(default=None, ge=0)
    date_format: Literal["mdy", "dmy"] | None = None


class TableParsingRequest(BaseModel):
    """Optional parser overrides used to re-review an ambiguous upload."""

    delimiter: str | None = None
    header_row: int | None = Field(default=None, ge=0)
    date_format: Literal["mdy", "dmy"] | None = None


class PolymarketProjectRequest(BaseModel):
    """Selected Polymarket event range and outcome filters."""

    url: str | None = Field(default=None, min_length=1)
    event_id: str | None = Field(default=None, min_length=1)
    preview_id: str | None = Field(default=None, min_length=1)
    title: str | None = Field(default=None, min_length=1, max_length=200)
    selected_market_ids: list[str] = Field(default_factory=list)
    markets: str | None = Field(default="all", min_length=1)
    outcome: str = Field(default="yes", min_length=1)
    start: datetime
    end: datetime
    max_candidates: int = Field(default=12, ge=1, le=20)

    @model_validator(mode="after")
    def validate_range(self) -> "PolymarketProjectRequest":
        if self.url is None and self.event_id is None:
            raise ValueError("Specify either url or event_id")
        if self.start.tzinfo is None or self.start.utcoffset() is None:
            raise ValueError("start must be timezone-aware")
        if self.end.tzinfo is None or self.end.utcoffset() is None:
            raise ValueError("end must be timezone-aware")
        if self.end <= self.start:
            raise ValueError("end must be after start")
        return self


class PolymarketPreviewRequest(BaseModel):
    """An event URL that should be resolved before the user selects markets."""

    url: str = Field(min_length=1)


class PolymarketPreviewResponse(PolymarketEventPreview):
    """Short-lived event availability evidence for the guided import UI."""

    preview_id: str = Field(min_length=1)


class PolymarketRangeRequest(BaseModel):
    """Selection whose verified availability intersection should be displayed."""

    preview_id: str = Field(min_length=1)
    selected_market_ids: list[str] = Field(min_length=1)
    outcome: str = Field(min_length=1)


class PolymarketRangeResponse(BaseModel):
    earliest_timestamp: datetime
    latest_timestamp: datetime
    selected_market_ids: list[str]
    outcome: str


class AmbiguousInterpretation(BaseModel):
    """A non-binding inference that needs explicit user confirmation."""

    dataset_id: str
    column_id: str
    reasons: list[str] = Field(min_length=1)


class SeriesSuggestion(BaseModel):
    """A non-binding backend-derived series candidate for import review."""

    dataset_id: str
    column_id: str
    label: str
    reasons: list[str] = Field(min_length=1)


class ImportReviewResponse(BaseModel):
    """Non-persistent import evidence shown before an explicit project create."""

    datasets: list[Dataset]
    review_id: str | None = None
    draft_selection: dict | None = None
    reviews: list[ImportReview]
    inferences: list[DatasetInference]
    ambiguous_interpretations: list[AmbiguousInterpretation]
    detected_series: list[TimeSeries] = Field(default_factory=list)
    series_suggestions: list[SeriesSuggestion] = Field(default_factory=list)
    interpretations: list[TableInterpretation] = Field(default_factory=list)


class ProjectCreationResponse(BaseModel):
    """Persisted project plus the deterministic import review required by clients."""

    project_id: str
    revision: int
    project: ProjectSpec
    reviews: list[ImportReview]
    inferences: list[DatasetInference]
    ambiguous_interpretations: list[AmbiguousInterpretation]
    interpretations: list[TableInterpretation] = Field(default_factory=list)


class ProjectReadResponse(BaseModel):
    """Current persisted ProjectSpec and its optimistic-concurrency revision."""

    project_id: str
    revision: int
    project: ProjectSpec

    @computed_field
    @property
    def recommend_adaptive_time(self) -> bool:
        return recommend_adaptive_axis(self.project.selected_series)


class ProjectMutationRequest(BaseModel):
    """Required revision precondition for every project mutation."""

    expected_revision: int = Field(gt=0)


class ProjectSaveRequest(ProjectMutationRequest):
    """Validated portable snapshot, never an ownership assignment."""

    project: ProjectSpec


class CopyDesignRequest(ProjectMutationRequest):
    """Apply a saved project's reusable settings to the current revision."""

    source_project_id: str = Field(min_length=1, max_length=128)
    include_video_settings: bool = False


class ProjectSummaryResponse(BaseModel):
    project_id: str
    title: str
    revision: int
    created_at: datetime
    updated_at: datetime


class AiContextRequest(ProjectMutationRequest):
    """Set or remove the user-confirmed semantic context used by AI features."""

    ai_context: str | None = Field(default=None, max_length=300)


class ChartSelectionRequest(ProjectMutationRequest):
    chart_type: Literal["line", "bar", "pie", "donut"]


class SeriesSelectionRequest(ProjectMutationRequest):
    series_ids: list[str] = Field(min_length=1)


class CustomHighlightRequest(ProjectMutationRequest):
    title: str = Field(min_length=1, max_length=500)
    start_timestamp: datetime
    end_timestamp: datetime
    series_id: str | None = Field(default=None, min_length=1)


class StoryMomentPresentationRequest(ProjectMutationRequest):
    title: str = Field(min_length=1, max_length=500)
    start_timestamp: datetime
    end_timestamp: datetime
    series_ids: list[str] = Field(default_factory=list, max_length=20)


class ManualHighlightRequest(ProjectMutationRequest):
    series_id: str = Field(min_length=1)
    start_timestamp: datetime
    end_timestamp: datetime
    highlight_id: str | None = Field(default=None, min_length=1)
    title: str | None = Field(default=None, min_length=1)
    annotation: str | None = Field(default=None, min_length=1)


class HighlightUpdateRequest(ProjectMutationRequest):
    series_id: str | None = Field(default=None, min_length=1)
    start_timestamp: datetime | None = None
    end_timestamp: datetime | None = None
    enabled: bool | None = None
    overlay_enabled: bool | None = None
    highlight_text: str | None = Field(default=None, min_length=1, max_length=160)
    title: str | None = Field(default=None, min_length=1)
    annotation: str | None = Field(default=None, min_length=1)


class DetectedHighlightRequest(ProjectMutationRequest):
    movement_id: str | None = Field(default=None, min_length=1)
    rank: int | None = Field(default=None, ge=1)
    highlight_id: str | None = Field(default=None, min_length=1)

    @model_validator(mode="after")
    def use_one_candidate_selector(self) -> "DetectedHighlightRequest":
        if (self.movement_id is None) == (self.rank is None):
            raise ValueError("Specify exactly one of movement_id or rank")
        return self


class HighlightOrderRequest(ProjectMutationRequest):
    highlight_ids: list[str]


class PrimaryHighlightRequest(ProjectMutationRequest):
    highlight_id: str = Field(min_length=1)


class TextGenerationRequest(ProjectMutationRequest):
    mode: Literal["fact", "story"]
    highlight_id: str | None = Field(default=None, min_length=1)


class TextOverrideRequest(ProjectMutationRequest):
    highlight_text: str = Field(min_length=1, max_length=240)


class TextOptionSelectionRequest(ProjectMutationRequest):
    """Choose one validated option from a saved text generation."""

    option_id: str = Field(min_length=1, max_length=80)


class StoryMomentCopySelectionRequest(ProjectMutationRequest):
    """Choose one persisted Default or AI option for a selected story moment."""

    option_id: str = Field(min_length=1, max_length=160)


class StoryMomentCopyOverrideRequest(ProjectMutationRequest):
    """Replace one story moment's active copy with user-owned wording."""

    text: str = Field(min_length=1, max_length=500)


class ResearchRequest(ProjectMutationRequest):
    highlight_id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    source: str = Field(min_length=1)
    source_url: str = Field(min_length=1)
    publication_date: date
    event_date: date | None = None
    summary: str = Field(min_length=1)
    confidence: float = Field(ge=0, le=1)
    relationship: Literal[
        "occurred_during", "occurred_shortly_before", "possibly_related"
    ]


class DesignProfileRequest(ProjectMutationRequest):
    apply_template_typography: bool | None = None
    profile: Literal["clean", "dark", "editorial", "social", "minimal"] | None = None
    aspect_ratio: Literal["9:16", "16:9", "1:1", "4:5"] | None = None
    video_duration_seconds: float | None = Field(
        default=None, ge=1, le=600, allow_inf_nan=False
    )
    fps: int | None = Field(default=None, gt=0, le=120)
    video_short_edge: Literal[720, 1080] | None = None
    line_animation_mode: Literal["full-domain", "expanding-domain"] | None = None
    dynamic_axis_scaling: bool | None = None
    axis_minimum: float | None = Field(default=None, allow_inf_nan=False)
    follow_threshold: float | None = Field(default=None, ge=0.65, le=0.90)
    show_grid: bool | None = None
    show_axis_titles: bool | None = None
    chart_title: str | None = Field(default=None, max_length=240)
    show_chart_title: bool | None = None
    background_color: str | None = None
    time_axis_mode: TimeAxisMode | None = None
    background_gradient: BackgroundGradient | None = None
    background_image: BackgroundImage | None = None
    font_family: Literal[
        "Arial", "Georgia", "Liberation Sans", "Liberation Serif", "Liberation Mono"
        , "Barlow", "Barlow Condensed", "Spectral", "Crimson Text", "Space Mono",
        "Archivo Black", "Anton", "Bree Serif"
    ] | None = None
    text_weight: Literal[400, 500, 600, 700, 800, 900] | None = None
    title_size: float | None = Field(default=None, ge=24, le=140)
    title_color: str | None = None
    title_weight: Literal[400, 500, 600, 700, 800, 900] | None = None
    title_stroke_size: float | None = Field(default=None, ge=0, le=12)
    title_stroke_color: str | None = None
    transparent_background: bool | None = None
    axis_label_size: float | None = Field(default=None, ge=10, le=48)
    axis_title_size: float | None = Field(default=None, ge=10, le=56)
    axis_label_color: str | None = None
    show_highlight_details: bool | None = None
    highlight_enabled: bool | None = None
    highlight_text_placement: Literal["above_plot", "below_plot"] | None = None
    highlight_opacity: float | None = Field(default=None, ge=0.02, le=0.5)
    highlight_zone_color: str | None = None
    highlight_text_color: str | None = None
    non_highlighted_opacity: float | None = Field(default=None, ge=0.1, le=1)
    highlight_fade_in_seconds: float | None = Field(default=None, ge=0, le=3)
    highlight_fade_out_seconds: float | None = Field(default=None, ge=0, le=3)
    highlight_minimum_hold_seconds: float | None = Field(default=None, ge=0.5, le=10)
    highlight_animation_seconds: float | None = Field(default=None, ge=1, le=10)
    series_colors: dict[str, str] | None = None
    series_labels: dict[str, str] | None = None
    series_icons: dict[str, SeriesIcon | None] | None = Field(
        default=None, max_length=10
    )
    line_thickness: float | None = Field(default=None, ge=1, le=16)
    line_label_size: float | None = Field(default=None, ge=10, le=112)
    line_label_color_mode: Literal["series", "custom"] | None = None
    line_label_color: str | None = None
    bar_corner_radius: float | None = Field(default=None, ge=0, le=100)
    bar_orientation: Literal["horizontal", "vertical"] | None = None
    show_bar_axes: bool | None = None
    bar_race_enabled: bool | None = None
    bar_race_top_n: int | None = Field(default=None, ge=1, le=20)
    pie_spacing: float | None = Field(default=None, ge=0, le=20)
    donut_inner_radius: float | None = Field(default=None, gt=0, lt=0.9)
    data_scale_start: float | None = Field(default=None, gt=0)
    decimal_places: Literal["auto", 0, 1, 2, 3, 4] | None = None
    custom_prefix: str | None = Field(default=None, max_length=40)
    custom_suffix: str | None = Field(default=None, max_length=40)


class MovementListResponse(BaseModel):
    """Detected movement candidates are read-only analysis results."""

    project_id: str
    revision: int
    movements: list[Movement]
    presentations: list["MovementPresentationResponse"] = Field(default_factory=list)


class MovementPresentationResponse(BaseModel):
    """Deterministic presentation metadata for one movement candidate card."""

    movement_id: str
    series_id: str
    series_label: str
    type_label: str
    strength_label: Literal["Very strong", "Strong", "Notable"]
    reason: str
    badges: list[Literal["High impact", "Fast move"]] = Field(default_factory=list)
    start_value_label: str
    end_value_label: str
    change_label: str
    start_share: float | None = Field(default=None, ge=0, le=1)
    end_share: float | None = Field(default=None, ge=0, le=1)


class ResearchCapabilityResponse(BaseModel):
    """Local Premium capability without implying an account entitlement."""

    enabled: bool
    provider_configured: bool
    reason: str


class ResearchHighlightListResponse(BaseModel):
    project_id: str
    revision: int
    capability: ResearchCapabilityResponse
    events: list[ResearchHighlightSpec]


class ResearchDiscoveryRequest(ProjectMutationRequest):
    scope: Literal["timeframe", "movements", "both"] = "both"
    max_results: int = Field(default=DEFAULT_RESEARCH_MAX_EVENTS, ge=1, le=20)
    refresh: bool = False


class ResearchHighlightSelectionRequest(ProjectMutationRequest):
    selected: bool


class ExportCreateRequest(BaseModel):
    """Optimistic-concurrency precondition for one durable project export."""

    expected_revision: int = Field(gt=0)
    format: Literal["png", "html", "mp4"]


class ExportJobResponse(BaseModel):
    """Pollable public state for an export job and its registered artifact."""

    job_id: str
    project_id: str
    project_revision: int
    format: Literal["png", "html", "mp4"]
    status: Literal["queued", "running", "succeeded", "failed", "cancelled"]
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    stdout: str
    stderr: str
    exit_code: int | None
    duration_seconds: float | None
    artifact_id: str | None
    error_code: str | None
    error_message: str | None


class ArtifactResponse(BaseModel):
    """Public artifact metadata; local storage paths remain server-only."""

    artifact_id: str
    project_id: str
    project_revision: int
    kind: str
    format: str
    content_type: str
    size_bytes: int
    sha256: str
    created_at: datetime
    current_renderer: bool = True
