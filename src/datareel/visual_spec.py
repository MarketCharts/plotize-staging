"""Resolve one deterministic page-level visual shared by PNG and Remotion."""

# ruff: noqa: E501

from __future__ import annotations

import base64
import math
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from pathlib import Path

from matplotlib.colors import to_rgb
from matplotlib.font_manager import FontProperties, findfont, fontManager
from matplotlib.textpath import TextToPath

from datareel import environment_value
from datareel.design_images import resolve_design_background, resolve_series_icon
from datareel.models import (
    ChartSpec,
    ResolvedChartVisualSpec,
    ResolvedGradientStop,
    ResolvedLineLabelPlan,
    ResolvedVisualAxes,
    ResolvedVisualBar,
    ResolvedVisualGradient,
    ResolvedVisualLabel,
    ResolvedVisualPie,
    ResolvedVisualRect,
    ResolvedVisualSeries,
    ResolvedVisualTick,
    ResolvedVisualTitle,
    UpwardAxisScale,
    format_value,
)
from datareel.project import DesignProfile, ProjectSpec, project_for_presentation
from datareel.temporal_axis import TemporalAxis, resolve_temporal_axis

_FALLBACK_COLORS = (
    "#075b63",
    "#e55d3a",
    "#1f7a8c",
    "#7d5ba6",
    "#d59f1a",
    "#b44227",
    "#4b7f52",
    "#7d8ca3",
)
_PIE_RADIUS_SCALE = 0.85
_FONT_ALIASES = {
    "Arial": "DejaVu Sans", "Georgia": "DejaVu Serif",
    "Liberation Sans": "DejaVu Sans", "Liberation Serif": "DejaVu Serif",
    "Liberation Mono": "DejaVu Sans Mono",
}
_BUNDLED_FONT_FAMILIES = {
    "Barlow", "Barlow Condensed", "Spectral", "Crimson Text", "Space Mono",
    "Archivo Black", "Anton", "Bree Serif",
}

for _font_path in (Path(__file__).parent / "assets" / "fonts").glob("*.ttf"):
    fontManager.addfont(str(_font_path))


@lru_cache(maxsize=16)
def chart_font_css(family: str) -> str:
    """Embed the same licensed font files measured by the Python renderer."""
    faces = []
    for weight in (400, 700):
        path = Path(findfont(FontProperties(family=_FONT_ALIASES.get(family, family), weight=weight), fallback_to_default=False))
        data = base64.b64encode(path.read_bytes()).decode("ascii")
        faces.append(f"@font-face{{font-family:'{family}';font-style:normal;font-weight:{weight};src:url(data:font/ttf;base64,{data}) format('truetype');}}")
    return "\n".join(faces)


def resolve_background_gradient(
    design: DesignProfile, width: int, height: int,
) -> ResolvedVisualGradient | None:
    gradient = design.background_gradient
    if design.transparent_background or gradient is None:
        return None
    base = to_rgb(design.background)
    stops = []
    for stop in gradient.stops:
        rgb = (
            round(255 * (b + (c - b) * stop.opacity))
            for b, c in zip(base, to_rgb(stop.color), strict=True)
        )
        stops.append(ResolvedGradientStop(
            color="#" + "".join(f"{channel:02x}" for channel in rgb),
            position=stop.position,
        ))
    angle = math.radians(gradient.angle)
    dx, dy = math.sin(angle), -math.cos(angle)
    half_span = (abs(dx) * width + abs(dy) * height) / 2
    return ResolvedVisualGradient(
        kind=gradient.kind,
        x1=gradient.center_x * width if gradient.kind == "radial" else width / 2 - dx * half_span,
        y1=gradient.center_y * height if gradient.kind == "radial" else height / 2 - dy * half_span,
        x2=width / 2 + dx * half_span,
        y2=height / 2 + dy * half_span,
        radius=gradient.spread * math.hypot(width, height) / 2,
        stops=stops,
    )


def resolve_chart_visual(
    project: ProjectSpec, *, include_background_image: bool = True,
) -> ResolvedChartVisualSpec:
    """Resolve the final frame in normalized page coordinates.

    The rectangles deliberately refer to the complete export canvas.  PNG and
    Remotion adapters must not reinterpret them as coordinates in a nested
    chart shell.
    """
    project = project_for_presentation(project)
    logical_family = project.design_profile.font_family
    requested = _FONT_ALIASES.get(
        project.design_profile.font_family, project.design_profile.font_family
    )
    resolved_font = FontProperties(fname=findfont(
        FontProperties(family=requested),
        fallback_to_default=requested not in _BUNDLED_FONT_FAMILIES,
    )).get_name()
    project = project.model_copy(update={"design_profile": project.design_profile.model_copy(
        update={"font_family": resolved_font}
    )})
    chart_spec = project.chart_spec
    if chart_spec is None:
        raise ValueError("Project has no selected chart")
    width = project.export_settings.width
    height = project.export_settings.height
    series = _resolved_series(project)
    axis = resolve_temporal_axis(project.selected_series, project.design_profile.time_axis_mode)
    axes = _resolved_axes(project)
    layout = _layout_for(project, series, axes, width, height)
    typography = _typography(project, series, layout, width, height)
    if axis is not None and axes is not None and chart_spec.chart_type == "line":
        axes.x_ticks = _compressed_time_ticks(
            axis, layout["plot_box"].width * width, float(typography["axis_size"])
        )
    if logical_family in _FONT_ALIASES:
        typography["font_family"] = logical_family
        typography["font_css"] = chart_font_css(logical_family)
    chart_title = resolve_chart_title(project)
    text = chart_title + "".join(
        item.label + item.formatted_value for item in series
    )
    for moment in [*project.highlights, *project.custom_highlights,
                   *project.research_highlights]:
        if moment.active_copy is not None:
            text += moment.active_copy.text
    characters = "".join(
        sorted(
            {char for char in text if char.isprintable()}
            | {chr(code) for code in range(32, 127)}
            | set("€£¥%−")
        )
    )
    metrics = {
        "title": _glyph_widths(
            project.design_profile.font_family,
            project.design_profile.title_weight,
            characters,
        ),
        "label": _glyph_widths(
            project.design_profile.font_family,
            project.design_profile.text_weight,
            characters,
        ),
    }
    title = fit_title_layout(
        chart_title,
        layout["title_box"],
        float(typography["title_size"]),
        metrics["title"],
        width,
        height,
    )
    typography["title_size"] = title.font_size
    line_labels = _line_label_plans(
        project, series, layout, typography, metrics["label"], width, height
    )
    labels = _resolved_labels(
        project, layout, axes, series, typography, width, height, line_labels,
        time_axis=axis,
    )
    series_by_id = {item.id: item for item in series}
    final_timestamp = _final_timestamp(project)
    plot = layout["plot_box"]
    pie = _resolved_pie(project, layout, plot, width, height, metrics["label"])
    if pie is not None and pie.inner_radius > 0:
        advances = metrics["label"]
        digit_width = max(advances[digit] for digit in "0123456789")
        month_width = max(
            measure_presentation_text(month, 1, advances)
            for month in "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
        )
        # Reserve one size for both the widest intraday date and the final date.
        date_width = month_width + 6 * digit_width * 1.03 + measure_presentation_text(
            " , :", 1, advances
        )
        typography["current_date_size"] = min(
            float(typography["current_date_size"]),
            pie.inner_radius * width * 0.24,
            pie.inner_radius * width * 0.84 / math.hypot(date_width / 2, 1.25),
        )
    bar = _resolved_bar(project, layout, series)
    return ResolvedChartVisualSpec(
        canvas={
            "width": width,
            "height": height,
            "background": project.design_profile.background,
        },
        time_axis={"source": axis.source, "display": axis.display} if axis else None,
        background_gradient=resolve_background_gradient(project.design_profile, width, height),
        background_image_png=(
            resolve_design_background(project.design_profile.background_image, width, height)
            if include_background_image and project.design_profile.background_image
            and not project.design_profile.transparent_background else None
        ),
        layout=layout,
        typography=typography,
        title=title,
        line_labels=line_labels,
        series_icons_png={
            plan.id: resolve_series_icon(
                project.design_profile.series_styles[plan.id].icon,
                plan.icon_size,
                _line_label_color(project, series_by_id[plan.id]),
            )
            for plan in line_labels if plan.icon_size
        } if include_background_image else {},
        text_metrics=metrics,
        axes=axes,
        series=series,
        labels=labels,
        category_order=_category_order(project),
        final_timestamp=final_timestamp,
        current_date_text=_date_label(final_timestamp) if final_timestamp else None,
        source_text=None,
        bar=bar,
        pie=pie,
        debug=environment_value("PLOTIZE_LAYOUT_DEBUG") == "1",
    )


