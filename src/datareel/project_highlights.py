"""Deterministic project highlight editing and conflict-resolved planning."""

from __future__ import annotations

from datetime import datetime, timedelta
from math import ceil, floor
from uuid import uuid4

from datareel.analysis import align_category_time_series
from datareel.models import (
    Movement,
    MovementType,
    TimeSeries,
    TimeSeriesPoint,
    format_change,
    format_value,
)
from datareel.project import (
    CustomHighlightSpec,
    HighlightSpec,
    HighlightText,
    HighlightTimelineEntry,
    ProjectSpec,
    RendererTimingSettings,
    ResearchHighlightSpec,
    StoryMomentCopy,
    StoryMomentCopyOption,
    StoryMomentPresentation,
    utc_now,
)
from datareel.temporal_axis import resolve_temporal_axis


class ProjectHighlightError(ValueError):
    """Clear failure editing a verified project highlight."""


def story_moment_interval(
    moment: HighlightSpec | ResearchHighlightSpec | CustomHighlightSpec,
) -> tuple[datetime, datetime]:
    """Return user-adjusted timing without changing the canonical evidence."""
    value = moment.presentation_override or moment
    return value.start_timestamp, value.end_timestamp


def story_moment_series_ids(
    moment: HighlightSpec | ResearchHighlightSpec | CustomHighlightSpec,
) -> list[str]:
    """Resolve display targets independently from a movement's measured series."""
    if moment.presentation_override is not None:
        return moment.presentation_override.series_ids
    if isinstance(moment, ResearchHighlightSpec):
        return moment.related_series_ids
    return [moment.series_id] if moment.series_id else []


def edit_story_moment_presentation(
    project: ProjectSpec,
    story_moment_id: str,
    *,
    title: str | None = None,
    start_timestamp: datetime | None = None,
    end_timestamp: datetime | None = None,
    series_ids: list[str] | None = None,
    restore: bool = False,
) -> ProjectSpec:
    """Fine-tune selected story presentation; retain every original fact/source."""
    field = next((name for name in (
        "highlights", "custom_highlights", "research_highlights"
    ) if any(item.id == story_moment_id for item in getattr(project, name))), None)
    if field is None:
        raise ProjectHighlightError("Selected highlight was not found")
    moment = next(
        item for item in getattr(project, field) if item.id == story_moment_id
    )
    if isinstance(moment, ResearchHighlightSpec) and not moment.selected:
        raise ProjectHighlightError("Select the research event before editing it")
    if not restore and (start_timestamp is None or end_timestamp is None):
        raise ProjectHighlightError("Choose a Start and End for this highlight")
    override = None if restore else StoryMomentPresentation(
        start_timestamp=start_timestamp, end_timestamp=end_timestamp,
        series_ids=(
            series_ids if series_ids is not None else story_moment_series_ids(moment)
        ),
    )
    original_series = (
        moment.related_series_ids if isinstance(moment, ResearchHighlightSpec)
        else [moment.series_id] if moment.series_id else []
    )
    if override is not None and (
        override.start_timestamp == moment.start_timestamp
        and override.end_timestamp == moment.end_timestamp
        and override.series_ids == original_series
    ):
        override = None
    updated = ProjectSpec.model_validate(project.model_copy(update={
        field: [item.model_copy(update={"presentation_override": override})
                if item.id == story_moment_id else item
                for item in getattr(project, field)],
        "schema_version": "2.0" if override is not None else project.schema_version,
        "updated_at": utc_now(), "highlight_timeline": [],
    }).model_dump(mode="json", by_alias=True))
    if title is not None and (
        moment.active_copy is None or title != moment.active_copy.text
    ):
        from datareel.project_text import override_story_moment_copy
        return override_story_moment_copy(
            updated, story_moment_id=story_moment_id, text=title
        )
    return refresh_highlight_schedule(updated)


