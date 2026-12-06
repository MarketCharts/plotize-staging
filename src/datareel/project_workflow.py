"""Source ingestion, recommendation, and chart selection for saved projects."""

from __future__ import annotations

import hashlib
import json
import re
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from datareel.analysis import (
    align_category_time_series,
    detect_movements,
    normalize_price_series,
)
from datareel.dataset import Cell, Column, DataRow, Dataset, SourceMetadata
from datareel.dataset_quality import analyze_dataset_quality
from datareel.dataset_to_price_series import (
    dataset_to_long_time_series,
    dataset_to_time_series,
    dataset_to_wide_time_series,
)
from datareel.models import (
    ChartSpec,
    EventInfo,
    MarketInfo,
    Movement,
    MovementDetectionConfiguration,
    PolymarketEventPreview,
    PolymarketMarketAvailability,
    PolymarketOutcomeAvailability,
    SeriesUnit,
    TimeSeries,
    UnitMetadata,
)
from datareel.polymarket_client import (
    MAX_POLYMARKET_MARKETS,
    InvalidPolymarketResponseError,
    PolymarketApiError,
    PolymarketClient,
    top_probability_markets,
)
from datareel.project import (
    BackgroundGradient,
    BackgroundImage,
    ChartRecommendation,
    DesignProfile,
    ExportSettings,
    ProjectChartType,
    ProjectProvenance,
    ProjectSelection,
    ProjectSourceReference,
    ProjectSpec,
    SeriesIcon,
    SeriesStyle,
    project_for_presentation,
    utc_now,
)
from datareel.table_interpretation import interpret_table
from datareel.tabular import TableParseOptions, import_csv, parse_pasted_table
from datareel.temporal_axis import TimeAxisMode
from datareel.url_parser import extract_polymarket_slug


class ProjectWorkflowError(ValueError):
    """Clear project creation or selection failure."""


_UNSET_DATA_SCALE = object()


def built_in_design_profile(name: str = "clean") -> DesignProfile:
    """Return one constrained built-in profile by exact name."""
    profiles = {
        "clean": DesignProfile(
            name="clean",
            background="#ffffff",
            foreground="#162126",
            accent="#075b63",
            muted="#657271",
            font_family="Arial",
            show_grid=False,
            show_axis_titles=False,
            axis_label_color="#162126",
            show_bar_axes=False,
            video_duration_seconds=30,
        ),
        "dark": DesignProfile(
            name="dark",
            background="#111716",
            foreground="#f5f7f6",
            accent="#59c3b6",
            muted="#9aaba8",
            font_family="Arial",
            show_grid=False,
            show_axis_titles=False,
            axis_label_color="#f5f7f6",
            show_bar_axes=False,
            video_duration_seconds=30,
        ),
        "editorial": DesignProfile(
            name="editorial",
            background="#f4f1ea",
            foreground="#1d2423",
            accent="#b4482d",
            muted="#6d716c",
            font_family="Georgia",
            spacing="generous",
            show_grid=True,
            show_axis_titles=True,
            axis_label_color="#1d2423",
            show_bar_axes=False,
            video_duration_seconds=30,
        ),
        "social": DesignProfile(
            name="social",
            background="#f7f7f5",
            foreground="#162126",
            accent="#e55d3a",
            muted="#687573",
            font_family="Arial",
            title_placement="overlay",
            show_bar_axes=False,
            video_duration_seconds=30,
        ),
        "minimal": DesignProfile(
            name="minimal",
            background="#ffffff",
            foreground="#222222",
            accent="#222222",
            muted="#888888",
            font_family="Arial",
            spacing="compact",
            legend_placement="bottom",
            show_bar_axes=False,
            video_duration_seconds=30,
        ),
    }
    try:
        typography = {
            "clean": ("Barlow", 700, 700, None, 2.5, 4),
            "dark": ("Barlow Condensed", 700, 700, 78, 3, 8),
            "editorial": ("Spectral", 400, 700, 70, 3, 0),
            "social": ("Archivo Black", 400, 400, 84, 5, 10),
            "minimal": ("Space Mono", 400, 700, 60, 2, 0),
        }[name]
        return profiles[name].model_copy(update=dict(zip((
            "font_family", "text_weight", "title_weight", "title_size",
            "line_thickness", "bar_corner_radius",
        ), typography, strict=True)))
    except KeyError as exc:
        raise ProjectWorkflowError(
            f"Unknown design profile '{name}'. Choose: {', '.join(profiles)}"
        ) from exc


def create_csv_project(
    *,
    path: Path,
    title: str,
    input_format: str,
    time_column: str | None,
    category_column: str | None,
    value_columns: list[str],
    series_labels: list[str] | None,
    unit: SeriesUnit,
    unit_metadata: UnitMetadata | None = None,
    max_candidates: int = 12,
    parse_options: TableParseOptions | None = None,
    source_name: str | None = None,
) -> ProjectSpec:
    """Import one explicit CSV shape into a reproducible project snapshot."""
    dataset = import_csv(path, options=parse_options)
    if source_name is not None:
        dataset = _with_source_name(dataset, source_name)
    selection = ProjectSelection(
        input_format=input_format,
        time_column=time_column,
        category_column=category_column,
        value_columns=value_columns,
        series_labels=series_labels or [],
        unit=unit,
    )
    series = _series_from_dataset(dataset, selection, unit_metadata=unit_metadata)
    return _new_project(
        title=title,
        source_type="csv",
        locators=[str(path.resolve())],
        datasets=[dataset],
        selection=selection,
        series=series,
        max_candidates=max_candidates,
    )


