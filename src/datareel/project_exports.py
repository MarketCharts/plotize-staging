"""Unified local PNG, HTML, and Remotion MP4 export from ProjectSpec."""

# ruff: noqa: E501

from __future__ import annotations

import base64
import html
import json
import math
import os
import shutil
import subprocess
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from io import BytesIO
from pathlib import Path
from typing import Literal

import matplotlib

matplotlib.use("Agg")
import matplotlib.image as mpimg
import matplotlib.pyplot as plt
import numpy as np
from matplotlib import font_manager, patheffects
from matplotlib.colors import to_rgb, to_rgba
from matplotlib.patches import FancyBboxPatch, Rectangle, Wedge
from matplotlib.path import Path as MplPath
from matplotlib.text import Text
from matplotlib.transforms import Affine2D
from PIL import Image

from datareel.models import (
    ChartAnnotation,
    ChartSpec,
    Highlight,
    HighlightOverlay,
    Movement,
    ResolvedVisualGradient,
    StoryAnnotation,
    TimeSeries,
    VideoInput,
    format_value,
)
from datareel.project import (
    CustomHighlightSpec,
    HighlightSpec,
    ProjectSpec,
    ResearchHighlightSpec,
    StoryMomentCopy,
    project_for_presentation,
)
from datareel.project_highlights import (
    calculate_data_reveal_seconds,
    movement_default_copy_options,
    plan_highlight_schedule,
    story_moment_display_interval,
    story_moment_series_ids,
)
from datareel.project_research import concise_research_title
from datareel.temporal_axis import TemporalAxis
from datareel.visual_spec import (
    position_multiline_labels,
    resolve_chart_title,
    resolve_chart_visual,
    wrap_presentation_label,
)

ExportFormat = Literal["png", "html", "mp4"]
EXPORT_COLORS = ("#075b63", "#e55d3a", "#1f7a8c", "#7d5ba6")
_PNG_DPI = 120
_HIGHLIGHT_ENVELOPE_MAX_PX = 14.0
_HIGHLIGHT_ENVELOPE_RANGE_FRACTION = 0.02


class ProjectExportError(ValueError):
    """Clear local project export failure."""

    def __init__(
        self,
        message: str,
        *,
        stdout: str = "",
        stderr: str = "",
        exit_code: int | None = None,
        code: str = "invalid_input",
    ) -> None:
        super().__init__(message)
        self.stdout = stdout
        self.stderr = stderr
        self.exit_code = exit_code
        self.code = code


@dataclass(frozen=True)
class RenderProcessResult:
    """Captured Remotion process outcome for durable export-job diagnostics."""

    stdout: str
    stderr: str
    exit_code: int


@dataclass(frozen=True)
class PieDirectLabelLayout:
    """One measured direct pie label positioned outside the chart mark."""

    lines: tuple[str, ...]
    mid_angle: float
    anchor_x: float
    anchor_y: float
    side: Literal["left", "right"]
    text_x: float
    text_y: float
    width: float
    height: float


@dataclass(frozen=True)
class PieSliceGeometry:
    """One category's current slice geometry for a static export frame."""

    category: str
    value: float
    start_angle: float
    end_angle: float


def _current_pie_slices(
    chart_spec: ChartSpec, visual: object
) -> list[PieSliceGeometry]:
    """Build slice angles from the current export frame, never stale source order."""
    assert visual.pie is not None
    values = (
        chart_spec.category_timeline[-1].values
        if chart_spec.category_timeline
        else chart_spec.slice_data
    )
    total = sum(item.value for item in values)
    cursor = visual.pie.start_angle
    slices: list[PieSliceGeometry] = []
    for item in values:
        end_angle = cursor + (item.value / total * 360 if total else 0)
        slices.append(
            PieSliceGeometry(
                category=item.category,
                value=item.value,
                start_angle=cursor,
                end_angle=end_angle,
            )
        )
        cursor = end_angle
    return slices


def _pie_label_anchor(
    center_x: float,
    center_y: float,
    radius: float,
    start_angle: float,
    end_angle: float,
) -> tuple[float, float, float]:
    """Return the exact radial anchor for a label's current slice mid-angle."""
    mid_angle = (start_angle + end_angle) / 2
    radians = math.radians(mid_angle)
    return (
        mid_angle,
        center_x + math.cos(radians) * radius,
        center_y + math.sin(radians) * radius,
    )


def _layout_pie_direct_labels(
    entries: list[tuple[str, str, float, float]],
    *,
    center_x: float,
    center_y: float,
    radius: float,
    bounds: tuple[float, float, float, float],
    font_size: float,
    gap: float,
    fixed_label_width: float | None = None,
    fixed_label_widths: Mapping[str, float] | None = None,
    fixed_text_widths: Mapping[str, float] | None = None,
    fixed_label_heights: Mapping[str, float] | None = None,
) -> list[PieDirectLabelLayout]:
    """Place fixed-width labels on their current slice midpoint rays."""
    left, top, right, bottom = bounds
    available_width = right - left
    maximum_width = min(210.0, available_width * 0.28)
    minimum_width = min(maximum_width, available_width * 0.10)
    layouts: list[PieDirectLabelLayout] = []
    for category, text, start_angle, end_angle in entries:
        maximum_label_width = (fixed_label_widths or {}).get(
            category, fixed_label_width
        ) or min(
            maximum_width,
            max(minimum_width, len(text) * font_size * 0.56),
        )
        mid_angle, anchor_x, anchor_y = _pie_label_anchor(
            center_x, center_y, radius, start_angle, end_angle
        )
        angle = math.radians(mid_angle)
        cosine = math.cos(angle)
        sine = math.sin(angle)
        side: Literal["left", "right"] = "left" if cosine < 0 else "right"
        lines = tuple(wrap_presentation_label(text, maximum_label_width, font_size))
        text_width = (fixed_text_widths or {}).get(
            category, max(map(len, lines)) * font_size * 0.56
        )
        label_height = (fixed_label_heights or {}).get(
            category, len(lines) * font_size * 1.18
        )
        clearance = gap + math.hypot(text_width, label_height) / 2
        box_x = anchor_x + cosine * clearance
        box_y = anchor_y + sine * clearance
        layouts.append(
            PieDirectLabelLayout(
                lines=lines,
                mid_angle=mid_angle,
                anchor_x=anchor_x,
                anchor_y=anchor_y,
                side=side,
                text_x=box_x,
                text_y=box_y,
                width=text_width,
                height=label_height,
            )
        )
    return layouts


def export_project(
    project: ProjectSpec,
    *,
    output_path: Path,
    export_format: ExportFormat,
    renderer_path: Path | None = None,
) -> Path:
    """Export one saved project without rerunning import or analysis."""
    if project.chart_spec is None:
        raise ProjectExportError("Select a chart before exporting the project")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    if export_format == "png":
        render_project_png(project, output_path)
    elif export_format == "html":
        render_project_html(project, output_path)
    elif export_format == "mp4":
        render_project_mp4(
            project,
            output_path,
            renderer_path=renderer_path,
        )
    else:
        raise ProjectExportError("format must be png, html, or mp4")
    return output_path


def _raster_gradient(gradient: ResolvedVisualGradient, width: int, height: int) -> np.ndarray:
    pixels = np.empty((height, width, 3), dtype=np.uint8)
    x = np.arange(width)[None, :] + 0.5 - gradient.x1
    positions = [stop.position for stop in gradient.stops]
    colors = np.array([to_rgb(stop.color) for stop in gradient.stops]) * 255
    dx, dy = gradient.x2 - gradient.x1, gradient.y2 - gradient.y1
    for row in range(0, height, 64):
        y = np.arange(row, min(row + 64, height))[:, None] + 0.5 - gradient.y1
        if gradient.kind == "radial":
            fraction = np.hypot(x, y) / gradient.radius
        else:
            fraction = (x * dx + y * dy) / (dx * dx + dy * dy)
        for channel in range(3):
            pixels[row:row + 64, :, channel] = np.rint(
                np.interp(fraction, positions, colors[:, channel])
            ).astype(np.uint8)
    return pixels


def _svg_gradient(gradient: ResolvedVisualGradient, width: int, height: int) -> str:
    if gradient.kind == "linear":
        tag = "linearGradient"
        geometry = f'x1="{gradient.x1}" y1="{gradient.y1}" x2="{gradient.x2}" y2="{gradient.y2}"'
    else:
        tag = "radialGradient"
        geometry = f'cx="{gradient.x1}" cy="{gradient.y1}" r="{gradient.radius}"'
    stops = "".join(
        f'<stop offset="{stop.position}" stop-color="{stop.color}" />'
        for stop in gradient.stops
    )
    return (
        f'<defs><{tag} id="plotize-background" gradientUnits="userSpaceOnUse" {geometry}>'
        f'{stops}</{tag}></defs>'
        f'<rect width="{width}" height="{height}" fill="url(#plotize-background)" />'
    )


def render_project_png(
    project: ProjectSpec,
    output_path: Path,
) -> None:
    """Render the canonical unanimated Remotion final frame with Matplotlib."""
    project = project_for_presentation(_with_export_active_copy(project))
    chart_spec = project.chart_spec
    if chart_spec is None:
        raise ProjectExportError("Project has no selected chart")
    if chart_spec.chart_type == "line":
        _, schedule_warnings = plan_highlight_schedule(project)
        if schedule_warnings:
            raise ProjectExportError(schedule_warnings[0])
    design = project.design_profile
    visual = resolve_chart_visual(project)
    canvas_width = int(visual.canvas["width"])
    canvas_height = int(visual.canvas["height"])
    figure = plt.figure(
        figsize=(canvas_width / _PNG_DPI, canvas_height / _PNG_DPI),
        dpi=_PNG_DPI,
        facecolor="none" if design.transparent_background else design.background,
    )
    try:
        if visual.background_gradient is not None:
            figure.figimage(
                _raster_gradient(visual.background_gradient, canvas_width, canvas_height),
                origin="upper", zorder=-1,
            )
        if visual.background_image_png:
            pixels = mpimg.imread(
                BytesIO(base64.b64decode(visual.background_image_png)), format="png"
            )
            figure.figimage(pixels, origin="upper", zorder=-0.5)
        with matplotlib.rc_context(
            {"font.family": _png_font_family(str(visual.typography["font_family"]))}
        ):
            _draw_png_title(figure, project, visual)
            if chart_spec.chart_type == "line":
                visual = _reserve_png_highlight_space(figure, project, visual)
                _draw_png_line(figure, project, visual)
            elif chart_spec.chart_type in {"vertical_bar", "horizontal_bar"}:
                _draw_png_bar(figure, project, visual)
            else:
                _draw_png_pie(figure, project, visual)
            if chart_spec.chart_type == "line":
                _draw_png_highlight_text(figure, project, visual)
            if visual.debug:
                _draw_png_layout_diagnostics(figure, visual)
            figure.savefig(
                output_path,
                facecolor=(
                    "none" if design.transparent_background else design.background
                ),
                transparent=design.transparent_background,
            )
    finally:
        plt.close(figure)


def _png_axes(figure: object, project: ProjectSpec, visual: object) -> object:
    """Create the only plot axes at the shared page-level rectangle."""
    plot = visual.layout["plot_box"]
    return figure.add_axes(
        [plot.x, 1 - plot.y - plot.height, plot.width, plot.height],
        facecolor="none",
    )


def _png_pie_axes(figure: object, visual: object) -> object:
    """Use full-canvas pixels so PNG shares pie geometry with HTML and MP4."""
    canvas_width = float(visual.canvas["width"])
    canvas_height = float(visual.canvas["height"])
    axes = figure.add_axes([0, 0, 1, 1], facecolor="none")
    axes.set_xlim(0, canvas_width)
    axes.set_ylim(canvas_height, 0)
    axes.set_aspect("equal")
    axes.set_axis_off()
    return axes