def save_custom_highlight(
    project: ProjectSpec,
    *,
    title: str,
    start_timestamp: datetime,
    end_timestamp: datetime,
    series_id: str | None = None,
    highlight_id: str | None = None,
) -> ProjectSpec:
    """Create or replace a user-owned annotation without calculating statistics."""
    current = next(
        (item for item in project.custom_highlights if item.id == highlight_id), None
    )
    if highlight_id is not None and current is None:
        raise ProjectHighlightError("Custom highlight was not found")
    normalized = title.replace("\\n", "\n").strip()
    if not normalized:
        raise ProjectHighlightError("Enter a title for this custom highlight")
    item = CustomHighlightSpec(
        id=current.id if current else f"custom-{uuid4()}",
        start_timestamp=start_timestamp,
        end_timestamp=end_timestamp,
        series_id=series_id,
        active_copy=StoryMomentCopy(
            text=normalized, source="manual", updated_at=utc_now()
        ),
        selected_text=HighlightText(highlight_text=normalized),
        display_order=(
            current.display_order if current else len(project.custom_highlights)
        ),
        renderer_timing=(
            current.renderer_timing if current else RendererTimingSettings()
        ),
        enabled=current.enabled if current else True,
        presentation_override=current.presentation_override if current else None,
    )
    items = [value for value in project.custom_highlights if value.id != item.id]
    # Validate references/range before planning; no snapping to observations.
    updated = ProjectSpec.model_validate(project.model_copy(update={
        "custom_highlights": [*items, item], "updated_at": utc_now(),
        "schema_version": "2.0",
        "highlight_timeline": [],
    }).model_dump(mode="json", by_alias=True))
    return refresh_highlight_schedule(updated)


def movement_presentation(
    project: ProjectSpec, movement: Movement
) -> dict[str, object]:
    """Describe one ranked candidate with deterministic, user-facing language."""
    series = _find_series(project, movement.series_id or "")
    style = project.design_profile.series_styles.get(series.source)
    label = style.display_name if style and style.display_name else series.label
    components = movement.score_components
    speed = float(components.get("speed") or 0)
    abruptness = float(components.get("abruptness") or 0)
    magnitude = max(
        float(components.get("absolute_magnitude") or 0),
        float(components.get("probability_point_magnitude") or 0),
    )
    values = [point.value for point in series.points]
    start_share, end_share = _highlight_shares(
        project,
        series.source,
        _find_point(series, movement.start_timestamp),
        _find_point(series, movement.end_timestamp),
    )
    if movement.movement_type == "crossover":
        type_label = "Overtake"
    elif movement.end_value >= max(values) and movement.direction == "increase":
        type_label = "New high"
    elif movement.end_value <= min(values) and movement.direction == "decrease":
        type_label = "New low"
    elif movement.movement_type == "turning_point":
        type_label = "Reversal"
    elif max(speed, abruptness) >= 0.72:
        type_label = "Sharp rise" if movement.direction == "increase" else "Sharp drop"
    elif movement.direction == "increase":
        type_label = "Strong rise" if movement.score >= 0.55 else "Notable rise"
    elif movement.direction == "decrease":
        type_label = "Strong decline" if movement.score >= 0.55 else "Notable decline"
    else:
        type_label = "Notable movement"
    strength_label = (
        "Very strong"
        if movement.score >= 0.72
        else "Strong"
        if movement.score >= 0.5
        else "Notable"
    )
    badges: list[str] = []
    if magnitude >= 0.7:
        badges.append("High impact")
    if max(speed, abruptness) >= 0.75:
        badges.append("Fast move")
    reason = (
        "A large, unusually fast change for this series."
        if len(badges) == 2
        else "A large change relative to this series."
        if badges == ["High impact"]
        else "A fast change over a short timeframe."
        if badges == ["Fast move"]
        else "A clear movement that stands out from nearby noise."
    )
    return {
        "movement_id": movement.id,
        "series_id": series.source,
        "series_label": label,
        "type_label": type_label,
        "strength_label": strength_label,
        "reason": reason,
        "badges": badges,
        "start_value_label": format_value(
            movement.start_value,
            series.unit,
            series.unit_metadata,
            project.design_profile.value_format,
        ),
        "end_value_label": format_value(
            movement.end_value,
            series.unit,
            series.unit_metadata,
            project.design_profile.value_format,
        ),
        "change_label": format_change(
            movement.start_value,
            movement.end_value,
            series.unit,
            series.unit_metadata,
            project.design_profile.value_format,
        ),
        "start_share": start_share,
        "end_share": end_share,
    }


