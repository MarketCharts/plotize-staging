"""Versioned local project aggregate and persistence boundary."""

from __future__ import annotations

import math
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    computed_field,
    field_serializer,
    field_validator,
    model_validator,
)

from datareel.dataset import Dataset
from datareel.models import (
    ChartSpec,
    GeneratedTextRecord,
    Movement,
    MovementDirection,
    MovementType,
    SeriesUnit,
    TimeSeries,
    UnitMetadata,
    ValueFormatSettings,
    validate_research_source_url,
)
from datareel.table_interpretation import TableInterpretation
from datareel.temporal_axis import TimeAxisMode

ProjectSourceType = Literal["polymarket", "csv", "csv-files", "table"]
ProjectChartType = Literal["line", "bar", "pie", "donut"]
DesignProfileName = Literal["clean", "dark", "editorial", "social", "minimal"]
AspectRatioPreset = Literal["9:16", "16:9", "1:1", "4:5"]
LineAnimationMode = Literal["full-domain", "expanding-domain"]
ResearchRelationship = Literal[
    "occurred_during",
    "occurred_shortly_before",
    "possibly_related",
]
StoryMomentCopySource = Literal["default", "ai", "manual", "research"]
StoryMomentCopyBasis = Literal["default", "ai", "research"]


def utc_now() -> datetime:
    """Return the current UTC timestamp behind one patchable boundary."""
    return datetime.now(UTC)


def _normalize_presentation_line_breaks(value: str | None) -> str | None:
    """Treat literal ``\\n`` and textarea newlines as the same presentation text."""
    return value.replace("\\n", "\n") if value is not None else None


class ProjectSourceReference(BaseModel):
    """Reproducible reference to one imported project source."""

    type: ProjectSourceType
    locator: str
    label: str | None = None
    snapshot_hash: str | None = None
    imported_at: datetime
    options: dict[str, object] = Field(default_factory=dict)

    @field_validator("imported_at")
    @classmethod
    def imported_at_must_be_aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("source imported_at must be timezone-aware")
        return value.astimezone(UTC)


class ProjectSelection(BaseModel):
    """Explicit user interpretation used to build project series or categories."""

    input_format: Literal["single", "wide", "long", "static"]
    time_column: str | None = None
    category_column: str | None = None
    value_columns: list[str] = Field(min_length=1)
    series_labels: list[str] = Field(default_factory=list)
    unit: SeriesUnit

    @model_validator(mode="after")
    def validate_shape(self) -> ProjectSelection:
        if self.input_format != "static" and self.time_column is None:
            raise ValueError("temporal project selections require a time column")
        if self.input_format == "long" and self.category_column is None:
            raise ValueError("long project selections require a category column")
        if self.input_format == "static" and self.category_column is None:
            raise ValueError("static project selections require a category column")
        if (
            self.input_format in {"single", "long", "static"}
            and len(self.value_columns) != 1
        ):
            raise ValueError(
                f"{self.input_format} project selections require one value column"
            )
        if len(set(self.value_columns)) != len(self.value_columns):
            raise ValueError("selected value columns must be unique")
        return self


class ChartRecommendation(BaseModel):
    """Deterministic chart compatibility and ranking result."""

    chart_type: ProjectChartType
    compatible: bool
    score: float = Field(ge=0, le=1)
    reason: str = Field(min_length=1)
    warnings: list[str] = Field(default_factory=list)


class HighlightText(BaseModel):
    """Optional user-owned presentation overrides for one highlight."""

    enabled: bool = True
    highlight_text: str | None = Field(default=None, max_length=500)
    # Legacy presentation fields remain readable for existing ProjectSpec files.
    title: str | None = None
    annotation: str | None = None

    @field_validator("highlight_text", "title", "annotation")
    @classmethod
    def normalize_line_breaks(cls, value: str | None) -> str | None:
        return _normalize_presentation_line_breaks(value)

    @model_validator(mode="after")
    def migrate_legacy_text(self) -> HighlightText:
        if self.highlight_text is None:
            self.highlight_text = self.annotation or self.title
        return self


class StoryMomentCopy(BaseModel):
    """The one user-visible wording rendered for a selected story moment."""

    text: str = Field(min_length=1, max_length=500)
    source: StoryMomentCopySource
    based_on: StoryMomentCopyBasis | None = None
    updated_at: datetime

    @field_validator("text")
    @classmethod
    def normalize_copy_line_breaks(cls, value: str) -> str:
        normalized = _normalize_presentation_line_breaks(value)
        if normalized is None or not normalized.strip():
            raise ValueError("story moment copy must not be blank")
        return normalized

    @field_validator("updated_at")
    @classmethod
    def updated_at_must_be_aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("story moment copy updated_at must be timezone-aware")
        return value.astimezone(UTC)


class StoryMomentCopyOption(BaseModel):
    """One persisted, selectable wording option for a story moment."""

    id: str = Field(min_length=1, max_length=120)
    text: str = Field(min_length=1, max_length=500)
    source: Literal["default", "ai", "research"]
    style: str = Field(default="default", min_length=1, max_length=40)

    @field_validator("text")
    @classmethod
    def normalize_option_line_breaks(cls, value: str) -> str:
        normalized = _normalize_presentation_line_breaks(value)
        if normalized is None or not normalized.strip():
            raise ValueError("story moment copy option must not be blank")
        return normalized