def _draw_png_title(figure: object, project: ProjectSpec, visual: object) -> None:
    title_box = visual.layout["title_box"]
    value = resolve_chart_title(project) if project.design_profile.show_chart_title else ""
    if value:
        lines = (
            visual.title.lines
            if visual.title
            else _wrap_presentation_title(value).splitlines()
        )
        for index, line in enumerate(lines):
            baseline = (
                visual.title.first_baseline + index * visual.title.line_height
                if visual.title
                else title_box.y * visual.canvas["height"]
            )
            title_artist = figure.text(
                title_box.x + title_box.width / 2,
                1 - baseline / visual.canvas["height"],
                line,
                color=str(visual.typography["title_color"]),
                fontsize=_png_font_size(float(visual.typography["title_size"])),
                fontfamily=_png_font_family(str(visual.typography["font_family"])),
                fontweight=int(visual.typography["title_weight"]),
                ha="center",
                va="baseline",
                linespacing=float(visual.typography.get("title_line_height", 1.08)),
            )
            stroke_size = float(visual.typography.get("title_stroke_size", 0))
            if stroke_size > 0:
                title_artist.set_path_effects(
                    [
                        patheffects.withStroke(
                            linewidth=stroke_size,
                            foreground=str(visual.typography["title_stroke_color"]),
                        )
                    ]
                )


def _wrap_presentation_title(value: str, maximum_characters: int = 28) -> str:
    """Wrap a presentation title deterministically without changing its words."""
    lines: list[str] = []
    for paragraph in value.replace("\\n", "\n").splitlines():
        current = ""
        for word in paragraph.split():
            candidate = f"{current} {word}".strip()
            if current and len(candidate) > maximum_characters:
                lines.append(current)
                current = word
            else:
                current = candidate
        if current:
            lines.append(current)
    return "\n".join(lines)


def _draw_png_line(figure: object, project: ProjectSpec, visual: object) -> None:
    chart_spec = project.chart_spec
    assert chart_spec is not None
    show_x_axis = chart_spec.axes.show_x_axis
    show_y_axis = chart_spec.axes.show_y_axis
    axes = _png_axes(figure, project, visual)
    assert visual.axes is not None and visual.axes.x_domain is not None
    assert visual.axes.y_domain is not None
    axis = _visual_time_axis(visual)
    domain = tuple(axis.date(value) for value in visual.axes.x_domain) if axis else visual.axes.x_domain
    axes.set_xlim(*domain)
    axes.set_ylim(*visual.axes.y_domain)
    axes.set_xticks([])
    axes.set_yticks([])
    _style_png_axes(axes, project, visual, left=show_y_axis, bottom=show_x_axis)
    if show_y_axis:
        _draw_png_y_grid(axes, project, visual)
    for identifier, display_start, display_end, _ in _line_story_moments(project):
        if axis:
            display_start, display_end = axis.date(display_start), axis.date(display_end)
        color = (
            project.design_profile.highlight_visuals.zone_color
            or project.design_profile.accent
        )
        envelope = _minimum_highlight_envelope(
            display_start,
            display_end,
            domain,
            plot_width=visual.layout["plot_box"].width * float(visual.canvas["width"]),
        )
        if envelope is not None:
            envelope_alpha = max(
                0.08,
                project.design_profile.highlight_visuals.highlight_opacity * 0.65,
            )
            envelope_artist = axes.axvspan(
                envelope[0],
                envelope[1],
                facecolor=to_rgba(color, envelope_alpha),
                edgecolor=to_rgba(color, 0.78),
                linewidth=1.5,
                zorder=0.4,
            )
            envelope_artist.set_gid(f"highlight-envelope:{identifier}")
        zone_artist = axes.axvspan(
            display_start,
            display_end,
            color=color,
            alpha=project.design_profile.highlight_visuals.highlight_opacity,
            zorder=0.6,
        )
        zone_artist.set_gid(f"highlight-zone:{identifier}")
    plans = {plan.id: plan for plan in visual.line_labels}
    labels = {label.id.removeprefix("endpoint-"): label for label in visual.labels}
    width, height = visual.canvas["width"], visual.canvas["height"]
    for index, series in enumerate(project.selected_series):
        (line,) = axes.plot(
            [axis.date(point.timestamp) if axis else point.timestamp for point in series.points],
            [point.value for point in series.points],
            color=visual.series[index].color,
            linewidth=_png_font_size(float(visual.typography["line_width"])),
            solid_capstyle="round",
            solid_joinstyle="round",
        )
        label = labels.get(series.source)
        plan = plans.get(series.source)
        if (
            visual.series_icons_png.get(series.source) and plan and plan.icon_size
            and label and label.anchor_x is not None and label.anchor_y is not None
        ):
            radius = plan.icon_size / 2 - 0.5
            # Reverse the circle's winding to cut a hole without painting a backdrop.
            circle = MplPath.unit_circle().transformed(
                Affine2D().scale(-radius / width, radius / height).translate(
                    label.anchor_x, 1 - label.anchor_y,
                )
            )
            clip = MplPath.make_compound_path(MplPath.unit_rectangle(), circle)
            line.set_clip_path(clip, figure.transFigure)
    for label in visual.labels:
        label_x, label_y = label.x, label.y
        identifier = label.id.removeprefix("endpoint-")
        plan = plans.get(identifier)
        bitmap = visual.series_icons_png.get(identifier)
        radius_x = 0.0
        if (
            bitmap and plan and plan.icon_size
            and label.anchor_x is not None and label.anchor_y is not None
        ):
            size = plan.icon_size
            with Image.open(BytesIO(base64.b64decode(bitmap))) as image:
                pixels = np.asarray(image.resize((size, size), Image.Resampling.LANCZOS))
            figure.figimage(
                pixels, xo=round(label.anchor_x * width - size / 2),
                yo=round((1 - label.anchor_y) * height - size / 2), origin="upper",
                zorder=2.5,
            )
            radius_x = size / (2 * width)
        if (
            label.displaced
            and label.anchor_x is not None
            and label.anchor_y is not None
        ):
            figure.add_artist(
                plt.Line2D(
                    [label.anchor_x + radius_x, label_x - (2 / width if radius_x else 0.006)],
                    [1 - label.anchor_y, 1 - label_y],
                    color=label.color,
                    linewidth=max(0.75, float(visual.typography["line_width"]) * 0.3),
                    transform=figure.transFigure,
                )
            )
        figure.text(
            label_x,
            1 - label_y,
            "\n".join(label.lines or [label.text]),
            color=label.color,
            fontsize=_png_font_size(float(visual.typography["label_size"])),
            fontfamily=_png_font_family(str(visual.typography["font_family"])),
            fontweight=project.design_profile.text_weight,
            ha="left",
            va="center",
            linespacing=1.16,
        )
    plot = visual.layout["plot_box"]
    for tick in visual.axes.y_ticks if show_y_axis else []:
        tick_y = plot.y + (1 - tick.position) * plot.height
        tick_x = plot.x - 0.018
        figure.text(
            tick_x,
            1 - tick_y,
            tick.label,
            color=project.design_profile.axis_label_color
            or project.design_profile.foreground,
            fontsize=_png_font_size(float(visual.typography["axis_size"])),
            fontweight=project.design_profile.text_weight,
            ha="right",
            va="center",
        )
    for tick in visual.axes.x_ticks if show_x_axis else []:
        tick_x = plot.x + tick.position * plot.width
        tick_y = plot.y + plot.height + 0.017
        figure.text(
            tick_x,
            1 - tick_y,
            tick.label,
            color=project.design_profile.axis_label_color
            or project.design_profile.foreground,
            fontsize=_png_font_size(float(visual.typography["axis_size"])),
            fontweight=project.design_profile.text_weight,
            ha="center",
            va="top",
        )
    _draw_png_axis_titles(figure, project, visual)
    _draw_png_date(figure, project, visual)


def _minimum_highlight_width(full_range_width: float, *, scale: float = 1.0) -> float:
    return min(_HIGHLIGHT_ENVELOPE_MAX_PX * scale,
               full_range_width * _HIGHLIGHT_ENVELOPE_RANGE_FRACTION)


def _minimum_highlight_envelope(
    start: datetime,
    end: datetime,
    domain: tuple[datetime, datetime],
    *,
    plot_width: float,
) -> tuple[datetime, datetime] | None:
    """Return a clipped visual envelope only when the exact zone is too narrow."""
    domain_start, domain_end = domain
    domain_seconds = (domain_end - domain_start).total_seconds()
    if domain_seconds <= 0 or plot_width <= 0 or end < start:
        return None
    exact_width = (end - start).total_seconds() / domain_seconds * plot_width
    target_width = _minimum_highlight_width(plot_width)
    if exact_width >= target_width or target_width == 0:
        return None
    envelope_seconds = domain_seconds * target_width / plot_width
    center = start + (end - start) / 2
    envelope_start = center - timedelta(seconds=envelope_seconds / 2)
    envelope_end = center + timedelta(seconds=envelope_seconds / 2)
    if envelope_start < domain_start:
        envelope_end += domain_start - envelope_start
        envelope_start = domain_start
    if envelope_end > domain_end:
        envelope_start -= envelope_end - domain_end
        envelope_end = domain_end
    return max(domain_start, envelope_start), min(domain_end, envelope_end)


def _draw_png_bar(figure: object, project: ProjectSpec, visual: object) -> None:
    chart_spec = project.chart_spec
    assert chart_spec is not None
    axes = _png_axes(figure, project, visual)
    assert visual.axes is not None and visual.axes.y_domain is not None
    axis_color = (
        project.design_profile.axis_label_color or project.design_profile.foreground
    )
    rendered_series = list(visual.series)
    if visual.bar is not None and visual.bar.race_enabled:
        rendered_series = sorted(rendered_series, key=lambda item: -item.value)[
            : visual.bar.race_top_n
        ]
    values = [series.value for series in rendered_series]
    categories = [series.label for series in rendered_series]
    colors = [series.color for series in rendered_series]
    focused_index = None
    positions = list(range(len(categories)))
    if chart_spec.chart_type == "horizontal_bar":
        _draw_rounded_barh(
            axes, positions, values, colors, visual, project, focused_index
        )
        axes.set_yticks(positions)
        axes.set_yticklabels(
            [
                "\n".join(
                    wrap_presentation_label(
                        label,
                        visual.layout["plot_box"].x * float(visual.canvas["width"])
                        - 36,
                        float(visual.typography["label_size"]),
                    )
                )
                for label in categories
            ],
            fontsize=_png_font_size(float(visual.typography["label_size"])),
        )
        axes.set_xlim(*visual.axes.y_domain)
        axes.set_xticks([float(tick.value) for tick in visual.axes.y_ticks])
        axes.set_xticklabels([tick.label for tick in visual.axes.y_ticks])
        axes.set_ylim(len(categories) - 0.5, -0.5)
        for index, series in enumerate(rendered_series):
            axes.text(
                series.value,
                index,
                f" {series.formatted_value}",
                color=axis_color,
                fontsize=_png_font_size(float(visual.typography["value_size"])),
                fontweight=project.design_profile.text_weight,
                ha="left" if series.value >= 0 else "right",
                va="center",
                clip_on=False,
            )
    else:
        _draw_rounded_bars(
            axes, positions, values, colors, visual, project, focused_index
        )
        # Patches do not update Matplotlib's categorical limits automatically.
        # Match SVG slots exactly, including the half-slot at both outer edges.
        slot_count = visual.bar.slot_count if visual.bar else len(categories)
        axes.set_xlim(-0.5, slot_count - 0.5)
        axes.set_xticks([])
        axes.set_ylim(*visual.axes.y_domain)
        axes.set_yticks([float(tick.value) for tick in visual.axes.y_ticks])
        axes.set_yticklabels([tick.label for tick in visual.axes.y_ticks])
        for index, series in enumerate(rendered_series):
            axes.annotate(
                series.formatted_value,
                xy=(index, series.value),
                xytext=(
                    0,
                    (visual.bar.value_label_gap if visual.bar else 12)
                    * 72
                    / 100
                    * (1 if series.value >= 0 else -1),
                ),
                textcoords="offset points",
                color=axis_color,
                fontsize=_png_font_size(float(visual.typography["value_size"])),
                fontweight=project.design_profile.text_weight,
                ha="center",
                va="bottom" if series.value >= 0 else "top",
                clip_on=False,
            )
            plot = visual.layout["plot_box"]
            lines = (
                visual.bar.category_lines.get(series.id, [series.label])
                if visual.bar
                else [series.label]
            )
            category_y = (
                plot.y
                + plot.height
                + (
                    (visual.bar.value_label_height + visual.bar.value_label_gap)
                    if visual.bar and visual.axes.y_domain[0] < 0
                    else 0
                )
                / visual.canvas["height"]
            )
            figure.text(
                plot.x + (index + 0.5) * plot.width / slot_count,
                1
                - category_y
                - (visual.bar.category_label_gap if visual.bar else 12)
                / visual.canvas["height"],
                "\n".join(lines),
                ha="center",
                va="top",
                linespacing=1.16,
                color=axis_color,
                fontweight=project.design_profile.text_weight,
                fontfamily=_png_font_family(str(visual.typography["font_family"])),
                fontsize=_png_font_size(float(visual.typography["label_size"])),
            )
    show_axes = visual.bar.show_axes if visual.bar is not None else True
    if not show_axes:
        if chart_spec.chart_type == "horizontal_bar":
            axes.set_xticks([])
        else:
            axes.set_yticks([])
    _style_png_axes(axes, project, visual, left=show_axes, bottom=show_axes)
    if show_axes:
        _draw_png_y_grid(axes, project, visual)
        _draw_png_axis_titles(figure, project, visual)
    _draw_png_date(figure, project, visual)