def select_detected_highlight(
    project: ProjectSpec,
    *,
    movement_id: str | None = None,
    rank: int | None = None,
    highlight_id: str | None = None,
) -> ProjectSpec:
    """Materialize one detected movement as an editable highlight."""
    if (movement_id is None) == (rank is None):
        raise ProjectHighlightError("Use exactly one of movement_id and rank")
    if rank is not None:
        if rank < 1 or rank > len(project.movement_candidates):
            raise ProjectHighlightError("movement rank is outside the candidate list")
        movement = project.movement_candidates[rank - 1]
        resolved_rank = rank
    else:
        movement = next(
            (item for item in project.movement_candidates if item.id == movement_id),
            None,
        )
        if movement is None:
            raise ProjectHighlightError(f"Movement was not found: {movement_id}")
        resolved_rank = project.movement_candidates.index(movement) + 1
    existing = next(
        (
            item
            for item in project.highlights
            if item.movement_id == movement.id
            or (
                item.source == "detected"
                and item.movement_id is None
                and item.series_id == movement.series_id
                and item.start_timestamp == movement.start_timestamp
                and item.end_timestamp == movement.end_timestamp
            )
        ),
        None,
    )
    if existing is None:
        highlight = _highlight_from_movement(
            project,
            movement,
            highlight_id=highlight_id or f"highlight-{uuid4()}",
            rank=resolved_rank,
        )
        highlights = [*project.highlights, highlight]
    else:
        highlight = _with_default_movement_copy(
            project, existing.model_copy(update={"enabled": True})
        )
        highlights = [
            highlight if item.id == existing.id else item for item in project.highlights
        ]
    return _with_planned_highlights(
        project,
        highlights=highlights,
        primary_highlight_id=project.primary_highlight_id or highlight.id,
    )


def add_manual_highlight(
    project: ProjectSpec,
    *,
    series_id: str,
    start_timestamp: datetime,
    end_timestamp: datetime,
    highlight_id: str | None = None,
    title: str | None = None,
    annotation: str | None = None,
) -> ProjectSpec:
    """Create a manual highlight from exact observed points."""
    identifier = highlight_id or f"highlight-{uuid4()}"
    if any(item.id == identifier for item in project.highlights):
        raise ProjectHighlightError(f"Highlight ID already exists: {identifier}")
    highlight = _with_default_movement_copy(
        project,
        _build_highlight(
            project,
            identifier=identifier,
            series_id=series_id,
            start_timestamp=start_timestamp,
            end_timestamp=end_timestamp,
            movement_type="custom",
            source="manual",
            rank=None,
            selected_text=HighlightText(title=title, annotation=annotation),
            enabled=True,
            display_order=len(project.highlights),
            renderer_timing=RendererTimingSettings(),
        ),
    )
    return _with_planned_highlights(
        project,
        highlights=[*project.highlights, highlight],
        primary_highlight_id=project.primary_highlight_id or highlight.id,
    )


def update_highlight(
    project: ProjectSpec,
    highlight_id: str,
    *,
    series_id: str | None = None,
    start_timestamp: datetime | None = None,
    end_timestamp: datetime | None = None,
    enabled: bool | None = None,
    overlay_enabled: bool | None = None,
    highlight_text: str | None = None,
    title: str | None = None,
    annotation: str | None = None,
) -> ProjectSpec:
    """Update one highlight and deterministically recalculate all affected facts."""
    current = _find_highlight(project, highlight_id)
    now = utc_now()
    selected_text = current.selected_text.model_copy(
        update={
            "enabled": (
                current.selected_text.enabled
                if overlay_enabled is None
                else overlay_enabled
            ),
            "highlight_text": (
                highlight_text
                if highlight_text is not None
                else current.selected_text.highlight_text
            ),
            "title": title if title is not None else current.selected_text.title,
            "annotation": (
                annotation
                if annotation is not None
                else current.selected_text.annotation
            ),
        }
    )
    updated = _build_highlight(
        project,
        identifier=current.id,
        series_id=series_id or current.series_id,
        start_timestamp=start_timestamp or current.start_timestamp,
        end_timestamp=end_timestamp or current.end_timestamp,
        movement_type=current.movement_type,
        source=current.source,
        rank=current.rank,
        selected_text=selected_text,
        enabled=enabled if enabled is not None else current.enabled,
        display_order=current.display_order,
        renderer_timing=current.renderer_timing,
    ).model_copy(
        update={
            "movement_id": current.movement_id,
            "presentation_override": current.presentation_override,
            "active_copy": (
                StoryMomentCopy(
                    text=highlight_text,
                    source="manual",
                    based_on=(
                        current.active_copy.source
                        if current.active_copy is not None
                        and current.active_copy.source in {"default", "ai", "research"}
                        else current.active_copy.based_on
                        if current.active_copy is not None
                        else None
                    ),
                    updated_at=now,
                )
                if highlight_text is not None
                else current.active_copy
            ),
            "default_copy_options": current.default_copy_options,
            "ai_copy_options": current.ai_copy_options,
        }
    )
    if updated.active_copy is None or updated.active_copy.source == "default":
        updated = _with_default_movement_copy(project, updated)
    highlights = [
        updated if item.id == highlight_id else item for item in project.highlights
    ]
    primary = _automatic_primary(highlights, project.primary_highlight_id)
    return _with_planned_highlights(
        project, highlights=highlights, primary_highlight_id=primary
    )