def _layout_for(
    project: ProjectSpec,
    series: list[ResolvedVisualSeries],
    axes: ResolvedVisualAxes | None,
    width: int,
    height: int,
) -> dict[str, ResolvedVisualRect]:
    """Return chart-type-specific regions on the full output page."""
    chart_type = project.chart_spec.chart_type if project.chart_spec else "line"
    line_offset_y = (
        0.07 if chart_type == "line" and project.export_settings.aspect_ratio == "9:16"
        else 0.0
    )
    story_height = (
        _category_story_height(project, width, height)
        if chart_type in {"horizontal_bar", "vertical_bar", "pie", "donut"}
        else 0.045
    )
    base = {
        "title_box": ResolvedVisualRect(
            x=0.067, y=0.04 + line_offset_y, width=0.866, height=0.14
        ),
        "story_text_box": ResolvedVisualRect(
            x=0.12, y=0.19 + line_offset_y, width=0.76, height=story_height
        ),
        "source_box": ResolvedVisualRect(x=0.0, y=0.999, width=0.001, height=0.001),
    }
    if chart_type == "line":
        tick_width = (
            max((len(tick.label) for tick in axes.y_ticks), default=4)
            * project.design_profile.axis_label_size
            * 0.56
            / width
        )
        line_label_lengths = [
            len(
                f"{_display_name(project, item.source, item.label)} "
                f"{format_value(point.value, project.chart_spec.unit, project.chart_spec.unit_metadata, project.design_profile.value_format)}"
            )
            for item in project.selected_series
            for point in item.points
        ]
        endpoint_width = min(
            0.30,
            max(
                0.16,
                max(line_label_lengths, default=12)
                * project.design_profile.line_label_size
                * 0.34
                / width,
            ),
        )
        plot_x = min(0.22, max(0.13, 0.075 + tick_width))
        icons = [
            project.design_profile.series_styles[series.source].icon
            for series in project.selected_series
            if series.source in project.design_profile.series_styles
        ]
        icon_allowance = max(
            (icon.size + icon.gap for icon in icons if icon and icon.visible),
            default=0,
        )
        if icon_allowance:
            endpoint_width = min(
                0.975 - plot_x - 0.46, endpoint_width + icon_allowance / width
            )
        plot_width = max(0.46, 0.965 - plot_x - endpoint_width)
        date_gap = 0.045 if project.export_settings.aspect_ratio == "16:9" else 0
        return base | {
            # These boxes reserve separate lanes for axis titles, tick labels,
            # direct line labels, and the current-date readout.
            "y_axis_title_box": ResolvedVisualRect(
                x=0.025, y=0.255 + line_offset_y, width=0.055, height=0.42
            ),
            "plot_box": ResolvedVisualRect(
                x=plot_x, y=0.255 + line_offset_y, width=plot_width, height=0.42
            ),
            "x_axis_title_box": ResolvedVisualRect(
                x=plot_x, y=0.705 + line_offset_y, width=plot_width, height=0.032
            ),
            "current_date_box": ResolvedVisualRect(
                x=0.0, y=0.755 + line_offset_y + date_gap, width=1.0, height=0.04
            ),
            "legend_box": ResolvedVisualRect(
                x=plot_x + plot_width + 0.012,
                y=0.255 + line_offset_y,
                width=endpoint_width - 0.012,
                height=0.482,
            ),
        }
    if chart_type == "horizontal_bar":
        plot_y = base["story_text_box"].y + base["story_text_box"].height + 0.02
        label_width = min(
            0.34,
            max(
                0.18,
                max((len(item.label) for item in series), default=10)
                * project.design_profile.line_label_size
                * 0.30
                / width,
            ),
        )
        value_labels = [item.formatted_value for item in series]
        if project.chart_spec is not None:
            value_labels.extend(
                format_value(
                    value.value,
                    project.chart_spec.unit,
                    project.chart_spec.unit_metadata,
                    project.design_profile.value_format,
                )
                for frame in project.chart_spec.category_timeline
                for value in frame.values
            )
        value_width = min(
            0.20,
            max(
                0.09,
                max((len(item) for item in value_labels), default=4)
                * project.design_profile.line_label_size
                * 0.62
                / width
                + 0.025,
            ),
        )
        plot_x = 0.04 + label_width
        plot_width = max(0.40, 0.96 - plot_x - value_width)
        return base | {
            "y_axis_title_box": ResolvedVisualRect(
                x=0.025, y=plot_y, width=0.055, height=max(0.30, 0.675 - plot_y)
            ),
            # The left lane wraps category names; the right lane is permanently
            # reserved for value labels, including the longest animated value.
            "plot_box": ResolvedVisualRect(
                x=plot_x, y=plot_y, width=plot_width, height=max(0.30, 0.675 - plot_y)
            ),
            "x_axis_title_box": ResolvedVisualRect(
                x=plot_x, y=0.705, width=plot_width, height=0.032
            ),
            "current_date_box": ResolvedVisualRect(
                x=0.0, y=0.755, width=1.0, height=0.04
            ),
            "legend_box": ResolvedVisualRect(x=0.0, y=0.0, width=0.001, height=0.001),
        }
    if chart_type == "vertical_bar":
        label_size = project.design_profile.line_label_size
        value_headroom = (12 + label_size * 1.2) / height
        plot_y = (
            base["story_text_box"].y
            + base["story_text_box"].height
            + 0.02
            + value_headroom
        )
        tick_width = (
            max((len(tick.label) for tick in axes.y_ticks), default=4)
            * project.design_profile.axis_label_size
            * 0.56
            / width
        )
        plot_x = (
            min(0.22, max(0.067, 0.065 + tick_width))
            if project.design_profile.show_bar_axes
            else 0.067
        )
        category_count = (
            min(project.design_profile.bar_race_top_n, max(1, len(series)))
            if project.design_profile.bar_race_enabled
            and project.chart_spec.category_timeline
            else max(1, len(series))
        )
        advances = _glyph_widths(
            project.design_profile.font_family,
            project.design_profile.text_weight,
            "".join(
                sorted(
                    {
                        char
                        for item in series
                        for char in item.label + item.formatted_value
                        if char.isprintable()
                    }
                    | {chr(code) for code in range(32, 127)}
                )
            ),
        )
        formatted_values = {item.formatted_value for item in series} | {
            format_value(
                item.value,
                project.chart_spec.unit,
                project.chart_spec.unit_metadata,
                project.design_profile.value_format,
            )
            for frame in project.chart_spec.category_timeline
            for item in frame.values
        }
        value_width = max(
            (
                measure_presentation_text(value, label_size, advances)
                for value in formatted_values
            ),
            default=0,
        )
        if category_count > 1:
            # First/last value boxes must retain the same outer safe margin.
            plot_x = max(
                plot_x,
                (0.067 * width + value_width / 2 - width / (2 * category_count))
                / (1 - 1 / category_count)
                / width,
            )
        if plot_x >= 0.45 or value_width > width * 0.866:
            raise ValueError(
                "Bar value labels cannot fit this canvas; reduce the label size or use shorter number formatting"
            )
        available_slot = (1 - 2 * plot_x) * width / category_count - 12
        maximum_lines = max(
            (
                len(
                    wrap_measured_text(
                        item.label,
                        available_slot,
                        label_size,
                        advances,
                    )
                )
                for item in series
            ),
            default=1,
        )
        category_lane = (
            12
            + maximum_lines * label_size * 1.16
            + (value_headroom * height if axes.y_domain[0] < 0 else 0)
        ) / height
        plot_bottom = 0.725 - category_lane
        plot_height = plot_bottom - plot_y
        if plot_height < 0.16:
            raise ValueError(
                "Bar labels cannot fit this canvas; reduce the number of bars or label size"
            )
        return base | {
            "y_axis_title_box": ResolvedVisualRect(
                x=0.025, y=plot_y, width=0.055, height=plot_height
            ),
            "plot_box": ResolvedVisualRect(
                x=plot_x, y=plot_y, width=1 - 2 * plot_x, height=plot_height
            ),
            "x_axis_title_box": ResolvedVisualRect(
                x=plot_x,
                y=plot_y + plot_height + category_lane + 0.025,
                width=1 - 2 * plot_x,
                height=0.032,
            ),
            "current_date_box": ResolvedVisualRect(
                x=0.0,
                y=plot_y + plot_height + category_lane + 0.075,
                width=1.0,
                height=0.04,
            ),
            "legend_box": ResolvedVisualRect(x=0.0, y=0.0, width=0.001, height=0.001),
        }
    plot_y = base["story_text_box"].y + base["story_text_box"].height + 0.015
    return base | {
        "plot_box": ResolvedVisualRect(
            x=0.08, y=plot_y, width=0.84, height=max(0.32, 0.67 - plot_y)
        ),
        "legend_box": ResolvedVisualRect(x=0.12, y=0.65, width=0.76, height=0.13),
        # For a donut this is the centered two-line date region; for pie it is below the circle.
        "current_date_box": ResolvedVisualRect(
            x=0.0,
            y=0.76 if chart_type == "pie" else 0.56,
            width=1.0,
            height=0.04,
        ),
    }