def create_csv_files_project(
    *,
    paths: list[Path],
    title: str,
    time_column: str,
    value_column: str,
    labels: list[str] | None,
    unit: SeriesUnit,
    unit_metadata: UnitMetadata | None = None,
    max_candidates: int = 12,
    parse_options: TableParseOptions | None = None,
    source_names: list[str] | None = None,
) -> ProjectSpec:
    """Import explicit timestamp/value CSV files as one multi-series project."""
    if len(paths) < 2:
        raise ProjectWorkflowError("csv-files projects require at least two files")
    resolved_labels = labels or [path.stem for path in paths]
    if len(resolved_labels) != len(paths):
        raise ProjectWorkflowError("labels must contain one value per CSV file")
    if len(set(resolved_labels)) != len(resolved_labels):
        raise ProjectWorkflowError("CSV file series labels must be unique")
    if source_names is not None and len(source_names) != len(paths):
        raise ProjectWorkflowError("source_names must contain one value per CSV file")
    datasets = [import_csv(path, options=parse_options) for path in paths]
    if source_names is not None:
        datasets = [
            _with_source_name(dataset, source_name)
            for dataset, source_name in zip(datasets, source_names, strict=True)
        ]
    series = [
        dataset_to_time_series(
            dataset,
            time_column_name=time_column,
            value_column_name=value_column,
            label=label,
            unit=unit,
            unit_metadata=unit_metadata,
            source=f"csv:{path.resolve()}",
            reject_duplicate_timestamps=True,
        )
        for dataset, path, label in zip(datasets, paths, resolved_labels, strict=True)
    ]
    selection = ProjectSelection(
        input_format="single",
        time_column=time_column,
        value_columns=[value_column],
        series_labels=resolved_labels,
        unit=unit,
    )
    return _new_project(
        title=title,
        source_type="csv-files",
        locators=[str(path.resolve()) for path in paths],
        datasets=datasets,
        selection=selection,
        series=series,
        max_candidates=max_candidates,
    )


def create_table_project(
    *,
    text: str,
    locator: str,
    title: str,
    input_format: str,
    time_column: str | None,
    category_column: str | None,
    value_columns: list[str],
    series_labels: list[str] | None,
    unit: SeriesUnit,
    unit_metadata: UnitMetadata | None = None,
    max_candidates: int = 12,
    parse_options: TableParseOptions | None = None,
) -> ProjectSpec:
    """Parse an explicit pasted-table shape into a project snapshot."""
    dataset = parse_pasted_table(text, title=title, options=parse_options)
    selection = ProjectSelection(
        input_format=input_format,
        time_column=time_column,
        category_column=category_column,
        value_columns=value_columns,
        series_labels=series_labels or [],
        unit=unit,
    )
    series = _series_from_dataset(dataset, selection, unit_metadata=unit_metadata)
    return _new_project(
        title=title,
        source_type="table",
        locators=[locator],
        datasets=[dataset],
        selection=selection,
        series=series,
        max_candidates=max_candidates,
    )


async def create_polymarket_project(
    *,
    url: str,
    title: str | None,
    markets: str = "all",
    market_ids: list[str] | None = None,
    outcome: str,
    start: datetime,
    end: datetime,
    max_candidates: int = 12,
    client: PolymarketClient | None = None,
) -> ProjectSpec:
    """Fetch selected Polymarket outcomes into Dataset and series snapshots."""
    requested_outcomes = _parse_outcomes(outcome)
    slug = extract_polymarket_slug(url)
    resolved_client = client or PolymarketClient()
    event = await resolved_client.resolve_event(slug)
    selected_markets = _select_event_markets(event, markets, market_ids=market_ids)
    datasets: list[Dataset] = []
    series: list[TimeSeries] = []
    semantic_markets: list[dict[str, object]] = []
    skipped: list[str] = []
    for market in selected_markets:
        for requested_outcome in requested_outcomes:
            matching = next(
                (
                    item
                    for item in market.outcomes
                    if item.label.casefold() == requested_outcome
                ),
                None,
            )
            if matching is None:
                skipped.append(f"{market.title} - {requested_outcome}")
                continue
            label = f"{market.title} - {matching.label}"
            try:
                fetched = await resolved_client.fetch_price_history(
                    token_id=matching.token_id,
                    start=start,
                    end=end,
                    label=label,
                )
                normalized = normalize_price_series(fetched).model_copy(
                    update={
                        "source": f"polymarket:{market.slug}:{matching.token_id}",
                        "label": label,
                    }
                )
            except (InvalidPolymarketResponseError, ValueError):
                skipped.append(label)
                continue
            dataset = _dataset_from_series(normalized, locator=url)
            datasets.append(dataset)
            semantic_markets.append(
                {
                    "market_id": market.slug,
                    "question": market.title,
                    "outcome": matching.label,
                    "series_id": normalized.source,
                }
            )
            series.append(
                dataset_to_time_series(
                    dataset,
                    time_column_name="timestamp",
                    value_column_name="value",
                    label=label,
                    unit="probability",
                    source=normalized.source,
                    reject_duplicate_timestamps=True,
                )
            )
    if not series:
        raise ProjectWorkflowError("No selected Polymarket outcomes had usable history")
    selection = ProjectSelection(
        input_format="single",
        time_column="timestamp",
        value_columns=["value"],
        series_labels=[item.label for item in series],
        unit="probability",
    )
    project = _new_project(
        title=title or event.title,
        source_type="polymarket",
        locators=[url],
        datasets=datasets,
        selection=selection,
        series=series,
        max_candidates=max_candidates,
    )
    options = {
        "market_ids": [market.slug for market in selected_markets],
        "outcome": outcome,
        "start": start.isoformat(),
        "end": end.isoformat(),
        "skipped": skipped,
        "polymarket_context": {
            "event_title": event.title,
            "event_description": event.description,
            "markets": semantic_markets,
        },
    }
    return project.model_copy(
        update={"sources": [project.sources[0].model_copy(update={"options": options})]}
    )


