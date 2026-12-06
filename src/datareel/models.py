"""Versioned internal time-series and renderer-input contracts."""

import ipaddress
import math
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Literal
from urllib.parse import urlparse
from uuid import uuid4

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    computed_field,
    field_serializer,
    field_validator,
    model_validator,
)

if TYPE_CHECKING:
    from datareel.dataset import Dataset

# ``count`` remains readable for serialized pre-1.0 projects. New project
# selections normalize it to ``number`` with zero decimal places.
SeriesUnit = Literal["probability", "percent", "currency", "count", "number", "custom"]
PresentationProfile = Literal["social", "report", "embed", "custom"]
GenerationMode = Literal["fact", "story", "research"]
ChangeUnit = Literal[
    "percent",
    "percentage_points",
    "currency",
    "count",
    "number",
    "custom",
]
ChartType = Literal["line", "vertical_bar", "horizontal_bar", "pie", "donut"]
BarSortOrder = Literal["none", "ascending", "descending"]
MAX_PIE_CATEGORIES = 8
MovementDirection = Literal["increase", "decrease", "unchanged"]
MovementType = Literal[
    "largest_absolute_change",
    "largest_increase",
    "largest_decrease",
    "trend",
    "all_time_high",
    "all_time_low",
    "turning_point",
    "volatility_spike",
    "crossover",
    "custom",
]


def _utc_isoformat(timestamp: datetime) -> str:
    return timestamp.astimezone(UTC).isoformat().replace("+00:00", "Z")


class OutcomeInfo(BaseModel):
    label: str
    token_id: str
    current_probability: float | None = Field(
        default=None, ge=0.0, le=1.0, exclude=True
    )


class MarketInfo(BaseModel):
    title: str
    slug: str
    outcomes: list[OutcomeInfo] = Field(min_length=1)
    history_start: datetime | None = Field(default=None, exclude=True)


class EventInfo(BaseModel):
    title: str
    slug: str
    description: str | None = None
    history_start: datetime | None = Field(default=None, exclude=True)
    markets: list[MarketInfo] = Field(min_length=1)


class PolymarketOutcomeAvailability(BaseModel):
    """Verified outcome history availability used while selecting an event."""

    outcome_id: str
    label: str
    enabled: bool
    disable_reason: str | None = None
    earliest_timestamp: datetime | None = None
    latest_timestamp: datetime | None = None


class PolymarketMarketAvailability(BaseModel):
    """One event market and the verified availability of its outcomes."""

    market_id: str
    label: str
    outcomes: list[PolymarketOutcomeAvailability] = Field(min_length=1)
    enabled: bool
    disable_reason: str | None = None


class PolymarketEventPreview(BaseModel):
    """Connector-neutral snapshot used to guide a Polymarket event import."""

    event_id: str
    event_title: str
    url: str
    markets: list[PolymarketMarketAvailability] = Field(min_length=1)


class UnitMetadata(BaseModel):
    """Required details for units whose display needs extra context."""

    currency_code: str | None = None
    currency_unspecified: bool = False
    custom_label: str | None = None

    @field_validator("currency_code")
    @classmethod
    def currency_code_must_be_iso_4217(cls, value: str | None) -> str | None:
        if value is not None and (len(value) != 3 or not value.isalpha()):
            raise ValueError("currency_code must be a three-letter ISO 4217 code")
        return value.upper() if value is not None else None


class SeriesFormatting(BaseModel):
    """Renderer-neutral display settings for a numeric time series."""

    minimum_fraction_digits: int = Field(default=0, ge=0, le=6)
    maximum_fraction_digits: int = Field(default=2, ge=0, le=6)
    use_grouping: bool = True

    @model_validator(mode="after")
    def minimum_digits_must_not_exceed_maximum(self) -> "SeriesFormatting":
        if self.minimum_fraction_digits > self.maximum_fraction_digits:
            raise ValueError(
                "minimum_fraction_digits must not exceed maximum_fraction_digits"
            )
        return self


class ValueFormatSettings(BaseModel):
    """Presentation-only value formatting owned by a project's design profile."""

    decimal_places: Literal["auto", 0, 1, 2, 3, 4] = "auto"
    custom_prefix: str | None = Field(default=None, max_length=40)
    custom_suffix: str | None = Field(default=None, max_length=40)


def format_value(
    raw_value: float,
    unit: SeriesUnit,
    unit_metadata: UnitMetadata,
    value_format: ValueFormatSettings,
) -> str:
    """Format a verified value without changing its semantic interpretation."""
    digits = value_format.decimal_places
    if digits == "auto":
        digits = 2 if unit == "currency" else 3
    value = raw_value * 100 if unit == "probability" else raw_value
    formatted = f"{value:,.{digits}f}"
    if value_format.decimal_places == "auto":
        formatted = formatted.rstrip("0").rstrip(".")
        if unit == "currency" and "." not in formatted:
            formatted = f"{formatted}.00"
    if unit in {"probability", "percent"}:
        formatted = f"{formatted}%"
    elif unit == "currency":
        symbols = {"USD": "$", "EUR": "€", "GBP": "£", "JPY": "¥"}
        code = unit_metadata.currency_code or "USD"
        formatted = f"{symbols.get(code, f'{code} ')}{formatted}"
    elif unit == "custom":
        formatted = f"{formatted} {unit_metadata.custom_label or ''}".rstrip()
    prefix = value_format.custom_prefix or ""
    suffix = value_format.custom_suffix or ""
    return f"{prefix}{formatted}{suffix}"


def format_change(
    start_value: float,
    end_value: float,
    unit: SeriesUnit,
    unit_metadata: UnitMetadata,
    value_format: ValueFormatSettings,
) -> str:
    """Format an absolute verified change using the selected unit's semantics."""
    change = end_value - start_value
    prefix = "+" if change > 0 else "-" if change < 0 else ""
    if unit in {"probability", "percent"}:
        settings = value_format.model_copy(
            update={"custom_prefix": None, "custom_suffix": None}
        )
        amount = format_value(abs(change), unit, unit_metadata, settings)
        return f"{prefix}{amount} percentage points"
    return f"{prefix}{format_value(abs(change), unit, unit_metadata, value_format)}"


def _validate_unit_metadata(unit: SeriesUnit, metadata: UnitMetadata) -> None:
    if unit == "custom" and not metadata.custom_label:
        raise ValueError("custom series require unit_metadata.custom_label")


class TimeSeriesPoint(BaseModel):
    """One finite numeric observation in a timezone-aware time series."""

    timestamp: datetime
    value: float

    @field_validator("timestamp")
    @classmethod
    def timestamp_must_be_timezone_aware(cls, timestamp: datetime) -> datetime:
        if timestamp.tzinfo is None or timestamp.utcoffset() is None:
            raise ValueError("timestamp must be timezone-aware")
        return timestamp

    @field_validator("value")
    @classmethod
    def value_must_be_finite(cls, value: float) -> float:
        if not math.isfinite(value):
            raise ValueError("value must be finite")
        return value

    @field_serializer("timestamp", when_used="json")
    def serialize_timestamp(self, timestamp: datetime) -> str:
        return _utc_isoformat(timestamp)


class TimeSeries(BaseModel):
    """A versioned generic numeric time-series contract."""

    model_config = ConfigDict(populate_by_name=True)

    schema_: Literal["datareel.time-series"] = Field(
        default="datareel.time-series",
        alias="schema",
        serialization_alias="schema",
    )
    schema_version: Literal["1.0"] = "1.0"
    source: str
    label: str
    unit: SeriesUnit
    unit_metadata: UnitMetadata = Field(default_factory=UnitMetadata)
    formatting: SeriesFormatting = Field(default_factory=SeriesFormatting)
    points: list[TimeSeriesPoint] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_unit_and_points(self) -> "TimeSeries":
        _validate_unit_metadata(self.unit, self.unit_metadata)
        if self.unit == "probability" and any(
            point.value < 0.0 or point.value > 1.0 for point in self.points
        ):
            raise ValueError("probability point values must be between 0 and 1")
        return self