def _draw_rounded_barh(
    axes: object,
    positions: list[int],
    values: list[float],
    colors: list[str],
    visual: object,
    project: ProjectSpec,
    focused_index: int | None,
) -> None:
    """Draw horizontal bars with the same resolved corner setting as Remotion."""
    domain = visual.axes.y_domain
    span = domain[1] - domain[0]
    radius_px = visual.bar.corner_radius if visual.bar is not None else 0
    radius = (
        radius_px
        / max(1, visual.layout["plot_box"].width * visual.canvas["width"])
        * span
    )
    for index, (position, value, color) in enumerate(
        zip(positions, values, colors, strict=True)
    ):
        baseline = min(domain[1], max(domain[0], 0.0))
        displayed_value = min(domain[1], max(domain[0], value))
        left = min(baseline, displayed_value)
        width = abs(displayed_value - baseline)
        rounding = min(radius, width / 2, 0.34)
        axes.add_patch(
            FancyBboxPatch(
                (left, position - 0.34),
                width,
                0.68,
                boxstyle=f"round,pad=0,rounding_size={max(0, rounding)}",
                facecolor=to_rgba(
                    color,
                    project.design_profile.highlight_visuals.non_highlighted_opacity
                    if focused_index is not None and index != focused_index
                    else 1,
                ),
                edgecolor=(
                    project.design_profile.highlight_visuals.zone_color
                    or project.design_profile.accent
                    if index == focused_index
                    else "none"
                ),
                linewidth=2 if index == focused_index else 0,
            )
        )


def _draw_rounded_bars(
    axes: object,
    positions: list[int],
    values: list[float],
    colors: list[str],
    visual: object,
    project: ProjectSpec,
    focused_index: int | None,
) -> None:
    """Draw vertical bars with fixed rounded geometry."""
    domain = visual.axes.y_domain
    span = domain[1] - domain[0]
    radius_px = visual.bar.corner_radius if visual.bar is not None else 0
    radius = (
        radius_px
        / max(1, visual.layout["plot_box"].height * visual.canvas["height"])
        * span
    )
    bar_width = visual.bar.width_ratio if visual.bar is not None else 0.68
    for index, (position, value, color) in enumerate(
        zip(positions, values, colors, strict=True)
    ):
        baseline = min(domain[1], max(domain[0], 0.0))
        displayed_value = min(domain[1], max(domain[0], value))
        bottom = min(baseline, displayed_value)
        height = abs(displayed_value - baseline)
        rounding = min(radius, height / 2, bar_width / 2)
        axes.add_patch(
            FancyBboxPatch(
                (position - bar_width / 2, bottom),
                bar_width,
                height,
                boxstyle=f"round,pad=0,rounding_size={max(0, rounding)}",
                facecolor=to_rgba(
                    color,
                    project.design_profile.highlight_visuals.non_highlighted_opacity
                    if focused_index is not None and index != focused_index
                    else 1,
                ),
                edgecolor=(
                    project.design_profile.highlight_visuals.zone_color
                    or project.design_profile.accent
                    if index == focused_index
                    else "none"
                ),
                linewidth=2 if index == focused_index else 0,
            )
        )


def _draw_png_pie(figure: object, project: ProjectSpec, visual: object) -> None:
    chart_spec = project.chart_spec
    assert chart_spec is not None and visual.pie is not None
    axes = _png_pie_axes(figure, visual)
    series_by_category = {series.id: series for series in visual.series}
    canvas_width = float(visual.canvas["width"])
    canvas_height = float(visual.canvas["height"])
    center_x = visual.pie.center_x * canvas_width
    center_y = visual.pie.center_y * canvas_height
    radius = visual.pie.outer_radius * canvas_width
    label_entries: list[tuple[str, str, float, float]] = []
    for slice_geometry in _current_pie_slices(chart_spec, visual):
        series = series_by_category[slice_geometry.category]
        axes.add_patch(
            Wedge(
                (center_x, center_y),
                radius,
                slice_geometry.start_angle,
                slice_geometry.end_angle,
                width=(radius - radius * project.design_profile.donut_inner_radius)
                if chart_spec.chart_type == "donut"
                else None,
                facecolor=series.color,
                edgecolor=project.design_profile.background,
                linewidth=1,
            )
        )
        text = _pie_label_text(project, series.id, series.label, slice_geometry.value)
        if text:
            label_entries.append(
                (
                    series.id,
                    text,
                    slice_geometry.start_angle,
                    slice_geometry.end_angle,
                )
            )
    if chart_spec.chart_type == "donut" and visual.current_date_text:
        figure.text(
            visual.pie.center_x,
            1 - visual.pie.center_y,
            "Current\n" + visual.current_date_text,
            color=project.design_profile.foreground,
            fontsize=_png_font_size(float(visual.typography["current_date_size"])),
            fontweight=project.design_profile.text_weight,
            ha="center",
            va="center",
        )
    label_bounds = visual.pie.label_bounds
    labels = _layout_pie_direct_labels(
        label_entries,
        center_x=center_x,
        center_y=center_y,
        radius=radius,
        bounds=(
            label_bounds.x * canvas_width if label_bounds else 32,
            label_bounds.y * canvas_height if label_bounds else 110,
            (label_bounds.x + label_bounds.width) * canvas_width
            if label_bounds
            else canvas_width - 32,
            (label_bounds.y + label_bounds.height) * canvas_height
            if label_bounds
            else canvas_height - 48,
        ),
        font_size=visual.pie.label_font_size or float(visual.typography["label_size"]),
        gap=(visual.pie.label_gap or 0.018) * canvas_width,
        fixed_label_width=(
            visual.pie.label_maximum_width * canvas_width
            if visual.pie.label_maximum_width
            else None
        ),
        fixed_label_widths=(
            {
                category: value * canvas_width
                for category, value in visual.pie.label_widths.items()
            }
            if visual.pie.label_widths
            else None
        ),
        fixed_text_widths={
            category: value * canvas_width
            for category, value in visual.pie.label_text_widths.items()
        },
        fixed_label_heights=(
            {
                category: value * canvas_height
                for category, value in visual.pie.label_heights.items()
            }
            if visual.pie.label_heights
            else None
        ),
    )
    for label in labels:
        axes.text(
            label.text_x,
            label.text_y,
            "\n".join(label.lines),
            color=project.design_profile.foreground,
            fontsize=_png_font_size(
                visual.pie.label_font_size or float(visual.typography["label_size"])
            ),
            fontweight=project.design_profile.text_weight,
            ha="center",
            va="center",
        )
    if chart_spec.chart_type != "donut":
        _draw_png_date(figure, project, visual)


def _style_png_axes(
    axes: object, project: ProjectSpec, visual: object, *, left: bool, bottom: bool
) -> None:
    axis_color = (
        project.design_profile.axis_label_color or project.design_profile.foreground
    )
    axes.tick_params(
        colors=axis_color,
        labelsize=_png_font_size(float(visual.typography["axis_size"])),
        length=0,
        pad=8,
    )
    for name, spine in axes.spines.items():
        spine.set_visible((name == "left" and left) or (name == "bottom" and bottom))
        spine.set_color(axis_color)
        spine.set_linewidth(1.2)


def _draw_png_y_grid(axes: object, project: ProjectSpec, visual: object) -> None:
    """Draw resolved grid values directly, including previews with custom tick text."""
    if visual.axes is None or not visual.axes.show_grid:
        return
    chart_spec = project.chart_spec
    if chart_spec is not None and chart_spec.chart_type == "horizontal_bar":
        for position in range(len(visual.category_order)):
            axes.axhline(
                position,
                color=project.design_profile.muted,
                alpha=0.22,
                linewidth=0.8,
                zorder=0,
            )
        return
    for tick in visual.axes.y_ticks:
        axes.axhline(
            float(tick.value),
            color=project.design_profile.muted,
            alpha=0.22,
            linewidth=0.8,
            zorder=0,
        )


def _draw_png_axis_titles(figure: object, project: ProjectSpec, visual: object) -> None:
    """Place axis titles in the shared page-level boxes used by Remotion."""
    for axes in figure.axes:
        for label in [*axes.get_xticklabels(), *axes.get_yticklabels()]:
            label.set_fontweight(project.design_profile.text_weight)
            label.set_fontfamily(
                _png_font_family(str(visual.typography["font_family"]))
            )
    chart_spec = project.chart_spec
    if chart_spec is None or not project.design_profile.show_axis_titles:
        return
    if chart_spec.chart_type in {"pie", "donut"}:
        return
    horizontal = chart_spec.chart_type == "horizontal_bar"
    x_label = chart_spec.labels.y if horizontal else chart_spec.labels.x
    y_label = chart_spec.labels.x if horizontal else chart_spec.labels.y
    color = project.design_profile.axis_label_color or project.design_profile.foreground
    style = {
        "color": color,
        "fontsize": _png_font_size(project.design_profile.axis_title_size),
        "fontweight": project.design_profile.text_weight,
        "fontfamily": _png_font_family(str(visual.typography["font_family"])),
    }
    x_box = visual.layout["x_axis_title_box"]
    y_box = visual.layout["y_axis_title_box"]
    show_x_axis = chart_spec.axes.show_x_axis
    show_y_axis = chart_spec.axes.show_y_axis
    if show_x_axis:
        figure.text(
            x_box.x + x_box.width / 2,
            1 - x_box.y - x_box.height / 2,
            x_label,
            ha="center",
            va="center",
            **style,
        )
    if show_y_axis:
        figure.text(
            y_box.x + y_box.width / 2,
            1 - y_box.y - y_box.height / 2,
            y_label,
            ha="center",
            va="center",
            rotation=90,
            **style,
        )