async def preview_polymarket_event(
    *,
    url: str,
    client: PolymarketClient | None = None,
    history_start: datetime = datetime(2000, 1, 1, tzinfo=UTC),
    history_end: datetime | None = None,
    market_ids: list[str] | None = None,
    outcome: str | None = None,
) -> PolymarketEventPreview:
    """Resolve an event and verify actual history availability for every outcome.

    The CLOB history endpoint is the source of truth for availability; event metadata
    alone can contain outcomes without any observed prices.
    """
    slug = extract_polymarket_slug(url)
    resolved_client = client or PolymarketClient()
    event = await resolved_client.resolve_event(slug)
    end = history_end or datetime.now(UTC)
    if end <= history_start:
        raise ProjectWorkflowError("Polymarket preview history range is invalid")

    selected_markets = _select_event_markets(
        event,
        "all",
        market_ids=market_ids,
    )
    requested_outcomes = _parse_outcomes(outcome) if outcome is not None else None
    markets: list[PolymarketMarketAvailability] = []
    for market in selected_markets:
        discovery_start = max(
            history_start,
            market.history_start or event.history_start or history_start,
        )
        outcomes: list[PolymarketOutcomeAvailability] = []
        market_outcomes = (
            [
                item
                for item in market.outcomes
                if item.label.casefold() in requested_outcomes
            ]
            if requested_outcomes is not None
            else market.outcomes
        )
        for outcome_item in market_outcomes:
            try:
                series = await resolved_client.fetch_price_history(
                    token_id=outcome_item.token_id,
                    start=discovery_start,
                    end=end,
                    label=f"{market.title} - {outcome_item.label}",
                )
                normalized = normalize_price_series(series)
                outcomes.append(
                    PolymarketOutcomeAvailability(
                        outcome_id=outcome_item.token_id,
                        label=outcome_item.label,
                        enabled=True,
                        earliest_timestamp=normalized.points[0].timestamp,
                        latest_timestamp=normalized.points[-1].timestamp,
                    )
                )
            except (
                InvalidPolymarketResponseError,
                PolymarketApiError,
                ValueError,
            ) as error:
                outcomes.append(
                    PolymarketOutcomeAvailability(
                        outcome_id=outcome_item.token_id,
                        label=outcome_item.label,
                        enabled=False,
                        disable_reason=_availability_error_message(error),
                    )
                )
        enabled = any(item.enabled for item in outcomes)
        markets.append(
            PolymarketMarketAvailability(
                market_id=market.slug,
                label=market.title,
                outcomes=outcomes,
                enabled=enabled,
                disable_reason=(
                    None if enabled else "No outcome has usable price history."
                ),
            )
        )
    return PolymarketEventPreview(
        event_id=event.slug,
        event_title=event.title,
        url=url,
        markets=markets,
    )


def shared_polymarket_time_range(
    preview: PolymarketEventPreview,
    *,
    market_ids: list[str],
    outcome: str,
) -> tuple[datetime, datetime]:
    """Return the exact observed-history intersection for selected outcomes."""
    if not market_ids:
        raise ProjectWorkflowError("Select at least one market")
    if len(market_ids) > MAX_POLYMARKET_MARKETS:
        raise ProjectWorkflowError(
            f"Select at most {MAX_POLYMARKET_MARKETS} Polymarket markets"
        )
    requested_outcomes = _parse_outcomes(outcome)
    markets_by_id = {market.market_id: market for market in preview.markets}
    missing = [market_id for market_id in market_ids if market_id not in markets_by_id]
    if missing:
        raise ProjectWorkflowError("Selected market is no longer part of this event")

    selected: list[PolymarketOutcomeAvailability] = []
    conflicts: list[str] = []
    for market_id in market_ids:
        market = markets_by_id[market_id]
        outcomes = {item.label.casefold(): item for item in market.outcomes}
        for requested in requested_outcomes:
            item = outcomes.get(requested)
            if item is None:
                conflicts.append(f"{market.label} does not offer {requested.title()}")
            elif not item.enabled:
                conflicts.append(
                    f"{market.label} - {item.label}: {item.disable_reason}"
                )
            else:
                selected.append(item)
    if conflicts:
        raise ProjectWorkflowError("; ".join(conflicts))
    if not selected:
        raise ProjectWorkflowError("Selected markets have no usable price history")
    start = max(item.earliest_timestamp for item in selected if item.earliest_timestamp)
    end = min(item.latest_timestamp for item in selected if item.latest_timestamp)
    if start >= end:
        raise ProjectWorkflowError(
            "Selected markets do not share an overlapping usable time range"
        )
    return start, end


def recommend_charts(project: ProjectSpec) -> ProjectSpec:
    """Deterministically rank line, bar, pie, and donut compatibility."""
    recommendations = _chart_recommendations(project)
    if recommendations == project.chart_recommendations:
        return project
    return project.model_copy(
        update={
            "chart_recommendations": recommendations,
            "updated_at": utc_now(),
        }
    )


def set_project_chart(
    project: ProjectSpec, chart_type: ProjectChartType
) -> ProjectSpec:
    """Set one user-selected compatible chart without rerunning analysis."""
    recommendations = _chart_recommendations(project)
    selected = next(
        (item for item in recommendations if item.chart_type == chart_type), None
    )
    if selected is None or not selected.compatible:
        reason = selected.reason if selected is not None else "not recommended"
        raise ProjectWorkflowError(f"Chart type {chart_type} is incompatible: {reason}")
    if chart_type == "line":
        chart_spec = ChartSpec.for_time_series(
            project.selected_series,
            title=project.title,
            movements=project.movement_candidates,
        )
    elif project.selected_series:
        timeline = align_category_time_series(project.selected_series)
        resolved_type = (
            chart_type
            if chart_type in {"pie", "donut"}
            else _bar_orientation(project.selected_series)
        )
        chart_spec = ChartSpec.for_category_time_series(
            project.selected_series,
            timeline,
            chart_type=resolved_type,
            title=project.title,
            movements=project.movement_candidates,
        )
    else:
        dataset = project.datasets[0]
        category = project.selection.category_column
        value = project.selection.value_columns[0]
        if category is None:
            raise ProjectWorkflowError("Static chart selection lacks a category column")
        if chart_type == "bar":
            chart_spec = ChartSpec.for_bar_chart(
                dataset,
                category_field=category,
                measure_field=value,
                title=project.title,
                unit=project.selection.unit,
            )
        else:
            chart_spec = ChartSpec.for_pie_chart(
                dataset,
                category_field=category,
                measure_field=value,
                title=project.title,
                unit=project.selection.unit,
                donut=chart_type == "donut",
            )
    return project.model_copy(
        update={
            "chart_recommendations": recommendations,
            "chart_spec": chart_spec,
            "updated_at": utc_now(),
        }
    )