class DesignImageRef(BaseModel):
    model_config = ConfigDict(extra="forbid")

    asset_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")


class SeriesIcon(BaseModel):
    model_config = ConfigDict(extra="forbid")

    asset: DesignImageRef
    visible: bool = True
    size: int = Field(default=32, ge=12, le=72)
    shape: Literal["circle", "rounded", "original"] = "circle"
    gap: int = Field(default=6, ge=2, le=20)
    border_color: str = Field(default="#ffffff", pattern=r"^#[0-9A-Fa-f]{6}$")
    border_size: int = Field(default=0, ge=0, le=5)
    position_x: float = Field(default=0.5, ge=0, le=1)
    position_y: float = Field(default=0.5, ge=0, le=1)


class SeriesStyle(BaseModel):
    """Optional presentation-only overrides for one verified series."""

    color: str | None = None
    display_name: str | None = Field(default=None, min_length=1, max_length=120)
    image_artifact_id: str | None = None
    icon: SeriesIcon | None = None

    @field_validator("display_name")
    @classmethod
    def normalize_display_name_line_breaks(cls, value: str | None) -> str | None:
        return _normalize_presentation_line_breaks(value)

    @field_validator("color")
    @classmethod
    def color_must_be_hex(cls, value: str | None) -> str | None:
        if value is not None and not value.startswith("#"):
            raise ValueError("series color must be a CSS hex color")
        return value


class RendererTimingSettings(BaseModel):
    """Requested highlight visibility around its verified end time."""

    pre_end_seconds: float = Field(default=3.0, ge=0)
    post_end_seconds: float = Field(default=3.0, ge=0)
    fade_in_seconds: float = Field(default=0.35, ge=0)
    fade_out_seconds: float = Field(default=0.35, ge=0)


class HighlightVisualSettings(BaseModel):
    """Shared, renderer-neutral presentation policy for scheduled story moments."""

    enabled: bool = True
    text_placement: Literal["above_plot", "below_plot"] = "above_plot"
    highlight_opacity: float = Field(default=0.12, ge=0.02, le=0.5)
    zone_color: str | None = None
    text_color: str | None = None
    non_highlighted_opacity: float = Field(default=0.38, ge=0.1, le=1)
    show_technical_details: bool = False
    fade_in_seconds: float = Field(default=0.3, ge=0, le=3)
    fade_out_seconds: float = Field(default=0.3, ge=0, le=3)
    minimum_hold_seconds: float = Field(default=2.0, ge=0.5, le=10)
    animation_duration_seconds: float = Field(default=3.0, ge=1.0, le=10.0)

    @model_validator(mode="after")
    def fades_must_leave_a_readable_hold(self) -> HighlightVisualSettings:
        return self

    @field_validator("zone_color", "text_color")
    @classmethod
    def colors_must_be_hex(cls, value: str | None) -> str | None:
        if value is not None and not value.startswith("#"):
            raise ValueError("highlight colors must be CSS hex colors")
        return value


class StoryMomentPresentation(BaseModel):
    """User-owned display interval/targets, separate from original evidence."""

    start_timestamp: datetime
    end_timestamp: datetime
    series_ids: list[str] = Field(default_factory=list)

    @field_validator("start_timestamp", "end_timestamp")
    @classmethod
    def timestamps_must_be_aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("Highlight display dates must be timezone-aware")
        return value.astimezone(UTC)

    @model_validator(mode="after")
    def validate_interval(self) -> StoryMomentPresentation:
        if self.end_timestamp < self.start_timestamp:
            raise ValueError("Start must be before or equal to End")
        if len(self.series_ids) != len(set(self.series_ids)):
            raise ValueError("Affected series must be unique")
        return self


class HighlightSpec(BaseModel):
    """Versioned editable highlight with deterministic numerical facts."""

    model_config = ConfigDict(populate_by_name=True)

    schema_: Literal["datareel.highlight-spec"] = Field(
        default="datareel.highlight-spec",
        alias="schema",
        serialization_alias="schema",
    )
    schema_version: Literal["1.0"] = "1.0"
    id: str = Field(min_length=1)
    source_type: Literal["movement"] = "movement"
    presentation_override: StoryMomentPresentation | None = None
    movement_id: str | None = Field(default=None, min_length=1)
    series_id: str = Field(min_length=1)
    start_timestamp: datetime
    end_timestamp: datetime
    start_value: float
    end_value: float
    signed_change: float
    absolute_change: float
    direction: MovementDirection
    movement_type: MovementType
    source: Literal["detected", "manual"]
    rank: int | None = Field(default=None, ge=1)
    start_share: float | None = Field(default=None, ge=0, le=1)
    end_share: float | None = Field(default=None, ge=0, le=1)
    active_copy: StoryMomentCopy | None = None
    default_copy_options: list[StoryMomentCopyOption] = Field(default_factory=list)
    ai_copy_options: list[StoryMomentCopyOption] = Field(default_factory=list)
    selected_text: HighlightText = Field(default_factory=HighlightText)
    enabled: bool = True
    display_order: int = Field(default=0, ge=0)
    renderer_timing: RendererTimingSettings = Field(
        default_factory=RendererTimingSettings
    )

    @computed_field(return_type=timedelta)
    @property
    def duration(self) -> timedelta:
        return self.end_timestamp - self.start_timestamp

    @field_validator("start_timestamp", "end_timestamp")
    @classmethod
    def timestamps_must_be_aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("highlight timestamps must be timezone-aware")
        return value.astimezone(UTC)

    @field_validator("start_value", "end_value", "signed_change", "absolute_change")
    @classmethod
    def values_must_be_finite(cls, value: float) -> float:
        if not math.isfinite(value):
            raise ValueError("highlight values must be finite")
        return value

    @model_validator(mode="after")
    def validate_facts(self) -> HighlightSpec:
        if self.end_timestamp < self.start_timestamp:
            raise ValueError("highlight end must not precede its start")
        expected_change = self.end_value - self.start_value
        if not math.isclose(
            self.signed_change, expected_change, rel_tol=1e-9, abs_tol=1e-12
        ):
            raise ValueError("highlight signed_change must match its values")
        if not math.isclose(
            self.absolute_change,
            abs(self.signed_change),
            rel_tol=1e-9,
            abs_tol=1e-12,
        ):
            raise ValueError("highlight absolute_change must match signed_change")
        expected_direction: MovementDirection = (
            "increase"
            if self.signed_change > 0
            else "decrease"
            if self.signed_change < 0
            else "unchanged"
        )
        if self.direction != expected_direction:
            raise ValueError("highlight direction must match signed_change")
        return self