# Compatibility aliases for the initial probability-only Python API.
PricePoint = TimeSeriesPoint
PriceSeries = TimeSeries


class Highlight(BaseModel):
    start_timestamp: datetime
    end_timestamp: datetime
    start_value: float
    end_value: float
    change: float
    absolute_change: float

    @field_validator("start_timestamp", "end_timestamp")
    @classmethod
    def timestamps_must_be_timezone_aware(cls, timestamp: datetime) -> datetime:
        if timestamp.tzinfo is None or timestamp.utcoffset() is None:
            raise ValueError("timestamp must be timezone-aware")
        return timestamp

    @field_serializer("start_timestamp", "end_timestamp", when_used="json")
    def serialize_timestamp(self, timestamp: datetime) -> str:
        return _utc_isoformat(timestamp)


class Movement(BaseModel):
    """A validated, source-neutral candidate describing one series movement."""

    id: str
    start_timestamp: datetime
    end_timestamp: datetime
    start_value: float
    end_value: float
    change: float
    absolute_change: float
    relative_change: float | None = None
    score: float
    score_components: dict[str, float | None] = Field(default_factory=dict)
    direction: MovementDirection
    movement_type: MovementType
    series_id: str | None = None

    @field_validator("id", "series_id")
    @classmethod
    def identifiers_must_not_be_blank(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("identifier must not be blank")
        return value

    @field_validator("start_timestamp", "end_timestamp")
    @classmethod
    def timestamps_must_be_timezone_aware(cls, timestamp: datetime) -> datetime:
        if timestamp.tzinfo is None or timestamp.utcoffset() is None:
            raise ValueError("timestamp must be timezone-aware")
        return timestamp

    @field_validator(
        "start_value",
        "end_value",
        "change",
        "absolute_change",
        "relative_change",
        "score",
    )
    @classmethod
    def numeric_values_must_be_finite(cls, value: float | None) -> float | None:
        if value is not None and not math.isfinite(value):
            raise ValueError("movement values must be finite")
        return value

    @field_validator("score_components")
    @classmethod
    def score_components_must_be_finite(
        cls, value: dict[str, float | None]
    ) -> dict[str, float | None]:
        for name, component in value.items():
            if not name.strip():
                raise ValueError("score component name must not be blank")
            if component is not None and not math.isfinite(component):
                raise ValueError("score components must be finite")
        return value

    @computed_field(return_type=timedelta)
    @property
    def duration(self) -> timedelta:
        """Elapsed time derived from the validated start and end timestamps."""
        return self.end_timestamp - self.start_timestamp

    @model_validator(mode="after")
    def validate_movement(self) -> "Movement":
        if self.end_timestamp < self.start_timestamp:
            raise ValueError("end_timestamp must not be earlier than start_timestamp")

        expected_change = self.end_value - self.start_value
        if not math.isclose(self.change, expected_change, rel_tol=1e-9, abs_tol=1e-12):
            raise ValueError("change must equal end_value minus start_value")
        if not math.isclose(
            self.absolute_change,
            abs(self.change),
            rel_tol=1e-9,
            abs_tol=1e-12,
        ):
            raise ValueError("absolute_change must equal abs(change)")

        expected_direction: MovementDirection
        if self.change > 0:
            expected_direction = "increase"
        elif self.change < 0:
            expected_direction = "decrease"
        else:
            expected_direction = "unchanged"
        if self.direction != expected_direction:
            raise ValueError("direction must agree with change")

        return self

    @field_serializer("start_timestamp", "end_timestamp", when_used="json")
    def serialize_timestamp(self, timestamp: datetime) -> str:
        return _utc_isoformat(timestamp)


class ResearchTextFact(BaseModel):
    """Cited research context approved for cautious presentation wording."""

    title: str = Field(min_length=1)
    source: str = Field(min_length=1)
    summary: str = Field(min_length=1)
    relationship: Literal[
        "occurred_during", "occurred_shortly_before", "possibly_related"
    ]
    source_url: str

    @field_validator("source_url")
    @classmethod
    def source_url_must_be_http(cls, value: str) -> str:
        return validate_research_source_url(value)


def validate_research_source_url(value: str) -> str:
    """Accept a public HTTP(S) citation URL without credentials or local targets."""
    parsed = urlparse(value)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("research source_url must be an absolute HTTP or HTTPS URL")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError("research source_url must not contain credentials")
    hostname = parsed.hostname.rstrip(".").lower()
    if hostname == "localhost" or hostname.endswith(".localhost"):
        raise ValueError("research source_url must not target localhost")
    try:
        address = ipaddress.ip_address(hostname)
    except ValueError:
        return value
    if not address.is_global:
        raise ValueError("research source_url must not target a private address")
    return value


class PolymarketRelatedMarket(BaseModel):
    """One selected market preserved as semantic context for presentation text."""

    market_id: str = Field(min_length=1)
    question: str = Field(min_length=1)
    outcomes: list[str] = Field(min_length=1)


class PolymarketStoryContext(BaseModel):
    """Structured event/market distinction supplied only to text providers."""

    event_title: str = Field(min_length=1)
    event_description: str | None = None
    selected_market_id: str = Field(min_length=1)
    selected_market_question: str = Field(min_length=1)
    outcome: str = Field(min_length=1)
    related_markets: list[PolymarketRelatedMarket] = Field(min_length=1)
    readable_series_label: str = Field(min_length=1)


class VerifiedStoryFacts(BaseModel):
    """Display-ready facts approved for a presentation-text generation request."""

    series: str = Field(min_length=1)
    start_value: float
    end_value: float
    signed_change: float
    change_unit: ChangeUnit
    duration_days: float = Field(ge=0)
    start_timestamp: datetime
    end_timestamp: datetime
    start_rank: int | None = Field(default=None, ge=1)
    end_rank: int | None = Field(default=None, ge=1)
    polymarket_context: PolymarketStoryContext | None = None
    research_context: list[ResearchTextFact] = Field(default_factory=list)
    formatted_claims: dict[str, str] = Field(default_factory=dict)

    @field_validator("formatted_claims")
    @classmethod
    def formatted_claims_must_be_non_blank(
        cls, value: dict[str, str]
    ) -> dict[str, str]:
        if any(not key.strip() or not text.strip() for key, text in value.items()):
            raise ValueError("formatted claim keys and values must not be blank")
        return value

    @field_validator("series")
    @classmethod
    def series_must_not_be_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("series must not be blank")
        return value

    @field_validator("start_value", "end_value", "signed_change", "duration_days")
    @classmethod
    def story_values_must_be_finite(cls, value: float) -> float:
        if not math.isfinite(value):
            raise ValueError("verified story values must be finite")
        return value

    @field_validator("start_timestamp", "end_timestamp")
    @classmethod
    def story_timestamps_must_be_timezone_aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("timestamp must be timezone-aware")
        return value

    @model_validator(mode="after")
    def validate_verified_story_facts(self) -> "VerifiedStoryFacts":
        if self.end_timestamp < self.start_timestamp:
            raise ValueError("end_timestamp must not be earlier than start_timestamp")
        if not math.isclose(
            self.signed_change,
            self.end_value - self.start_value,
            rel_tol=1e-9,
            abs_tol=1e-12,
        ):
            raise ValueError("signed_change must equal end_value minus start_value")
        duration_seconds = (self.end_timestamp - self.start_timestamp).total_seconds()
        duration_days = duration_seconds / 86400
        if not math.isclose(
            self.duration_days, duration_days, rel_tol=1e-9, abs_tol=1e-9
        ):
            raise ValueError("duration_days must match the timestamp timeframe")
        return self

    @field_serializer("start_timestamp", "end_timestamp", when_used="json")
    def serialize_timestamp(self, timestamp: datetime) -> str:
        return _utc_isoformat(timestamp)


class GeneratedText(BaseModel):
    """One concise user-facing highlight sentence.

    Existing project snapshots may still contain the former multi-field shape.
    It is accepted on input, but only ``highlight_text`` is serialized onward.
    """

    highlight_text: str = Field(min_length=1, max_length=240)

    @model_validator(mode="before")
    @classmethod
    def migrate_legacy_generated_text(cls, value: object) -> object:
        if not isinstance(value, dict) or "highlight_text" in value:
            return value
        legacy_text = (
            value.get("chart_annotation")
            or value.get("hook")
            or value.get("title")
            or value.get("caption")
        )
        return {"highlight_text": legacy_text}

    @field_validator("highlight_text")
    @classmethod
    def generated_text_must_not_be_blank(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("generated text must not be blank")
        return value

    # Compatibility accessors for code loading a pre-single-field project.
    # They are not Pydantic fields and therefore never appear in API responses.
    @property
    def chart_annotation(self) -> str:
        return self.highlight_text

    @property
    def title(self) -> str:
        return self.highlight_text

    @property
    def hook(self) -> str:
        return self.highlight_text

    @property
    def short_explanation(self) -> str:
        return self.highlight_text

    @property
    def caption(self) -> str:
        return self.highlight_text

    @property
    def narration(self) -> None:
        return None


class GeneratedTextOption(BaseModel):
    """One short selectable wording option in a generated text set."""

    id: str = Field(min_length=1, max_length=80)
    text: str = Field(min_length=1, max_length=160)
    style: str = Field(min_length=1, max_length=40)
    selected: bool = False


class GeneratedTextRecord(BaseModel):
    """Reproducible selectable highlight wording with provider provenance."""

    id: str = Field(default_factory=lambda: f"text-{uuid4()}", min_length=1)
    provider_id: str = Field(min_length=1)
    model_id: str = Field(min_length=1)
    prompt_version: str = Field(min_length=1)
    generation_mode: GenerationMode
    highlight_id: str | None = None
    verified_facts: VerifiedStoryFacts
    generated_text: GeneratedText
    recommended_option_id: str = Field(default="option-1", min_length=1)
    options: list[GeneratedTextOption] = Field(default_factory=list)
    selected_option_id: str | None = None
    context_hash: str = Field(default="legacy", min_length=1)
    generation_context: dict[str, object] = Field(default_factory=dict)
    used_fact_keys: list[str] = Field(default_factory=list)
    used_pattern_tags: list[str] = Field(default_factory=list)
    source_ids: list[str] = Field(default_factory=list)
    status: Literal["generated", "fallback", "edited"] = "generated"
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    fallback_reason: str | None = None

    @model_validator(mode="before")
    @classmethod
    def migrate_legacy_record(cls, value: object) -> object:
        if not isinstance(value, dict):
            return value
        migrated = dict(value)
        if "status" not in migrated:
            migrated["status"] = (
                "fallback"
                if migrated.get("fallback_used")
                or migrated.get("validation_status") == "fallback"
                else "generated"
            )
        elif migrated["status"] == "ai_generated":
            migrated["status"] = "generated"
        if not migrated.get("options"):
            generated = migrated.get("generated_text", {})
            text = (
                generated.get("highlight_text") if isinstance(generated, dict) else None
            )
            if not text and isinstance(generated, dict):
                text = (
                    generated.get("chart_annotation")
                    or generated.get("hook")
                    or generated.get("title")
                    or generated.get("caption")
                )
            if isinstance(text, str) and text.strip():
                migrated["options"] = [
                    {
                        "id": "legacy-option",
                        "text": text,
                        "style": "legacy",
                        "selected": True,
                    }
                ]
                migrated.setdefault("recommended_option_id", "legacy-option")
                migrated.setdefault("selected_option_id", "legacy-option")
        return migrated

    @model_validator(mode="after")
    def validate_option_selection(self) -> "GeneratedTextRecord":
        if not self.options:
            self.options = [
                GeneratedTextOption(
                    id="option-1",
                    text=self.generated_text.highlight_text,
                    style="legacy",
                    selected=True,
                )
            ]
        option_ids = {item.id for item in self.options}
        if self.recommended_option_id not in option_ids:
            raise ValueError("recommended_option_id must reference an option")
        if self.selected_option_id is None:
            self.selected_option_id = self.recommended_option_id
        if self.selected_option_id not in option_ids:
            raise ValueError("selected_option_id must reference an option")
        selected = next(
            item for item in self.options if item.id == self.selected_option_id
        )
        if self.generated_text.highlight_text != selected.text:
            raise ValueError("generated_text must match the selected option")
        self.options = [
            item.model_copy(update={"selected": item.id == self.selected_option_id})
            for item in self.options
        ]
        return self

    @field_validator("provider_id", "model_id", "prompt_version")
    @classmethod
    def generation_identifiers_must_not_be_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("generation identifier must not be blank")
        return value

    @field_validator("created_at")
    @classmethod
    def generated_time_must_be_aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("created_at must be timezone-aware")
        return value.astimezone(UTC)

    @property
    def fallback_used(self) -> bool:
        return self.status == "fallback"

    @property
    def validation_status(self) -> Literal["accepted", "fallback"]:
        return "fallback" if self.status == "fallback" else "accepted"


class MovementDetectionConfiguration(BaseModel):
    """Explicit thresholds for deterministic local-extrema movement detection."""

    noise_tolerance: float = Field(ge=0)
    minimum_movement_size: float = Field(gt=0)
    max_results: int = Field(gt=0)
    overlap_threshold: float = Field(default=0.8, gt=0, le=1)

    @field_validator("noise_tolerance", "minimum_movement_size", "overlap_threshold")
    @classmethod
    def thresholds_must_be_finite(cls, value: float) -> float:
        if not math.isfinite(value):
            raise ValueError("movement detection thresholds must be finite")
        return value


class ChartDataReference(BaseModel):
    """Stable provenance references for a renderer-neutral chart specification."""

    series_id: str | None = None
    series_ids: list[str] = Field(default_factory=list)
    dataset_id: str | None = None
    dataset_revision: int | None = Field(default=None, gt=0)

    @model_validator(mode="after")
    def dataset_revision_requires_dataset(self) -> "ChartDataReference":
        if self.dataset_revision is not None and self.dataset_id is None:
            raise ValueError("dataset_revision requires dataset_id")
        if any(not series_id.strip() for series_id in self.series_ids):
            raise ValueError("series_ids must not contain blank values")
        if len(set(self.series_ids)) != len(self.series_ids):
            raise ValueError("series_ids must be unique")
        if self.series_id is not None and self.series_id not in self.series_ids:
            raise ValueError("series_id must be included in series_ids")
        return self


class ChartLabels(BaseModel):
    """Human-readable labels for one chart's title and axes."""

    x: str = Field(min_length=1)
    y: str = Field(min_length=1)
    legend: str | None = None


class AxisSettings(BaseModel):
    """Renderer-neutral axis visibility, grid, and optional numeric y domain."""

    show_x_axis: bool = True
    show_y_axis: bool = True
    show_x_grid: bool = False
    show_y_grid: bool = True
    y_min: float | None = None
    y_max: float | None = None

    @field_validator("y_min", "y_max")
    @classmethod
    def axis_bounds_must_be_finite(cls, value: float | None) -> float | None:
        if value is not None and not math.isfinite(value):
            raise ValueError("axis bounds must be finite")
        return value

    @model_validator(mode="after")
    def y_bounds_must_be_complete_and_ordered(self) -> "AxisSettings":
        if (self.y_min is None) != (self.y_max is None):
            raise ValueError("y_min and y_max must be supplied together")
        if (
            self.y_min is not None
            and self.y_max is not None
            and self.y_min >= self.y_max
        ):
            raise ValueError("y_min must be less than y_max")
        return self


class SelectedTimeframe(BaseModel):
    """The observed time range intentionally selected for a chart."""

    start_timestamp: datetime
    end_timestamp: datetime

    @field_validator("start_timestamp", "end_timestamp")
    @classmethod
    def timestamps_must_be_timezone_aware(cls, timestamp: datetime) -> datetime:
        if timestamp.tzinfo is None or timestamp.utcoffset() is None:
            raise ValueError("timestamp must be timezone-aware")
        return timestamp

    @model_validator(mode="after")
    def end_must_not_precede_start(self) -> "SelectedTimeframe":
        if self.end_timestamp < self.start_timestamp:
            raise ValueError("end_timestamp must not be earlier than start_timestamp")
        return self

    @field_serializer("start_timestamp", "end_timestamp", when_used="json")
    def serialize_timestamp(self, timestamp: datetime) -> str:
        return _utc_isoformat(timestamp)


class ChartAnnotation(BaseModel):
    """A renderer-neutral annotation linked to an optional movement."""

    id: str = Field(min_length=1)
    kind: Literal["movement", "note"]
    label: str | None = None
    movement_id: str | None = None

    @model_validator(mode="after")
    def validate_movement_reference(self) -> "ChartAnnotation":
        if self.kind == "movement" and self.movement_id is None:
            raise ValueError("movement annotations require movement_id")
        if self.kind == "note" and self.movement_id is not None:
            raise ValueError("note annotations must not reference a movement")
        return self


class BarDatum(BaseModel):
    """One verified category/value pair prepared before rendering."""

    category: str = Field(min_length=1)
    value: float

    @field_validator("value")
    @classmethod
    def value_must_be_finite(cls, value: float) -> float:
        if not math.isfinite(value):
            raise ValueError("bar values must be finite")
        return value


class SliceDatum(BaseModel):
    """One verified part-to-whole category/value pair prepared before rendering."""

    category: str = Field(min_length=1)
    value: float

    @field_validator("value")
    @classmethod
    def value_must_be_non_negative_and_finite(cls, value: float) -> float:
        if not math.isfinite(value):
            raise ValueError("slice values must be finite")
        if value < 0:
            raise ValueError("slice values must be non-negative")
        return value


class CategoryTimelineFrame(BaseModel):
    """One carry-forward-aligned category snapshot for animated category charts."""

    timestamp: datetime
    values: list[BarDatum] = Field(min_length=1)

    @field_validator("timestamp")
    @classmethod
    def timestamp_must_be_timezone_aware(cls, timestamp: datetime) -> datetime:
        if timestamp.tzinfo is None or timestamp.utcoffset() is None:
            raise ValueError("category timeline timestamp must be timezone-aware")
        return timestamp.astimezone(UTC)

    @field_serializer("timestamp", when_used="json")
    def serialize_timestamp(self, timestamp: datetime) -> str:
        return _utc_isoformat(timestamp)


class ChartSpec(BaseModel):
    """Versioned renderer-neutral specification for supported chart variants."""

    model_config = ConfigDict(populate_by_name=True)

    schema_: Literal["datareel.chart-spec"] = Field(
        default="datareel.chart-spec",
        alias="schema",
        serialization_alias="schema",
    )
    schema_version: Literal["1.0"] = "1.0"
    chart_type: ChartType = "line"
    data: ChartDataReference
    x_field: str = Field(min_length=1)
    y_fields: list[str] = Field(min_length=1, max_length=1)
    category_field: str | None = None
    sort: BarSortOrder = "none"
    top_n: int | None = Field(default=None, gt=0)
    bar_data: list[BarDatum] = Field(default_factory=list)
    slice_data: list[SliceDatum] = Field(default_factory=list)
    category_timeline_alignment: Literal["union-carry-forward"] | None = None
    category_timeline: list[CategoryTimelineFrame] = Field(default_factory=list)
    show_slice_labels: bool = True
    show_slice_percentages: bool = True
    title: str = Field(min_length=1)
    labels: ChartLabels
    unit: SeriesUnit
    unit_metadata: UnitMetadata = Field(default_factory=UnitMetadata)
    formatting: SeriesFormatting = Field(default_factory=SeriesFormatting)
    axes: AxisSettings = Field(default_factory=AxisSettings)
    timeframe: SelectedTimeframe | None = None
    movement_ids: list[str] = Field(default_factory=list)
    annotations: list[ChartAnnotation] = Field(default_factory=list)
    presentation_profile: PresentationProfile = "social"

    @model_validator(mode="after")
    def validate_chart_compatibility(self) -> "ChartSpec":
        _validate_unit_metadata(self.unit, self.unit_metadata)
        if self.chart_type == "line":
            if self.x_field != "timestamp" or self.y_fields != ["value"]:
                raise ValueError(
                    "line chart specs require x_field 'timestamp' and "
                    "y_fields ['value']"
                )
            if not self.data.series_ids:
                raise ValueError("line chart specs require data.series_ids")
            if self.timeframe is None:
                raise ValueError("line chart specs require timeframe")
            if (
                self.category_field is not None
                or self.bar_data
                or self.slice_data
                or self.category_timeline
                or self.category_timeline_alignment is not None
            ):
                raise ValueError(
                    "line chart specs must not include category chart fields"
                )
        elif self.chart_type in {"vertical_bar", "horizontal_bar"}:
            _validate_category_chart_reference(self.data, "bar")
            if self.category_field is None:
                raise ValueError("bar chart specs require category_field")
            if self.x_field != self.category_field or len(self.y_fields) != 1:
                raise ValueError(
                    "bar chart fields require one category and one measure"
                )
            if self.category_field == self.y_fields[0]:
                raise ValueError("bar category_field and measure field must differ")
            if not self.bar_data:
                raise ValueError("bar chart specs require bar_data")
            categories = [datum.category for datum in self.bar_data]
            if len(categories) != len(set(categories)):
                raise ValueError("bar chart categories must be unique")
            if self.top_n is not None and len(self.bar_data) > self.top_n:
                raise ValueError("bar_data must already respect top_n")
            values = [datum.value for datum in self.bar_data]
            if self.sort == "ascending" and values != sorted(values):
                raise ValueError("ascending bar_data must be sorted by value")
            if self.sort == "descending" and values != sorted(values, reverse=True):
                raise ValueError("descending bar_data must be sorted by value")
            if self.timeframe is not None:
                raise ValueError("bar chart specs must not include timeframe")
            if self.slice_data:
                raise ValueError("bar chart specs must not include slice_data")
        else:
            _validate_category_chart_reference(self.data, "pie")
            if self.category_field is None:
                raise ValueError("pie chart specs require category_field")
            if self.x_field != self.category_field or len(self.y_fields) != 1:
                raise ValueError(
                    "pie chart fields require one category and one measure"
                )
            if self.category_field == self.y_fields[0]:
                raise ValueError("pie category_field and measure field must differ")
            if self.bar_data:
                raise ValueError("pie chart specs must not include bar_data")
            if not 2 <= len(self.slice_data) <= MAX_PIE_CATEGORIES:
                raise ValueError(
                    f"pie chart specs require between 2 and {MAX_PIE_CATEGORIES} slices"
                )
            categories = [datum.category for datum in self.slice_data]
            if len(categories) != len(set(categories)):
                raise ValueError("pie chart categories must be unique")
            if sum(datum.value for datum in self.slice_data) <= 0:
                raise ValueError("pie chart values must have a positive total")
            if self.sort != "none" or self.top_n is not None:
                raise ValueError("pie chart specs do not support sorting or top_n")
            if self.timeframe is not None:
                raise ValueError("pie chart specs must not include timeframe")
        self._validate_category_timeline()
        if len(set(self.y_fields)) != len(self.y_fields):
            raise ValueError("y_fields must be unique")
        if self.x_field in self.y_fields:
            raise ValueError("x_field must not also be a y_field")
        if len(set(self.movement_ids)) != len(self.movement_ids):
            raise ValueError("movement_ids must be unique")
        unknown_annotation_movements = {
            annotation.movement_id
            for annotation in self.annotations
            if annotation.movement_id is not None
        } - set(self.movement_ids)
        if unknown_annotation_movements:
            raise ValueError("annotations must reference movement_ids")
        return self

    def _validate_category_timeline(self) -> None:
        if self.chart_type == "line":
            return
        if not self.category_timeline:
            if self.category_timeline_alignment is not None:
                raise ValueError(
                    "category_timeline_alignment requires category_timeline"
                )
            if self.data.series_ids:
                raise ValueError(
                    "series-backed category chart specs require category_timeline"
                )
            return
        if self.category_timeline_alignment != "union-carry-forward":
            raise ValueError("category_timeline requires union-carry-forward alignment")
        timestamps = [frame.timestamp for frame in self.category_timeline]
        if timestamps != sorted(timestamps) or len(set(timestamps)) != len(timestamps):
            raise ValueError("category timeline timestamps must be strictly increasing")
        static_data = (
            self.bar_data
            if self.chart_type in {"vertical_bar", "horizontal_bar"}
            else self.slice_data
        )
        categories = [datum.category for datum in static_data]
        for frame in self.category_timeline:
            frame_categories = [datum.category for datum in frame.values]
            if frame_categories != categories:
                raise ValueError(
                    "category timeline frames must use the prepared category order"
                )
            if self.chart_type in {"pie", "donut"} and any(
                datum.value < 0 for datum in frame.values
            ):
                raise ValueError("pie category timeline values must be non-negative")
            if (
                self.chart_type in {"pie", "donut"}
                and sum(datum.value for datum in frame.values) <= 0
            ):
                raise ValueError(
                    "pie category timeline values must have a positive total"
                )
            if self.unit == "probability" and any(
                datum.value < 0 or datum.value > 1 for datum in frame.values
            ):
                raise ValueError(
                    "probability category timeline values must be between 0 and 1"
                )
        final_values = [datum.value for datum in self.category_timeline[-1].values]
        static_values = [datum.value for datum in static_data]
        if not all(
            math.isclose(final, static, rel_tol=1e-9, abs_tol=1e-12)
            for final, static in zip(final_values, static_values, strict=True)
        ):
            raise ValueError(
                "category chart data must match the final category timeline frame"
            )

    def validate_for_dataset(self, dataset: "Dataset") -> None:
        """Validate a bar specification against one exact imported Dataset revision."""
        if self.chart_type == "line":
            raise ValueError("line chart specs are not validated against Dataset rows")
        if self.data.dataset_id != dataset.dataset_id:
            raise ValueError("chart spec dataset_id must match the Dataset")
        if self.data.dataset_revision != dataset.revision:
            raise ValueError("chart spec dataset_revision must match the Dataset")
        column_ids = {column.id for column in dataset.columns}
        if self.category_field not in column_ids or self.y_fields[0] not in column_ids:
            raise ValueError("bar chart fields must reference Dataset columns")

    def validate_for_time_series(self, series: TimeSeries | list[TimeSeries]) -> None:
        """Validate line fields and formatting against verified series data."""
        series_list = series if isinstance(series, list) else [series]
        series_by_id = {item.source: item for item in series_list}
        if len(series_by_id) != len(series_list):
            raise ValueError("time series sources must be unique for a chart")
        if set(self.data.series_ids) != set(series_by_id):
            raise ValueError(
                "chart spec series_ids must match the supplied time series"
            )
        if self.x_field != "timestamp" or self.y_fields != ["value"]:
            raise ValueError(
                "line chart specs for TimeSeries require x_field 'timestamp' "
                "and y_fields ['value']"
            )
        for item in series_list:
            if self.unit != item.unit:
                raise ValueError("chart spec unit must match every time series unit")
            if self.unit_metadata != item.unit_metadata:
                raise ValueError(
                    "chart spec unit_metadata must match every time series"
                )
            if self.formatting != item.formatting:
                raise ValueError("chart spec formatting must match every time series")
        series_start = min(
            point.timestamp for item in series_list for point in item.points
        )
        series_end = max(
            point.timestamp for item in series_list for point in item.points
        )
        if (
            self.timeframe.start_timestamp < series_start
            or self.timeframe.end_timestamp > series_end
        ):
            raise ValueError("chart spec timeframe must be within the time series")

    def validate_for_category_time_series(self, series: list[TimeSeries]) -> None:
        """Validate series-backed category chart provenance and compatible units."""
        if self.chart_type == "line":
            raise ValueError("line chart specs use validate_for_time_series")
        if not series:
            raise ValueError("at least one category time series is required")
        sources = [item.source for item in series]
        if len(set(sources)) != len(sources):
            raise ValueError("category time series sources must be unique")
        if set(self.data.series_ids) != set(sources):
            raise ValueError("chart spec series_ids must match category time series")
        if self.data.dataset_id is not None:
            raise ValueError(
                "series-backed category chart specs must not reference a Dataset"
            )
        for item in series:
            if item.unit != self.unit:
                raise ValueError(
                    "chart spec unit must match every category time series"
                )
            if item.unit_metadata != self.unit_metadata:
                raise ValueError(
                    "chart spec unit_metadata must match every category time series"
                )
            if item.formatting != self.formatting:
                raise ValueError(
                    "chart spec formatting must match every category time series"
                )

    @classmethod
    def for_time_series(
        cls,
        series: TimeSeries | list[TimeSeries],
        *,
        title: str,
        labels: ChartLabels | None = None,
        dataset_id: str | None = None,
        dataset_revision: int | None = None,
        movements: list[Movement] | None = None,
        presentation_profile: PresentationProfile = "social",
    ) -> "ChartSpec":
        series_list = series if isinstance(series, list) else [series]
        if not series_list:
            raise ValueError("at least one time series is required")
        primary_series = series_list[0]
        selected_movements = movements or []
        movement_ids = [movement.id for movement in selected_movements]
        return cls(
            data=ChartDataReference(
                series_id=primary_series.source,
                series_ids=[item.source for item in series_list],
                dataset_id=dataset_id,
                dataset_revision=dataset_revision,
            ),
            x_field="timestamp",
            y_fields=["value"],
            title=title,
            labels=labels
            or ChartLabels(x="Time", y=_unit_display_label(primary_series)),
            unit=primary_series.unit,
            unit_metadata=primary_series.unit_metadata,
            formatting=primary_series.formatting,
            axes=AxisSettings(
                y_min=0.0 if primary_series.unit == "probability" else None,
                y_max=1.0 if primary_series.unit == "probability" else None,
            ),
            timeframe=SelectedTimeframe(
                start_timestamp=min(
                    point.timestamp for item in series_list for point in item.points
                ),
                end_timestamp=max(
                    point.timestamp for item in series_list for point in item.points
                ),
            ),
            movement_ids=movement_ids,
            annotations=[
                ChartAnnotation(
                    id=f"movement-{movement.id}",
                    kind="movement",
                    movement_id=movement.id,
                )
                for movement in selected_movements
            ],
            presentation_profile=presentation_profile,
        )

    @classmethod
    def for_bar_chart(
        cls,
        dataset: "Dataset",
        *,
        category_field: str,
        measure_field: str,
        title: str,
        unit: SeriesUnit = "number",
        unit_metadata: UnitMetadata | None = None,
        formatting: SeriesFormatting | None = None,
        labels: ChartLabels | None = None,
        sort: BarSortOrder = "none",
        top_n: int | None = None,
        orientation: Literal["vertical", "horizontal", "auto"] = "auto",
        presentation_profile: PresentationProfile = "social",
    ) -> "ChartSpec":
        """Build a verified bar specification without renderer-side selection."""
        category_column = _dataset_column(dataset, category_field)
        measure_column = _dataset_column(dataset, measure_field)
        if category_column.id == measure_column.id:
            raise ValueError("bar category and measure columns must differ")
        if measure_column.primitive_type not in {"integer", "number", "decimal"}:
            raise ValueError("bar measure column must contain numeric values")
        data = []
        for row in dataset.rows:
            category_cell = row.values[category_column.id]
            measure_cell = row.values[measure_column.id]
            if category_cell.state != "valid" or not category_cell.raw:
                raise ValueError(
                    "bar category column contains missing or invalid values"
                )
            if measure_cell.state != "valid" or not isinstance(
                measure_cell.value, (int, float)
            ):
                raise ValueError(
                    "bar measure column contains missing or invalid values"
                )
            data.append(
                BarDatum(category=category_cell.raw, value=float(measure_cell.value))
            )
        if len({datum.category for datum in data}) != len(data):
            raise ValueError("bar category values must be unique")
        if sort == "ascending":
            data.sort(key=lambda datum: (datum.value, datum.category))
        elif sort == "descending":
            data.sort(key=lambda datum: (-datum.value, datum.category))
        if top_n is not None:
            data = data[:top_n]
        chart_type: ChartType
        if orientation == "vertical":
            chart_type = "vertical_bar"
        elif orientation == "horizontal":
            chart_type = "horizontal_bar"
        else:
            chart_type = (
                "horizontal_bar"
                if len(data) > 6 or max(len(datum.category) for datum in data) > 12
                else "vertical_bar"
            )
        resolved_metadata = unit_metadata or UnitMetadata()
        return cls(
            chart_type=chart_type,
            data=ChartDataReference(
                dataset_id=dataset.dataset_id,
                dataset_revision=dataset.revision,
            ),
            x_field=category_column.id,
            y_fields=[measure_column.id],
            category_field=category_column.id,
            sort=sort,
            top_n=top_n,
            bar_data=data,
            title=title,
            labels=labels or ChartLabels(x=category_column.name, y=measure_column.name),
            unit=unit,
            unit_metadata=resolved_metadata,
            formatting=formatting or SeriesFormatting(),
            presentation_profile=presentation_profile,
        )

    @classmethod
    def for_category_time_series(
        cls,
        series: list[TimeSeries],
        category_timeline: list[CategoryTimelineFrame],
        *,
        chart_type: Literal["vertical_bar", "horizontal_bar", "pie", "donut"],
        title: str,
        labels: ChartLabels | None = None,
        movements: list[Movement] | None = None,
        presentation_profile: PresentationProfile = "social",
    ) -> "ChartSpec":
        """Build a category chart from verified source time series and snapshots."""
        if not series:
            raise ValueError("at least one category time series is required")
        if not category_timeline:
            raise ValueError("category time series require an aligned timeline")
        primary_series = series[0]
        selected_movements = movements or []
        if len({item.source for item in series}) != len(series):
            raise ValueError("category time series sources must be unique")
        if len({item.label for item in series}) != len(series):
            raise ValueError("category time series labels must be unique")
        for item in series:
            if (
                item.unit != primary_series.unit
                or item.unit_metadata != primary_series.unit_metadata
                or item.formatting != primary_series.formatting
            ):
                raise ValueError("category time series must share unit formatting")
        final_frame = category_timeline[-1]
        if chart_type in {"pie", "donut"}:
            slice_data = [
                SliceDatum(category=value.category, value=value.value)
                for value in final_frame.values
            ]
            bar_data: list[BarDatum] = []
        else:
            bar_data = final_frame.values
            slice_data = []
        return cls(
            chart_type=chart_type,
            data=ChartDataReference(
                series_id=primary_series.source,
                series_ids=[item.source for item in series],
            ),
            x_field="market",
            y_fields=["value"],
            category_field="market",
            bar_data=bar_data,
            slice_data=slice_data,
            category_timeline_alignment="union-carry-forward",
            category_timeline=category_timeline,
            title=title,
            labels=labels
            or ChartLabels(x="Market", y=_unit_display_label(primary_series)),
            unit=primary_series.unit,
            unit_metadata=primary_series.unit_metadata,
            formatting=primary_series.formatting,
            axes=AxisSettings(
                y_min=0.0 if primary_series.unit == "probability" else None,
                y_max=1.0 if primary_series.unit == "probability" else None,
            ),
            movement_ids=[movement.id for movement in selected_movements],
            annotations=[
                ChartAnnotation(
                    id=f"movement-{movement.id}",
                    kind="movement",
                    movement_id=movement.id,
                )
                for movement in selected_movements
            ],
            presentation_profile=presentation_profile,
        )

    @classmethod
    def for_pie_chart(
        cls,
        dataset: "Dataset",
        *,
        category_field: str,
        measure_field: str,
        title: str,
        unit: SeriesUnit = "number",
        unit_metadata: UnitMetadata | None = None,
        formatting: SeriesFormatting | None = None,
        labels: ChartLabels | None = None,
        donut: bool = False,
        show_labels: bool = True,
        show_percentages: bool = True,
        presentation_profile: PresentationProfile = "social",
    ) -> "ChartSpec":
        """Build a verified, bounded part-to-whole specification from a Dataset."""
        category_column = _dataset_column(dataset, category_field)
        measure_column = _dataset_column(dataset, measure_field)
        if category_column.id == measure_column.id:
            raise ValueError("pie category and measure columns must differ")
        if measure_column.primitive_type not in {"integer", "number", "decimal"}:
            raise ValueError("pie measure column must contain numeric values")
        data: list[SliceDatum] = []
        for row in dataset.rows:
            category_cell = row.values[category_column.id]
            measure_cell = row.values[measure_column.id]
            if category_cell.state != "valid" or not category_cell.raw:
                raise ValueError(
                    "pie category column contains missing or invalid values"
                )
            if measure_cell.state != "valid" or not isinstance(
                measure_cell.value, (int, float)
            ):
                raise ValueError(
                    "pie measure column contains missing or invalid values"
                )
            data.append(
                SliceDatum(category=category_cell.raw, value=float(measure_cell.value))
            )
        if len(data) > MAX_PIE_CATEGORIES:
            raise ValueError(
                f"pie charts support at most {MAX_PIE_CATEGORIES} categories"
            )
        if len({datum.category for datum in data}) != len(data):
            raise ValueError("pie category values must be unique")
        return cls(
            chart_type="donut" if donut else "pie",
            data=ChartDataReference(
                dataset_id=dataset.dataset_id,
                dataset_revision=dataset.revision,
            ),
            x_field=category_column.id,
            y_fields=[measure_column.id],
            category_field=category_column.id,
            slice_data=data,
            show_slice_labels=show_labels,
            show_slice_percentages=show_percentages,
            title=title,
            labels=labels or ChartLabels(x=category_column.name, y=measure_column.name),
            unit=unit,
            unit_metadata=unit_metadata or UnitMetadata(),
            formatting=formatting or SeriesFormatting(),
            presentation_profile=presentation_profile,
        )


def _unit_display_label(series: TimeSeries) -> str:
    if series.unit == "probability":
        return "Probability"
    if series.unit == "percent":
        return "Percent"
    if series.unit == "currency":
        return series.unit_metadata.currency_code or "Currency"
    if series.unit == "count":
        return "Count"
    if series.unit == "custom":
        return series.unit_metadata.custom_label or "Value"
    return "Value"


def _validate_category_chart_reference(
    data: ChartDataReference, chart_name: str
) -> None:
    has_dataset = data.dataset_id is not None and data.dataset_revision is not None
    has_series = bool(data.series_ids)
    if has_dataset == has_series:
        raise ValueError(
            f"{chart_name} chart specs require exactly one Dataset or "
            "time-series reference"
        )
    if has_dataset and data.series_id is not None:
        raise ValueError(
            f"{chart_name} Dataset chart specs must not reference a primary series"
        )


def _dataset_column(dataset: "Dataset", identifier: str) -> object:
    for column in dataset.columns:
        if column.id == identifier or column.name == identifier:
            return column
    raise ValueError(f"Dataset column was not found: {identifier}")


class HighlightOverlay(BaseModel):
    """Presentation text explicitly bound to one verified movement."""

    highlight_id: str = Field(min_length=1)
    title: str | None = None
    annotation: str | None = Field(default=None, max_length=500)


class StoryAnnotation(BaseModel):
    """Renderer-neutral story moment with canonical and presentation timestamps."""

    id: str = Field(min_length=1)
    source_type: Literal["movement", "research", "manual"]
    start_timestamp: datetime
    end_timestamp: datetime
    display_start_timestamp: datetime | None = None
    display_end_timestamp: datetime | None = None
    headline: str = Field(min_length=1, max_length=500)
    related_series_ids: list[str] = Field(default_factory=list)

    @field_validator(
        "start_timestamp",
        "end_timestamp",
        "display_start_timestamp",
        "display_end_timestamp",
    )
    @classmethod
    def annotation_times_must_be_aware(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("story annotation timestamps must be timezone-aware")
        return value.astimezone(UTC)

    @model_validator(mode="after")
    def annotation_end_must_follow_start(self) -> "StoryAnnotation":
        if self.end_timestamp < self.start_timestamp:
            raise ValueError("story annotation end must not precede start")
        if (self.display_start_timestamp is None) != (
            self.display_end_timestamp is None
        ):
            raise ValueError(
                "story annotation display timestamps must be provided together"
            )
        if (
            self.display_start_timestamp is not None
            and self.display_end_timestamp is not None
            and self.display_end_timestamp < self.display_start_timestamp
        ):
            raise ValueError(
                "story annotation display end must not precede display start"
            )
        if len(set(self.related_series_ids)) != len(self.related_series_ids):
            raise ValueError("story annotation series IDs must be unique")
        return self


class ResolvedVisualRect(BaseModel):
    """A normalized top-left-origin rectangle shared by final render adapters."""

    x: float = Field(ge=0, le=1)
    y: float = Field(ge=0, le=1)
    width: float = Field(gt=0, le=1)
    height: float = Field(gt=0, le=1)

    @model_validator(mode="after")
    def must_fit_inside_canvas(self) -> "ResolvedVisualRect":
        if self.x + self.width > 1.000001 or self.y + self.height > 1.000001:
            raise ValueError("resolved visual rectangles must fit inside the canvas")
        return self


class ResolvedVisualTick(BaseModel):
    """One deterministic tick in a resolved final chart visual."""

    value: float | datetime
    label: str = Field(min_length=1)
    position: float = Field(ge=0, le=1)


class ResolvedVisualSeries(BaseModel):
    """One color and final verified value shown by a renderer."""

    id: str = Field(min_length=1)
    label: str = Field(min_length=1)
    color: str = Field(pattern=r"^#[0-9a-fA-F]{3,8}$")
    value: float
    formatted_value: str = Field(min_length=1)


class ResolvedVisualLabel(BaseModel):
    """A collision-resolved final-frame label in normalized canvas coordinates."""

    id: str = Field(min_length=1)
    text: str = Field(min_length=1)
    lines: list[str] = Field(default_factory=list)
    x: float = Field(ge=0, le=1)
    y: float = Field(ge=0, le=1)
    color: str = Field(pattern=r"^#[0-9a-fA-F]{3,8}$")
    anchor_x: float | None = Field(default=None, ge=0, le=1)
    anchor_y: float | None = Field(default=None, ge=0, le=1)
    displaced: bool = False
    width: float = Field(default=0, ge=0, le=1)
    height: float = Field(default=0, ge=0, le=1)


class ResolvedVisualTitle(BaseModel):
    """Measured, immutable title lines and baselines in canvas pixels."""

    lines: list[str] = Field(min_length=1)
    font_size: float = Field(gt=0)
    line_height: float = Field(gt=0)
    first_baseline: float = Field(ge=0)


class ResolvedLineLabelPlan(BaseModel):
    """Worst-case endpoint label box; only its verified value changes per frame."""

    id: str = Field(min_length=1)
    name_lines: list[str] = Field(min_length=1)
    value_inline: bool
    width: float = Field(gt=0, le=1)
    height: float = Field(gt=0, le=1)
    icon_size: int = Field(default=0, ge=0, le=72)
    icon_gap: int = Field(default=0, ge=0, le=20)


class UpwardAxisScale(BaseModel):
    """Fixed data-unit headroom and lower bound for an upward-only temporal axis."""

    minimum: float = Field(allow_inf_nan=False)
    padding: float = Field(gt=0, allow_inf_nan=False)


class ResolvedVisualAxes(BaseModel):
    """Final axis domains and semantic ticks, resolved outside both renderers."""

    x_domain: tuple[datetime, datetime] | None = None
    y_domain: tuple[float, float] | None = None
    upward_scale: UpwardAxisScale | None = None
    x_ticks: list[ResolvedVisualTick] = Field(default_factory=list)
    y_ticks: list[ResolvedVisualTick] = Field(default_factory=list)
    show_top_border: bool = False
    show_right_border: bool = False
    show_grid: bool = False


class ResolvedVisualPie(BaseModel):
    """Normalized geometry shared by pie and donut final frames."""

    center_x: float = Field(ge=0, le=1)
    center_y: float = Field(ge=0, le=1)
    outer_radius: float = Field(gt=0, le=1)
    inner_radius: float = Field(ge=0, lt=1)
    start_angle: float
    clockwise: bool = True
    # Label measurements are resolved once from the complete category timeline.
    # They keep the chart mark fixed while direct labels follow animated slices.
    label_bounds: ResolvedVisualRect | None = None
    label_maximum_width: float | None = Field(default=None, gt=0, le=1)
    label_widths: dict[str, float] = Field(default_factory=dict)
    label_text_widths: dict[str, float] = Field(default_factory=dict)
    label_font_size: float | None = Field(default=None, gt=0)
    label_heights: dict[str, float] = Field(default_factory=dict)
    label_gap: float | None = Field(default=None, gt=0, le=1)


class ResolvedVisualBar(BaseModel):
    """Fixed bar geometry and presentation settings shared by renderers."""

    orientation: Literal["horizontal", "vertical"]
    show_axes: bool = True
    corner_radius: float = Field(ge=0)
    race_enabled: bool = False
    width_ratio: float = Field(default=0.68, gt=0, lt=1)
    value_label_gap: float = Field(default=12, ge=0)
    value_label_height: float = Field(default=34, gt=0)
    category_label_gap: float = Field(default=12, ge=0)
    category_line_height: float = Field(default=32.48, gt=0)
    category_lines: dict[str, list[str]] = Field(default_factory=dict)
    race_top_n: int = Field(ge=1, le=20)
    slot_count: int = Field(ge=1)
    category_label_width: float = Field(ge=0, le=1)
    value_label_width: float = Field(ge=0, le=1)


class ResolvedGradientStop(BaseModel):
    color: str = Field(pattern=r"^#[0-9A-Fa-f]{6}$")
    position: float = Field(ge=0, le=1)


class ResolvedVisualGradient(BaseModel):
    kind: Literal["linear", "radial"]
    x1: float
    y1: float
    x2: float
    y2: float
    radius: float = Field(gt=0)
    stops: list[ResolvedGradientStop] = Field(min_length=2, max_length=8)


class ResolvedChartVisualSpec(BaseModel):
    """Versioned renderer-neutral final-frame visual resolved from ProjectSpec."""

    model_config = ConfigDict(populate_by_name=True)

    schema_: Literal["datareel.resolved-chart-visual"] = Field(
        default="datareel.resolved-chart-visual",
        alias="schema",
        serialization_alias="schema",
    )
    schema_version: Literal["1.0"] = "1.0"
    canvas: dict[str, int | str]
    time_axis: dict[str, tuple[float, ...]] | None = None
    time_axis_label: str | None = None
    background_gradient: ResolvedVisualGradient | None = None
    background_image_png: str | None = None
    layout: dict[str, ResolvedVisualRect]
    typography: dict[str, float | int | str]
    title: ResolvedVisualTitle | None = None
    line_labels: list[ResolvedLineLabelPlan] = Field(default_factory=list)
    series_icons_png: dict[str, str] = Field(default_factory=dict)
    text_metrics: dict[str, dict[str, float]] = Field(default_factory=dict)
    axes: ResolvedVisualAxes | None = None
    series: list[ResolvedVisualSeries] = Field(default_factory=list)
    labels: list[ResolvedVisualLabel] = Field(default_factory=list)
    category_order: list[str] = Field(default_factory=list)
    final_timestamp: datetime | None = None
    current_date_text: str | None = None
    source_text: str | None = None
    bar: ResolvedVisualBar | None = None
    pie: ResolvedVisualPie | None = None
    debug: bool = False


class VideoInput(BaseModel):
    """Versioned numeric line-video contract accepted by the Remotion renderer."""

    model_config = ConfigDict(populate_by_name=True)

    schema_: Literal["datareel.video-input"] = Field(
        default="datareel.video-input",
        alias="schema",
        serialization_alias="schema",
    )
    schema_version: Literal["1.0", "2.0"] = "1.0"
    title: str
    label: str
    unit: SeriesUnit
    unit_metadata: UnitMetadata = Field(default_factory=UnitMetadata)
    formatting: SeriesFormatting = Field(default_factory=SeriesFormatting)
    chart_spec: ChartSpec | None = None
    category_series_ids: dict[str, str] = Field(default_factory=dict)
    series: list[TimeSeries] = Field(default_factory=list)
    points: list[TimeSeriesPoint] = Field(default_factory=list)
    highlight: Highlight | None = None
    movements: list[Movement] = Field(default_factory=list)
    primary_movement_id: str | None = None
    visible_movement_ids: list[str] | None = None
    highlight_timeline: list[dict[str, float | int | str]] = Field(default_factory=list)
    highlight_overlays: list[HighlightOverlay] = Field(default_factory=list)
    story_annotations: list[StoryAnnotation] = Field(default_factory=list)
    data_timeline_seconds: float | None = Field(default=None, gt=0)
    design_profile: dict[str, object] = Field(default_factory=dict)
    source_attribution: str | None = None
    visual_spec: ResolvedChartVisualSpec | None = None
    background_image_data_url: str | None = None
    width: int = Field(default=1080, gt=0)
    height: int = Field(default=1920, gt=0)
    fps: int = Field(default=30, gt=0)
    duration_seconds: float = Field(default=15, ge=1, le=600, allow_inf_nan=False)

    @model_validator(mode="after")
    def validate_unit_and_values(self) -> "VideoInput":
        _validate_unit_metadata(self.unit, self.unit_metadata)
        is_line_chart = self.chart_spec is None or self.chart_spec.chart_type == "line"
        if is_line_chart:
            if not self.points:
                raise ValueError("line video inputs require at least one point")
        elif self.series:
            raise ValueError("bar video inputs must not include time series")
        movement_ids = [movement.id for movement in self.movements]
        if len(set(movement_ids)) != len(movement_ids):
            raise ValueError("movement IDs must be unique")
        if self.movements and self.primary_movement_id is None:
            raise ValueError(
                "primary_movement_id is required when movements are present"
            )
        if (
            self.primary_movement_id is not None
            and self.primary_movement_id not in movement_ids
        ):
            raise ValueError("primary_movement_id must reference a movement")
        if self.visible_movement_ids is not None:
            if len(set(self.visible_movement_ids)) != len(self.visible_movement_ids):
                raise ValueError("visible_movement_ids must not contain duplicates")
            unknown_visible_ids = set(self.visible_movement_ids) - set(movement_ids)
            if unknown_visible_ids:
                raise ValueError("visible_movement_ids must reference movements")
        overlay_ids = [overlay.highlight_id for overlay in self.highlight_overlays]
        if len(set(overlay_ids)) != len(overlay_ids):
            raise ValueError("highlight_overlays must contain unique story IDs")
        story_ids = [annotation.id for annotation in self.story_annotations]
        if self.schema_version != "2.0" and any(
            item.source_type == "manual" for item in self.story_annotations
        ):
            raise ValueError("Manual story annotations require VideoInput version 2.0")
        if len(set(story_ids)) != len(story_ids):
            raise ValueError("story annotation IDs must be unique")
        if set(story_ids) & set(movement_ids):
            movement_story_ids = {
                annotation.id
                for annotation in self.story_annotations
                if annotation.source_type == "movement"
            }
            if (set(story_ids) & set(movement_ids)) != movement_story_ids:
                raise ValueError("research story IDs must not collide with movements")
        valid_story_ids = set(movement_ids) | set(story_ids)
        if set(overlay_ids) - valid_story_ids:
            raise ValueError("highlight_overlays must reference story annotations")
        timeline_ids = {
            str(entry.get("highlight_id", "")) for entry in self.highlight_timeline
        }
        if timeline_ids - valid_story_ids:
            raise ValueError("highlight_timeline must reference story annotations")
        if self.chart_spec is not None:
            if self.chart_spec.chart_type == "line" and self.series:
                self.chart_spec.validate_for_time_series(self.series)
            if self.chart_spec.unit != self.unit:
                raise ValueError("chart_spec unit must match the video input unit")
            if self.chart_spec.unit_metadata != self.unit_metadata:
                raise ValueError("chart_spec unit_metadata must match the video input")
            if self.chart_spec.formatting != self.formatting:
                raise ValueError("chart_spec formatting must match the video input")
            unknown_chart_movements = set(self.chart_spec.movement_ids) - set(
                movement_ids
            )
            if unknown_chart_movements:
                raise ValueError("chart_spec movement_ids must reference movements")
            if self.category_series_ids:
                if self.chart_spec.chart_type == "line":
                    raise ValueError(
                        "line video inputs must not map categories to series"
                    )
                categories = (
                    [
                        item.category
                        for item in self.chart_spec.category_timeline[0].values
                    ]
                    if self.chart_spec.category_timeline
                    else [
                        item.category
                        for item in (
                            self.chart_spec.bar_data
                            if self.chart_spec.chart_type
                            in {"vertical_bar", "horizontal_bar"}
                            else self.chart_spec.slice_data
                        )
                    ]
                )
                if set(self.category_series_ids) != set(categories):
                    raise ValueError(
                        "category_series_ids must map every chart category"
                    )
                if set(self.category_series_ids.values()) != set(
                    self.chart_spec.data.series_ids
                ):
                    raise ValueError("category_series_ids must reference chart series")
        elif self.series:
            raise ValueError("series requires chart_spec")
        if self.unit == "probability":
            values = [
                *(point.value for point in self.points),
                *(movement.start_value for movement in self.movements),
                *(movement.end_value for movement in self.movements),
            ]
            if self.highlight is not None:
                values.extend([self.highlight.start_value, self.highlight.end_value])
            if any(value < 0.0 or value > 1.0 for value in values):
                raise ValueError("probability values must be between 0 and 1")
        return self