def _draw_png_date(figure: object, project: ProjectSpec, visual: object) -> None:
    if not visual.current_date_text:
        return
    box = visual.layout["current_date_box"]
    figure.text(
        0.5,
        1 - box.y - box.height / 2,
        f"Current: {visual.current_date_text}",
        color=project.design_profile.foreground,
        fontsize=_png_font_size(
            float(
                visual.typography.get(
                    "current_date_size", float(visual.typography["axis_size"]) * 1.3
                )
            )
        ),
        fontfamily=_png_font_family(str(visual.typography["font_family"])),
        fontweight=project.design_profile.text_weight,
        ha="center",
        va="top",
    )


def _draw_png_highlight_text(
    figure: object, project: ProjectSpec, visual: object
) -> None:
    """Render every enabled wording above its own rendered line-chart zone."""
    for label in _png_highlight_labels(figure, project, visual):
        artist = figure.text(
            label.x / float(visual.canvas["width"]),
            1 - label.top / float(visual.canvas["height"]),
            label.text,
            **_png_highlight_text_style(project, visual),
        )
        artist.set_gid(f"highlight-label:{label.identifier}")


@dataclass(frozen=True)
class _PngHighlightLabel:
    identifier: str
    text: str
    x: float
    top: float
    width: float
    height: float


def _png_highlight_text_style(project: ProjectSpec, visual: object) -> dict:
    return {
        "color": project.design_profile.highlight_visuals.text_color
        or project.design_profile.foreground,
        "fontsize": _png_font_size(float(visual.typography["axis_size"])),
        "fontfamily": _png_font_family(str(visual.typography["font_family"])),
        "fontweight": project.design_profile.text_weight,
        "ha": "center",
        "va": "top",
        "multialignment": "center",
        "linespacing": 1.2,
    }


def _png_highlight_labels(
    figure: object, project: ProjectSpec, visual: object
) -> list[_PngHighlightLabel]:
    """Measure PNG text in actual output pixels and stack colliding boxes upward."""
    domain = visual.axes.x_domain if visual.axes else None
    if domain is None or domain[1] <= domain[0]:
        return []
    axis = _visual_time_axis(visual)
    if axis:
        domain = tuple(axis.date(value) for value in domain)
    width, height = float(visual.canvas["width"]), float(visual.canvas["height"])
    plot = visual.layout["plot_box"]
    margin, gap = width * 0.04, 12.0
    renderer = figure.canvas.get_renderer()
    style = _png_highlight_text_style(project, visual)

    def measure(value: str) -> tuple[float, float]:
        bounds = Text(text=value, figure=figure, **style).get_window_extent(renderer)
        return bounds.width, bounds.height

    labels: list[_PngHighlightLabel] = []
    for identifier, start, end, text in _line_story_moments(project):
        if not text:
            continue
        if axis:
            start, end = axis.date(start), axis.date(end)
        envelope = _minimum_highlight_envelope(
            start, end, domain, plot_width=plot.width * width
        )
        start, end = envelope or (max(start, domain[0]), min(end, domain[1]))
        center = (start + (end - start) / 2 - domain[0]) / (domain[1] - domain[0])
        anchor = (plot.x + center * plot.width) * width
        # Use the real anchor's side space, not a shared assumed-width clamp.
        available = min(
            width * 0.60,
            max(width * 0.22, 2 * min(anchor - margin, width - margin - anchor)),
        )
        lines: list[str] = []
        for paragraph in text.replace("\\n", "\n").split("\n"):
            current = ""
            for word in paragraph.split():
                candidate = f"{current} {word}".strip()
                if current and measure(candidate)[0] > available:
                    lines.append(current)
                    current = word
                else:
                    current = candidate
            lines.append(current)
        wrapped = "\n".join(lines)
        label_width, label_height = measure(wrapped)
        x = max(margin + label_width / 2, min(anchor, width - margin - label_width / 2))
        top = plot.y * height - gap - label_height
        while True:
            collisions = [
                other
                for other in labels
                if (
                    abs(x - other.x) < (label_width + other.width) / 2 + gap
                    and top < other.top + other.height + gap
                    and top + label_height + gap > other.top
                )
            ]
            if not collisions:
                break
            top = min(other.top for other in collisions) - gap - label_height
        labels.append(
            _PngHighlightLabel(identifier, wrapped, x, top, label_width, label_height)
        )
    return labels


def _reserve_png_highlight_space(
    figure: object, project: ProjectSpec, visual: object
) -> object:
    """Grow only the static annotation lane; never change the MP4 visual contract."""
    labels = _png_highlight_labels(figure, project, visual)
    if not labels:
        return visual
    height = float(visual.canvas["height"])
    renderer = figure.canvas.get_renderer()
    title_bottom = max(
        (height - artist.get_window_extent(renderer).y0 for artist in figure.texts),
        default=height * 0.04,
    )
    shift = max(0.0, title_bottom + 16 - min(label.top for label in labels)) / height
    if shift == 0:
        return visual
    plot = visual.layout["plot_box"]
    if shift >= plot.height - 0.12:
        raise ProjectExportError(
            "Too many highlight titles to fit this PNG. Shorten the titles or use a taller canvas."
        )
    updated_plot = plot.model_copy(
        update={"y": plot.y + shift, "height": plot.height - shift}
    )
    layout = dict(visual.layout)
    layout["plot_box"] = updated_plot
    layout["y_axis_title_box"] = updated_plot.model_copy(
        update={
            "x": layout["y_axis_title_box"].x,
            "width": layout["y_axis_title_box"].width,
        }
    )

    def remap(y: float) -> float:
        return updated_plot.y + (y - plot.y) / plot.height * updated_plot.height

    ordered = sorted(visual.labels, key=lambda label: label.anchor_y or label.y)
    anchors = [
        remap(label.anchor_y if label.anchor_y is not None else label.y)
        for label in ordered
    ]
    positions = position_multiline_labels(
        anchors,
        [label.height for label in ordered],
        updated_plot.y,
        layout["legend_box"].y + layout["legend_box"].height,
        12 / height,
    )
    return visual.model_copy(
        update={
            "layout": layout,
            "labels": [
                label.model_copy(
                    update={
                        "y": position,
                        "anchor_y": anchor,
                        "displaced": (
                            not math.isclose(position, anchor, abs_tol=0.001)
                            or (bool(visual.time_axis) and label.displaced)
                        ),
                    }
                )
                for label, position, anchor in zip(
                    ordered, positions, anchors, strict=True
                )
            ],
        }
    )


def _line_story_moments(
    project: ProjectSpec,
) -> list[tuple[str, datetime, datetime, str | None]]:
    """Normalize movement and research moments for line rendering adapters."""
    moments = [
        (
            item.id,
            *story_moment_display_interval(project, item),
            _highlight_overlay(project, item).annotation,
        )
        for item in _enabled_highlights(project)
    ]
    moments.extend(
        (
            item.id,
            *story_moment_display_interval(project, item),
            item.active_copy.text if item.active_copy else None,
        )
        for item in _selected_research_highlights(project)
    )
    moments.extend(
        (item.id, *story_moment_display_interval(project, item), item.active_copy.text)
        for item in project.custom_highlights
        if item.enabled
    )
    return sorted(moments, key=lambda item: (item[1], item[2], item[0]))


def _enabled_highlights(project: ProjectSpec) -> list[HighlightSpec]:
    """Keep all user-selected highlights in a stable chronological render order."""
    return sorted(
        (item for item in project.highlights if item.enabled),
        key=lambda item: (
            item.start_timestamp,
            item.end_timestamp,
            item.display_order,
            item.id,
        ),
    )


def _selected_research_highlights(project: ProjectSpec) -> list[ResearchHighlightSpec]:
    return sorted(
        (
            item
            for item in project.research_highlights
            if item.selected and item.enabled
        ),
        key=lambda item: (item.start_timestamp, item.display_order, item.id),
    )


def _static_category_highlight(
    project: ProjectSpec,
) -> HighlightSpec | ResearchHighlightSpec | CustomHighlightSpec | None:
    """Choose the one category emphasis represented by a static artifact."""
    highlights = _enabled_highlights(project)
    movement = next(
        (item for item in highlights if item.id == project.primary_highlight_id),
        highlights[0] if highlights else None,
    )
    if movement is not None:
        return movement
    return next(
        (
            item
            for item in _selected_research_highlights(project)
            if item.related_series_ids
        ),
        next(
            (
                item
                for item in sorted(
                    project.custom_highlights,
                    key=lambda item: (item.start_timestamp, item.id),
                )
                if item.enabled
            ),
            None,
        ),
    )


def _category_emphasis_svg_attributes(project: ProjectSpec, category: str) -> str:
    """Return static SVG emphasis using stable category-to-series identity."""
    highlight = _static_category_highlight(project)
    if highlight is None:
        return ""
    if not story_moment_series_ids(highlight):
        return ""
    if _is_category_highlight_target(project, category, highlight):
        color = (
            project.design_profile.highlight_visuals.zone_color
            or project.design_profile.accent
        )
        return f'stroke="{color}" stroke-width="3" style="filter:brightness(1.12)"'
    return (
        f'opacity="{project.design_profile.highlight_visuals.non_highlighted_opacity}"'
    )


def _is_category_highlight_target(
    project: ProjectSpec,
    category: str,
    highlight: HighlightSpec | ResearchHighlightSpec | CustomHighlightSpec,
) -> bool:
    """Match a display category to an immutable highlight series ID."""
    if project.chart_spec is None:
        return False
    series_id = _category_series_ids(project.chart_spec).get(category, category)
    target_ids = story_moment_series_ids(highlight)
    return series_id in target_ids


def _draw_png_layout_diagnostics(figure: object, visual: object) -> None:
    """Draw page-level resolver anchors for local layout debugging only."""
    for name, box in visual.layout.items():
        figure.add_artist(
            Rectangle(
                (box.x, 1 - box.y - box.height),
                box.width,
                box.height,
                edgecolor="#d13c7b",
                facecolor="none",
                linewidth=0.8,
                linestyle="--",
                transform=figure.transFigure,
            )
        )
        figure.text(box.x, 1 - box.y, name, color="#d13c7b", fontsize=8, va="bottom")
    if visual.pie is not None:
        figure.add_artist(
            plt.Circle(
                (visual.pie.center_x, 1 - visual.pie.center_y),
                visual.pie.outer_radius,
                edgecolor="#d13c7b",
                facecolor="none",
                linewidth=0.8,
                linestyle=":",
                transform=figure.transFigure,
            )
        )


def _png_font_family(requested: str) -> str:
    """Use the requested family when installed, else the stable Matplotlib fallback."""
    requested = {
        "Arial": "DejaVu Sans",
        "Georgia": "DejaVu Serif",
        "Liberation Sans": "DejaVu Sans",
        "Liberation Serif": "DejaVu Serif",
        "Liberation Mono": "DejaVu Sans Mono",
    }.get(requested, requested)
    available = {item.name.casefold() for item in font_manager.fontManager.ttflist}
    return requested if requested.casefold() in available else "DejaVu Sans"


def _png_font_size(css_pixels: float) -> float:
    """Translate the resolved CSS-pixel token to Matplotlib points."""
    return css_pixels * 72 / _PNG_DPI