class CustomHighlightSpec(BaseModel):
    """User-owned timed annotation, never a detected or calculated movement."""

    id: str = Field(min_length=1)
    source_type: Literal["manual"] = "manual"
    presentation_override: StoryMomentPresentation | None = None
    start_timestamp: datetime
    end_timestamp: datetime
    series_id: str | None = None
    active_copy: StoryMomentCopy
    selected_text: HighlightText = Field(default_factory=HighlightText)
    enabled: bool = True
    display_order: int = Field(default=0, ge=0)
    renderer_timing: RendererTimingSettings = Field(
        default_factory=RendererTimingSettings
    )

    @field_validator("start_timestamp", "end_timestamp")
    @classmethod
    def timestamps_must_be_aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("custom highlight timestamps must be timezone-aware")
        return value.astimezone(UTC)

    @model_validator(mode="after")
    def dates_must_be_ordered(self) -> CustomHighlightSpec:
        if self.end_timestamp < self.start_timestamp:
            raise ValueError("Start must be before or equal to End")
        return self


class HighlightTimelineEntry(BaseModel):
    """One conflict-resolved renderer interval for an enabled highlight."""

    highlight_id: str = Field(min_length=1)
    start_seconds: float = Field(ge=0)
    end_seconds: float = Field(gt=0)
    fade_in_seconds: float = Field(ge=0)
    fade_out_seconds: float = Field(ge=0)
    priority: int = Field(ge=0)

    @model_validator(mode="after")
    def end_must_follow_start(self) -> HighlightTimelineEntry:
        if self.end_seconds <= self.start_seconds:
            raise ValueError("highlight timeline end must follow start")
        duration = self.end_seconds - self.start_seconds
        if self.fade_in_seconds + self.fade_out_seconds > duration:
            raise ValueError("highlight fades must fit inside its timeline interval")
        return self


class ResearchCitation(BaseModel):
    """One validated public source retained for an external story event."""

    id: str | None = Field(default=None, min_length=1, max_length=100)
    title: str = Field(min_length=1, max_length=240)
    publisher: str = Field(min_length=1, max_length=160)
    url: str
    publication_date: date | None = None

    @field_validator("url")
    @classmethod
    def citation_url_must_be_public(cls, value: str) -> str:
        return validate_research_source_url(value)


class ResearchMovementRelation(BaseModel):
    """Optional, non-causal temporal relation to one verified movement."""

    movement_id: str = Field(min_length=1)
    time_difference_seconds: float


class ResearchRejectionDiagnostic(BaseModel):
    """Persisted internal reason why a research candidate was not exposed."""

    candidate_url: str
    candidate_title: str
    reason: str = Field(min_length=1, max_length=80)
    explanation: str = Field(min_length=1, max_length=1000)