def _resolved_bar(
    project: ProjectSpec,
    layout: dict[str, ResolvedVisualRect],
    series: list[ResolvedVisualSeries],
) -> ResolvedVisualBar | None:
    chart_spec = project.chart_spec
    assert chart_spec is not None
    if chart_spec.chart_type not in {"horizontal_bar", "vertical_bar"}:
        return None
    race_enabled = project.design_profile.bar_race_enabled and bool(
        chart_spec.category_timeline
    )
    slot_count = (
        min(project.design_profile.bar_race_top_n, max(1, len(series)))
        if race_enabled
        else max(1, len(series))
    )
    plot = layout["plot_box"]
    label_size = project.design_profile.line_label_size
    advances = _glyph_widths(
        project.design_profile.font_family,
        project.design_profile.text_weight,
        "".join(
            sorted(
                {char for item in series for char in item.label if char.isprintable()}
                | {chr(code) for code in range(32, 127)}
            )
        ),
    )
    return ResolvedVisualBar(
        orientation="horizontal"
        if chart_spec.chart_type == "horizontal_bar"
        else "vertical",
        show_axes=project.design_profile.show_bar_axes,
        corner_radius=project.design_profile.bar_corner_radius,
        race_enabled=race_enabled,
        race_top_n=project.design_profile.bar_race_top_n,
        slot_count=slot_count,
        width_ratio=0.68,
        value_label_gap=12,
        value_label_height=label_size * 1.2,
        category_label_gap=12,
        category_line_height=label_size * 1.16,
        category_lines={
            item.id: wrap_measured_text(
                item.label,
                plot.width * project.export_settings.width / slot_count - 12,
                label_size,
                advances,
            )
            for item in series
        }
        if chart_spec.chart_type == "vertical_bar"
        else {},
        category_label_width=max(0.0, plot.x - 0.04),
        value_label_width=max(0.0, 0.96 - plot.x - plot.width),
    )


def _category_story_height(project: ProjectSpec, width: int, height: int) -> float:
    """Reserve one fixed band for the longest enabled category annotation."""
    texts = [
        highlight.selected_text.highlight_text
        for highlight in project.highlights
        if highlight.enabled
        and highlight.selected_text.enabled
        and highlight.selected_text.highlight_text
    ]
    texts.extend(
        item.selected_text.highlight_text or item.headline
        for item in project.research_highlights
        if item.selected and item.enabled and item.selected_text.enabled
    )
    texts.extend(
        item.active_copy.text for item in project.custom_highlights
        if item.enabled and item.selected_text.enabled
    )
    if not texts:
        return 0.045
    font_size = float(project.design_profile.axis_label_size)
    available_width = 0.76 * width
    line_count = max(
        len(wrap_presentation_label(text, available_width, font_size)) for text in texts
    )
    required = (line_count * font_size * 1.22 + 18) / height
    return min(0.13, max(0.045, required))