def delete_highlight(project: ProjectSpec, highlight_id: str) -> ProjectSpec:
    """Delete one saved highlight while preserving detected candidates."""
    if any(item.id == highlight_id for item in project.custom_highlights):
        return refresh_highlight_schedule(project.model_copy(update={
            "custom_highlights": [
                item for item in project.custom_highlights if item.id != highlight_id
            ],
            "updated_at": utc_now(),
        }))
    _find_highlight(project, highlight_id)
    highlights = [item for item in project.highlights if item.id != highlight_id]
    primary = _automatic_primary(highlights, project.primary_highlight_id)
    updated = project.model_copy(
        update={
            "research_results": [
                item
                for item in project.research_results
                if item.highlight_id != highlight_id
            ]
        }
    )
    return _with_planned_highlights(
        updated, highlights=highlights, primary_highlight_id=primary
    )


def reorder_highlights(project: ProjectSpec, ordered_ids: list[str]) -> ProjectSpec:
    """Persist an exact display order for all current highlights."""
    existing_ids = {item.id for item in project.highlights}
    if len(ordered_ids) != len(set(ordered_ids)) or set(ordered_ids) != existing_ids:
        raise ProjectHighlightError(
            "Reorder IDs must include every highlight exactly once"
        )
    by_id = {item.id: item for item in project.highlights}
    highlights = [
        by_id[identifier].model_copy(update={"display_order": index})
        for index, identifier in enumerate(ordered_ids)
    ]
    return _with_planned_highlights(
        project,
        highlights=highlights,
        primary_highlight_id=project.primary_highlight_id,
    )


def set_primary_highlight(project: ProjectSpec, highlight_id: str) -> ProjectSpec:
    """Choose one enabled project highlight as primary."""
    highlight = _find_highlight(project, highlight_id)
    if not highlight.enabled:
        raise ProjectHighlightError("Primary highlight must be enabled")
    return _with_planned_highlights(
        project,
        highlights=project.highlights,
        primary_highlight_id=highlight_id,
    )


def plan_highlight_timeline(project: ProjectSpec) -> list[HighlightTimelineEntry]:
    """Return the conflict-free visual schedule for enabled highlights."""
    return plan_highlight_schedule(project)[0]


WORDS_PER_SECOND = 3.0
MAXIMUM_HOLD_SECONDS = 5.0
MINIMUM_VISUAL_HIGHLIGHT_SECONDS = 3.0


def _highlight_animation_seconds(project: ProjectSpec) -> float:
    """Return the user-configured complete fade/hold/fade presentation window."""
    return project.design_profile.highlight_visuals.animation_duration_seconds


def _scheduled_fades(project: ProjectSpec, duration: float) -> tuple[float, float]:
    """Keep a full-opacity phase even for legacy projects with long fade settings."""
    visuals = project.design_profile.highlight_visuals
    return (
        min(visuals.fade_in_seconds, duration / 4),
        min(visuals.fade_out_seconds, duration / 4),
    )


def _highlight_hold_seconds(
    project: ProjectSpec,
    highlight: HighlightSpec | ResearchHighlightSpec | CustomHighlightSpec,
) -> float:
    """Return a deterministic readable hold based on the visible story wording."""
    text = (highlight.active_copy.text if highlight.active_copy else None) or (
        highlight.headline if isinstance(highlight, ResearchHighlightSpec) else ""
    )
    word_count = len(text.split())
    visuals = project.design_profile.highlight_visuals
    return min(
        MAXIMUM_HOLD_SECONDS,
        max(visuals.minimum_hold_seconds, word_count / WORDS_PER_SECOND),
    )


def calculate_minimum_video_duration(project: ProjectSpec) -> float:
    """Return the shortest duration that can show every enabled story moment."""
    enabled = _enabled_story_moments(project)
    visual_time = len(enabled) * _highlight_animation_seconds(project)
    requested_tail = max(
        (item.renderer_timing.post_end_seconds for item in enabled), default=0.0
    )
    return max(visual_time, requested_tail) + 0.1


def calculate_data_reveal_seconds(project: ProjectSpec) -> float:
    """Keep line data progression independent of the number of story windows."""
    if project.chart_spec is not None and project.chart_spec.chart_type == "line":
        duration = float(project.export_settings.video_duration_seconds)
        return duration - min(1.0, duration * 0.1)
    enabled = _enabled_story_moments(project)
    tail = max(
        len(enabled) * _highlight_animation_seconds(project),
        max((item.renderer_timing.post_end_seconds for item in enabled), default=0.0),
    )
    return max(0.1, float(project.export_settings.video_duration_seconds) - tail)