class ResearchHighlightSpec(BaseModel):
    """Independent, cited external event selected as a project story moment."""

    model_config = ConfigDict(populate_by_name=True)

    schema_: Literal["datareel.research-highlight-spec"] = Field(
        default="datareel.research-highlight-spec",
        alias="schema",
        serialization_alias="schema",
    )
    schema_version: Literal["1.0"] = "1.0"
    id: str = Field(min_length=1)
    source_type: Literal["research"] = "research"
    presentation_override: StoryMomentPresentation | None = None
    validation_status: Literal["legacy", "validated"] = "legacy"
    start_timestamp: datetime
    end_timestamp: datetime
    event_date: date | None = None
    event_end_date: date | None = None
    event_type: str | None = Field(default=None, max_length=120)
    event_category: str | None = Field(default=None, max_length=120)
    headline: str = Field(min_length=1, max_length=240)
    summary: str = Field(min_length=1, max_length=1000)
    citations: list[ResearchCitation] = Field(min_length=1)
    primary_source_id: str | None = Field(default=None, min_length=1, max_length=100)
    event_evidence_source_id: str | None = Field(
        default=None, min_length=1, max_length=100
    )
    date_evidence_source_id: str | None = Field(
        default=None, min_length=1, max_length=100
    )
    evidence: str | None = Field(default=None, max_length=2000)
    date_evidence: str | None = Field(default=None, max_length=1000)
    date_confidence: Literal["low", "medium", "high"] | None = None
    topic_relevance: float | None = Field(default=None, ge=0, le=1)
    event_specificity: float | None = Field(default=None, ge=0, le=1)
    source_quality: float | None = Field(default=None, ge=0, le=1)
    significance: float | None = Field(default=None, ge=0, le=1)
    relevance: float = Field(ge=0, le=1)
    score_components: dict[str, float] = Field(default_factory=dict)
    selected: bool = False
    enabled: bool = True
    display_order: int = Field(default=0, ge=0)
    related_series_ids: list[str] = Field(default_factory=list)
    nearby_movement_ids: list[str] = Field(default_factory=list)
    movement_relation: ResearchMovementRelation | None = None
    active_copy: StoryMomentCopy | None = None
    ai_copy_options: list[StoryMomentCopyOption] = Field(default_factory=list)
    selected_text: HighlightText = Field(default_factory=HighlightText)
    renderer_timing: RendererTimingSettings = Field(
        default_factory=RendererTimingSettings
    )

    @field_validator("start_timestamp", "end_timestamp")
    @classmethod
    def timestamps_must_be_aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("research highlight timestamps must be timezone-aware")
        return value.astimezone(UTC)

    @model_validator(mode="after")
    def validate_event(self) -> ResearchHighlightSpec:
        if self.end_timestamp < self.start_timestamp:
            raise ValueError("research highlight end must not precede its start")
        if (
            self.event_date is not None
            and self.event_date != self.start_timestamp.date()
        ):
            raise ValueError("research event_date must match start_timestamp")
        if self.event_end_date is not None:
            if self.event_date is None:
                raise ValueError("research event_end_date requires event_date")
            if self.event_end_date < self.event_date:
                raise ValueError("research event_end_date must not precede event_date")
        if len(set(self.related_series_ids)) != len(self.related_series_ids):
            raise ValueError("research related_series_ids must be unique")
        if len(set(self.nearby_movement_ids)) != len(self.nearby_movement_ids):
            raise ValueError("research nearby_movement_ids must be unique")
        citation_urls = [citation.url for citation in self.citations]
        if len(set(citation_urls)) != len(citation_urls):
            raise ValueError("research citations must have unique URLs")
        citation_ids = [citation.id for citation in self.citations if citation.id]
        if len(set(citation_ids)) != len(citation_ids):
            raise ValueError("research citations must have unique source IDs")
        ownership_ids = (
            self.primary_source_id,
            self.event_evidence_source_id,
            self.date_evidence_source_id,
        )
        if any(ownership_ids):
            if not all(ownership_ids):
                raise ValueError("research evidence ownership must be complete")
            if any(source_id not in citation_ids for source_id in ownership_ids):
                raise ValueError("research evidence must reference a retained citation")
        if any(value < 0 or value > 1 for value in self.score_components.values()):
            raise ValueError("research score components must be between zero and one")
        if self.movement_relation is not None:
            if self.movement_relation.movement_id not in self.nearby_movement_ids:
                raise ValueError(
                    "research movement relation must reference a nearby movement"
                )
        if self.validation_status == "validated" and not self.event_type:
            raise ValueError("validated research events require an event_type")
        if self.validation_status == "validated" and (
            not self.evidence or not self.date_evidence
        ):
            raise ValueError(
                "validated research events require event and date evidence"
            )
        return self


class ResearchResult(BaseModel):
    """Cited contextual event that may be temporally related to a movement."""

    id: str = Field(min_length=1)
    highlight_id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    source: str = Field(min_length=1)
    source_url: str
    publication_date: date
    event_date: date | None = None
    movement_start: datetime
    movement_end: datetime
    summary: str = Field(min_length=1)
    confidence: float = Field(ge=0, le=1)
    relationship: ResearchRelationship
    evidence_classification: Literal[
        "confirmed_cause", "likely_influence", "timing_coincidence"
    ] = "timing_coincidence"

    @field_validator("movement_start", "movement_end")
    @classmethod
    def movement_times_must_be_aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("research movement timestamps must be timezone-aware")
        return value.astimezone(UTC)

    @model_validator(mode="after")
    def validate_movement_timeframe(self) -> ResearchResult:
        if self.movement_end < self.movement_start:
            raise ValueError("research movement_end must not precede movement_start")
        validate_research_source_url(self.source_url)
        return self


class GradientStop(BaseModel):
    model_config = ConfigDict(extra="forbid")

    color: str = Field(pattern=r"^#[0-9A-Fa-f]{6}$")
    position: float = Field(ge=0, le=1)
    opacity: float = Field(default=1, ge=0, le=1)