def select_project_series(project: ProjectSpec, series_ids: list[str]) -> ProjectSpec:
    """Select explicit series and safely rebuild every dependent project choice.

    A changed series set invalidates a selected chart and generated wording. Saved
    highlights that no longer reference a selected series are removed; remaining
    highlight facts continue to refer to exact source observations.
    """
    if not series_ids:
        raise ProjectWorkflowError("Select at least one series")
    if len(series_ids) != len(set(series_ids)):
        raise ProjectWorkflowError("Selected series IDs must be unique")
    available = {item.source: item for item in project.selected_series}
    unknown = set(series_ids) - set(available)
    if unknown:
        raise ProjectWorkflowError(
            f"Selected series were not found: {', '.join(sorted(unknown))}"
        )
    selected = [available[identifier] for identifier in series_ids]
    if any(
        item.presentation_override is not None
        and set(item.presentation_override.series_ids) - set(series_ids)
        for item in [
            *project.highlights,
            *project.research_highlights,
            *project.custom_highlights,
        ]
    ):
        raise ProjectWorkflowError(
            "Edit affected series on adjusted highlights before excluding those series"
        )
    if any(
        item.presentation_override is not None and item.series_id not in series_ids
        for item in project.highlights
    ):
        raise ProjectWorkflowError(
            "Remove adjusted movement highlights before excluding their original series"
        )
    if any(
        item.series_id is not None and item.series_id not in series_ids
        for item in project.custom_highlights
    ):
        raise ProjectWorkflowError(
            "Edit or remove custom highlights for excluded series before continuing"
        )
    highlights = [
        item for item in project.highlights if item.series_id in set(series_ids)
    ]
    highlight_ids = {item.id for item in highlights}
    primary = (
        project.primary_highlight_id
        if project.primary_highlight_id in highlight_ids
        else None
    )
    # A chart and generated wording depend on the former series set.
    updated = project.model_copy(
        update={
            "selected_series": selected,
            "chart_spec": None,
            "movement_candidates": _detect_project_movements(
                selected, max_candidates=12
            ),
            "highlights": highlights,
            "primary_highlight_id": primary,
            "highlight_timeline": [],
            "generated_text": [],
            "research_results": [
                item
                for item in project.research_results
                if item.highlight_id in highlight_ids
            ],
            "updated_at": utc_now(),
        }
    )
    from datareel.project_highlights import plan_highlight_schedule

    timeline, warnings = plan_highlight_schedule(updated)
    return updated.model_copy(
        update={
            "chart_recommendations": _chart_recommendations(updated),
            "highlight_timeline": timeline,
            "highlight_schedule_warnings": warnings,
        }
    )


