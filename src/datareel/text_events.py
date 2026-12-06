"""Deterministic chart-event analysis for short highlight wording."""
# ruff: noqa: E501

from __future__ import annotations

import re
from datetime import datetime
from typing import TYPE_CHECKING, Literal

from pydantic import BaseModel, Field

from datareel.models import PolymarketStoryContext, TimeSeries

if TYPE_CHECKING:
    from datareel.project import ProjectSpec

TextEventType = Literal[
    "increase",
    "decrease",
    "largest_movement",
    "new_high",
    "new_low",
    "crossover",
    "lead_change",
    "first_time_lead",
    "widening_gap",
    "closing_gap",
    "tie",
    "reversal",
    "recovery",
    "comeback",
    "acceleration",
    "deceleration",
    "final_leader",
    "strongest_performing_series",
    "rank_gain",
    "rank_loss",
    "external_event",
]

RawNameQuality = Literal["clean", "noisy"]

_DUPLICATE_SUFFIX = re.compile(r"\s*\(\d+\)\s*$")
_LONG_MACHINE_TOKEN = re.compile(r"\b[A-Za-z]{0,6}\d{5,}[A-Za-z0-9]*\b")
_UUID_TOKEN = re.compile(
    r"\b[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}\b",
    re.IGNORECASE,
)
_FILE_EXTENSION = re.compile(r"\.(?:csv|tsv|txt|xlsx?|json)\s*$", re.IGNORECASE)
_SOURCE_ARTIFACT = re.compile(
    r"\b(download|export|historical data|price history|data dump|copy of)\b",
    re.IGNORECASE,
)


class RawNameAssessment(BaseModel):
    """Explain whether an imported name is safe as optional wording context."""

    quality: RawNameQuality
    reasons: list[str] = Field(default_factory=list)
    machine_tokens: list[str] = Field(default_factory=list)


class SemanticNamingContext(BaseModel):
    """Keep confirmed meaning, user wording, and raw provenance distinct."""

    ai_context: str | None = Field(default=None, min_length=1, max_length=300)
    user_facing_series_name: str | None = Field(default=None, min_length=1)
    raw_source_name: str = Field(min_length=1)
    raw_source_name_quality: RawNameQuality
    raw_source_name_reasons: list[str] = Field(default_factory=list)
    raw_machine_tokens: list[str] = Field(default_factory=list)


class VerifiedTextEvent(BaseModel):
    """A source-independent, observation-backed event safe for wording."""

    event_type: TextEventType
    series_label: str = Field(min_length=1)
    other_series_label: str | None = None
    timestamp: datetime
    first_time_in_range: bool = False
    facts: dict[str, str] = Field(default_factory=dict)


class TextSurroundingContext(BaseModel):
    """Small deterministic context around the selected event."""

    leader: str | None = None
    lead_duration: str | None = None
    prior_direction: Literal["up", "down", "flat"] | None = None
    prior_high: float | None = None
    prior_low: float | None = None
    movement_continues: bool | None = None
    gap_widens: bool | None = None
    later_reversal: bool | None = None


class TextUniqueness(BaseModel):
    """Verified first/record flags that distinguish ordinary movements."""

    first_crossover: bool = False
    first_lead: bool = False
    largest_movement: bool = False
    new_high: bool = False
    new_low: bool = False


class ChartTextContext(BaseModel):
    """Verified chart-level context shared by title and research providers."""

    chart_type: str | None = None
    chart_title: str
    event_title: str | None = None
    series_labels: list[str] = Field(default_factory=list)
    start_timestamp: datetime | None = None
    end_timestamp: datetime | None = None


class HighlightTextContext(BaseModel):
    """Compact verified package supplied to text templates and providers."""

    highlight_id: str = Field(min_length=1)
    ai_context: str | None = Field(default=None, min_length=1, max_length=300)
    naming_context: SemanticNamingContext | None = None
    chart_context: ChartTextContext | None = None
    current_event: VerifiedTextEvent
    previous_context: TextSurroundingContext | None = None
    next_context: TextSurroundingContext | None = None
    uniqueness: TextUniqueness = Field(default_factory=TextUniqueness)
    approved_formatted_facts: dict[str, str] = Field(default_factory=dict)
    verified_pattern_tags: list[str] = Field(default_factory=list)
    source_facts: list[dict[str, str]] = Field(default_factory=list)
    polymarket_context: PolymarketStoryContext | None = None