def _typography(
    project: ProjectSpec,
    series: list[ResolvedVisualSeries],
    layout: dict[str, ResolvedVisualRect],
    width: int,
    height: int,
) -> dict[str, float | int | str]:
    design = project.design_profile
    title_size = design.title_size
    if title_size is None:
        # Preserve the pre-direct-controls responsive default for old projects.
        title_size = min(78, max(32, round(width * 0.065, 2)))
    label_size = float(project.design_profile.line_label_size)
    return {
        "font_family": design.font_family,
        "font_css": chart_font_css(design.font_family),
        "title_size": title_size,
        "axis_size": design.axis_label_size,
        "axis_title_size": design.axis_title_size,
        "current_date_size": round(design.axis_label_size * 1.3, 2),
        "label_size": round(label_size, 2),
        "value_size": round(label_size, 2),
        "source_size": max(14, round(width * 0.0167, 2)),
        "text_weight": design.text_weight,
        "title_weight": design.title_weight,
        "title_color": design.title_color or design.foreground,
        "title_stroke_size": design.title_stroke_size,
        "title_stroke_color": design.title_stroke_color or design.background,
        "title_alignment": "center",
        "title_background_opacity": 0.0,
        "title_line_height": 1.08,
        "title_letter_spacing": 0.0,
        "line_width": design.line_thickness,
    }


def _resolved_pie(
    project: ProjectSpec,
    layout: dict[str, ResolvedVisualRect],
    plot: ResolvedVisualRect,
    width: int,
    height: int,
    advances: dict[str, float],
) -> ResolvedVisualPie | None:
    chart_spec = project.chart_spec
    assert chart_spec is not None
    if chart_spec.chart_type not in {"pie", "donut"}:
        return None
    center_x = plot.x + plot.width / 2
    story_bottom = layout["story_text_box"].y + layout["story_text_box"].height
    # Resolve the center once below the complete title/story stack. Slice and
    # label animation must never change this geometry.
    center_y = min(0.56, max(0.46, story_bottom + 0.20))
    label_texts = _pie_label_texts(project)
    if not label_texts:
        outer_radius = (
            _maximum_pie_radius(
                chart_spec,
                layout,
                center_x=center_x,
                center_y=center_y,
                width=width,
                height=height,
                has_visible_story=False,
            )
            / width
        )
        return ResolvedVisualPie(
            center_x=center_x,
            center_y=center_y,
            outer_radius=outer_radius,
            inner_radius=(outer_radius * project.design_profile.donut_inner_radius)
            if chart_spec.chart_type == "donut"
            else 0,
            start_angle=-90,
            clockwise=True,
        )

    # Resolve one fixed label lane from every possible value and slice angle.
    # Adapters must only move these boxes with their slices, never refit the pie.
    has_visible_story = any(
        highlight.enabled and highlight.selected_text.enabled
        for highlight in project.highlights
    ) or any(
        item.selected and item.enabled and item.selected_text.enabled
        for item in project.research_highlights
    ) or any(
        item.enabled and item.selected_text.enabled for item in project.custom_highlights
    )
    # Direct labels need the complete title-to-date canvas while they orbit the
    # mark. Reserving the transient story band here made a fixed top label lane
    # impossible and forced frame-dependent wrapping.
    safe_top = story_bottom + 0.015
    bounds = ResolvedVisualRect(
        x=0.03,
        y=max(0.11, safe_top),
        width=0.94,
        height=(
            (layout["current_date_box"].y - 0.017)
            if chart_spec.chart_type == "pie"
            else 0.97
        )
        - max(0.11, safe_top),
    )
    horizontalness = _pie_label_horizontalness(chart_spec)
    maximum_label_widths = {
        category: min(
            0.24 if horizontalness.get(category, 0.0) >= 0.55 else 0.32,
            bounds.width
            * (0.28 if horizontalness.get(category, 0.0) >= 0.55 else 0.36),
        )
        for category in label_texts
    }
    requested_font_size = float(project.design_profile.line_label_size)
    label_font_size = requested_font_size
    label_gap = max(4.0, label_font_size * 0.22)
    label_widths, text_widths, label_heights, maximum_radius = _resolve_pie_label_lanes(
        chart_spec,
        label_texts=label_texts,
        maximum_label_widths=maximum_label_widths,
        center_x=center_x,
        center_y=center_y,
        maximum_radius=_maximum_pie_radius(
            chart_spec,
            layout,
            center_x=center_x,
            center_y=center_y,
            width=width,
            height=height,
            has_visible_story=has_visible_story,
        ),
        bounds=bounds,
        label_font_size=label_font_size,
        gap=label_gap,
        width=width,
        height=height,
        advances=advances,
    )
    outer_radius = max(24.0, maximum_radius) / width
    return ResolvedVisualPie(
        center_x=center_x,
        center_y=center_y,
        outer_radius=outer_radius,
        inner_radius=(outer_radius * project.design_profile.donut_inner_radius)
        if chart_spec.chart_type == "donut"
        else 0,
        start_angle=-90,
        clockwise=True,
        label_bounds=bounds,
        label_maximum_width=max(label_widths.values()),
        label_widths=label_widths,
        label_text_widths=text_widths,
        label_font_size=label_font_size,
        label_heights=label_heights,
        label_gap=label_gap / width,
    )


def _maximum_pie_radius(
    chart_spec: ChartSpec,
    layout: dict[str, ResolvedVisualRect],
    *,
    center_x: float,
    center_y: float,
    width: int,
    height: int,
    has_visible_story: bool,
) -> float:
    """Use the page-level safe bands, not a smaller nested plot rectangle."""
    top = (
        layout["story_text_box"].y + layout["story_text_box"].height + 0.011
        if has_visible_story
        else layout["title_box"].y + layout["title_box"].height + 0.015
    )
    bottom = (
        layout["current_date_box"].y - 0.035 if chart_spec.chart_type == "pie" else 0.96
    )
    return _PIE_RADIUS_SCALE * min(
        0.348 * width,
        center_x * width - 32,
        (1 - center_x) * width - 32,
        (center_y - top) * height,
        (bottom - center_y) * height,
    )