def set_project_design(
    project: ProjectSpec,
    profile_name: str | None = None,
    *,
    apply_template_typography: bool = False,
    aspect_ratio: str | None = None,
    video_short_edge: int | None = None,
    video_duration_seconds: float | None = None,
    fps: int | None = None,
    line_animation_mode: str | None = None,
    dynamic_axis_scaling: bool | None = None,
    axis_minimum: float | None | object = _UNSET_DATA_SCALE,
    follow_threshold: float | None = None,
    show_grid: bool | None = None,
    show_axis_titles: bool | None = None,
    chart_title: str | None = None,
    show_chart_title: bool | None = None,
    background_color: str | None = None,
    time_axis_mode: TimeAxisMode | None = None,
    background_gradient: BackgroundGradient | None | object = _UNSET_DATA_SCALE,
    background_image: BackgroundImage | None | object = _UNSET_DATA_SCALE,
    font_family: str | None = None,
    text_weight: int | None = None,
    title_size: float | None = None,
    title_color: str | None = None,
    title_weight: int | None = None,
    title_stroke_size: float | None = None,
    title_stroke_color: str | None = None,
    transparent_background: bool | None = None,
    axis_label_size: float | None = None,
    axis_title_size: float | None = None,
    axis_label_color: str | None = None,
    show_highlight_details: bool | None = None,
    highlight_enabled: bool | None = None,
    highlight_text_placement: str | None = None,
    highlight_opacity: float | None = None,
    highlight_zone_color: str | None = None,
    highlight_text_color: str | None = None,
    non_highlighted_opacity: float | None = None,
    highlight_fade_in_seconds: float | None = None,
    highlight_fade_out_seconds: float | None = None,
    highlight_minimum_hold_seconds: float | None = None,
    highlight_animation_seconds: float | None = None,
    series_colors: dict[str, str] | None = None,
    series_labels: dict[str, str] | None = None,
    series_icons: dict[str, SeriesIcon | None] | None = None,
    line_thickness: float | None = None,
    line_label_size: float | None = None,
    line_label_color_mode: str | None = None,
    line_label_color: str | None = None,
    bar_corner_radius: float | None = None,
    bar_orientation: str | None = None,
    show_bar_axes: bool | None = None,
    bar_race_enabled: bool | None = None,
    bar_race_top_n: int | None = None,
    pie_spacing: float | None = None,
    donut_inner_radius: float | None = None,
    data_scale_start: float | None | object = _UNSET_DATA_SCALE,
    decimal_places: str | int | None = None,
    custom_prefix: str | None = None,
    custom_suffix: str | None = None,
) -> ProjectSpec:
    """Persist presentation-only settings without changing verified facts."""
    design = project.design_profile
    if axis_minimum is not _UNSET_DATA_SCALE:
        design = design.model_copy(update={"axis_minimum": axis_minimum})
    if profile_name:
        template = built_in_design_profile(profile_name)
        design = design.model_copy(
            update={
                **{key: getattr(template, key) for key in (
                    "name", "background", "foreground", "accent", "muted",
                    "spacing", "highlight_style",
                )},
                "axis_label_color": (
                    template.foreground if design.axis_label_color == design.foreground
                    else design.axis_label_color
                ),
                **({key: getattr(template, key) for key in (
                    "font_family", "text_weight", "title_weight", "title_size",
                    "line_thickness", "line_label_size", "bar_corner_radius",
                )} if apply_template_typography else {}),
            }
        )
    styles = dict(design.series_styles)
    if series_colors:
        for series_id, color in series_colors.items():
            current = styles.get(series_id)
            styles[series_id] = (
                current.model_copy(update={"color": color})
                if current is not None
                else {"color": color}
            )
    if series_labels:
        for series_id, display_name in series_labels.items():
            normalized = display_name.replace("\\n", "\n").strip()
            if not normalized:
                raise ProjectWorkflowError("Series display names must not be blank")
            current = styles.get(series_id)
            styles[series_id] = (
                current.model_copy(update={"display_name": normalized})
                if current is not None
                else {"display_name": normalized}
            )
    if series_icons:
        from datareel.project import SeriesStyle

        selected_ids = {series.source for series in project.selected_series}
        for series_id, icon in series_icons.items():
            if series_id not in selected_ids:
                raise ProjectWorkflowError("Choose a series in this project")
            style = SeriesStyle.model_validate(styles.get(series_id, {}))
            styles[series_id] = style.model_copy(update={"icon": icon})
    if styles:
        from datareel.project import SeriesStyle

        styles = {
            series_id: (
                style
                if isinstance(style, SeriesStyle)
                else SeriesStyle.model_validate(style)
            )
            for series_id, style in styles.items()
        }
    dimensions = {
        "9:16": (1080, 1920),
        "16:9": (1920, 1080),
        "1:1": (1080, 1080),
        "4:5": (1080, 1350),
    }
    export = project.export_settings
    if aspect_ratio is not None or video_short_edge is not None:
        ratio = aspect_ratio or export.aspect_ratio
        width, height = dimensions[ratio]
        edge = video_short_edge or min(export.width, export.height)
        scale = edge / min(width, height)
        width, height = (round(size * scale / 2) * 2 for size in (width, height))
        export = export.model_copy(
            update={"aspect_ratio": ratio, "width": width, "height": height}
        )
    export = export.model_copy(
        update={
            "video_duration_seconds": (
                export.video_duration_seconds
                if video_duration_seconds is None else video_duration_seconds
            ),
            "fps": fps or export.fps,
        }
    )
    design = design.model_copy(
        update={
            "video_duration_seconds": export.video_duration_seconds,
            "line_animation_mode": (line_animation_mode or design.line_animation_mode),
            "dynamic_axis_scaling": (
                design.dynamic_axis_scaling
                if dynamic_axis_scaling is None
                else dynamic_axis_scaling
            ),
            "follow_threshold": (
                design.follow_threshold
                if follow_threshold is None
                else follow_threshold
            ),
            "show_grid": design.show_grid if show_grid is None else show_grid,
            "show_axis_titles": (
                design.show_axis_titles
                if show_axis_titles is None
                else show_axis_titles
            ),
            "chart_title": design.chart_title if chart_title is None else chart_title,
            "show_chart_title": (
                design.show_chart_title
                if show_chart_title is None
                else show_chart_title
            ),
            "background": background_color or design.background,
            "time_axis_mode": time_axis_mode or design.time_axis_mode,
            "background_gradient": (
                design.background_gradient if background_gradient is _UNSET_DATA_SCALE
                else background_gradient
            ),
            "background_image": (
                design.background_image if background_image is _UNSET_DATA_SCALE
                else background_image
            ),
            "font_family": font_family or design.font_family,
            "text_weight": design.text_weight if text_weight is None else text_weight,
            "title_size": design.title_size if title_size is None else title_size,
            "title_color": title_color or design.title_color,
            "title_weight": (
                design.title_weight if title_weight is None else title_weight
            ),
            "title_stroke_size": (
                design.title_stroke_size
                if title_stroke_size is None
                else title_stroke_size
            ),
            "title_stroke_color": title_stroke_color or design.title_stroke_color,
            "transparent_background": (
                design.transparent_background
                if transparent_background is None
                else transparent_background
            ),
            "axis_label_size": (
                design.axis_label_size if axis_label_size is None else axis_label_size
            ),
            "axis_title_size": (
                design.axis_title_size if axis_title_size is None else axis_title_size
            ),
            "axis_label_color": axis_label_color or design.axis_label_color,
            "show_highlight_details": (
                design.show_highlight_details
                if show_highlight_details is None
                else show_highlight_details
            ),
            "highlight_visuals": design.highlight_visuals.model_copy(
                update={
                    "enabled": design.highlight_visuals.enabled
                    if highlight_enabled is None
                    else highlight_enabled,
                    "text_placement": design.highlight_visuals.text_placement
                    if highlight_text_placement is None
                    else highlight_text_placement,
                    "highlight_opacity": design.highlight_visuals.highlight_opacity
                    if highlight_opacity is None
                    else highlight_opacity,
                    "zone_color": design.highlight_visuals.zone_color
                    if highlight_zone_color is None
                    else highlight_zone_color,
                    "text_color": design.highlight_visuals.text_color
                    if highlight_text_color is None
                    else highlight_text_color,
                    "non_highlighted_opacity": (
                        design.highlight_visuals.non_highlighted_opacity
                        if non_highlighted_opacity is None
                        else non_highlighted_opacity
                    ),
                    "show_technical_details": (
                        design.highlight_visuals.show_technical_details
                        if show_highlight_details is None
                        else show_highlight_details
                    ),
                    "fade_in_seconds": design.highlight_visuals.fade_in_seconds
                    if highlight_fade_in_seconds is None
                    else highlight_fade_in_seconds,
                    "fade_out_seconds": design.highlight_visuals.fade_out_seconds
                    if highlight_fade_out_seconds is None
                    else highlight_fade_out_seconds,
                    "minimum_hold_seconds": (
                        design.highlight_visuals.minimum_hold_seconds
                        if highlight_minimum_hold_seconds is None
                        else highlight_minimum_hold_seconds
                    ),
                    "animation_duration_seconds": (
                        design.highlight_visuals.animation_duration_seconds
                        if highlight_animation_seconds is None
                        else highlight_animation_seconds
                    ),
                }
            ),
            "bar_orientation": (
                design.bar_orientation if bar_orientation is None else bar_orientation
            ),
            "series_styles": styles,
            "line_thickness": (
                design.line_thickness if line_thickness is None else line_thickness
            ),
            "line_label_size": (
                design.line_label_size if line_label_size is None else line_label_size
            ),
            "line_label_color_mode": (
                design.line_label_color_mode
                if line_label_color_mode is None
                else line_label_color_mode
            ),
            "line_label_color": line_label_color or design.line_label_color,
            "bar_corner_radius": (
                design.bar_corner_radius
                if bar_corner_radius is None
                else bar_corner_radius
            ),
            "show_bar_axes": (
                design.show_bar_axes if show_bar_axes is None else show_bar_axes
            ),
            "bar_race_enabled": (
                design.bar_race_enabled
                if bar_race_enabled is None
                else bar_race_enabled
            ),
            "bar_race_top_n": (
                design.bar_race_top_n if bar_race_top_n is None else bar_race_top_n
            ),
            "pie_spacing": design.pie_spacing if pie_spacing is None else pie_spacing,
            "donut_inner_radius": (
                design.donut_inner_radius
                if donut_inner_radius is None
                else donut_inner_radius
            ),
            "data_scale_start": (
                design.data_scale_start
                if data_scale_start is _UNSET_DATA_SCALE
                else data_scale_start
            ),
            "value_format": design.value_format.model_copy(
                update={
                    "decimal_places": (
                        design.value_format.decimal_places
                        if decimal_places is None
                        else decimal_places
                    ),
                    "custom_prefix": (
                        design.value_format.custom_prefix
                        if custom_prefix is None
                        else custom_prefix
                    ),
                    "custom_suffix": (
                        design.value_format.custom_suffix
                        if custom_suffix is None
                        else custom_suffix
                    ),
                }
            ),
        }
    )
    design = type(design).model_validate(design.model_dump())
    export = type(export).model_validate(export.model_dump())
    updated = project.model_copy(
        update={
            "design_profile": design,
            "export_settings": export,
            "highlight_timeline": [],
            "highlight_schedule_warnings": [],
            "updated_at": utc_now(),
        }
    )
    if bar_orientation is not None and updated.chart_spec is not None:
        if updated.chart_spec.chart_type not in {"vertical_bar", "horizontal_bar"}:
            raise ProjectWorkflowError(
                "bar orientation is only available for bar charts"
            )
        updated = updated.model_copy(
            update={
                "chart_spec": updated.chart_spec.model_copy(
                    update={
                        "chart_type": (
                            "horizontal_bar"
                            if bar_orientation == "horizontal"
                            else "vertical_bar"
                        )
                    }
                )
            }
        )
    if bar_race_enabled and updated.chart_spec is not None:
        if updated.chart_spec.chart_type not in {"vertical_bar", "horizontal_bar"}:
            raise ProjectWorkflowError(
                "bar chart race is only available for bar charts"
            )
        if not updated.chart_spec.category_timeline:
            raise ProjectWorkflowError("bar chart race requires temporal category data")
    try:
        project_for_presentation(updated)
        if updated.design_profile.axis_minimum is not None or (
            series_icons is not None and updated.chart_spec is not None
        ):
            from datareel.visual_spec import resolve_chart_visual

            resolve_chart_visual(
                project_for_presentation(updated), include_background_image=False
            )
    except ValueError as exc:
        raise ProjectWorkflowError(str(exc)) from exc
    from datareel.project_highlights import plan_highlight_schedule

    timeline, warnings = plan_highlight_schedule(updated)
    return updated.model_copy(
        update={"highlight_timeline": timeline, "highlight_schedule_warnings": warnings}
    )