def render_project_html(
    project: ProjectSpec,
    output_path: Path,
) -> None:
    """Write one self-contained interactive SVG embed for all supported charts."""
    source_project = _with_export_active_copy(project)
    project = project_for_presentation(source_project)
    chart_spec = project.chart_spec
    if chart_spec is None:
        raise ProjectExportError("Project has no selected chart")
    design = project.design_profile
    visual = resolve_chart_visual(project)
    width = 960
    height = round(
        width * project.export_settings.height / project.export_settings.width
    )
    resolved_plot = visual.layout["plot_box"]
    plot = {
        "x": resolved_plot.x * width,
        "y": resolved_plot.y * height,
        "width": resolved_plot.width * width,
        "height": resolved_plot.height * height,
    }
    if chart_spec.chart_type == "line":
        chart_svg = _line_svg(project, plot, visual=visual)
    elif chart_spec.chart_type in {"vertical_bar", "horizontal_bar"}:
        chart_svg = _bar_svg(project, plot, visual=visual)
    else:
        chart_svg = _pie_svg(project, plot, visual=visual)
    category_chart = chart_spec.chart_type != "line"
    story_svg = (
        _html_category_story_svg(project, visual, width, height)
        if category_chart
        else ""
    )
    date_svg = _html_current_date_svg(project, visual, width, height)
    annotations = (
        ""
        if category_chart
        else "".join(
            f'<span class="annotation">{html.escape(text)}</span>'
            for text in _all_annotation_text(project)
        )
    )
    title_box = visual.layout["title_box"]
    title_x = (title_box.x + title_box.width / 2) * width
    canvas_scale = width / visual.canvas["width"]
    title_size = float(visual.typography["title_size"]) * canvas_scale
    title_y = (
        visual.title.first_baseline * canvas_scale
        if visual.title
        else title_box.y * height + title_size
    )
    title_tspans = (
        "".join(
            f'<tspan x="{title_x}" dy="{0 if index == 0 else visual.title.line_height * canvas_scale}">{html.escape(line)}</tspan>'
            for index, line in enumerate(visual.title.lines)
        )
        if visual.title
        else _html_title_tspans(
            resolve_chart_title(project),
            title_x,
            float(visual.typography.get("title_line_height", 1.08))
            * float(visual.typography["title_size"]),
        )
    )
    background_svg = (
        ""
        if design.transparent_background
        else f'<rect width="{width}" height="{height}" fill="{design.background}" />'
    )
    if visual.background_gradient is not None:
        canvas_width = int(visual.canvas["width"])
        canvas_height = int(visual.canvas["height"])
        background_svg = (
            f'<g transform="scale({width / canvas_width} {height / canvas_height})">'
            f'{_svg_gradient(visual.background_gradient, canvas_width, canvas_height)}</g>'
        )
    if visual.background_image_png:
        background_svg += (
            f'<image width="{width}" height="{height}" preserveAspectRatio="none" '
            f'href="data:image/png;base64,{visual.background_image_png}" />'
        )
    project_json = json.dumps(
        source_project.model_dump(mode="json", by_alias=True), separators=(",", ":")
    ).replace("<", "\\u003c")
    title_svg = (
        f'<text x="{title_x:.2f}" y="{title_y:.2f}" fill="{visual.typography["title_color"]}" stroke="{visual.typography["title_stroke_color"]}" stroke-width="{float(visual.typography["title_stroke_size"]) * canvas_scale:.2f}" paint-order="stroke fill" font-size="{title_size:.2f}" font-weight="{int(visual.typography["title_weight"])}" letter-spacing="0" text-anchor="middle">{title_tspans}</text>'
        if design.show_chart_title
        else ""
    )
    document = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(resolve_chart_title(project))}</title>