def _resolve_pie_label_lanes(
    chart_spec: ChartSpec,
    *,
    label_texts: dict[str, list[str]],
    maximum_label_widths: dict[str, float],
    center_x: float,
    center_y: float,
    maximum_radius: float,
    bounds: ResolvedVisualRect,
    label_font_size: float,
    gap: float,
    width: int,
    height: int,
    advances: dict[str, float],
) -> tuple[dict[str, float], dict[str, float], dict[str, float], float]:
    """Choose one fixed wrap width per category for the complete timeline."""
    minimum_widths = {
        category: min(maximum_width, max(0.125, 135 / width))
        for category, maximum_width in maximum_label_widths.items()
    }
    widest_lane = max(maximum_label_widths.values()) * width
    narrowest_lane = min(minimum_widths.values()) * width
    lane_candidates = {
        narrowest_lane,
        widest_lane,
        *(
            float(candidate)
            for candidate in range(int(narrowest_lane), int(widest_lane) + 1, 12)
        ),
    }
    observations = _pie_label_observations(chart_spec)
    best: tuple[
        float, float, dict[str, float], dict[str, float], dict[str, float]
    ] | None = None
    for lane in sorted(lane_candidates):
        label_widths = {
            category: min(
                maximum_label_width, max(minimum_widths[category], lane / width)
            )
            for category, maximum_label_width in maximum_label_widths.items()
        }
        text_widths, label_heights = {}, {}
        for category, texts in label_texts.items():
            lines = [
                wrap_presentation_label(text, label_widths[category] * width, label_font_size)
                for text in set(texts)
            ]
            text_widths[category] = max(
                measure_presentation_text(line, label_font_size, advances)
                for block in lines for line in block
            ) / width
            label_heights[category] = max(map(len, lines)) * label_font_size * 1.18 / height
        radius = _fit_pie_radius(
            center_x=center_x,
            center_y=center_y,
            maximum_radius=maximum_radius,
            bounds=bounds,
            observations=observations,
            label_widths=text_widths,
            label_heights=label_heights,
            gap=gap,
            width=width,
            height=height,
        )
        candidate = (radius, sum(label_widths.values()), label_widths, text_widths, label_heights)
        if best is None or candidate[:2] > best[:2]:
            best = candidate
    assert best is not None
    return best[2], best[3], best[4], best[0]


def _pie_label_observations(chart_spec: ChartSpec) -> dict[str, list[float]]:
    """Collect slice midpoint angles over the full timeline."""
    frames = [frame.values for frame in chart_spec.category_timeline] or [
        chart_spec.slice_data
    ]
    observations: dict[str, list[float]] = {}
    for values in frames:
        total = sum(item.value for item in values)
        if total <= 0:
            continue
        cursor = -90.0
        for item in values:
            end_angle = cursor + item.value / total * 360
            observations.setdefault(item.category, []).append((cursor + end_angle) / 2)
            cursor = end_angle
    return observations


def _pie_label_texts(project: ProjectSpec) -> dict[str, list[str]]:
    """Return every direct category label that can occur during animation."""
    chart_spec = project.chart_spec
    assert chart_spec is not None
    if not chart_spec.show_slice_labels and not chart_spec.show_slice_percentages:
        return {}
    display_names = {item.id: item.label for item in _resolved_series(project)}
    frames = [frame.values for frame in chart_spec.category_timeline] or [
        chart_spec.slice_data
    ]
    labels: dict[str, list[str]] = {}
    for values in frames:
        for value in values:
            parts = []
            if chart_spec.show_slice_labels:
                parts.append(display_names.get(value.category, value.category))
            if chart_spec.show_slice_percentages:
                parts.append(
                    format_value(
                        value.value,
                        chart_spec.unit,
                        chart_spec.unit_metadata,
                        project.design_profile.value_format,
                    )
                )
            labels.setdefault(value.category, []).append("\n".join(parts))
    return labels


def _pie_label_horizontalness(chart_spec: ChartSpec) -> dict[str, float]:
    """Measure how often each category needs a left/right label lane."""
    frames = [frame.values for frame in chart_spec.category_timeline] or [
        chart_spec.slice_data
    ]
    result: dict[str, float] = {}
    for values in frames:
        total = sum(item.value for item in values)
        if total <= 0:
            continue
        cursor = -90.0
        for item in values:
            end_angle = cursor + item.value / total * 360
            result[item.category] = max(
                result.get(item.category, 0.0),
                abs(math.cos(math.radians((cursor + end_angle) / 2))),
            )
            cursor = end_angle
    return result


def _fit_pie_radius(
    *,
    center_x: float,
    center_y: float,
    maximum_radius: float,
    bounds: ResolvedVisualRect,
    observations: dict[str, list[float]],
    label_widths: dict[str, float],
    label_heights: dict[str, float],
    gap: float,
    width: int,
    height: int,
) -> float:
    """Fit one fixed radius against the actual text and angle at every frame."""
    left = bounds.x * width
    right = (bounds.x + bounds.width) * width
    top = bounds.y * height
    bottom = (bounds.y + bounds.height) * height
    center_x *= width
    center_y *= height
    radius = maximum_radius
    for category, angles in observations.items():
        label_width = label_widths.get(category, 0.0) * width
        label_height = label_heights[category] * height
        padding = math.hypot(label_width, label_height) / 2 + gap
        # A midpoint can cross an axis between observations, where its box
        # reaches farther than either endpoint of the interval.
        minimum, maximum = min(angles), max(angles)
        angles = [minimum, maximum] + [
            axis for axis in (-90, 0, 90, 180, 270) if minimum <= axis <= maximum
        ]
        for mid_angle in angles:
            angle = math.radians(mid_angle)
            cosine = math.cos(angle)
            sine = math.sin(angle)
            if cosine > 1e-6:
                radius = min(
                    radius,
                    (right - label_width / 2 - center_x) / cosine - padding,
                )
            if cosine < -1e-6:
                radius = min(
                    radius,
                    (center_x - label_width / 2 - left) / -cosine - padding,
                )
            if sine > 1e-6:
                radius = min(
                    radius,
                    (bottom - label_height / 2 - center_y) / sine - padding,
                )
            if sine < -1e-6:
                radius = min(
                    radius, (center_y - label_height / 2 - top) / -sine - padding
                )
    return max(24.0, radius)


def _resolved_series(project: ProjectSpec) -> list[ResolvedVisualSeries]:
    chart_spec = project.chart_spec
    assert chart_spec is not None
    if chart_spec.chart_type == "line":
        values = [
            (item.source, item.source, item.label, item.points[-1].value)
            for item in project.selected_series
            if item.points
        ]
    else:
        data = (
            chart_spec.bar_data
            if chart_spec.chart_type in {"vertical_bar", "horizontal_bar"}
            else chart_spec.slice_data
        )
        values = [
            (
                item.category,
                chart_spec.data.series_ids[index]
                if index < len(chart_spec.data.series_ids)
                else item.category,
                item.category,
                item.value,
            )
            for index, item in enumerate(data)
        ]
    return [
        ResolvedVisualSeries(
            id=category,
            label=_display_name(project, series_id, label),
            color=_series_color(project, index, series_id),
            value=value,
            formatted_value=format_value(
                value,
                chart_spec.unit,
                chart_spec.unit_metadata,
                project.design_profile.value_format,
            ),
        )
        for index, (category, series_id, label, value) in enumerate(values)
    ]