def copy_project_design(
    target: ProjectSpec, source: ProjectSpec, *, include_video_settings: bool = False
) -> ProjectSpec:
    """Copy portable presentation settings without linking the two projects."""
    if target.project_id == source.project_id:
        raise ProjectWorkflowError("Choose a different project to copy from")
    original = target.design_profile
    source_style = source.design_profile
    portable = set(
        "name background foreground accent muted font_family text_weight title_size "
        "title_color title_weight title_stroke_size title_stroke_color "
        "transparent_background background_gradient title_placement legend_placement "
        "highlight_style spacing show_chart_title show_grid show_axis_titles "
        "axis_label_size axis_title_size axis_label_color line_animation_mode "
        "dynamic_axis_scaling follow_threshold highlight_visuals line_thickness "
        "line_label_size line_label_color_mode line_label_color bar_corner_radius "
        "show_bar_axes bar_race_top_n pie_spacing donut_inner_radius".split()
    )

    def color_targets(project: ProjectSpec) -> list[str]:
        if project.selected_series:
            return [series.source for series in project.selected_series]
        chart = project.chart_spec
        if chart is None:
            return []
        return [item.category for item in chart.bar_data or chart.slice_data]

    styles = dict(original.series_styles)
    for old, new in zip(color_targets(source), color_targets(target), strict=False):
        old_style = source_style.series_styles.get(old)
        new_style = styles.get(new)
        if old_style is not None and old_style.color is not None:
            styles[new] = (new_style or SeriesStyle()).model_copy(
                update={"color": old_style.color}
            )
        elif new_style is not None and new_style.color is not None:
            styles[new] = new_style.model_copy(update={"color": None})

    update = {field: getattr(source_style, field) for field in portable}
    bars = {"horizontal_bar", "vertical_bar"}
    if (
        source.chart_spec and source.chart_spec.chart_type in bars
        and target.chart_spec and target.chart_spec.chart_type in bars
        and target.chart_spec.category_timeline
    ):
        update["bar_race_enabled"] = source_style.bar_race_enabled
    design = original.model_copy(update={
        **update,
        "series_styles": styles,
        "value_format": original.value_format.model_copy(
            update={"decimal_places": source_style.value_format.decimal_places}
        ),
    })
    video_fields = ("aspect_ratio", "width", "height", "fps", "video_duration_seconds")
    export = target.export_settings
    if include_video_settings:
        export = export.model_copy(update={
            field: getattr(source.export_settings, field) for field in video_fields
        })
    if design == original and export == target.export_settings:
        return target
    updated = set_project_design(
        target.model_copy(update={"design_profile": design, "export_settings": export})
    )
    if updated.chart_spec is not None:
        from datareel.visual_spec import resolve_chart_visual

        resolve_chart_visual(updated, include_background_image=False)
    return updated