def assess_raw_name(value: str) -> RawNameAssessment:
    """Flag filename and machine-identifier signals without inventing a clean name."""
    normalized = " ".join(value.split())
    reasons: list[str] = []
    machine_tokens: list[str] = []
    duplicate = _DUPLICATE_SUFFIX.search(normalized)
    if duplicate:
        reasons.append("duplicate_download_suffix")
        machine_tokens.append(duplicate.group(0).strip())
    for match in _LONG_MACHINE_TOKEN.finditer(normalized):
        reasons.append("long_machine_token")
        machine_tokens.append(match.group(0))
    for match in _UUID_TOKEN.finditer(normalized):
        reasons.append("uuid_like_token")
        machine_tokens.append(match.group(0))
    extension = _FILE_EXTENSION.search(normalized)
    if extension:
        reasons.append("file_extension")
        machine_tokens.append(extension.group(0).strip())
    if "/" in normalized or "\\" in normalized:
        reasons.append("path_like_name")
    if _SOURCE_ARTIFACT.search(normalized):
        reasons.append("source_artifact_wording")
    return RawNameAssessment(
        quality="noisy" if reasons else "clean",
        reasons=list(dict.fromkeys(reasons)),
        machine_tokens=list(dict.fromkeys(machine_tokens)),
    )


def build_semantic_naming_context(
    *,
    ai_context: str | None,
    raw_source_name: str,
    user_facing_series_name: str | None,
) -> SemanticNamingContext:
    """Build the explicit naming priority supplied to a wording provider."""
    assessment = assess_raw_name(raw_source_name)
    return SemanticNamingContext(
        ai_context=ai_context,
        user_facing_series_name=user_facing_series_name,
        raw_source_name=raw_source_name,
        raw_source_name_quality=assessment.quality,
        raw_source_name_reasons=assessment.reasons,
        raw_machine_tokens=assessment.machine_tokens,
    )


def resolve_semantic_series_name(
    *,
    ai_context: str | None,
    raw_source_name: str,
    user_facing_series_name: str | None,
) -> str:
    """Choose wording context without silently rewriting imported provenance."""
    if user_facing_series_name and user_facing_series_name.strip():
        return user_facing_series_name.strip()
    if assess_raw_name(raw_source_name).quality == "clean":
        return raw_source_name
    return ai_context or raw_source_name


def project_semantic_series_names(project: ProjectSpec) -> dict[str, str]:
    """Remove only repeated framing across clean, unedited names for AI context."""
    names = {}
    candidates = []
    for series in project.selected_series:
        style = project.design_profile.series_styles.get(series.source)
        explicit = style.display_name if style else None
        names[series.source] = resolve_semantic_series_name(
            ai_context=project.ai_context,
            raw_source_name=series.label,
            user_facing_series_name=explicit,
        )
        if not explicit and assess_raw_name(series.label).quality == "clean":
            candidates.append(series.source)
    if len(candidates) < 2:
        return names
    tokens = [names[identifier].split() for identifier in candidates]
    prefix = 0
    while (
        all(len(words) > prefix + 1 for words in tokens)
        and len({words[prefix].casefold() for words in tokens}) == 1
    ):
        prefix += 1
    suffix = 0
    while (
        all(len(words) - prefix > suffix + 1 for words in tokens)
        and len({words[-suffix - 1].casefold() for words in tokens}) == 1
    ):
        suffix += 1
    if prefix + suffix < 2:
        return names
    aliases = [
        " ".join(words[prefix : len(words) - suffix if suffix else None])
        for words in tokens
    ]
    if len({alias.casefold() for alias in aliases}) != len(aliases):
        return names
    names.update(zip(candidates, aliases, strict=True))
    return names


def build_project_chart_text_context(project: ProjectSpec) -> ChartTextContext:
    """Resolve stable display labels and timeframe without exposing raw datasets."""
    labels: list[str] = []
    semantic_names = project_semantic_series_names(project)
    timestamps: list[datetime] = []
    for series in project.selected_series:
        labels.append(semantic_names[series.source])
        timestamps.extend(point.timestamp for point in series.points)
    timeframe = project.chart_spec.timeframe if project.chart_spec else None
    chart_title = project.chart_spec.title if project.chart_spec else project.title
    if project.ai_context and assess_raw_name(chart_title).quality == "noisy":
        chart_title = project.ai_context
    return ChartTextContext(
        chart_type=project.chart_spec.chart_type if project.chart_spec else None,
        chart_title=chart_title,
        event_title=next(
            (
                context["event_title"]
                for source in project.sources
                if isinstance(context := source.options.get("polymarket_context"), dict)
                and isinstance(context.get("event_title"), str)
            ),
            None,
        ),
        series_labels=list(dict.fromkeys(labels)),
        start_timestamp=(
            timeframe.start_timestamp
            if timeframe is not None
            else min(timestamps, default=None)
        ),
        end_timestamp=(
            timeframe.end_timestamp
            if timeframe is not None
            else max(timestamps, default=None)
        ),
    )