def _display_name(project: ProjectSpec, identifier: str, fallback: str) -> str:
    """Return a presentation override without changing the verified source ID."""
    style = project.design_profile.series_styles.get(identifier)
    return style.display_name if style and style.display_name else fallback


def _resolved_axes(project: ProjectSpec) -> ResolvedVisualAxes | None:
    chart_spec = project.chart_spec
    assert chart_spec is not None
    if chart_spec.chart_type in {"pie", "donut"}:
        return None
    if chart_spec.chart_type == "line":
        points = [
            point for series in project.selected_series for point in series.points
        ]
        x_start = min(point.timestamp for point in points)
        x_end = max(point.timestamp for point in points)
        values = [point.value for point in points]
    else:
        x_start = x_end = None
        values = [item.value for item in chart_spec.bar_data] + [
            item.value
            for frame in chart_spec.category_timeline
            for item in frame.values
        ]
    y_min, y_max, y_values = _nice_domain(project, values)
    upward_scale = None
    automatic_bounds = (
        chart_spec.axes.y_min is None and chart_spec.axes.y_max is None
    ) or (
        chart_spec.unit == "probability"
        and chart_spec.axes.y_min == 0.0
        and chart_spec.axes.y_max == 1.0
    )
    if project.design_profile.dynamic_axis_scaling and automatic_bounds:
        initial_values = []
        if chart_spec.chart_type == "line" and x_start != x_end:
            initial_values = [
                point.value for point in points if point.timestamp == x_start
            ]
        elif len(chart_spec.category_timeline) > 1:
            categories = {item.category for item in chart_spec.bar_data}
            initial_values = [
                item.value
                for item in chart_spec.category_timeline[0].values
                if item.category in categories
            ]
            values = [
                item.value
                for frame in chart_spec.category_timeline
                for item in frame.values
                if item.category in categories
            ]
        if initial_values:
            upward_scale = resolve_upward_axis_scale(initial_values, values)
            if project.design_profile.axis_minimum is not None:
                minimum = project.design_profile.axis_minimum
                if minimum >= max(initial_values):
                    raise ValueError("Axis minimum must be below the initial axis maximum")
                padding = max((max(initial_values) - minimum) * 0.1, 1e-9)
                padding += max(0.0, -max(initial_values))
                upward_scale = upward_scale.model_copy(update={
                    "minimum": minimum, "padding": padding,
                })
            y_min = upward_scale.minimum
            y_max = max(values) + upward_scale.padding
            y_values = _ticks_inside_domain(y_min, y_max)
    return ResolvedVisualAxes(
        x_domain=(x_start, x_end) if x_start and x_end else None,
        y_domain=(y_min, y_max),
        upward_scale=upward_scale,
        x_ticks=_time_ticks(x_start, x_end) if x_start and x_end else [],
        y_ticks=[
            ResolvedVisualTick(
                value=value,
                label=format_value(
                    value,
                    chart_spec.unit,
                    chart_spec.unit_metadata,
                    project.design_profile.value_format,
                ),
                position=(value - y_min) / (y_max - y_min) if y_max > y_min else 0.5,
            )
            for value in y_values
        ],
        show_grid=project.design_profile.show_grid,
    )


@lru_cache(maxsize=64)
def _glyph_widths(family: str, weight: int, characters: str) -> dict[str, float]:
    """Export font advances once so browsers wrap the same text as Matplotlib."""
    properties = FontProperties(family=family, weight=weight, size=100)
    converter = TextToPath()
    return {
        char: converter.get_text_width_height_descent(char, properties, False)[0] / 100
        for char in characters
    }


def measure_presentation_text(
    text: str, size: float, advances: dict[str, float]
) -> float:
    return sum(advances.get(char, 0.6) for char in text) * size * 1.03


def wrap_measured_text(
    text: str, available_width: float, size: float, advances: dict[str, float]
) -> list[str]:
    """Word wrapping with preserved manual breaks and font-measured safe widths."""
    lines = []
    for paragraph in text.replace("\\n", "\n").split("\n"):
        current = ""
        for word in paragraph.split():
            candidate = f"{current}{word}".strip()
            if (
                current
                and measure_presentation_text(candidate, size, advances)
                > available_width
            ):
                lines.append(current.rstrip())
                current = ""
            for char in word:
                candidate = current + char
                if (
                    current
                    and measure_presentation_text(candidate, size, advances)
                    > available_width
                ):
                    lines.append(current)
                    current = ""
                current += char
            # Separate complete words, but never introduce a leading space.
            current += " "
        lines.append(current.rstrip())
    return lines or [""]


def fit_title_layout(
    text: str,
    box: ResolvedVisualRect,
    size: float,
    advances: dict[str, float],
    width: int,
    height: int,
) -> ResolvedVisualTitle:
    available_width = box.width * width - 12
    available_height = box.height * height - 12
    while True:
        lines = wrap_measured_text(text, available_width, size, advances)
        line_height = size * 1.16
        text_height = size * 1.2 + (len(lines) - 1) * line_height
        if text_height <= available_height or size <= 10:
            break
        size = max(10, size - 0.5)
    if text_height > available_height:
        raise ValueError(
            "Chart title cannot fit the canvas; shorten the title or remove blank lines"
        )
    return ResolvedVisualTitle(
        lines=lines,
        font_size=size,
        line_height=line_height,
        first_baseline=box.y * height + (box.height * height - text_height) / 2 + size,
    )


def resolve_chart_title(project: ProjectSpec) -> str:
    """Provide a nonblank chart name independently of title visibility."""
    custom = project.design_profile.chart_title
    if custom and custom.strip():
        return custom
    if project.chart_spec:
        title = project.chart_spec.title
        if title.strip() and title.strip().lower() != "untitled dataset":
            return title
    return "Plotize chart"


def _line_label_color(project: ProjectSpec, series: ResolvedVisualSeries) -> str:
    if project.design_profile.line_label_color_mode == "custom":
        return project.design_profile.line_label_color or series.color
    return series.color