class BackgroundGradient(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["linear", "radial"]
    stops: list[GradientStop] = Field(min_length=2, max_length=8)
    angle: float = Field(default=90, ge=0, le=360)
    center_x: float = Field(default=0.5, ge=0, le=1)
    center_y: float = Field(default=0.5, ge=0, le=1)
    spread: float = Field(default=1, ge=0.1, le=2)

    @model_validator(mode="after")
    def validate_stop_order(self) -> BackgroundGradient:
        pairs = zip(self.stops, self.stops[1:], strict=False)
        if any(a.position >= b.position for a, b in pairs):
            raise ValueError("Gradient stops must have distinct, increasing positions")
        return self


class BackgroundImage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    asset: DesignImageRef
    fit: Literal["cover", "contain", "stretch"] = "cover"
    position_x: float = Field(default=0.5, ge=0, le=1)
    position_y: float = Field(default=0.5, ge=0, le=1)
    scale: float = Field(default=1, ge=0.5, le=3)
    opacity: float = Field(default=1, ge=0, le=1)
    blur: float = Field(default=0, ge=0, le=30)
    overlay: Literal["dark", "light"] = "dark"
    overlay_opacity: float = Field(default=0, ge=0, le=1)


class DesignProfile(BaseModel):
    """Versioned constrained presentation profile shared by exporters."""

    model_config = ConfigDict(populate_by_name=True)

    schema_: Literal["datareel.design-profile"] = Field(
        default="datareel.design-profile",
        alias="schema",
        serialization_alias="schema",
    )
    schema_version: Literal["1.0"] = "1.0"
    name: DesignProfileName
    background: str
    foreground: str
    accent: str
    muted: str
    font_family: str
    text_weight: Literal[400, 500, 600, 700, 800, 900] = 700
    title_size: float | None = Field(default=None, ge=24, le=140)
    title_color: str | None = None
    title_weight: Literal[400, 500, 600, 700, 800, 900] = 800
    title_stroke_size: float = Field(default=0, ge=0, le=12)
    title_stroke_color: str | None = None
    transparent_background: bool = False
    background_gradient: BackgroundGradient | None = None
    background_image: BackgroundImage | None = None
    time_axis_mode: TimeAxisMode = "real"
    # Deprecated compatibility fields. Existing snapshots still load, but new
    # editing and rendering paths do not expose or use these options.
    title_style_preset: Literal["clean", "bold", "compact", "editorial"] = "clean"
    background_image_artifact_id: str | None = Field(default=None, min_length=1)
    background_image_opacity: float = Field(default=0.3, ge=0.05, le=1.0)
    title_placement: Literal["top", "overlay"] = "top"
    legend_placement: Literal["top", "right", "bottom"] = "top"
    highlight_style: Literal["band", "outline"] = "band"
    spacing: Literal["compact", "regular", "generous"] = "regular"
    width: int = Field(default=1080, gt=0)
    height: int = Field(default=1920, gt=0)
    fps: int = Field(default=30, gt=0)
    video_duration_seconds: float = Field(default=15, ge=1, le=600, allow_inf_nan=False)
    show_source_attribution: bool = True
    chart_title: str | None = Field(default=None, max_length=240)
    show_chart_title: bool = True
    show_grid: bool = False
    show_axis_titles: bool = False
    axis_label_size: float = Field(default=26, ge=10, le=48)
    axis_title_size: float = Field(default=24, ge=10, le=56)
    axis_label_color: str | None = None
    line_animation_mode: LineAnimationMode = "expanding-domain"
    dynamic_axis_scaling: bool = True
    axis_minimum: float | None = Field(default=None, allow_inf_nan=False)
    follow_threshold: float = Field(default=0.78, ge=0.65, le=0.90)
    # Kept for existing project files. New renderers read highlight_visuals.
    show_highlight_details: bool = False
    highlight_visuals: HighlightVisualSettings = Field(
        default_factory=HighlightVisualSettings
    )
    series_styles: dict[str, SeriesStyle] = Field(default_factory=dict)

    @field_validator("series_styles")
    @classmethod
    def limit_series_icons(
        cls, styles: dict[str, SeriesStyle],
    ) -> dict[str, SeriesStyle]:
        if sum(style.icon is not None for style in styles.values()) > 10:
            raise ValueError("A project can have up to 10 series icons")
        return styles
    line_thickness: float = Field(default=2.5, ge=1, le=16)
    line_label_size: float = Field(default=28, ge=10, le=112)
    line_label_color_mode: Literal["series", "custom"] = "series"
    line_label_color: str | None = None
    bar_corner_radius: float = Field(default=8, ge=0, le=100)
    bar_orientation: Literal["horizontal", "vertical"] | None = None
    show_bar_axes: bool = True
    bar_race_enabled: bool = True
    bar_race_top_n: int = Field(default=5, ge=1, le=20)
    pie_spacing: float = Field(default=0, ge=0, le=20)
    donut_inner_radius: float = Field(default=0.58, gt=0, lt=0.9)
    data_scale_start: float | None = Field(default=None, gt=0)
    value_format: ValueFormatSettings = Field(default_factory=ValueFormatSettings)

    @field_validator("chart_title")
    @classmethod
    def normalize_chart_title_line_breaks(cls, value: str | None) -> str | None:
        return _normalize_presentation_line_breaks(value)

    @field_validator("title_color", "title_stroke_color")
    @classmethod
    def title_colors_must_be_hex(cls, value: str | None) -> str | None:
        if value is not None and not value.startswith("#"):
            raise ValueError("title colors must be CSS hex colors")
        return value


class ExportSettings(BaseModel):
    """Persisted defaults used by local project exporters."""

    renderer_path: str = "apps/renderer"
    png_width: int = Field(default=1600, gt=0)
    html_self_contained: bool = True
    aspect_ratio: AspectRatioPreset = "9:16"
    width: int = Field(default=1080, gt=0)
    height: int = Field(default=1920, gt=0)
    fps: int = Field(default=30, gt=0)
    video_duration_seconds: float = Field(default=15, ge=1, le=600, allow_inf_nan=False)

    @model_validator(mode="after")
    def dimensions_match_aspect_ratio(self) -> ExportSettings:
        expected = {
            "9:16": 9 / 16,
            "16:9": 16 / 9,
            "1:1": 1,
            "4:5": 4 / 5,
        }[self.aspect_ratio]
        actual = self.width / self.height
        if not math.isclose(actual, expected, rel_tol=0.02):
            raise ValueError("export dimensions must match the selected aspect_ratio")
        return self


class ProjectProvenance(BaseModel):
    """Versions and timestamps needed to audit a saved local project."""

    datareel_version: str
    created_by: str = "datareel-cli"
    analysis_version: str = "movement-v1"
    recommendation_version: str = "chart-recommendation-v1"
    highlight_timeline_version: str = "highlight-timeline-v1"


class ProjectSpec(BaseModel):
    """Complete renderer-independent local project snapshot."""

    model_config = ConfigDict(populate_by_name=True)

    schema_: Literal["datareel.project"] = Field(
        default="datareel.project",
        alias="schema",
        serialization_alias="schema",
    )
    schema_version: Literal["1.0", "2.0"] = "1.0"
    project_id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    ai_context: str | None = Field(default=None, max_length=300)
    sources: list[ProjectSourceReference] = Field(min_length=1)
    datasets: list[Dataset] = Field(min_length=1)
    table_interpretations: list[TableInterpretation] = Field(default_factory=list)
    selection: ProjectSelection
    selected_series: list[TimeSeries] = Field(default_factory=list)
    chart_spec: ChartSpec | None = None
    chart_recommendations: list[ChartRecommendation] = Field(default_factory=list)
    movement_candidates: list[Movement] = Field(default_factory=list)
    highlights: list[HighlightSpec] = Field(default_factory=list)
    custom_highlights: list[CustomHighlightSpec] = Field(default_factory=list)
    primary_highlight_id: str | None = None
    highlight_timeline: list[HighlightTimelineEntry] = Field(default_factory=list)
    highlight_schedule_warnings: list[str] = Field(default_factory=list)
    generated_text: list[GeneratedTextRecord] = Field(default_factory=list)
    research_results: list[ResearchResult] = Field(default_factory=list)
    research_highlights: list[ResearchHighlightSpec] = Field(default_factory=list)
    research_rejections: list[ResearchRejectionDiagnostic] = Field(
        default_factory=list
    )
    research_event_categories: list[str] = Field(default_factory=list)
    research_cache_key: str | None = Field(default=None, min_length=1)
    research_cache_updated_at: datetime | None = None
    design_profile: DesignProfile
    export_settings: ExportSettings = Field(default_factory=ExportSettings)
    provenance: ProjectProvenance
    created_at: datetime
    updated_at: datetime

    @field_validator("created_at", "updated_at", "research_cache_updated_at")
    @classmethod
    def project_times_must_be_aware(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("project timestamps must be timezone-aware")
        return value.astimezone(UTC)

    @field_validator("ai_context")
    @classmethod
    def normalize_ai_context(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = " ".join(value.split())
        return normalized or None

    @model_validator(mode="after")
    def validate_references(self) -> ProjectSpec:
        self._migrate_story_moment_copy()
        # Count was an early formatting shortcut. Keep old projects loadable,
        # but persist the single general numeric interpretation going forward.
        if self.selection.unit == "count":
            self.selection.unit = "number"
            self.design_profile.value_format.decimal_places = 0
        for series in self.selected_series:
            if series.unit == "count":
                series.unit = "number"
        if self.chart_spec is not None and self.chart_spec.unit == "count":
            self.chart_spec.unit = "number"
        if self.updated_at < self.created_at:
            raise ValueError("project updated_at must not precede created_at")
        dataset_ids = [dataset.dataset_id for dataset in self.datasets]
        if len(set(dataset_ids)) != len(dataset_ids):
            raise ValueError("project dataset IDs must be unique")
        interpretation_ids = [
            interpretation.dataset_id for interpretation in self.table_interpretations
        ]
        if interpretation_ids and interpretation_ids != dataset_ids:
            raise ValueError(
                "project table interpretations must match datasets in source order"
            )
        series_ids = [series.source for series in self.selected_series]
        if len(set(series_ids)) != len(series_ids):
            raise ValueError("project selected series IDs must be unique")
        if self.chart_spec is not None and self.selected_series:
            if self.chart_spec.data.series_ids:
                unknown_series = set(self.chart_spec.data.series_ids) - set(series_ids)
                if unknown_series:
                    raise ValueError("project chart references unknown series")
        movement_ids = [movement.id for movement in self.movement_candidates]
        if len(set(movement_ids)) != len(movement_ids):
            raise ValueError("project movement IDs must be unique")
        highlight_ids = [highlight.id for highlight in self.highlights]
        for item in [
            *self.highlights, *self.research_highlights, *self.custom_highlights
        ]:
            override = item.presentation_override
            if override is None:
                continue
            if self.schema_version != "2.0":
                raise ValueError(
                    "Highlight presentation overrides require ProjectSpec 2.0"
                )
            if set(override.series_ids) - set(series_ids):
                raise ValueError("Affected series was not found in this project")
            points = [
                point for series in self.selected_series for point in series.points
            ]
            if not points or not (
                min(point.timestamp for point in points) <= override.start_timestamp
                <= override.end_timestamp <= max(point.timestamp for point in points)
            ):
                raise ValueError(
                    "Highlight display dates must be within the data range"
                )
        custom_ids = [item.id for item in self.custom_highlights]
        if custom_ids and self.schema_version != "2.0":
            raise ValueError("Custom highlights require ProjectSpec schema version 2.0")
        if len(set(custom_ids)) != len(custom_ids):
            raise ValueError("custom highlight IDs must be unique")
        if set(custom_ids) & (set(highlight_ids) | {
            item.id for item in self.research_highlights
        }):
            raise ValueError("custom highlight IDs must be distinct from other stories")
        for item in self.custom_highlights:
            if item.series_id is not None and item.series_id not in series_ids:
                raise ValueError("custom highlight references an unknown series")
            points = [
                point for series in self.selected_series
                if item.series_id is None or series.source == item.series_id
                for point in series.points
            ]
            if not points or not (
                min(point.timestamp for point in points) <= item.start_timestamp
                <= item.end_timestamp <= max(point.timestamp for point in points)
            ):
                raise ValueError("Custom highlight dates must be within the data range")
        if len(set(highlight_ids)) != len(highlight_ids):
            raise ValueError("project highlight IDs must be unique")
        if self.primary_highlight_id is not None:
            primary = next(
                (
                    highlight
                    for highlight in self.highlights
                    if highlight.id == self.primary_highlight_id
                ),
                None,
            )
            if primary is None:
                raise ValueError("primary_highlight_id must reference a highlight")
            if not primary.enabled:
                raise ValueError("primary highlight must be enabled")
        timeline_ids = [entry.highlight_id for entry in self.highlight_timeline]
        if len(set(timeline_ids)) != len(timeline_ids):
            raise ValueError("highlight timeline IDs must be unique")
        if set(timeline_ids) - set(highlight_ids):
            research_ids = {
                item.id
                for item in self.research_highlights
                if item.selected and item.enabled
            }
            if set(timeline_ids) - set(highlight_ids) - research_ids - set(custom_ids):
                raise ValueError(
                    "highlight timeline must reference selected project story moments"
                )
        research_event_ids = [item.id for item in self.research_highlights]
        if len(set(research_event_ids)) != len(research_event_ids):
            raise ValueError("project research highlight IDs must be unique")
        if set(research_event_ids) & set(highlight_ids):
            raise ValueError("movement and research highlight IDs must be distinct")
        for item in self.research_highlights:
            if set(item.related_series_ids) - set(series_ids):
                raise ValueError("research highlight references unknown series")
            if set(item.nearby_movement_ids) - set(movement_ids):
                raise ValueError("research highlight references unknown movements")
        research_highlights = {result.highlight_id for result in self.research_results}
        if research_highlights - set(highlight_ids):
            raise ValueError("research results must reference project highlights")
        return self

    def _migrate_story_moment_copy(self) -> None:
        """Promote legacy selected/generated wording into canonical active copy."""
        records_by_highlight: dict[str, list[GeneratedTextRecord]] = {}
        for record in self.generated_text:
            if record.highlight_id:
                records_by_highlight.setdefault(record.highlight_id, []).append(record)

        migrated_highlights: list[HighlightSpec] = []
        for highlight in self.highlights:
            records = records_by_highlight.get(highlight.id, [])
            active = highlight.active_copy
            if active is None:
                text = highlight.selected_text.highlight_text
                matching = next(
                    (
                        record
                        for record in reversed(records)
                        if text is None or record.generated_text.highlight_text == text
                    ),
                    None,
                )
                if matching is not None:
                    source: StoryMomentCopySource = (
                        "manual"
                        if matching.status == "edited"
                        else "default"
                        if matching.generation_mode == "fact"
                        else "research"
                        if matching.generation_mode == "research"
                        else "ai"
                    )
                    text = text or matching.generated_text.highlight_text
                    active = StoryMomentCopy(
                        text=text,
                        source=source,
                        based_on=(
                            "default"
                            if matching.generation_mode == "fact"
                            else "research"
                            if matching.generation_mode == "research"
                            else "ai"
                        ),
                        updated_at=matching.created_at,
                    )
                elif text:
                    active = StoryMomentCopy(
                        text=text,
                        source="manual",
                        updated_at=self.updated_at,
                    )
            default_options = list(highlight.default_copy_options)
            ai_options = list(highlight.ai_copy_options)
            for record in records:
                destination = (
                    default_options if record.generation_mode == "fact" else ai_options
                )
                option_source = "default" if record.generation_mode == "fact" else "ai"
                known = {item.text.casefold() for item in destination}
                destination.extend(
                    StoryMomentCopyOption(
                        id=f"legacy-{record.id}-{option.id}",
                        text=option.text,
                        source=option_source,
                        style=option.style,
                    )
                    for option in record.options
                    if option.text.casefold() not in known
                )
            selected_text = highlight.selected_text
            if active is not None and selected_text.highlight_text != active.text:
                selected_text = selected_text.model_copy(
                    update={"highlight_text": active.text}
                )
            migrated_highlights.append(
                highlight.model_copy(
                    update={
                        "active_copy": active,
                        "default_copy_options": default_options,
                        "ai_copy_options": ai_options,
                        "selected_text": selected_text,
                    }
                )
            )
        self.highlights = migrated_highlights

        migrated_research: list[ResearchHighlightSpec] = []
        for item in self.research_highlights:
            active = item.active_copy
            legacy_text = item.selected_text.highlight_text
            if active is None and (legacy_text or item.selected):
                initial_text = legacy_text or (
                    item.summary
                    if item.summary and len(item.summary) <= 500
                    else item.headline
                )
                active = StoryMomentCopy(
                    text=initial_text,
                    source="manual" if legacy_text else "research",
                    based_on="research" if legacy_text else None,
                    updated_at=self.updated_at,
                )
            selected_text = item.selected_text
            if active is not None and selected_text.highlight_text != active.text:
                selected_text = selected_text.model_copy(
                    update={"highlight_text": active.text}
                )
            migrated_research.append(
                item.model_copy(
                    update={"active_copy": active, "selected_text": selected_text}
                )
            )
        self.research_highlights = migrated_research

    @field_serializer("created_at", "updated_at", when_used="json")
    def serialize_timestamp(self, value: datetime) -> str:
        return value.isoformat().replace("+00:00", "Z")


def project_for_presentation(project: ProjectSpec) -> ProjectSpec:
    """Return a render-only project with temporal series rebased for display.

    Every series is independently multiplied by ``target / first_value``. The
    persisted Dataset, selected series, movements, and highlight facts remain
    unchanged. Rebased values are displayed as an index rather than retaining
    source units such as probability or currency.
    """

    target = project.design_profile.data_scale_start
    if target is None:
        return project
    if not project.selected_series:
        raise ValueError("Data scaling requires temporal series data")

    factors: dict[str, float] = {}
    scaled_series: list[TimeSeries] = []
    for series in project.selected_series:
        if not series.points:
            raise ValueError(f"Series '{series.label}' has no values to scale")
        first_point = min(series.points, key=lambda point: point.timestamp)
        if math.isclose(first_point.value, 0.0, abs_tol=1e-12):
            raise ValueError(
                f"Series '{series.label}' starts at zero and cannot be scaled"
            )
        factor = target / first_point.value
        factors[series.source] = factor
        scaled_series.append(
            series.model_copy(
                update={
                    "unit": "number",
                    "unit_metadata": UnitMetadata(),
                    "points": [
                        point.model_copy(
                            update={
                                "value": (
                                    target
                                    if point is first_point
                                    else point.value * factor
                                )
                            }
                        )
                        for point in series.points
                    ],
                }
            )
        )

    chart_spec = project.chart_spec
    if chart_spec is None:
        return project.model_copy(update={"selected_series": scaled_series})

    category_factors: dict[str, float] = {}
    if chart_spec.category_timeline and chart_spec.data.series_ids:
        categories = [
            item.category for item in chart_spec.category_timeline[0].values
        ]
        category_factors = {
            category: factors[series_id]
            for category, series_id in zip(
                categories, chart_spec.data.series_ids, strict=True
            )
        }

    def scaled_category_value(item):
        factor = category_factors.get(item.category, 1.0)
        return item.model_copy(update={"value": item.value * factor})

    scaled_timeline = [
        frame.model_copy(
            update={
                "values": [scaled_category_value(item) for item in frame.values]
            }
        )
        for frame in chart_spec.category_timeline
    ]
    scaled_chart_spec = chart_spec.model_copy(
        update={
            "unit": "number",
            "unit_metadata": UnitMetadata(),
            "labels": chart_spec.labels.model_copy(update={"y": "Indexed value"}),
            "axes": chart_spec.axes.model_copy(update={"y_min": None, "y_max": None}),
            "bar_data": [scaled_category_value(item) for item in chart_spec.bar_data],
            "slice_data": [
                scaled_category_value(item) for item in chart_spec.slice_data
            ],
            "category_timeline": scaled_timeline,
        }
    )
    return project.model_copy(
        update={
            "selected_series": scaled_series,
            "chart_spec": scaled_chart_spec,
        }
    )


class ProjectPersistenceError(ValueError):
    """Clear failure loading or storing a local ProjectSpec."""


def load_project(path: Path) -> ProjectSpec:
    """Load and validate one supported ProjectSpec JSON file."""
    if not path.is_file():
        raise ProjectPersistenceError(f"Project file does not exist: {path}")
    try:
        contents = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ProjectPersistenceError(
            f"Could not read project file {path}: {exc}"
        ) from exc
    try:
        return ProjectSpec.model_validate_json(contents)
    except ValueError as exc:
        raise ProjectPersistenceError(
            f"Project file is invalid: {path}: {exc}"
        ) from exc


def save_project(project: ProjectSpec, path: Path) -> None:
    """Atomically persist a fully validated ProjectSpec snapshot."""
    validated = ProjectSpec.model_validate(project.model_dump(mode="python"))
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = path.with_name(f".{path.name}.tmp")
    try:
        temporary_path.write_text(
            validated.model_dump_json(by_alias=True, indent=2) + "\n",
            encoding="utf-8",
        )
        temporary_path.replace(path)
    except OSError as exc:
        raise ProjectPersistenceError(
            f"Could not write project file {path}: {exc}"
        ) from exc