def build_highlight_text_context(
    *,
    highlight_id: str,
    series_id: str,
    series: list[TimeSeries],
    start_timestamp: datetime,
    end_timestamp: datetime,
    start_value: float,
    end_value: float,
    approved_formatted_facts: dict[str, str],
    pattern_tags: list[str],
    source_facts: list[dict[str, str]],
    ai_context: str | None = None,
    chart_context: ChartTextContext | None = None,
    polymarket_context: PolymarketStoryContext | None = None,
    series_labels: dict[str, str] | None = None,
    naming_context: SemanticNamingContext | None = None,
) -> HighlightTextContext:
    """Analyze a selected movement without exposing raw chart data to an LLM."""
    selected = next(item for item in series if item.source == series_id)
    resolved_labels = series_labels or {item.source: item.label for item in series}
    start_states = _states_at(series, start_timestamp, resolved_labels)
    end_states = _states_at(series, end_timestamp, resolved_labels)
    previous = _previous_context(selected, start_timestamp)
    next_context = _next_context(selected, end_timestamp, end_value, start_value)
    events = _detect_events(
        selected=selected,
        all_series=series,
        start_states=start_states,
        end_states=end_states,
        start_timestamp=start_timestamp,
        end_timestamp=end_timestamp,
        start_value=start_value,
        end_value=end_value,
        pattern_tags=pattern_tags,
        approved_facts=approved_formatted_facts,
        series_labels=resolved_labels,
    )
    current = _select_current_event(events)
    return HighlightTextContext(
        highlight_id=highlight_id,
        ai_context=ai_context,
        naming_context=naming_context,
        chart_context=chart_context,
        current_event=current,
        previous_context=previous,
        next_context=next_context,
        uniqueness=TextUniqueness(
            first_crossover=current.event_type == "crossover"
            and current.first_time_in_range,
            first_lead=current.event_type == "first_time_lead",
            largest_movement=any(
                item.event_type == "largest_movement" for item in events
            ),
            new_high=any(item.event_type == "new_high" for item in events),
            new_low=any(item.event_type == "new_low" for item in events),
        ),
        approved_formatted_facts=approved_formatted_facts,
        verified_pattern_tags=pattern_tags,
        source_facts=source_facts,
        polymarket_context=polymarket_context,
    )


def _detect_events(
    *,
    selected: TimeSeries,
    all_series: list[TimeSeries],
    start_states: dict[str, tuple[str, float]],
    end_states: dict[str, tuple[str, float]],
    start_timestamp: datetime,
    end_timestamp: datetime,
    start_value: float,
    end_value: float,
    pattern_tags: list[str],
    approved_facts: dict[str, str],
    series_labels: dict[str, str],
) -> list[VerifiedTextEvent]:
    events: list[VerifiedTextEvent] = []
    selected_label = series_labels.get(selected.source, selected.label)
    direction = "increase" if end_value > start_value else "decrease"
    events.append(
        VerifiedTextEvent(
            event_type=direction,
            series_label=selected_label,
            timestamp=end_timestamp,
            facts={
                key: value
                for key, value in approved_facts.items()
                if key in {"signed_change", "relative_change", "duration"}
            },
        )
    )
    values = [point.value for point in selected.points]
    if end_value >= max(values):
        events.append(
            VerifiedTextEvent(
                event_type="new_high",
                series_label=selected_label,
                timestamp=end_timestamp,
            )
        )
    if end_value <= min(values):
        events.append(
            VerifiedTextEvent(
                event_type="new_low",
                series_label=selected_label,
                timestamp=end_timestamp,
            )
        )
    tag_events: dict[str, TextEventType] = {
        "comeback": "comeback",
        "recovery": "recovery",
        "reversal": "reversal",
        "acceleration": "acceleration",
        "deceleration": "deceleration",
    }
    for tag, event_type in tag_events.items():
        if tag in pattern_tags:
            events.append(
                VerifiedTextEvent(
                    event_type=event_type,
                    series_label=selected_label,
                    timestamp=end_timestamp,
                )
            )
    selected_start = start_states.get(selected.source)
    selected_end = end_states.get(selected.source)
    if selected_start and selected_end and len(end_states) > 1:
        start_leader = _leader(start_states)
        end_leader = _leader(end_states)
        previous_leader = start_leader[0] if start_leader else None
        current_leader = end_leader[0] if end_leader else None
        if current_leader == selected_label and previous_leader != selected_label:
            first = not _was_leader_before(
                all_series, selected.source, start_timestamp, series_labels
            )
            events.append(
                VerifiedTextEvent(
                    event_type="first_time_lead" if first else "lead_change",
                    series_label=selected_label,
                    other_series_label=previous_leader,
                    timestamp=end_timestamp,
                    first_time_in_range=first,
                )
            )
        for source, (label, end_other) in end_states.items():
            if source == selected.source or source not in start_states:
                continue
            start_other = start_states[source][1]
            before = selected_start[1] - start_other
            after = selected_end[1] - end_other
            if before <= 0 < after:
                events.append(
                    VerifiedTextEvent(
                        event_type="crossover",
                        series_label=selected_label,
                        other_series_label=label,
                        timestamp=end_timestamp,
                        first_time_in_range=not _was_ahead_before(
                            all_series, selected.source, source, start_timestamp
                        ),
                    )
                )
            elif abs(after) <= 1e-12:
                events.append(
                    VerifiedTextEvent(
                        event_type="tie",
                        series_label=selected_label,
                        other_series_label=label,
                        timestamp=end_timestamp,
                    )
                )
            elif abs(after) > abs(before) and after * before >= 0:
                events.append(
                    VerifiedTextEvent(
                        event_type="widening_gap",
                        series_label=selected_label,
                        other_series_label=label,
                        timestamp=end_timestamp,
                    )
                )
            elif abs(after) < abs(before) and after * before >= 0:
                events.append(
                    VerifiedTextEvent(
                        event_type="closing_gap",
                        series_label=selected_label,
                        other_series_label=label,
                        timestamp=end_timestamp,
                    )
                )
        if current_leader == selected_label:
            events.append(
                VerifiedTextEvent(
                    event_type="final_leader",
                    series_label=selected_label,
                    timestamp=end_timestamp,
                )
            )
    return events