def _line_label_plans(
    project: ProjectSpec,
    series: list[ResolvedVisualSeries],
    layout: dict[str, ResolvedVisualRect],
    typography: dict[str, float | int | str],
    advances: dict[str, float],
    width: int,
    height: int,
) -> list[ResolvedLineLabelPlan]:
    if project.chart_spec.chart_type != "line":
        return []
    lane_width = layout["legend_box"].width * width - 12
    size = float(typography["label_size"])
    plans = []
    by_id = {item.source: item for item in project.selected_series}
    for item in sorted(series, key=lambda item: (-item.value, item.id)):
        style = project.design_profile.series_styles.get(item.id)
        icon = style.icon if style else None
        icon_size = icon.size if icon and icon.visible else 0
        icon_gap = icon.gap if icon_size and icon else 0
        text_width = lane_width - icon_size / 2 - icon_gap
        formatted = {
            format_value(
                point.value,
                project.chart_spec.unit,
                project.chart_spec.unit_metadata,
                project.design_profile.value_format,
            )
            for point in by_id[item.id].points
        }
        value_width = max(
            (measure_presentation_text(value, size, advances) for value in formatted),
            default=0,
        )
        lines = wrap_measured_text(item.label, text_width, size, advances)
        inline = (
            measure_presentation_text(lines[-1] + " ", size, advances) + value_width
            <= text_width
        )
        count = len(lines) + (0 if inline else 1)
        plans.append(
            ResolvedLineLabelPlan(
                id=item.id,
                name_lines=lines,
                value_inline=inline,
                width=lane_width / width,
                height=size * (1.16 * (count - 1) + 1.2) / height,
                icon_size=icon_size,
                icon_gap=icon_gap,
            )
        )
    return plans


def position_multiline_labels(
    anchors: list[float], heights: list[float], top: float, bottom: float, gap: float
) -> list[float]:
    """Pack complete text boxes while retaining a stable, precomputed ID order."""
    if sum(heights) + max(0, len(heights) - 1) * gap > bottom - top:
        raise ValueError(
            "Line labels cannot fit at the selected size; shorten labels or use a taller canvas"
        )
    positions = [
        max(top + size / 2, min(bottom - size / 2, anchor))
        for anchor, size in zip(anchors, heights, strict=True)
    ]
    for index in range(1, len(positions)):
        positions[index] = max(
            positions[index],
            positions[index - 1] + (heights[index - 1] + heights[index]) / 2 + gap,
        )
    if positions:
        overflow = max(0, positions[-1] + heights[-1] / 2 - bottom)
        positions = [value - overflow for value in positions]
        for index in range(len(positions) - 2, -1, -1):
            positions[index] = min(
                positions[index],
                positions[index + 1] - (heights[index] + heights[index + 1]) / 2 - gap,
            )
    return positions


def _resolved_labels(
    project: ProjectSpec,
    layout: dict[str, ResolvedVisualRect],
    axes: ResolvedVisualAxes | None,
    series: list[ResolvedVisualSeries],
    typography: dict[str, float | int | str],
    width: int,
    height: int,
    plans: list[ResolvedLineLabelPlan],
    *,
    time_axis: TemporalAxis | None = None,
) -> list[ResolvedVisualLabel]:
    chart_spec = project.chart_spec
    assert chart_spec is not None
    if chart_spec.chart_type != "line" or axes is None or axes.y_domain is None:
        return []
    minimum, maximum = axes.y_domain
    if maximum <= minimum:
        return []
    plot = layout["plot_box"]
    lane = layout["legend_box"]
    by_id = {item.id: item for item in series}
    final_times = {item.source: item.points[-1].timestamp for item in project.selected_series}
    assert axes.x_domain is not None
    domain_start, domain_end = (point.timestamp() * 1000 for point in axes.x_domain)

    def endpoint_x(identifier: str) -> float:
        first, last = domain_start, domain_end
        end = final_times[identifier].timestamp() * 1000
        if time_axis:
            first, last, end = (time_axis.at(value) for value in (first, last, end))
        return plot.x + plot.width * (end - first) / (last - first or 1)

    def label_x(plan: ResolvedLineLabelPlan) -> float:
        base = lane.x + 0.006
        if not plan.icon_size:
            return base
        return endpoint_x(plan.id) + (plan.icon_size / 2 + plan.icon_gap) / width
    ordered = []
    for plan in plans:
        item = by_id[plan.id]
        if not minimum <= item.value <= maximum:
            continue
        lines = list(plan.name_lines)
        if plan.value_inline:
            lines[-1] += " " + item.formatted_value
        else:
            lines.append(item.formatted_value)
        anchor_y = plot.y + plot.height * (
            1 - (item.value - minimum) / (maximum - minimum)
        )
        ordered.append(
            (anchor_y, item, f"{item.label} {item.formatted_value}", lines, plan)
        )
    positions = position_multiline_labels(
        [item[0] for item in ordered],
        [item[4].height for item in ordered],
        lane.y,
        lane.y + lane.height,
        12 / height,
    )
    return [
        ResolvedVisualLabel(
            id=f"endpoint-{item.id}",
            text=text,
            lines=lines,
            width=plan.width,
            height=plan.height,
            x=label_x(plan),
            y=positions[index],
            anchor_x=endpoint_x(item.id),
            anchor_y=anchor_y,
            color=_line_label_color(project, item),
            displaced=(
                not math.isclose(positions[index], anchor_y, abs_tol=0.001)
                or not math.isclose(endpoint_x(item.id), plot.x + plot.width, abs_tol=.001)
            ),
        )
        for index, (anchor_y, item, text, lines, plan) in enumerate(ordered)
    ]


def wrap_presentation_label(
    text: str, available_width: float, font_size: float
) -> list[str]:
    """Wrap manual and automatic presentation text within one safe label lane."""
    characters = max(8, int(available_width / max(1, font_size * 0.56)))
    lines: list[str] = []
    for paragraph in text.replace("\\n", "\n").splitlines():
        words = paragraph.split()
        line = ""
        for word in words:
            chunks = [
                word[index : index + characters]
                for index in range(0, len(word), characters)
            ] or [word]
            if len(chunks) > 1 and len(chunks[-1]) < characters / 2:
                last_chunk = chunks.pop()
                chunks[-1] = chunks[-1] + last_chunk
            for chunk in chunks:
                candidate = chunk if not line else f"{line} {chunk}"
                if line and len(candidate) > characters:
                    lines.append(line)
                    line = chunk
                else:
                    line = candidate
        if line:
            lines.append(line)
    return lines or [""]


def resolve_upward_axis_scale(
    initial_values: list[float], all_values: list[float]
) -> UpwardAxisScale:
    """Resolve headroom once from the initial state, never from future record highs.

    Zero stays visible; all-negative initial states reserve enough fixed padding
    to include zero, while record highs still expand by their exact increase.
    """
    high = max(initial_values + [0.0])
    low = min(initial_values + [0.0])
    headroom = max(abs(high), abs(low), high - low) * 0.1 or 0.1
    padding = headroom + max(0.0, -max(initial_values))
    minimum = min(all_values + [0.0])
    return UpwardAxisScale(
        minimum=minimum - padding if minimum < 0 else 0.0, padding=padding
    )