<style>
{visual.typography.get("font_css", "")}
body {{ margin:0; background:{"transparent" if design.transparent_background else design.background}; color:{design.foreground}; font-family:{html.escape(str(visual.typography["font_family"]))},sans-serif; font-weight:{design.text_weight}; font-synthesis:none; }}
main {{ max-width:960px; margin:auto; padding:24px; }}
svg {{ width:100%; height:auto; }} .axis {{ stroke:{design.muted}; }}
.label {{ fill:{design.axis_label_color or design.foreground}; font-size:{design.axis_label_size}px; }}
.annotation {{ display:inline-block; margin:8px 8px 0 0; padding:6px 9px; border:1px solid {design.accent}; }}
.mark {{ transition:opacity .15s ease; }} .mark:hover {{ opacity:.72; }}
</style></head><body><main>
<svg viewBox="0 0 {width} {height}" role="img" aria-labelledby="title desc">
<title id="title">{html.escape(resolve_chart_title(project))}</title>
<desc id="desc">{html.escape(chart_spec.chart_type)} chart.</desc>
{background_svg}
{title_svg}
{story_svg}
{chart_svg}
{date_svg}
</svg><section aria-label="Chart annotations">{annotations}</section>
<script type="application/json" id="datareel-project">{project_json}</script>
</main></body></html>"""
    output_path.write_text(document, encoding="utf-8")


def _html_title_tspans(value: str, center_x: float, line_height: float = 30) -> str:
    """Create centered SVG title lines using the same deterministic wrapping rule."""
    lines = _wrap_presentation_title(value).splitlines() or [value]
    return "".join(
        f'<tspan x="{center_x}" dy="{0 if index == 0 else line_height}">{html.escape(line)}</tspan>'
        for index, line in enumerate(lines)
    )


def _html_current_date_svg(
    project: ProjectSpec, visual: object, width: int, height: int
) -> str:
    """Keep the final date centered on the complete embed canvas."""
    if not visual.current_date_text:
        return ""
    chart_spec = project.chart_spec
    assert chart_spec is not None
    font_size = (
        float(
            visual.typography.get(
                "current_date_size", float(visual.typography["axis_size"]) * 1.3
            )
        )
        * width
        / visual.canvas["width"]
    )
    if chart_spec.chart_type == "donut" and visual.pie is not None:
        center_x = visual.pie.center_x * width
        center_y = visual.pie.center_y * height
        line_height = font_size * 1.14
        return (
            f'<text class="current-date" x="{center_x:.2f}" dominant-baseline="central" '
            f'y="{center_y - line_height / 2:.2f}" fill="{project.design_profile.foreground}" '
            f'font-size="{font_size:.2f}" font-weight="{project.design_profile.text_weight}" text-anchor="middle">'
            f'<tspan x="{center_x:.2f}">Current</tspan>'
            f'<tspan x="{center_x:.2f}" dy="{line_height:.2f}">{html.escape(visual.current_date_text)}</tspan>'
            "</text>"
        )
    box = visual.layout["current_date_box"]
    center_y = (box.y + box.height / 2) * height
    return (
        f'<text class="current-date" x="{width / 2:.2f}" y="{center_y:.2f}" '
        f'fill="{project.design_profile.foreground}" font-size="{font_size:.2f}" '
        f'font-weight="{project.design_profile.text_weight}" text-anchor="middle">Current: '
        f"{html.escape(visual.current_date_text)}</text>"
    )


def _html_category_story_svg(
    project: ProjectSpec, visual: object, width: int, height: int
) -> str:
    highlight = _static_category_highlight(project)
    if highlight is None:
        return ""
    text = (
        _highlight_overlay(project, highlight).annotation
        if isinstance(highlight, HighlightSpec)
        else highlight.active_copy.text
        if highlight.active_copy
        else None
    )
    if not text:
        return ""
    box = visual.layout["story_text_box"]
    font_size = float(visual.typography["axis_size"])
    maximum = max(8, int(box.width * width / (font_size * 0.56)))
    lines = _wrap_presentation_title(text, maximum).splitlines()
    center_x = (box.x + box.width / 2) * width
    center_y = (box.y + box.height / 2) * height
    line_height = font_size * 1.22
    first_y = center_y - (len(lines) - 1) * line_height / 2
    tspans = "".join(
        f'<tspan x="{center_x:.2f}" y="{first_y + index * line_height:.2f}">{html.escape(line)}</tspan>'
        for index, line in enumerate(lines)
    )
    color = (
        project.design_profile.highlight_visuals.text_color
        or project.design_profile.foreground
    )
    return (
        f'<text class="highlight-story" fill="{color}" font-size="{font_size:.2f}" '
        f'font-weight="{project.design_profile.text_weight}" text-anchor="middle">{tspans}</text>'
    )


def render_project_mp4(
    project: ProjectSpec,
    output_path: Path,
    *,
    renderer_path: Path | None = None,
) -> RenderProcessResult:
    """Build verified VideoInput and invoke the existing Remotion CLI workflow."""
    resolved_output = output_path.resolve()
    node = shutil.which("node")
    npm = shutil.which("npm")
    if node is None:
        raise ProjectExportError(
            "Node.js was not found on PATH", code="renderer_unavailable",
        )
    if npm is None:
        raise ProjectExportError("npm was not found on PATH", code="renderer_unavailable")
    resolved_renderer = renderer_path or Path(project.export_settings.renderer_path)
    resolved_renderer = resolved_renderer.resolve()
    if not (resolved_renderer / "package.json").is_file():
        raise ProjectExportError(
            f"Renderer was not found: {resolved_renderer}", code="renderer_unavailable",
        )
    if project.design_profile.transparent_background:
        raise ProjectExportError(
            "Transparent backgrounds are supported for PNG and HTML exports. "
            "The current MP4/H.264 renderer does not preserve alpha."
        )
    video_input = project_video_input(project)
    input_path = resolved_output.with_suffix(".video-input.json")
    input_path.write_text(
        video_input.model_dump_json(by_alias=True, indent=2) + "\n",
        encoding="utf-8",
    )
    command = [npm, "run", "render", "--", str(input_path), str(resolved_output)]
    renderer_environment = os.environ.copy()
    for name in tuple(renderer_environment):
        if name.upper().endswith(
            (
                "_API_KEY",
                "_SERVICE_KEY",
                "_SECRET_KEY",
                "_TOKEN",
                "_SECRET",
                "_PASSWORD",
                "DATABASE_URL",
            )
        ):
            renderer_environment.pop(name)
    try:
        result = subprocess.run(
            command,
            cwd=resolved_renderer,
            capture_output=True,
            env=renderer_environment,
            shell=False,
            encoding="utf-8",
            errors="replace",
            timeout=900,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        stdout = getattr(exc, "stdout", "") or ""
        stderr = getattr(exc, "stderr", "") or ""
        raise ProjectExportError(
            f"Remotion rendering failed to start: {exc}",
            stdout=stdout,
            stderr=stderr,
            code=(
                "renderer_process_timeout" if isinstance(exc, subprocess.TimeoutExpired)
                else "renderer_unavailable"
            ),
        ) from exc
    if result.returncode != 0:
        details = result.stderr.strip() or result.stdout.strip() or "unknown error"
        code = {
            31: "render_input_rejected",
            32: "render_output_setup_failed",
            33: "renderer_dependencies_missing",
            34: "remotion_render_failed",
            35: "frame_check_failed",
            36: "blank_frames_detected",
        }.get(result.returncode, "remotion_failed")
        if code == "remotion_render_failed":
            # Convert known renderer failures to fixed categories, never raw log text.
            if "Failed to launch the browser process!" in result.stderr:
                code = "browser_launch_failed"
            elif "ff_frame_thread_encoder_init failed" in result.stderr:
                code = "encoder_start_failed"
        raise ProjectExportError(
            f"Remotion rendering failed: {details}",
            stdout=result.stdout,
            stderr=result.stderr,
            exit_code=result.returncode,
            code=code,
        )
    if not resolved_output.is_file():
        raise ProjectExportError(
            "Remotion reported success but no MP4 was created", code="remotion_failed",
        )
    return RenderProcessResult(
        stdout=result.stdout,
        stderr=result.stderr,
        exit_code=result.returncode,
    )


def project_video_input(project: ProjectSpec) -> VideoInput:
    """Derive renderer input solely from one persisted project snapshot."""
    project = project_for_presentation(_with_export_active_copy(project))
    chart_spec = project.chart_spec
    if chart_spec is None:
        raise ProjectExportError("Project has no selected chart")
    # The timeline is derived data. Rebuild it at the renderer boundary so a
    # project saved under an older scheduling rule cannot retain a one-frame
    # category highlight indefinitely.
    highlight_timeline, highlight_schedule_warnings = plan_highlight_schedule(project)
    if highlight_schedule_warnings:
        raise ProjectExportError(highlight_schedule_warnings[0])
    highlights = [item for item in project.highlights if item.enabled]
    research_highlights = [
        item for item in project.research_highlights if item.selected and item.enabled
    ]
    custom_highlights = [item for item in project.custom_highlights if item.enabled]
    is_line_chart = chart_spec.chart_type == "line"
    movements = [_movement_from_highlight(project, item) for item in highlights]
    movement_ids = [item.id for item in movements]
    annotations = [
        ChartAnnotation(
            id=f"highlight-{item.id}",
            kind="movement",
            label=item.active_copy.text if item.active_copy else None,
            movement_id=item.id,
        )
        for item in highlights
    ]
    render_chart_spec = chart_spec.model_copy(
        update={"movement_ids": movement_ids, "annotations": annotations}
    )
    primary = next(
        (item for item in movements if item.id == project.primary_highlight_id),
        None,
    )
    primary_highlight = (
        Highlight(
            start_timestamp=primary.start_timestamp,
            end_timestamp=primary.end_timestamp,
            start_value=primary.start_value,
            end_value=primary.end_value,
            change=primary.change,
            absolute_change=primary.absolute_change,
        )
        if primary is not None
        else None
    )
    # Visibility is the user's enabled selection; the timeline only determines
    # when each one appears. A stale derived schedule must never hide a saved
    # highlight from the renderer contract.
    visible_ids = [item.id for item in highlights]
    story_annotations = (
        [
            StoryAnnotation(
                id=item.id,
                source_type="movement",
                start_timestamp=item.start_timestamp,
                end_timestamp=item.end_timestamp,
                display_start_timestamp=interval[0],
                display_end_timestamp=interval[1],
                headline=item.active_copy.text if item.active_copy else "",
                related_series_ids=story_moment_series_ids(item),
            )
            for item in highlights
            for interval in [story_moment_display_interval(project, item)]
        ]
        + [
            StoryAnnotation(
                id=item.id,
                source_type="research",
                start_timestamp=item.start_timestamp,
                end_timestamp=item.end_timestamp,
                display_start_timestamp=interval[0],
                display_end_timestamp=interval[1],
                headline=item.active_copy.text if item.active_copy else "",
                related_series_ids=story_moment_series_ids(item),
            )
            for item in research_highlights
            for interval in [story_moment_display_interval(project, item)]
        ]
        + [
            StoryAnnotation(
                id=item.id,
                source_type="manual",
                start_timestamp=item.start_timestamp,
                end_timestamp=item.end_timestamp,
                display_start_timestamp=interval[0],
                display_end_timestamp=interval[1],
                headline=item.active_copy.text,
                related_series_ids=story_moment_series_ids(item),
            )
            for item in custom_highlights
            for interval in [story_moment_display_interval(project, item)]
        ]
    )
    primary_series = project.selected_series[0] if project.selected_series else None
    return VideoInput(
        schema_version="2.0"
        if custom_highlights
        or any(
            item.presentation_override for item in [*highlights, *research_highlights]
        )
        else "1.0",
        title=resolve_chart_title(project),
        label=render_chart_spec.labels.y,
        unit=render_chart_spec.unit,
        unit_metadata=render_chart_spec.unit_metadata,
        formatting=render_chart_spec.formatting,
        chart_spec=render_chart_spec,
        category_series_ids=_category_series_ids(render_chart_spec),
        series=[
            _series_with_display_name(project, item) for item in project.selected_series
        ]
        if render_chart_spec.chart_type == "line"
        else [],
        points=primary_series.points if primary_series is not None else [],
        highlight=primary_highlight if is_line_chart else None,
        movements=movements,
        primary_movement_id=project.primary_highlight_id,
        visible_movement_ids=visible_ids,
        highlight_timeline=[
            item.model_dump(mode="json") for item in highlight_timeline
        ],
        highlight_overlays=[
            *(_highlight_overlay(project, item) for item in highlights),
            *(
                HighlightOverlay(
                    highlight_id=item.id,
                    title=item.headline,
                    annotation=item.active_copy.text if item.active_copy else None,
                )
                for item in research_highlights
            ),
            *(
                HighlightOverlay(highlight_id=item.id, annotation=item.active_copy.text)
                for item in custom_highlights
            ),
        ],
        story_annotations=story_annotations,
        data_timeline_seconds=(
            calculate_data_reveal_seconds(project)
            if is_line_chart or highlights or research_highlights or custom_highlights
            else None
        ),
        design_profile=project.design_profile.model_dump(mode="json", by_alias=True),
        source_attribution=None,
        visual_spec=resolve_chart_visual(project),
        width=project.export_settings.width,
        height=project.export_settings.height,
        fps=project.export_settings.fps,
        duration_seconds=project.export_settings.video_duration_seconds,
    )


def _with_export_active_copy(project: ProjectSpec) -> ProjectSpec:
    """Normalize bypassed legacy in-memory models before the renderer boundary."""
    highlights: list[HighlightSpec] = []
    for item in project.highlights:
        if item.active_copy is not None:
            highlights.append(item)
            continue
        options = movement_default_copy_options(project, item)
        copy = StoryMomentCopy(
            text=item.selected_text.highlight_text or options[0].text,
            source="manual" if item.selected_text.highlight_text else "default",
            updated_at=project.updated_at,
        )
        highlights.append(
            item.model_copy(
                update={
                    "active_copy": copy,
                    "default_copy_options": item.default_copy_options or options,
                }
            )
        )
    research = [
        item
        if item.active_copy is not None
        else item.model_copy(
            update={
                "active_copy": StoryMomentCopy(
                    text=item.selected_text.highlight_text
                    or concise_research_title(item.headline),
                    source=(
                        "manual" if item.selected_text.highlight_text else "research"
                    ),
                    updated_at=project.updated_at,
                )
            }
        )
        for item in project.research_highlights
    ]
    return project.model_copy(
        update={"highlights": highlights, "research_highlights": research}
    )


def _display_name(project: ProjectSpec, identifier: str, fallback: str) -> str:
    style = project.design_profile.series_styles.get(identifier)
    return style.display_name if style and style.display_name else fallback


def _pie_label_text(
    project: ProjectSpec,
    category: str,
    display_name: str,
    value: float,
) -> str:
    """Build direct pie text using the same saved visibility settings as video."""
    chart_spec = project.chart_spec
    assert chart_spec is not None
    parts = [display_name] if chart_spec.show_slice_labels else []
    if chart_spec.show_slice_percentages:
        parts.append(_format_project_value(project, value))
    return "\n".join(parts)


def _series_with_display_name(project: ProjectSpec, series):
    return series.model_copy(
        update={"label": _display_name(project, series.source, series.label)}
    )


def _category_series_ids(chart_spec) -> dict[str, str]:
    """Map immutable category keys to immutable series IDs for category renderers."""
    if chart_spec.chart_type == "line" or not chart_spec.data.series_ids:
        return {}
    categories = (
        [item.category for item in chart_spec.category_timeline[0].values]
        if chart_spec.category_timeline
        else [
            item.category
            for item in (
                chart_spec.bar_data
                if chart_spec.chart_type in {"vertical_bar", "horizontal_bar"}
                else chart_spec.slice_data
            )
        ]
    )
    return dict(zip(categories, chart_spec.data.series_ids, strict=True))


def _chart_spec_with_display_names(project: ProjectSpec, chart_spec):
    """Copy category labels for renderers while retaining stable series IDs."""
    identifiers = chart_spec.data.series_ids

    def label(index: int, fallback: str) -> str:
        identifier = identifiers[index] if index < len(identifiers) else fallback
        return _display_name(project, identifier, fallback)

    return chart_spec.model_copy(
        update={
            "bar_data": [
                item.model_copy(update={"category": label(index, item.category)})
                for index, item in enumerate(chart_spec.bar_data)
            ],
            "slice_data": [
                item.model_copy(update={"category": label(index, item.category)})
                for index, item in enumerate(chart_spec.slice_data)
            ],
            "category_timeline": [
                frame.model_copy(
                    update={
                        "values": [
                            value.model_copy(
                                update={"category": label(index, value.category)}
                            )
                            for index, value in enumerate(frame.values)
                        ]
                    }
                )
                for frame in chart_spec.category_timeline
            ],
        }
    )


def _highlight_overlay(
    _project: ProjectSpec, highlight: HighlightSpec
) -> HighlightOverlay:
    """Expose only the story moment's canonical active copy to renderers."""
    if not highlight.selected_text.enabled:
        return HighlightOverlay(highlight_id=highlight.id)
    return HighlightOverlay(
        highlight_id=highlight.id,
        title=None,
        annotation=highlight.active_copy.text if highlight.active_copy else None,
    )


def _movement_from_highlight(
    project: ProjectSpec, highlight: HighlightSpec
) -> Movement:
    start_value = highlight.start_value
    end_value = highlight.end_value
    if project.chart_spec is not None and project.chart_spec.chart_type in {
        "pie",
        "donut",
    }:
        # Share facts improve pie wording, but category focus remains valid when
        # a timeline frame is incomplete or has no positive total.
        if highlight.start_share is not None and highlight.end_share is not None:
            start_value = highlight.start_share
            end_value = highlight.end_share
    change = end_value - start_value
    return Movement(
        id=highlight.id,
        start_timestamp=highlight.start_timestamp,
        end_timestamp=highlight.end_timestamp,
        start_value=start_value,
        end_value=end_value,
        change=change,
        absolute_change=abs(change),
        relative_change=change / abs(start_value) if start_value else None,
        score=1.0,
        direction="increase"
        if change > 0
        else "decrease"
        if change < 0
        else "unchanged",
        movement_type=highlight.movement_type,
        series_id=highlight.series_id,
    )


def _visual_time_axis(visual: object) -> TemporalAxis | None:
    return TemporalAxis(**visual.time_axis) if visual.time_axis else None