def story_moment_display_interval(
    project: ProjectSpec,
    moment: HighlightSpec | ResearchHighlightSpec | CustomHighlightSpec,
) -> tuple[datetime, datetime]:
    """Resolve stable render geometry without changing canonical story timestamps."""
    if moment.presentation_override is not None or (
        project.chart_spec is not None and project.chart_spec.chart_type == "line"
    ):
        return story_moment_interval(moment)
    if isinstance(moment, HighlightSpec) or not project.selected_series:
        return moment.start_timestamp, moment.end_timestamp
    data_start = min(
        point.timestamp for series in project.selected_series for point in series.points
    )
    data_end = max(
        point.timestamp for series in project.selected_series for point in series.points
    )
    data_span_seconds = (data_end - data_start).total_seconds()
    if data_span_seconds <= 0:
        return moment.start_timestamp, moment.end_timestamp
    reveal_seconds = calculate_data_reveal_seconds(project)
    display_fraction = min(
        0.08,
        max(0.025, _highlight_animation_seconds(project) / reveal_seconds),
    )
    minimum_span = data_span_seconds * display_fraction
    canonical_span = (moment.end_timestamp - moment.start_timestamp).total_seconds()
    if canonical_span >= minimum_span:
        return moment.start_timestamp, moment.end_timestamp

    center = (
        moment.start_timestamp
        + (moment.end_timestamp - moment.start_timestamp) / 2
    )
    half_span = timedelta(seconds=minimum_span / 2)
    display_start = center - half_span
    display_end = center + half_span
    if display_start < data_start:
        display_end += data_start - display_start
        display_start = data_start
    if display_end > data_end:
        display_start -= display_end - data_end
        display_end = data_end
    return max(data_start, display_start), min(data_end, display_end)


def plan_highlight_schedule(
    project: ProjectSpec,
) -> tuple[list[HighlightTimelineEntry], list[str]]:
    """Plan movement and external-event annotations on one conflict-free timeline."""
    movements = [item for item in project.highlights if item.enabled]
    movements.extend(item for item in project.custom_highlights if item.enabled)
    research = [
        item
        for item in project.research_highlights
        if item.selected and item.enabled
    ]
    if not project.selected_series or not movements and not research:
        return [], []
    category_chart = (
        project.chart_spec is not None
        and project.chart_spec.chart_type
        in {"horizontal_bar", "vertical_bar", "pie", "donut"}
    )
    if category_chart:
        return _plan_category_highlight_schedule(project, [*movements, *research])

    return _plan_line_highlight_schedule(project, [*movements, *research])


def _plan_line_highlight_schedule(
    project: ProjectSpec,
    moments: list[HighlightSpec | ResearchHighlightSpec | CustomHighlightSpec],
) -> tuple[list[HighlightTimelineEntry], list[str]]:
    """Release each story on or after the frame revealing its complete range."""
    duration = float(project.export_settings.video_duration_seconds)
    minimum = calculate_minimum_video_duration(project)
    if duration < minimum:
        return [], [
            f"Selected highlights need at least {minimum:.1f}s of video. "
            f"The project is set to {duration:.1f}s. "
            "Increase video duration or reduce enabled highlights."
        ]
    fps = project.export_settings.fps
    total_frames = max(1, floor(duration * fps + 0.5))
    # Match temporal-progress.ts, including the frame at the end of the reveal.
    pause_frames = floor(fps * min(1.0, duration * 0.1) + 0.5)
    last_data_frame = max(0, min(total_frames - 1, total_frames - pause_frames))
    data_start = min(series.points[0].timestamp for series in project.selected_series)
    data_end = max(series.points[-1].timestamp for series in project.selected_series)
    axis = resolve_temporal_axis(
        project.selected_series, project.design_profile.time_axis_mode
    )
    if axis:
        data_start, data_end = axis.date(data_start), axis.date(data_end)
    data_span = (data_end - data_start).total_seconds()

    def release_frame(
        moment: HighlightSpec | ResearchHighlightSpec | CustomHighlightSpec,
    ) -> int:
        _, end = story_moment_interval(moment)
        if axis:
            end = axis.date(end)
        fraction = (end - data_start).total_seconds() / data_span if data_span else 0
        return ceil(max(0.0, min(1.0, fraction)) * last_data_frame)

    ordered = sorted(
        moments,
        key=lambda item: (
            release_frame(item), story_moment_interval(item)[1],
            story_moment_interval(item)[0], item.display_order, item.id,
        ),
    )
    releases = [release_frame(moment) for moment in ordered]
    requested = max(1, floor(_highlight_animation_seconds(project) * fps + 0.5))

    def end_frame(from_index: int, cursor: int, length: int) -> int:
        for available in releases[from_index:]:
            cursor = max(cursor, available) + length
        return cursor

    if end_frame(0, 0, 1) > total_frames:
        return [], [
            "Too many highlights become visible in the final frames. "
            "Select fewer nearby highlights or increase the frame rate."
        ]
    # Find a shared minimum window for crowded stories, then use spare capacity
    # for longer early windows. Never backdate a story or pad the video.
    low, high = 1, requested
    while low < high:
        candidate = (low + high + 1) // 2
        if end_frame(0, 0, candidate) <= total_frames:
            low = candidate
        else:
            high = candidate - 1
    minimum_frames = low
    planned = []
    cursor = 0
    for index, moment in enumerate(ordered):
        start = max(cursor, releases[index])
        low, high = minimum_frames, requested
        while low < high:
            candidate = (low + high + 1) // 2
            if end_frame(index + 1, start + candidate, minimum_frames) <= total_frames:
                low = candidate
            else:
                high = candidate - 1
        cursor = start + low
        seconds = low / fps
        fade_in, fade_out = _scheduled_fades(project, seconds) if low > 2 else (0, 0)
        planned.append(
            HighlightTimelineEntry(
                highlight_id=moment.id,
                start_seconds=start / fps,
                end_seconds=duration if cursor == total_frames else cursor / fps,
                fade_in_seconds=fade_in,
                fade_out_seconds=fade_out,
                priority=index,
            )
        )
    return planned, []