def _ticks_inside_domain(minimum: float, maximum: float) -> list[float]:
    """Readable ticks never expand the exact temporal value domain."""
    raw_step = (maximum - minimum) / 4
    base = 10 ** math.floor(math.log10(raw_step))
    step = next(
        factor * base for factor in (1, 2, 2.5, 5, 10) if factor * base >= raw_step
    )
    return [
        round(index * step, max(0, -math.floor(math.log10(step)) + 1))
        for index in range(math.ceil(minimum / step), math.floor(maximum / step) + 1)
    ]


def _nice_domain(
    project: ProjectSpec, values: list[float]
) -> tuple[float, float, list[float]]:
    chart_spec = project.chart_spec
    assert chart_spec is not None
    if chart_spec.unit == "probability" and project.design_profile.axis_minimum is None:
        return 0.0, 1.0, [0.0, 0.25, 0.5, 0.75, 1.0]
    minimum = (
        chart_spec.axes.y_min
        if chart_spec.axes.y_min is not None
        else min(values + [0.0])
    )
    maximum = (
        chart_spec.axes.y_max
        if chart_spec.axes.y_max is not None
        else max(values + [0.0])
    )
    if project.design_profile.axis_minimum is not None:
        minimum = project.design_profile.axis_minimum
        if minimum >= maximum:
            raise ValueError("Axis minimum must be below the axis maximum")
    if math.isclose(minimum, maximum):
        padding = abs(minimum) * 0.1 or 1.0
        minimum -= padding
        maximum += padding
    raw_step = (maximum - minimum) / 4
    base = 10 ** math.floor(math.log10(raw_step))
    step = next(
        (factor * base for factor in (1, 2, 2.5, 5, 10) if factor * base >= raw_step),
        10 * base,
    )
    low = math.floor(minimum / step) * step
    if project.design_profile.axis_minimum is not None:
        low = minimum
    high = math.ceil(maximum / step) * step
    values = []
    value = (
        low if project.design_profile.axis_minimum is None
        else math.ceil(low / step) * step
    )
    while value <= high + step / 1_000_000:
        values.append(round(value, max(0, -math.floor(math.log10(step)) + 1)))
        value += step
    return low, high, values


def _compressed_time_ticks(
    axis: TemporalAxis, plot_width: float, font_size: float,
) -> list[ResolvedVisualTick]:
    """Label real observations, never synthetic dates within removed gaps."""
    from bisect import bisect_left

    span = axis.display[-1] - axis.display[0]
    count = max(2, min(8, 1 + int(plot_width / (font_size * 5.8))))
    ticks = []
    for offset in range(count):
        desired = axis.display[0] + span * offset / (count - 1)
        index = bisect_left(axis.display, desired)
        if index > 0 and abs(axis.display[index - 1] - desired) < abs(axis.display[index] - desired):
            index -= 1
        position = (axis.display[index] - axis.display[0]) / span
        if ticks and position - ticks[-1].position < 0.65 / (count - 1):
            continue
        date = datetime.fromtimestamp(axis.source[index] / 1000, UTC)
        ticks.append(ResolvedVisualTick(
            value=date, label=date.strftime("%d %b %H:%M"), position=position,
        ))
    dates = {tick.value.date() for tick in ticks}
    if len(ticks) > 1 and len(dates) == len(ticks):
        date_format = "%d %b %Y" if len({date.year for date in dates}) > 1 else "%d %b"
        for tick in ticks:
            tick.label = tick.value.strftime(date_format)
    return ticks


def _time_ticks(start: datetime, end: datetime) -> list[ResolvedVisualTick]:
    """Choose unique calendar boundaries rather than evenly spaced labels."""
    if start == end:
        return [ResolvedVisualTick(value=start, label=_date_label(start), position=0.5)]
    span = end - start
    span_days = span.total_seconds() / 86_400
    if span_days <= 45:
        step = 7 if span_days > 14 else 1
        values = _calendar_days(start, end, step)
        label_format = "%d %b"
    elif span_days <= 540:
        values = _calendar_months(start, end)
        label_format = "%b %Y"
    else:
        values = _calendar_years(start, end)
        label_format = "%Y"
    ticks: list[ResolvedVisualTick] = []
    seen: set[str] = set()
    for value in values:
        position = (value - start).total_seconds() / span.total_seconds()
        formatted = value.astimezone(UTC).strftime(label_format)
        if formatted in seen or (ticks and position - ticks[-1].position < 0.13):
            continue
        seen.add(formatted)
        ticks.append(
            ResolvedVisualTick(value=value, label=formatted, position=position)
        )
    return ticks


def _calendar_days(start: datetime, end: datetime, step: int) -> list[datetime]:
    values = [start]
    cursor = datetime(start.year, start.month, start.day, tzinfo=UTC) + timedelta(
        days=step
    )
    while cursor < end:
        values.append(cursor)
        cursor += timedelta(days=step)
    if values[-1] != end:
        values.append(end)
    return values


def _calendar_months(start: datetime, end: datetime) -> list[datetime]:
    values = [start]
    year, month = start.year, start.month
    while True:
        month += 1
        if month == 13:
            year, month = year + 1, 1
        cursor = datetime(year, month, 1, tzinfo=UTC)
        if cursor >= end:
            break
        values.append(cursor)
    if values[-1] != end:
        values.append(end)
    return values


def _calendar_years(start: datetime, end: datetime) -> list[datetime]:
    values = [start]
    for year in range(start.year + 1, end.year + 1):
        cursor = datetime(year, 1, 1, tzinfo=UTC)
        if cursor < end:
            values.append(cursor)
    if values[-1] != end:
        values.append(end)
    return values


def _final_timestamp(project: ProjectSpec) -> datetime | None:
    chart_spec = project.chart_spec
    assert chart_spec is not None
    if chart_spec.category_timeline:
        return chart_spec.category_timeline[-1].timestamp
    timestamps = [
        point.timestamp for series in project.selected_series for point in series.points
    ]
    return max(timestamps) if timestamps else None


def _category_order(project: ProjectSpec) -> list[str]:
    chart_spec = project.chart_spec
    assert chart_spec is not None
    data = (
        chart_spec.bar_data
        if chart_spec.chart_type in {"vertical_bar", "horizontal_bar"}
        else chart_spec.slice_data
    )
    return [item.category for item in data]


def _series_color(project: ProjectSpec, index: int, identifier: str) -> str:
    style = project.design_profile.series_styles.get(identifier)
    return (
        style.color
        if style is not None and style.color
        else (
            _FALLBACK_COLORS[index % len(_FALLBACK_COLORS)]
            if index
            else project.design_profile.accent
        )
    )


def _date_label(value: datetime) -> str:
    return value.astimezone(UTC).strftime("%d %b %Y")


def _source_text(project: ProjectSpec) -> str:
    return "Source: " + ", ".join(
        item.label or item.locator for item in project.sources
    )