def _line_svg(
    project: ProjectSpec, plot: dict[str, float], *, visual: object | None = None
) -> str:
    points = [point for item in project.selected_series for point in item.points]
    start = min(point.timestamp.timestamp() for point in points)
    end = max(point.timestamp.timestamp() for point in points)
    visual = visual or resolve_chart_visual(project)
    axis = _visual_time_axis(visual)
    if axis:
        start, end = axis.at(start * 1000) / 1000, axis.at(end * 1000) / 1000
    assert visual.axes is not None and visual.axes.y_domain is not None
    lower, upper = visual.axes.y_domain

    def x(timestamp: float) -> float:
        if axis:
            timestamp = axis.at(timestamp * 1000) / 1000
        return plot["x"] + (timestamp - start) / (end - start or 1) * plot["width"]

    def y(value: float) -> float:
        return plot["y"] + (1 - (value - lower) / (upper - lower)) * plot["height"]

    story_regions = _line_svg_story_regions(
        project, plot, start, end, axis=axis, scale=960 / visual.canvas["width"],
    )
    time_ticks = "".join(
        f'<text class="label" x="{plot["x"] + plot["width"] * tick.position}" '
        f'style="font-size:{float(visual.typography["axis_size"]) * 960 / visual.canvas["width"]:.2f}px" '
        f'y="{plot["y"] + plot["height"] + 25}" text-anchor="middle">'
        f'{html.escape(tick.label)}</text>'
        for tick in visual.axes.x_ticks
    ) if axis and project.chart_spec.axes.show_x_axis else ""
    paths = []
    masks = []
    plans = {plan.id: plan for plan in visual.line_labels}
    labels = {label.id.removeprefix("endpoint-"): label for label in visual.labels}
    scale = 960 / visual.canvas["width"]
    endpoints: list[tuple[float, int, TimeSeries]] = []
    for index, series in enumerate(project.selected_series):
        path = " ".join(
            f"{'M' if point_index == 0 else 'L'}{x(point.timestamp.timestamp()):.2f},{y(point.value):.2f}"
            for point_index, point in enumerate(series.points)
        )
        plan = plans.get(series.source)
        label = labels.get(series.source)
        mask = ""
        if (
            visual.series_icons_png.get(series.source) and plan and plan.icon_size
            and label and label.anchor_x is not None and label.anchor_y is not None
        ):
            masks.append(
                f'<mask id="endpoint-mask-{index}" maskUnits="userSpaceOnUse" x="0" y="0" '
                f'width="960" height="{visual.canvas["height"] * scale}">'
                '<rect width="100%" height="100%" fill="white" />'
                f'<circle cx="{label.anchor_x * 960:.2f}" '
                f'cy="{label.anchor_y * visual.canvas["height"] * scale:.2f}" '
                f'r="{(plan.icon_size / 2 - 0.5) * scale:.2f}" fill="black" /></mask>'
            )
            mask = f' mask="url(#endpoint-mask-{index})"'
        paths.append(
            f'<path class="mark" clip-path="url(#plotize-line-plot)"{mask} d="{path}" fill="none" stroke="{_series_color(project, index)}" stroke-width="{float(visual.typography["line_width"]) * 960 / float(visual.canvas["width"]):.2f}"><title>{html.escape(_display_name(project, series.source, series.label))}</title></path>'
        )
        if series.points:
            endpoints.append((y(series.points[-1].value), index, series))
    endpoint_labels = _line_svg_endpoint_labels(project, visual)
    clip = f'<defs><clipPath id="plotize-line-plot"><rect x="{plot["x"]}" y="{plot["y"]}" width="{plot["width"]}" height="{plot["height"]}" /></clipPath></defs>'
    return (
        clip
        + ("<defs>" + "".join(masks) + "</defs>" if masks else "")
        + story_regions
        + "".join(paths)
        + endpoint_labels
        + _svg_axes(project, plot)
        + time_ticks
    )


def _line_svg_story_regions(
    project: ProjectSpec,
    plot: dict[str, float],
    domain_start: float,
    domain_end: float,
    *,
    axis: TemporalAxis | None = None,
    scale: float = 1.0,
) -> str:
    """Render shared line story regions and concise titles in HTML exports."""
    if not project.design_profile.highlight_visuals.enabled:
        return ""
    color = (
        project.design_profile.highlight_visuals.zone_color
        or project.design_profile.accent
    )
    text_color = (
        project.design_profile.highlight_visuals.text_color
        or project.design_profile.foreground
    )
    domain_span = domain_end - domain_start or 1
    previous_x: float | None = None
    previous_y = plot["y"] - 18
    output: list[str] = []
    for moment_id, display_start, display_end, text in _line_story_moments(project):
        if axis:
            display_start, display_end = axis.date(display_start), axis.date(display_end)
        start_x = (
            plot["x"]
            + (display_start.timestamp() - domain_start) / domain_span * plot["width"]
        )
        end_x = (
            plot["x"]
            + (display_end.timestamp() - domain_start) / domain_span * plot["width"]
        )
        exact_width = max(0.0, end_x - start_x)
        minimum_width = _minimum_highlight_width(plot["width"], scale=scale)
        visible_width = max(minimum_width, exact_width)
        center_x = min(
            plot["x"] + plot["width"] - visible_width / 2,
            max(plot["x"] + visible_width / 2, (start_x + end_x) / 2),
        )
        region_x = center_x - visible_width / 2
        outline = (
            f' stroke="{color}" stroke-opacity="0.78" stroke-width="{1.5 * scale}"'
            if exact_width < minimum_width else ""
        )
        output.append(
            f'<rect class="story-highlight-region" data-story-id="{html.escape(moment_id)}" '
            f'x="{region_x:.2f}" y="{plot["y"]:.2f}" width="{visible_width:.2f}" '
            f'height="{plot["height"]:.2f}" fill="{color}" '
            f'fill-opacity="{project.design_profile.highlight_visuals.highlight_opacity:.3f}"'
            f'{outline} />'
        )
        if not text:
            continue
        available_width = max(120.0, min(visible_width, plot["width"]))
        maximum = max(
            8,
            int(
                available_width / max(1, project.design_profile.axis_label_size * 0.56)
            ),
        )
        lines = _wrap_presentation_title(text, maximum).splitlines()
        y = previous_y
        if previous_x is not None and abs(previous_x - center_x) < available_width / 2:
            y -= len(lines) * project.design_profile.axis_label_size * 1.2
        tspans = "".join(
            f'<tspan x="{center_x:.2f}" dy="{0 if index == 0 else 1.15}em">{html.escape(line)}</tspan>'
            for index, line in enumerate(lines)
        )
        output.append(
            f'<text class="story-highlight-title" data-story-id="{html.escape(moment_id)}" '
            f'x="{center_x:.2f}" y="{y:.2f}" fill="{text_color}" '
            f'font-size="{project.design_profile.axis_label_size}px" font-weight="{project.design_profile.text_weight}" '
            f'text-anchor="middle">{tspans}</text>'
        )
        previous_x = center_x
        previous_y = y
    return "".join(output)


def _line_svg_endpoint_labels(
    project: ProjectSpec,
    visual: object,
) -> str:
    """Use the same measured multiline boxes and wrapping as PNG and video."""
    scale = 960 / visual.canvas["width"]
    height = visual.canvas["height"] * scale
    size = float(visual.typography["label_size"]) * scale
    labels: list[str] = []
    plans = {plan.id: plan for plan in visual.line_labels}
    for label in visual.labels:
        x, y = label.x * 960, label.y * height
        identifier = label.id.removeprefix("endpoint-")
        plan = plans.get(identifier)
        bitmap = visual.series_icons_png.get(identifier)
        edge = plan.icon_size * scale if bitmap and plan else 0
        leader = (
            f'<line stroke="{label.color}" x1="{label.anchor_x * 960 + (edge / 2 or 3 * scale):.2f}" x2="{x - (2 if edge else 4) * scale:.2f}" y1="{label.anchor_y * height:.2f}" y2="{y:.2f}" />'
            if label.displaced
            and label.anchor_x is not None
            and label.anchor_y is not None
            else ""
        )
        icon = ""
        if edge and label.anchor_x is not None and label.anchor_y is not None:
            icon = (
                f'<image class="series-endpoint-icon" x="{label.anchor_x * 960 - edge / 2:.2f}" '
                f'y="{label.anchor_y * height - edge / 2:.2f}" width="{edge:.2f}" height="{edge:.2f}" '
                f'href="data:image/png;base64,{bitmap}" />'
            )
        tspans = "".join(
            f'<tspan x="{x:.2f}" dy="{-(len(label.lines) - 1) * 0.58 if index == 0 else 1.16}em">{html.escape(line)}</tspan>'
            for index, line in enumerate(label.lines)
        )
        labels.append(
            f'{leader}{icon}<text class="endpoint-label" x="{x:.2f}" y="{y:.2f}" dominant-baseline="middle" fill="{label.color}" font-size="{size:.2f}px" font-weight="{project.design_profile.text_weight}">{tspans}</text>'
        )
    return "".join(labels)


def _bar_svg(
    project: ProjectSpec,
    plot: dict[str, float],
    *,
    visual: object | None = None,
) -> str:
    chart_spec = project.chart_spec
    assert chart_spec is not None
    visual = visual or resolve_chart_visual(project)
    data = list(chart_spec.bar_data)
    if visual.bar is not None and visual.bar.race_enabled:
        data = sorted(data, key=lambda item: -item.value)[: visual.bar.race_top_n]
    values = [item.value for item in data]
    assert visual.axes is not None and visual.axes.y_domain is not None
    minimum, maximum = visual.axes.y_domain
    span = maximum - minimum or 1
    if chart_spec.chart_type == "vertical_bar":
        slot_width = plot["width"] / (
            visual.bar.slot_count if visual.bar else len(values)
        )
        scale = 960 / visual.canvas["width"]
        label_size = float(visual.typography["label_size"]) * scale
        label_gap = (visual.bar.value_label_gap if visual.bar else 12) * scale
        baseline = min(maximum, max(minimum, 0.0))
        zero = plot["y"] + ((maximum - baseline) / span) * plot["height"]
        bars = []
        for index, item in enumerate(data):
            displayed_value = min(maximum, max(minimum, item.value))
            value_y = plot["y"] + (maximum - displayed_value) / span * plot["height"]
            width_ratio = visual.bar.width_ratio if visual.bar else 0.68
            x = plot["x"] + index * slot_width + slot_width * (1 - width_ratio) / 2
            y = min(zero, value_y)
            height = abs(value_y - zero)
            width = slot_width * width_ratio
            category = _display_name(project, item.category, item.category)
            category_lines = (
                visual.bar.category_lines.get(item.category, [category])
                if visual.bar
                else wrap_presentation_label(
                    category, slot_width - 12 * scale, label_size
                )
            )
            category_y = (
                plot["y"]
                + plot["height"]
                + (visual.bar.category_label_gap if visual.bar else 12) * scale
            )
            if minimum < 0 and visual.bar:
                category_y += (
                    visual.bar.value_label_height + visual.bar.value_label_gap
                ) * scale
            label_y = y + height + label_gap if item.value < 0 else y - label_gap
            category_tspans = "".join(
                f'<tspan x="{x + width / 2:.2f}" dy="{0 if line_index == 0 else 1.16}em">{html.escape(line)}</tspan>'
                for line_index, line in enumerate(category_lines)
            )
            bars.append(
                f'<rect class="mark" x="{x:.2f}" y="{y:.2f}" width="{width:.2f}" height="{height:.2f}" rx="{visual.bar.corner_radius if visual.bar else 0:.2f}" fill="{_series_color(project, index, item.category)}" {_category_emphasis_svg_attributes(project, item.category)}><title>{html.escape(_display_name(project, item.category, item.category))}: {html.escape(_format_project_value(project, item.value))}</title></rect>'
                f'<text class="bar-value-label" fill="{project.design_profile.axis_label_color or project.design_profile.foreground}" font-size="{label_size}px" font-weight="{project.design_profile.text_weight}" x="{x + width / 2:.2f}" y="{label_y:.2f}" dominant-baseline="{"text-before-edge" if item.value < 0 else "text-after-edge"}" text-anchor="middle">{html.escape(_format_project_value(project, item.value))}</text>'
                f'<text class="category-label" fill="{project.design_profile.axis_label_color or project.design_profile.foreground}" font-size="{label_size}px" font-weight="{project.design_profile.text_weight}" x="{x + width / 2:.2f}" y="{category_y:.2f}" dominant-baseline="text-before-edge" text-anchor="middle">{category_tspans}</text>'
            )
        return "".join(bars) + _svg_axes(
            project, plot, show_axes=visual.bar.show_axes if visual.bar else True
        )

    bar_height = plot["height"] / len(values) * 0.65
    bars = []
    for index, item in enumerate(data):
        y = plot["y"] + index * plot["height"] / len(values)
        baseline = min(maximum, max(minimum, 0.0))
        displayed_value = min(maximum, max(minimum, item.value))
        zero = plot["x"] + (baseline - minimum) / span * plot["width"]
        value_x = plot["x"] + (displayed_value - minimum) / span * plot["width"]
        x = min(zero, value_x)
        width = abs(value_x - zero)
        category = _display_name(project, item.category, item.category)
        category_lines = wrap_presentation_label(
            category, plot["x"] - 32, project.design_profile.line_label_size
        )
        category_tspans = "".join(
            f'<tspan x="{plot["x"] - 10}" dy="{0 if line_index == 0 else 1.08}em">{html.escape(line)}</tspan>'
            for line_index, line in enumerate(category_lines)
        )
        bar_end = x if item.value < 0 else x + width
        bars.append(
            f'<rect class="mark" x="{x:.2f}" y="{y:.2f}" width="{width:.2f}" height="{bar_height:.2f}" rx="{visual.bar.corner_radius if visual.bar else 0:.2f}" fill="{_series_color(project, index, item.category)}" {_category_emphasis_svg_attributes(project, item.category)}><title>{html.escape(_display_name(project, item.category, item.category))}: {html.escape(_format_project_value(project, item.value))}</title></rect>'
            f'<text class="label category-label" font-size="{project.design_profile.line_label_size}px" x="{plot["x"] - 10}" y="{y + bar_height * 0.5 - (len(category_lines) - 1) * project.design_profile.line_label_size * 0.54:.2f}" text-anchor="end">{category_tspans}</text>'
            f'<text class="label" font-size="{project.design_profile.line_label_size}px" x="{bar_end + 10:.2f}" y="{y + bar_height * 0.7:.2f}" text-anchor="start">{html.escape(_format_project_value(project, item.value))}</text>'
        )
    return "".join(bars) + _svg_axes(
        project, plot, show_axes=visual.bar.show_axes if visual.bar else True
    )