def _plan_category_highlight_schedule(
    project: ProjectSpec,
    enabled: list[HighlightSpec | ResearchHighlightSpec | CustomHighlightSpec],
) -> tuple[list[HighlightTimelineEntry], list[str]]:
    """Queue category stories near resolved display times without shortening them.

    The first visual window starts at its resolved data position. A later story
    that would overlap waits until the previous readable window has completed.
    The verified timestamps remain unchanged on the story models and annotations.
    """
    data_start = min(
        point.timestamp for series in project.selected_series for point in series.points
    )
    data_end = max(
        point.timestamp for series in project.selected_series for point in series.points
    )
    axis = resolve_temporal_axis(
        project.selected_series, project.design_profile.time_axis_mode
    )
    if axis and project.chart_spec and project.chart_spec.category_timeline:
        data_start = axis.date(project.chart_spec.category_timeline[0].timestamp)
        data_end = axis.date(project.chart_spec.category_timeline[-1].timestamp)
    data_seconds = (data_end - data_start).total_seconds()
    reveal_seconds = calculate_data_reveal_seconds(project)
    video_seconds = float(project.export_settings.video_duration_seconds)
    def video_position(timestamp: datetime) -> float:
        if data_seconds <= 0:
            return 0.0
        if axis:
            timestamp = axis.date(timestamp)
        progress = (timestamp - data_start).total_seconds() / data_seconds
        if axis:
            fps = project.export_settings.fps
            last_frame = max(0, floor(reveal_seconds * fps + 0.5) - 1)
            return ceil(max(0.0, min(1.0, progress)) * last_frame) / fps
        return max(0.0, min(reveal_seconds, progress * reveal_seconds))

    chronological = sorted(
        enabled,
        key=lambda item: (
            story_moment_interval(item)[0],
            story_moment_interval(item)[1],
            item.display_order,
            item.id,
        ),
    )
    planned: list[HighlightTimelineEntry] = []
    for priority, highlight in enumerate(chronological):
        requested_start_seconds = video_position(story_moment_interval(highlight)[0])
        requested_duration = _highlight_animation_seconds(project)
        start_seconds = max(
            requested_start_seconds,
            planned[-1].end_seconds if planned else 0.0,
        )
        end_seconds = start_seconds + requested_duration
        # Line charts pack the combined movement/event windows in the caller.
        # Rejecting here bypassed that fitting step for late research events.
        if end_seconds > video_seconds + 1e-9 and (
            project.chart_spec is None or project.chart_spec.chart_type != "line"
        ):
            return [], [
                "Selected highlights do not fit with their minimum readable "
                "duration. Increase video duration or select fewer nearby moments."
            ]
        duration = end_seconds - start_seconds
        fade_in, fade_out = _scheduled_fades(project, duration)
        planned.append(
            HighlightTimelineEntry(
                highlight_id=highlight.id,
                start_seconds=start_seconds,
                end_seconds=end_seconds,
                fade_in_seconds=fade_in,
                fade_out_seconds=fade_out,
                priority=priority,
            )
        )
    return planned, []