def set_project_ai_context(project: ProjectSpec, ai_context: str | None) -> ProjectSpec:
    """Persist one optional user-confirmed semantic description project-wide."""
    normalized = " ".join(ai_context.split()) if ai_context is not None else None
    if normalized and len(normalized) > 300:
        raise ProjectWorkflowError("AI context must contain at most 300 characters")
    return project.model_copy(
        update={"ai_context": normalized or None, "updated_at": utc_now()}
    )


def _new_project(
    *,
    title: str,
    source_type: str,
    locators: list[str],
    datasets: list[Dataset],
    selection: ProjectSelection,
    series: list[TimeSeries],
    max_candidates: int,
) -> ProjectSpec:
    now = utc_now()
    datasets = [_with_quality_report(dataset) for dataset in datasets]
    # Sources may use opaque column identifiers as labels. Keep the source ID for
    # joins, but persist a readable presentation label for every downstream view.
    series = [
        item.model_copy(update={"label": _presentation_series_label(item.label)})
        for item in series
    ]
    movements = _detect_project_movements(series, max_candidates=max_candidates)
    digest = hashlib.sha256(
        json.dumps(
            [dataset.model_dump(mode="json", by_alias=True) for dataset in datasets],
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()
    sources = [
        ProjectSourceReference(
            type=source_type,
            locator=locator,
            snapshot_hash=digest,
            imported_at=now,
        )
        for locator in locators
    ]
    return ProjectSpec(
        project_id=str(uuid4()),
        title=title,
        sources=sources,
        datasets=datasets,
        table_interpretations=[interpret_table(dataset) for dataset in datasets],
        selection=selection,
        selected_series=series,
        movement_candidates=movements,
        design_profile=built_in_design_profile(),
        export_settings=ExportSettings(video_duration_seconds=30),
        provenance=ProjectProvenance(datareel_version="0.1.0"),
        created_at=now,
        updated_at=now,
    )


def _with_quality_report(dataset: Dataset) -> Dataset:
    existing = {finding.id: finding for finding in dataset.quality_findings}
    for finding in analyze_dataset_quality(dataset):
        existing.setdefault(finding.id, finding)
    return dataset.model_copy(update={"quality_findings": list(existing.values())})


def _with_source_name(dataset: Dataset, source_name: str) -> Dataset:
    """Restore user-facing source metadata after importing a staged upload."""
    return dataset.model_copy(
        update={
            "title": Path(source_name).stem,
            "source": dataset.source.model_copy(update={"name": source_name}),
        }
    )


def _series_from_dataset(
    dataset: Dataset,
    selection: ProjectSelection,
    *,
    unit_metadata: UnitMetadata | None,
) -> list[TimeSeries]:
    if selection.input_format == "static":
        return []
    if selection.time_column is None:
        raise ProjectWorkflowError("Temporal selections require --time-column")
    if selection.input_format == "wide":
        series = dataset_to_wide_time_series(
            dataset,
            time_column_name=selection.time_column,
            value_column_names=selection.value_columns,
            unit=selection.unit,
            unit_metadata=unit_metadata,
        )
        if selection.series_labels:
            if len(selection.series_labels) != len(series):
                raise ProjectWorkflowError(
                    "series labels must match selected wide value columns"
                )
            series = [
                item.model_copy(update={"label": label})
                for item, label in zip(series, selection.series_labels, strict=True)
            ]
        return series
    if selection.input_format == "long":
        if selection.category_column is None:
            raise ProjectWorkflowError("Long format requires --category-column")
        return dataset_to_long_time_series(
            dataset,
            time_column_name=selection.time_column,
            category_column_name=selection.category_column,
            value_column_name=selection.value_columns[0],
            unit=selection.unit,
            unit_metadata=unit_metadata,
        )
    label = selection.series_labels[0] if selection.series_labels else dataset.title
    return [
        dataset_to_time_series(
            dataset,
            time_column_name=selection.time_column,
            value_column_name=selection.value_columns[0],
            label=label or selection.value_columns[0],
            unit=selection.unit,
            unit_metadata=unit_metadata,
            reject_duplicate_timestamps=True,
        )
    ]


def _detect_project_movements(
    series: list[TimeSeries], *, max_candidates: int
) -> list[Movement]:
    candidates: list[Movement] = []
    for item in series:
        values = [point.value for point in item.points]
        value_range = max(values) - min(values)
        if value_range <= 0:
            continue
        configuration = MovementDetectionConfiguration(
            noise_tolerance=value_range * 0.01,
            minimum_movement_size=value_range * 0.05,
            max_results=max_candidates,
        )
        candidates.extend(
            movement.model_copy(
                update={
                    "id": f"{item.source}:{movement.id}",
                    "series_id": item.source,
                }
            )
            for movement in detect_movements(item, configuration)
        )
    candidates.sort(
        key=lambda item: (
            -item.score,
            -item.absolute_change,
            item.start_timestamp,
            item.end_timestamp,
            item.id,
        )
    )
    return candidates[:max_candidates]


def _chart_recommendations(project: ProjectSpec) -> list[ChartRecommendation]:
    temporal = bool(project.selected_series)
    category_count = _category_count(project)
    values = _category_values(project)
    has_negative = any(value < 0 for value in values)
    positive_total = bool(values) and sum(values) > 0
    part_to_whole = 2 <= category_count <= 8 and not has_negative and positive_total
    multi_category = category_count >= 2
    recommendations = [
        ChartRecommendation(
            chart_type="line",
            compatible=temporal,
            score=0.98 if temporal else 0.0,
            reason=(
                "Verified timestamps and numeric series support change over time."
                if temporal
                else "A line chart requires selected timestamped series."
            ),
        ),
        ChartRecommendation(
            chart_type="bar",
            compatible=multi_category,
            score=0.86 if multi_category else 0.0,
            reason=(
                "Multiple categories support direct value comparison."
                if multi_category
                else "Bar charts need at least two categories or value series. "
                "Use Line to show a single series over time."
            ),
            warnings=(
                ["Temporal bars use deterministic carry-forward alignment."]
                if temporal and multi_category
                else []
            ),
        ),
    ]
    pie_reason = (
        "Values are finite, non-negative, and have a positive total."
        if part_to_whole
        else "Pie and donut require 2-8 non-negative values with a positive total."
    )
    pie_warnings = []
    if part_to_whole and temporal:
        pie_warnings.append(
            "Confirm the series represent meaningful parts of one whole at each time."
        )
    if has_negative:
        pie_warnings.append(
            "Negative values are incompatible with part-to-whole charts."
        )
    for chart_type, score in (("pie", 0.72), ("donut", 0.70)):
        recommendations.append(
            ChartRecommendation(
                chart_type=chart_type,
                compatible=part_to_whole,
                score=score if part_to_whole else 0.0,
                reason=pie_reason,
                warnings=pie_warnings,
            )
        )
    return sorted(recommendations, key=lambda item: (-item.score, item.chart_type))


def _category_count(project: ProjectSpec) -> int:
    if project.selected_series:
        return len(project.selected_series)
    dataset = project.datasets[0]
    category_name = project.selection.category_column
    column = next(
        (item for item in dataset.columns if item.name == category_name), None
    )
    if column is None:
        return 0
    return len(
        {
            row.values[column.id].raw
            for row in dataset.rows
            if row.values[column.id].state == "valid"
        }
    )


def _category_values(project: ProjectSpec) -> list[float]:
    if project.selected_series:
        return [item.points[-1].value for item in project.selected_series]
    dataset = project.datasets[0]
    value_name = project.selection.value_columns[0]
    column = next((item for item in dataset.columns if item.name == value_name), None)
    if column is None:
        return []
    values = [
        row.values[column.id].value
        for row in dataset.rows
        if row.values[column.id].state == "valid"
    ]
    return [float(value) for value in values if isinstance(value, (int, float))]


def _bar_orientation(series: list[TimeSeries]) -> str:
    """Use the readable ranking layout by default for temporal categories.

    Vertical bars remain available through the explicit ChartSpec orientation;
    this only selects the default for the guided temporal workflow.
    """
    del series
    return "horizontal_bar"


def _presentation_series_label(label: str) -> str:
    """Turn a source-shaped label into presentation text without changing IDs."""
    normalized = label.strip()
    normalized = re.sub(r"^\d{1,6}[-_]+", "", normalized)
    normalized = normalized.replace("_", " ").replace("-", " ")
    normalized = re.sub(r"\s+", " ", normalized).strip()
    if not normalized:
        return "Series"
    return normalized.title() if normalized.casefold() == normalized else normalized


def _dataset_from_series(series: TimeSeries, *, locator: str) -> Dataset:
    dataset_id = "polymarket-" + hashlib.sha256(series.source.encode()).hexdigest()[:16]
    return Dataset(
        dataset_id=dataset_id,
        title=series.label,
        source=SourceMetadata(type="polymarket", name=series.label, locator=locator),
        columns=[
            Column(id="timestamp", name="timestamp", primitive_type="datetime"),
            Column(id="value", name="value", primitive_type="number"),
        ],
        rows=[
            DataRow(
                id=f"row-{index + 1}",
                values={
                    "timestamp": Cell(
                        raw=point.timestamp.isoformat(),
                        value=point.timestamp.astimezone(UTC).isoformat(),
                        state="valid",
                    ),
                    "value": Cell(
                        raw=str(point.value), value=point.value, state="valid"
                    ),
                },
            )
            for index, point in enumerate(series.points)
        ],
    )


def _select_event_markets(
    event: EventInfo, selection: str, *, market_ids: list[str] | None = None
) -> list[MarketInfo]:
    available = top_probability_markets(event)
    if market_ids is not None:
        if len(market_ids) > MAX_POLYMARKET_MARKETS:
            raise ProjectWorkflowError(
                f"Select at most {MAX_POLYMARKET_MARKETS} Polymarket markets"
            )
        by_id = {market.slug: market for market in available}
        missing_ids = [market_id for market_id in market_ids if market_id not in by_id]
        if missing_ids:
            event_ids = {market.slug for market in event.markets}
            outside_top = [
                market_id for market_id in missing_ids if market_id in event_ids
            ]
            if outside_top:
                raise ProjectWorkflowError(
                    "Selected markets are outside the current top 10 by Yes "
                    f"probability: {', '.join(outside_top)}"
                )
            raise ProjectWorkflowError(
                "Selected market IDs are no longer part of this event: "
                f"{', '.join(missing_ids)}"
            )
        return [by_id[market_id] for market_id in market_ids]
    if selection.strip().casefold() == "all":
        return available
    requested = [item.strip() for item in selection.split(",") if item.strip()]
    if len(requested) > MAX_POLYMARKET_MARKETS:
        raise ProjectWorkflowError(
            f"Select at most {MAX_POLYMARKET_MARKETS} Polymarket markets"
        )
    by_title = {market.title.casefold(): market for market in available}
    missing = [item for item in requested if item.casefold() not in by_title]
    if missing:
        event_titles = {market.title.casefold() for market in event.markets}
        outside_top = [item for item in missing if item.casefold() in event_titles]
        if outside_top:
            raise ProjectWorkflowError(
                "Selected markets are outside the current top 10 by Yes probability: "
                f"{', '.join(outside_top)}"
            )
        raise ProjectWorkflowError(f"Markets not found: {', '.join(missing)}")
    return [by_title[item.casefold()] for item in requested]


def _parse_outcomes(value: str) -> list[str]:
    normalized = value.strip().casefold()
    if normalized == "both":
        return ["yes", "no"]
    if normalized not in {"yes", "no"}:
        raise ProjectWorkflowError("outcome must be yes, no, or both")
    return [normalized]


def _availability_error_message(error: Exception) -> str:
    message = str(error).casefold()
    if "empty" in message or "no observed points" in message:
        return "No observed price history is available."
    if isinstance(error, PolymarketApiError):
        return str(error)
    return "Price history could not be loaded."