def _pie_svg(
    project: ProjectSpec, plot: dict[str, float], *, visual: object | None = None
) -> str:
    chart_spec = project.chart_spec
    assert chart_spec is not None
    visual = visual or resolve_chart_visual(project)
    assert visual.pie is not None
    canvas_width = 960.0
    canvas_height = (
        canvas_width * project.export_settings.height / project.export_settings.width
    )
    center_x = visual.pie.center_x * canvas_width
    center_y = visual.pie.center_y * canvas_height
    radius = visual.pie.outer_radius * canvas_width
    label_font_size = (
        (visual.pie.label_font_size or project.design_profile.line_label_size)
        * canvas_width
        / float(visual.canvas["width"])
    )
    inner = (
        radius * project.design_profile.donut_inner_radius
        if chart_spec.chart_type == "donut"
        else 0
    )
    paths = []
    label_entries: list[tuple[str, str, float, float]] = []
    series_by_category = {series.id: series for series in visual.series}
    slice_geometries = _current_pie_slices(chart_spec, visual)
    total = sum(item.value for item in slice_geometries)
    for slice_geometry in slice_geometries:
        series = series_by_category[slice_geometry.category]
        gap = min(4.0, project.design_profile.pie_spacing / radius * 180 / math.pi)
        paths.append(
            f'<path class="mark" d="{_arc_path(center_x, center_y, radius, inner, slice_geometry.start_angle + gap / 2, slice_geometry.end_angle - gap / 2)}" fill="{series.color}" {_category_emphasis_svg_attributes(project, slice_geometry.category)}><title>{html.escape(series.label)}: {html.escape(_format_project_value(project, slice_geometry.value))} ({slice_geometry.value / total:.1%})</title></path>'
        )
        label_text = _pie_label_text(
            project,
            slice_geometry.category,
            series.label,
            slice_geometry.value,
        )
        if label_text:
            label_entries.append(
                (
                    slice_geometry.category,
                    label_text,
                    slice_geometry.start_angle,
                    slice_geometry.end_angle,
                )
            )
    label_bounds = visual.pie.label_bounds
    labels = _layout_pie_direct_labels(
        label_entries,
        center_x=center_x,
        center_y=center_y,
        radius=radius,
        bounds=(
            label_bounds.x * canvas_width if label_bounds else 32,
            label_bounds.y * canvas_height
            if label_bounds
            else max(
                110,
                (
                    visual.layout["story_text_box"].y
                    + visual.layout["story_text_box"].height
                )
                * canvas_height
                + 22,
            ),
            (label_bounds.x + label_bounds.width) * canvas_width
            if label_bounds
            else canvas_width - 32,
            (label_bounds.y + label_bounds.height) * canvas_height
            if label_bounds
            else (
                visual.layout["current_date_box"].y * canvas_height - 32
                if chart_spec.chart_type == "pie"
                else canvas_height - 48
            ),
        ),
        font_size=label_font_size,
        gap=(
            visual.pie.label_gap
            or max(12, project.design_profile.line_label_size * 0.5) / canvas_width
        )
        * canvas_width,
        fixed_label_width=(
            visual.pie.label_maximum_width * canvas_width
            if visual.pie.label_maximum_width
            else None
        ),
        fixed_label_widths=(
            {
                category: value * canvas_width
                for category, value in visual.pie.label_widths.items()
            }
            if visual.pie.label_widths
            else None
        ),
        fixed_text_widths={
            category: value * canvas_width
            for category, value in visual.pie.label_text_widths.items()
        },
        fixed_label_heights=(
            {
                category: value * canvas_height
                for category, value in visual.pie.label_heights.items()
            }
            if visual.pie.label_heights
            else None
        ),
    )
    for label in labels:
        label_tspans = "".join(
            f'<tspan x="{label.text_x:.2f}" dy="{0 if line_index == 0 else 1.12}em">{html.escape(line)}</tspan>'
            for line_index, line in enumerate(label.lines)
        )
        label_y = label.text_y + (0.33 - (len(label.lines) - 1) * 0.56) * label_font_size
        paths.append(
            f'<text class="label" font-size="{label_font_size}px" x="{label.text_x:.2f}" y="{label_y:.2f}" text-anchor="middle">{label_tspans}</text>'
        )
    return "".join(paths)


def _arc_path(
    center_x: float,
    center_y: float,
    radius: float,
    inner_radius: float,
    start_angle: float,
    end_angle: float,
) -> str:
    def point(value: float, target_radius: float) -> tuple[float, float]:
        radians = math.radians(value)
        return (
            center_x + math.cos(radians) * target_radius,
            center_y + math.sin(radians) * target_radius,
        )

    outer_start = point(start_angle, radius)
    outer_end = point(end_angle, radius)
    large = 1 if end_angle - start_angle > 180 else 0
    if inner_radius == 0:
        return (
            f"M {center_x} {center_y} L {outer_start[0]} {outer_start[1]} "
            f"A {radius} {radius} 0 {large} 1 {outer_end[0]} {outer_end[1]} Z"
        )
    inner_end = point(end_angle, inner_radius)
    inner_start = point(start_angle, inner_radius)
    return (
        f"M {outer_start[0]} {outer_start[1]} A {radius} {radius} 0 {large} 1 "
        f"{outer_end[0]} {outer_end[1]} L {inner_end[0]} {inner_end[1]} "
        f"A {inner_radius} {inner_radius} 0 {large} 0 "
        f"{inner_start[0]} {inner_start[1]} Z"
    )


def _svg_axes(
    project: ProjectSpec,
    plot: dict[str, float],
    *,
    show_axes: bool = True,
) -> str:
    chart_spec = project.chart_spec
    assert chart_spec is not None
    show_x_axis = show_axes and chart_spec.axes.show_x_axis
    show_y_axis = show_axes and chart_spec.axes.show_y_axis
    titles = ""
    if show_axes and project.design_profile.show_axis_titles:
        titles = "".join(
            (
                f'<text class="label" x="{plot["x"]}" y="{plot["y"] + plot["height"] + 35}">{html.escape(chart_spec.labels.x)}</text>'
                if show_x_axis
                else "",
                f'<text class="label" x="{plot["x"]}" y="{plot["y"] - 18}">{html.escape(chart_spec.labels.y)} ({html.escape(_unit_label(project))})</text>'
                if show_y_axis
                else "",
            )
        )
    if not show_axes:
        return ""
    return "".join(
        (
            f'<line class="axis" x1="{plot["x"]}" x2="{plot["x"]}" y1="{plot["y"]}" y2="{plot["y"] + plot["height"]}" />'
            if show_y_axis
            else "",
            f'<line class="axis" x1="{plot["x"]}" x2="{plot["x"] + plot["width"]}" y1="{plot["y"] + plot["height"]}" y2="{plot["y"] + plot["height"]}" />'
            if show_x_axis
            else "",
            titles,
        )
    )


def _series_color(project: ProjectSpec, index: int, style_id: str | None = None) -> str:
    category_series_ids = (
        _category_series_ids(project.chart_spec)
        if project.chart_spec is not None
        else {}
    )
    series_id = (
        category_series_ids.get(style_id, style_id)
        if style_id is not None
        else project.selected_series[index].source
        if index < len(project.selected_series)
        else None
    )
    if series_id is not None:
        style = project.design_profile.series_styles.get(series_id)
        if style is not None and style.color is not None:
            return style.color
    if index == 0:
        return project.design_profile.accent
    return EXPORT_COLORS[index % len(EXPORT_COLORS)]


def _add_line_endpoint_labels(axes: object, project: ProjectSpec) -> None:
    """Place compact, collision-avoiding labels beside line endpoints."""
    endpoints = sorted(
        (
            series.points[-1].value,
            index,
            series,
        )
        for index, series in enumerate(project.selected_series)
        if series.points
    )
    if not endpoints:
        return
    minimum, maximum = axes.get_ylim()
    separation = max((maximum - minimum) * 0.045, 1e-9)
    timestamps = [
        point.timestamp for series in project.selected_series for point in series.points
    ]
    timestamp_offset = timedelta(
        seconds=max(1.0, (max(timestamps) - min(timestamps)).total_seconds() * 0.015)
    )
    placed: list[float] = []
    for value, index, series in endpoints:
        label_value = max(value, placed[-1] + separation) if placed else value
        label_value = min(label_value, maximum - separation / 2)
        placed.append(label_value)
        displaced = not math.isclose(label_value, value, abs_tol=1e-9)
        color = (
            (
                project.design_profile.line_label_color
                if project.design_profile.line_label_color_mode == "custom"
                else _series_color(project, index)
            )
            or project.design_profile.axis_label_color
            or project.design_profile.foreground
        )
        axes.annotate(
            series.label,
            xy=(series.points[-1].timestamp, value),
            xytext=(series.points[-1].timestamp + timestamp_offset, label_value),
            textcoords="data",
            color=color,
            fontsize=project.design_profile.line_label_size * 0.55,
            fontweight=project.design_profile.text_weight,
            va="center",
            xycoords="data",
            arrowprops={"arrowstyle": "-", "color": _series_color(project, index)}
            if displaced
            else None,
        )


def _unit_label(project: ProjectSpec) -> str:
    unit = project.selection.unit
    if unit == "currency" and project.selected_series:
        return project.selected_series[0].unit_metadata.currency_code or "currency"
    if unit == "custom" and project.selected_series:
        return project.selected_series[0].unit_metadata.custom_label or "custom"
    return unit


def _format_project_value(project: ProjectSpec, value: float) -> str:
    """Use the one project-owned visual setting in static export paths."""
    chart_spec = project.chart_spec
    if chart_spec is None:
        return str(value)
    return format_value(
        value,
        chart_spec.unit,
        chart_spec.unit_metadata,
        project.design_profile.value_format,
    )


def _all_annotation_text(project: ProjectSpec) -> list[str]:
    values = [
        item.active_copy.text
        for item in sorted(project.highlights, key=lambda item: item.display_order)
        if item.enabled and item.active_copy is not None
    ]
    values.extend(
        item.active_copy.text
        for item in _selected_research_highlights(project)
        if item.selected_text.enabled and item.active_copy is not None
    )
    values.extend(
        item.active_copy.text for item in project.custom_highlights if item.enabled
    )
    return values


def _annotation_text(project: ProjectSpec) -> str:
    return " | ".join(_all_annotation_text(project))