def _enabled_story_moments(
    project: ProjectSpec,
) -> list[HighlightSpec | ResearchHighlightSpec | CustomHighlightSpec]:
    return [
        *(item for item in project.highlights if item.enabled),
        *(item for item in project.custom_highlights if item.enabled),
        *(
            item
            for item in project.research_highlights
            if item.selected and item.enabled
        ),
    ]


def _highlight_from_movement(
    project: ProjectSpec,
    movement: Movement,
    *,
    highlight_id: str,
    rank: int,
) -> HighlightSpec:
    if movement.series_id is None:
        raise ProjectHighlightError("Detected movement lacks a series ID")
    return _with_default_movement_copy(
        project,
        _build_highlight(
            project,
            identifier=highlight_id,
            series_id=movement.series_id,
            start_timestamp=movement.start_timestamp,
            end_timestamp=movement.end_timestamp,
            movement_type=movement.movement_type,
            source="detected",
            rank=rank,
            selected_text=HighlightText(),
            enabled=True,
            display_order=len(project.highlights),
            renderer_timing=RendererTimingSettings(),
        ).model_copy(update={"movement_id": movement.id}),
    )


def movement_default_copy_options(
    project: ProjectSpec, highlight: HighlightSpec
) -> list[StoryMomentCopyOption]:
    """Build deterministic, verified wording choices without calling an LLM."""
    series = _find_series(project, highlight.series_id)
    style = project.design_profile.series_styles.get(series.source)
    label = style.display_name if style and style.display_name else series.label
    start = format_value(
        highlight.start_value,
        series.unit,
        series.unit_metadata,
        project.design_profile.value_format,
    )
    end = format_value(
        highlight.end_value,
        series.unit,
        series.unit_metadata,
        project.design_profile.value_format,
    )
    absolute_change = format_change(
        0,
        highlight.absolute_change,
        series.unit,
        series.unit_metadata,
        project.design_profile.value_format,
    ).lstrip("+").replace("% percentage points", " percentage points")
    duration = _format_copy_duration(highlight.duration.total_seconds())
    date_label = (
        f"{highlight.end_timestamp.strftime('%b')} "
        f"{highlight.end_timestamp.day}, {highlight.end_timestamp.year}"
    )
    if highlight.direction == "increase":
        verb, past = "rose", "increased"
    elif highlight.direction == "decrease":
        verb, past = "fell", "declined"
    else:
        verb, past = "held steady", "was unchanged"
    templates = [
        f"{label} {verb} {absolute_change} in {duration}.",
        f"{label} moved from {start} to {end}.",
        f"{label} {past} {absolute_change} on {date_label}.",
        f"{label} finished at {end}.",
    ]
    options: list[StoryMomentCopyOption] = []
    seen: set[str] = set()
    for index, text in enumerate(templates, start=1):
        normalized = " ".join(text.split())
        key = normalized.casefold()
        if key in seen:
            continue
        seen.add(key)
        options.append(
            StoryMomentCopyOption(
                id=f"default-{index}",
                text=normalized,
                source="default",
                style=("recommended" if index == 1 else "alternative"),
            )
        )
    return options


def _with_default_movement_copy(
    project: ProjectSpec, highlight: HighlightSpec
) -> HighlightSpec:
    options = movement_default_copy_options(project, highlight)
    active = highlight.active_copy
    if active is None or active.source == "default":
        selected = next(
            (item for item in options if active and item.text == active.text),
            options[0],
        )
        active = StoryMomentCopy(
            text=selected.text,
            source="default",
            updated_at=utc_now(),
        )
    return highlight.model_copy(
        update={
            "active_copy": active,
            "default_copy_options": options,
            "selected_text": highlight.selected_text.model_copy(
                update={"highlight_text": active.text}
            ),
        }
    )


def _format_copy_duration(seconds: float) -> str:
    whole = max(0, int(seconds))
    days, remainder = divmod(whole, 86_400)
    hours, remainder = divmod(remainder, 3_600)
    minutes, remaining_seconds = divmod(remainder, 60)
    parts: list[str] = []
    for amount, unit in ((days, "day"), (hours, "hour"), (minutes, "minute")):
        if amount:
            parts.append(f"{amount} {unit}{'' if amount == 1 else 's'}")
        if len(parts) == 2:
            break
    if parts:
        return " ".join(parts)
    return f"{remaining_seconds} second{'' if remaining_seconds == 1 else 's'}"