def _select_current_event(events: list[VerifiedTextEvent]) -> VerifiedTextEvent:
    priority: dict[TextEventType, int] = {
        "crossover": 0,
        "first_time_lead": 1,
        "lead_change": 2,
        "comeback": 3,
        "recovery": 4,
        "reversal": 5,
        "new_high": 6,
        "new_low": 7,
        "tie": 8,
        "widening_gap": 9,
        "closing_gap": 10,
        "acceleration": 11,
        "deceleration": 12,
        "increase": 13,
        "decrease": 14,
        "largest_movement": 15,
        "final_leader": 16,
        "strongest_performing_series": 17,
        "rank_gain": 18,
        "rank_loss": 19,
    }
    return min(events, key=lambda item: priority[item.event_type])


def _states_at(
    series: list[TimeSeries],
    timestamp: datetime,
    labels: dict[str, str] | None = None,
) -> dict[str, tuple[str, float]]:
    return {
        item.source: ((labels or {}).get(item.source, item.label), value)
        for item in series
        if (value := _value_at(item, timestamp)) is not None
    }


def _value_at(series: TimeSeries, timestamp: datetime) -> float | None:
    values = [point.value for point in series.points if point.timestamp <= timestamp]
    return values[-1] if values else None


def _leader(states: dict[str, tuple[str, float]]) -> tuple[str, float] | None:
    if not states:
        return None
    return max(states.values(), key=lambda item: item[1])


def _was_leader_before(
    all_series: list[TimeSeries],
    selected_source: str,
    timestamp: datetime,
    labels: dict[str, str] | None = None,
) -> bool:
    return any(
        (leader := _leader(_states_at(all_series, observed_at, labels))) is not None
        and (labels or {}).get(
            selected_source,
            next(item.label for item in all_series if item.source == selected_source),
        )
        == leader[0]
        for observed_at in sorted(
            {
                point.timestamp
                for item in all_series
                for point in item.points
                if point.timestamp < timestamp
            }
        )
    )


def _was_ahead_before(
    all_series: list[TimeSeries],
    selected_source: str,
    other_source: str,
    timestamp: datetime,
) -> bool:
    return any(
        selected_source in states
        and other_source in states
        and states[selected_source][1] > states[other_source][1]
        for observed_at in sorted(
            {
                point.timestamp
                for item in all_series
                for point in item.points
                if point.timestamp < timestamp
            }
        )
        if (states := _states_at(all_series, observed_at))
    )


def _previous_context(
    series: TimeSeries, timestamp: datetime
) -> TextSurroundingContext | None:
    points = [point for point in series.points if point.timestamp < timestamp]
    if len(points) < 2:
        return None
    direction: Literal["up", "down", "flat"] = (
        "up"
        if points[-1].value > points[-2].value
        else "down"
        if points[-1].value < points[-2].value
        else "flat"
    )
    return TextSurroundingContext(
        prior_direction=direction,
        prior_high=max(point.value for point in points),
        prior_low=min(point.value for point in points),
    )


def _next_context(
    series: TimeSeries,
    timestamp: datetime,
    end_value: float,
    start_value: float,
) -> TextSurroundingContext | None:
    points = [point for point in series.points if point.timestamp > timestamp]
    if not points:
        return None
    movement_continues = (end_value - start_value) * (points[0].value - end_value) > 0
    return TextSurroundingContext(
        movement_continues=movement_continues,
        later_reversal=not movement_continues,
    )