def _build_highlight(
    project: ProjectSpec,
    *,
    identifier: str,
    series_id: str,
    start_timestamp: datetime,
    end_timestamp: datetime,
    movement_type: MovementType,
    source: str,
    rank: int | None,
    selected_text: HighlightText,
    enabled: bool,
    display_order: int,
    renderer_timing: RendererTimingSettings,
) -> HighlightSpec:
    series = _find_series(project, series_id)
    start = _find_point(series, start_timestamp)
    end = _find_point(series, end_timestamp)
    if end.timestamp < start.timestamp:
        raise ProjectHighlightError("Highlight end must not precede its start")
    change = end.value - start.value
    start_share, end_share = _highlight_shares(project, series_id, start, end)
    return HighlightSpec(
        id=identifier,
        series_id=series_id,
        start_timestamp=start.timestamp,
        end_timestamp=end.timestamp,
        start_value=start.value,
        end_value=end.value,
        signed_change=change,
        absolute_change=abs(change),
        direction=(
            "increase" if change > 0 else "decrease" if change < 0 else "unchanged"
        ),
        movement_type=movement_type,
        source=source,
        rank=rank,
        start_share=start_share,
        end_share=end_share,
        selected_text=selected_text,
        enabled=enabled,
        display_order=display_order,
        renderer_timing=renderer_timing,
    )


def _highlight_shares(
    project: ProjectSpec,
    series_id: str,
    start: TimeSeriesPoint,
    end: TimeSeriesPoint,
) -> tuple[float | None, float | None]:
    if project.chart_spec is None or project.chart_spec.chart_type not in {
        "pie",
        "donut",
    }:
        return None, None
    timeline = align_category_time_series(project.selected_series)
    series_index = [item.source for item in project.selected_series].index(series_id)

    def share_at(timestamp: datetime) -> float:
        frame = next((item for item in timeline if item.timestamp == timestamp), None)
        if frame is None:
            return None
        total = sum(item.value for item in frame.values)
        if total <= 0:
            return None
        return frame.values[series_index].value / total

    return share_at(start.timestamp), share_at(end.timestamp)


def _find_highlight(project: ProjectSpec, highlight_id: str) -> HighlightSpec:
    highlight = next(
        (item for item in project.highlights if item.id == highlight_id), None
    )
    if highlight is None:
        raise ProjectHighlightError(f"Highlight was not found: {highlight_id}")
    return highlight


def _find_series(project: ProjectSpec, series_id: str) -> TimeSeries:
    series = next(
        (item for item in project.selected_series if item.source == series_id), None
    )
    if series is None:
        raise ProjectHighlightError(f"Series was not found: {series_id}")
    return series


def _find_point(series: TimeSeries, timestamp: datetime) -> TimeSeriesPoint:
    point = next((item for item in series.points if item.timestamp == timestamp), None)
    if point is None:
        raise ProjectHighlightError(
            f"Series '{series.label}' has no observed point at {timestamp.isoformat()}"
        )
    return point


def _with_planned_highlights(
    project: ProjectSpec,
    *,
    highlights: list[HighlightSpec],
    primary_highlight_id: str | None,
) -> ProjectSpec:
    updated = project.model_copy(
        update={
            "highlights": highlights,
            "primary_highlight_id": primary_highlight_id,
            "highlight_timeline": [],
            "highlight_schedule_warnings": [],
            "updated_at": utc_now(),
        }
    )
    return refresh_highlight_schedule(updated)


def refresh_highlight_schedule(project: ProjectSpec) -> ProjectSpec:
    """Rebuild the derived schedule after any saved highlight presentation edit."""
    timeline, warnings = plan_highlight_schedule(project)
    return project.model_copy(
        update={"highlight_timeline": timeline, "highlight_schedule_warnings": warnings}
    )


def _automatic_primary(
    highlights: list[HighlightSpec], current: str | None
) -> str | None:
    """Maintain the legacy focus field without exposing it as a user decision."""
    enabled = [item for item in highlights if item.enabled]
    if not enabled:
        return None
    return min(
        enabled,
        key=lambda item: (
            item.end_timestamp,
            item.start_timestamp,
            item.display_order,
            item.id,
        ),
    ).id


def _subtract_intervals(
    requested: tuple[float, float],
    occupied: list[tuple[float, float]],
) -> list[tuple[float, float]]:
    intervals = [requested]
    for occupied_start, occupied_end in occupied:
        next_intervals: list[tuple[float, float]] = []
        for start, end in intervals:
            if occupied_end <= start or occupied_start >= end:
                next_intervals.append((start, end))
                continue
            if occupied_start > start:
                next_intervals.append((start, occupied_start))
            if occupied_end < end:
                next_intervals.append((occupied_end, end))
        intervals = next_intervals
    return intervals
