"""Chart generation helpers for Plotize outputs."""

# ruff: noqa: E501

import html
import json
import math
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from datareel.models import ChartSpec, Highlight, PriceSeries, TimeSeries

LINE_COLORS = ("#075b63", "#e55d3a", "#1f7a8c", "#7d5ba6")


@dataclass(frozen=True)
class LineExportPayload:
    """One verified line-chart payload shared by PNG and HTML export formats."""

    chart_spec: ChartSpec
    series: tuple[TimeSeries, ...]
    source_attribution: str
    annotation_labels: tuple[str, ...]


def render_line_exports(
    chart_spec: ChartSpec,
    series: list[TimeSeries],
    output_dir: Path,
    *,
    source_attribution: str | None = None,
) -> tuple[Path, Path]:
    """Write production-oriented PNG and self-contained HTML line-chart exports."""
    payload = _prepare_line_export(
        chart_spec,
        series,
        source_attribution=source_attribution,
    )
    output_dir.mkdir(parents=True, exist_ok=True)
    png_path = output_dir / "chart.png"
    html_path = output_dir / "chart.html"
    _render_production_line_png(payload, png_path)
    render_line_html_embed(payload, html_path)
    return png_path, html_path


def render_line_html_embed(payload: LineExportPayload, output_path: Path) -> None:
    """Write a standalone SVG/HTML line chart with native hover inspection."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    chart_spec = payload.chart_spec
    width = 960
    height = 540
    margin = {"top": 82, "right": 48, "bottom": 90, "left": 100}
    plot_width = width - margin["left"] - margin["right"]
    plot_height = height - margin["top"] - margin["bottom"]
    points = [point for item in payload.series for point in item.points]
    start_timestamp = min(point.timestamp for point in points)
    end_timestamp = max(point.timestamp for point in points)
    y_min, y_max = _line_y_domain(chart_spec, payload.series)

    def x_position(timestamp: datetime) -> float:
        start_value = start_timestamp.timestamp()
        end_value = end_timestamp.timestamp()
        if math.isclose(start_value, end_value):
            return margin["left"] + plot_width / 2
        return (
            margin["left"]
            + ((timestamp.timestamp() - start_value) / (end_value - start_value))
            * plot_width
        )

    def y_position(value: float) -> float:
        return margin["top"] + (1 - (value - y_min) / (y_max - y_min)) * plot_height

    x_ticks = _timestamp_ticks(start_timestamp, end_timestamp, 5)
    y_ticks = _numeric_ticks(y_min, y_max, 5)
    grid_lines = "".join(
        f'<line class="grid" x1="{margin["left"]}" x2="{width - margin["right"]}" '
        f'y1="{y_position(value):.2f}" y2="{y_position(value):.2f}" />'
        for value in y_ticks
    )
    y_labels = "".join(
        f'<text class="tick" x="{margin["left"] - 12}" '
        f'y="{y_position(value) + 4:.2f}" text-anchor="end">'
        f"{html.escape(_format_export_value(value, chart_spec))}</text>"
        for value in y_ticks
    )
    x_labels = "".join(
        f'<text class="tick" x="{x_position(timestamp):.2f}" '
        f'y="{height - margin["bottom"] + 26}" text-anchor="middle">'
        f"{timestamp.strftime('%Y-%m-%d')}</text>"
        for timestamp in x_ticks
    )
    paths = []
    legend = []
    for index, item in enumerate(payload.series):
        color = LINE_COLORS[index % len(LINE_COLORS)]
        path = " ".join(
            f"{'M' if point_index == 0 else 'L'}{x_position(point.timestamp):.2f},"
            f"{y_position(point.value):.2f}"
            for point_index, point in enumerate(item.points)
        )
        paths.append(f'<path class="series" d="{path}" stroke="{color}" />')
        legend_x = margin["left"] + index * 150
        legend.append(
            f'<line x1="{legend_x}" x2="{legend_x + 20}" y1="58" y2="58" '
            f'stroke="{color}" stroke-width="3" />'
            f'<text class="legend" x="{legend_x + 28}" y="62">'
            f"{html.escape(item.label)}</text>"
        )
    annotations = "".join(
        f'<span class="annotation">{html.escape(label)}</span>'
        for label in payload.annotation_labels
    )
    serialized_spec = _json_for_html(chart_spec.model_dump(mode="json", by_alias=True))
    serialized_series = _json_for_html(
        [item.model_dump(mode="json", by_alias=True) for item in payload.series]
    )
    unit_label = _unit_display(chart_spec)
    document = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(chart_spec.title)}</title>
<style>
body {{ margin: 0; background: #f7f7f5; color: #162126; font-family: Arial, sans-serif; }}
.chart {{ max-width: 960px; margin: 0 auto; padding: 24px; }}
svg {{ width: 100%; height: auto; background: #ffffff; border: 1px solid #d7dddc; }}
.grid {{ stroke: #e4e9e8; stroke-width: 1; }} .axis {{ stroke: #7e8988; stroke-width: 1; }}
.series {{ fill: none; stroke-width: 3; stroke-linejoin: round; stroke-linecap: round; }}
.tick {{ fill: #53605f; font-size: 12px; }} .legend {{ fill: #263332; font-size: 13px; }}
.title {{ fill: #162126; font-size: 24px; font-weight: 700; }} .axis-label {{ fill: #53605f; font-size: 13px; }}
.annotation {{ display: inline-block; margin: 10px 8px 0 0; padding: 5px 8px; background: #e8f1ef; color: #075b63; font-size: 13px; }}
#tooltip {{ min-height: 22px; margin-top: 10px; color: #263332; font-size: 14px; }}
</style>
</head>
<body>
<main class="chart">
<svg viewBox="0 0 {width} {height}" role="img" aria-labelledby="chart-title chart-description">
<title id="chart-title">{html.escape(chart_spec.title)}</title>
<desc id="chart-description">{html.escape(chart_spec.labels.y)} over time. {html.escape(payload.source_attribution)}</desc>
<text class="title" x="{margin["left"]}" y="34">{html.escape(chart_spec.title)}</text>
{"".join(legend)}
{grid_lines}
<line class="axis" x1="{margin["left"]}" x2="{margin["left"]}" y1="{margin["top"]}" y2="{height - margin["bottom"]}" />
<line class="axis" x1="{margin["left"]}" x2="{width - margin["right"]}" y1="{height - margin["bottom"]}" y2="{height - margin["bottom"]}" />
{"".join(paths)}
{y_labels}{x_labels}
<text class="axis-label" x="{margin["left"]}" y="{height - 30}">{html.escape(chart_spec.labels.x)}</text>
<text class="axis-label" x="20" y="{margin["top"] - 18}">{html.escape(chart_spec.labels.y)} ({html.escape(unit_label)})</text>
<rect id="hit-area" x="{margin["left"]}" y="{margin["top"]}" width="{plot_width}" height="{plot_height}" fill="transparent" />
</svg>
<section aria-label="Chart annotations">{annotations}</section>
<p>{html.escape(payload.source_attribution)}</p>
<p id="tooltip" aria-live="polite">Move over the chart to inspect observed values.</p>
</main>
<script>
const chartSpec = {serialized_spec};
const series = {serialized_series};
const hitArea = document.getElementById('hit-area');
const tooltip = document.getElementById('tooltip');
hitArea.addEventListener('mousemove', (event) => {{
  const bounds = hitArea.getBoundingClientRect();
  const fraction = Math.max(0, Math.min(1, (event.clientX - bounds.left) / bounds.width));
  const start = new Date(chartSpec.timeframe.start_timestamp).getTime();
  const end = new Date(chartSpec.timeframe.end_timestamp).getTime();
  const target = start + (end - start) * fraction;
  tooltip.textContent = series.map((item) => {{
    const point = item.points.reduce((nearest, candidate) =>
      Math.abs(new Date(candidate.timestamp).getTime() - target) <
      Math.abs(new Date(nearest.timestamp).getTime() - target) ? candidate : nearest
    );
    return `${{item.label}}: ${{point.value}} (${{point.timestamp}})`;
  }}).join(' | ');
}});
</script>
</body>
</html>
"""
    output_path.write_text(document, encoding="utf-8")


def _prepare_line_export(
    chart_spec: ChartSpec,
    series: list[TimeSeries],
    *,
    source_attribution: str | None,
) -> LineExportPayload:
    if chart_spec.chart_type != "line":
        raise ValueError("line exports require a line ChartSpec")
    chart_spec.validate_for_time_series(series)
    sources = ", ".join(dict.fromkeys(item.source for item in series))
    annotations = tuple(
        annotation.label or f"Annotation: {annotation.id}"
        for annotation in chart_spec.annotations
    )
    return LineExportPayload(
        chart_spec=chart_spec,
        series=tuple(series),
        source_attribution=source_attribution or f"Source: {sources}",
        annotation_labels=annotations,
    )


def _render_production_line_png(payload: LineExportPayload, output_path: Path) -> None:
    chart_spec = payload.chart_spec
    figure, axes = plt.subplots(figsize=(12, 7), dpi=180)
    try:
        figure.patch.set_facecolor("#f7f7f5")
        axes.set_facecolor("#ffffff")
        for index, item in enumerate(payload.series):
            axes.plot(
                [point.timestamp for point in item.points],
                [point.value for point in item.points],
                color=LINE_COLORS[index % len(LINE_COLORS)],
                linewidth=2.4,
                label=item.label,
            )
        axes.set_title(chart_spec.title, loc="left", fontweight="bold", pad=18)
        axes.set_xlabel(chart_spec.labels.x)
        axes.set_ylabel(f"{chart_spec.labels.y} ({_unit_display(chart_spec)})")
        axes.xaxis.set_visible(chart_spec.axes.show_x_axis)
        axes.yaxis.set_visible(chart_spec.axes.show_y_axis)
        axes.grid(axis="x", visible=chart_spec.axes.show_x_grid)
        axes.grid(axis="y", visible=chart_spec.axes.show_y_grid)
        if chart_spec.axes.show_x_grid or chart_spec.axes.show_y_grid:
            for grid_line in axes.get_xgridlines() + axes.get_ygridlines():
                grid_line.set_color("#e4e9e8")
        y_min, y_max = _line_y_domain(chart_spec, payload.series)
        axes.set_ylim(y_min, y_max)
        if len(payload.series) > 1:
            axes.legend(frameon=False, loc="upper left")
        annotation_text = " | ".join(payload.annotation_labels)
        if annotation_text:
            figure.text(0.125, 0.045, annotation_text, color="#075b63", fontsize=9)
        figure.text(0.99, 0.015, payload.source_attribution, ha="right", fontsize=8)
        figure.autofmt_xdate()
        figure.tight_layout(rect=(0, 0.07, 1, 0.97))
        figure.savefig(output_path, facecolor=figure.get_facecolor())
    finally:
        plt.close(figure)


def _line_y_domain(
    chart_spec: ChartSpec,
    series: tuple[TimeSeries, ...] | list[TimeSeries],
) -> tuple[float, float]:
    if chart_spec.axes.y_min is not None and chart_spec.axes.y_max is not None:
        return chart_spec.axes.y_min, chart_spec.axes.y_max
    values = [point.value for item in series for point in item.points]
    lower = min(values)
    upper = max(values)
    if math.isclose(lower, upper):
        padding = abs(lower) * 0.1 or 1.0
        return lower - padding, upper + padding
    padding = (upper - lower) * 0.08
    return lower - padding, upper + padding


def _timestamp_ticks(
    start_timestamp: datetime,
    end_timestamp: datetime,
    count: int,
) -> list[datetime]:
    if count < 2 or start_timestamp == end_timestamp:
        return [start_timestamp]
    duration = end_timestamp - start_timestamp
    return [start_timestamp + duration * index / (count - 1) for index in range(count)]


def _numeric_ticks(lower: float, upper: float, count: int) -> list[float]:
    return [lower + (upper - lower) * index / (count - 1) for index in range(count)]


def _format_export_value(value: float, chart_spec: ChartSpec) -> str:
    digits = chart_spec.formatting.maximum_fraction_digits
    if chart_spec.unit == "probability":
        return f"{value * 100:.{digits}f}%"
    if chart_spec.unit == "percent":
        return f"{value:.{digits}f}%"
    if chart_spec.unit == "currency":
        return f"{chart_spec.unit_metadata.currency_code} {value:.{digits}f}"
    return f"{value:.{digits}f}"


def _unit_display(chart_spec: ChartSpec) -> str:
    if chart_spec.unit == "probability":
        return "probability"
    if chart_spec.unit == "percent":
        return "percent"
    if chart_spec.unit == "currency":
        return chart_spec.unit_metadata.currency_code or "currency"
    if chart_spec.unit == "custom":
        return chart_spec.unit_metadata.custom_label or "custom"
    return chart_spec.unit


def _json_for_html(value: object) -> str:
    return json.dumps(value, separators=(",", ":")).replace("<", "\\u003c")


def render_line_chart(
    chart_spec: ChartSpec,
    series: list[TimeSeries],
    highlight: Highlight,
    output_path: Path,
) -> None:
    """Render a verified line ChartSpec and its referenced series as PNG."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    chart_spec.validate_for_time_series(series)

    figure, axes = plt.subplots()
    try:
        for index, item in enumerate(series):
            axes.plot(
                [point.timestamp for point in item.points],
                [point.value for point in item.points],
                color=LINE_COLORS[index % len(LINE_COLORS)],
                label=item.label,
            )
        axes.scatter(
            [highlight.start_timestamp, highlight.end_timestamp],
            [highlight.start_value, highlight.end_value],
            zorder=3,
        )
        axes.set_title(chart_spec.title)
        axes.set_xlabel(chart_spec.labels.x)
        axes.set_ylabel(chart_spec.labels.y)
        axes.xaxis.set_visible(chart_spec.axes.show_x_axis)
        axes.yaxis.set_visible(chart_spec.axes.show_y_axis)
        axes.grid(axis="x", visible=chart_spec.axes.show_x_grid)
        axes.grid(axis="y", visible=chart_spec.axes.show_y_grid)
        if chart_spec.axes.y_min is not None:
            axes.set_ylim(chart_spec.axes.y_min, chart_spec.axes.y_max)
        if len(series) > 1:
            axes.legend()
        figure.autofmt_xdate()
        figure.tight_layout()
        figure.savefig(output_path)
    finally:
        plt.close(figure)


def render_bar_chart(chart_spec: ChartSpec, output_path: Path) -> None:
    """Render prepared vertical or horizontal bar ChartSpec data as PNG."""
    if chart_spec.chart_type not in {"vertical_bar", "horizontal_bar"}:
        raise ValueError("render_bar_chart requires a bar ChartSpec")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    categories = [datum.category for datum in chart_spec.bar_data]
    values = [datum.value for datum in chart_spec.bar_data]

    figure, axes = plt.subplots()
    try:
        if chart_spec.chart_type == "vertical_bar":
            axes.bar(categories, values, color="#075b63")
            axes.set_xlabel(chart_spec.labels.x)
            axes.set_ylabel(chart_spec.labels.y)
            axes.tick_params(axis="x", rotation=30)
        else:
            axes.barh(categories, values, color="#075b63")
            axes.set_xlabel(chart_spec.labels.y)
            axes.set_ylabel(chart_spec.labels.x)
            axes.invert_yaxis()
        axes.set_title(chart_spec.title)
        axes.xaxis.set_visible(chart_spec.axes.show_x_axis)
        axes.yaxis.set_visible(chart_spec.axes.show_y_axis)
        axes.grid(
            axis="x" if chart_spec.chart_type == "horizontal_bar" else "y",
            visible=chart_spec.axes.show_y_grid,
        )
        if chart_spec.axes.y_min is not None:
            if chart_spec.chart_type == "vertical_bar":
                axes.set_ylim(chart_spec.axes.y_min, chart_spec.axes.y_max)
            else:
                axes.set_xlim(chart_spec.axes.y_min, chart_spec.axes.y_max)
        figure.tight_layout()
        figure.savefig(output_path)
    finally:
        plt.close(figure)


def render_pie_chart(chart_spec: ChartSpec, output_path: Path) -> None:
    """Render prepared pie or donut ChartSpec data as a PNG."""
    if chart_spec.chart_type not in {"pie", "donut"}:
        raise ValueError("render_pie_chart requires a pie or donut ChartSpec")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    labels = [datum.category for datum in chart_spec.slice_data]
    values = [datum.value for datum in chart_spec.slice_data]

    figure, axes = plt.subplots()
    try:
        wedges, _labels, percentages = axes.pie(
            values,
            labels=labels if chart_spec.show_slice_labels else None,
            autopct="%1.1f%%" if chart_spec.show_slice_percentages else None,
            startangle=90,
            wedgeprops={"width": 0.48} if chart_spec.chart_type == "donut" else None,
        )
        for index, wedge in enumerate(wedges):
            wedge.set_facecolor(LINE_COLORS[index % len(LINE_COLORS)])
        for percentage in percentages:
            percentage.set_fontweight("bold")
        axes.set_title(chart_spec.title)
        axes.axis("equal")
        figure.tight_layout()
        figure.savefig(output_path)
    finally:
        plt.close(figure)


def render_price_chart(
    series: PriceSeries,
    highlight: Highlight,
    output_path: Path,
    chart_spec: ChartSpec | None = None,
) -> None:
    """Render a simple PNG chart for a price series and its highlight.

    When supplied, ``chart_spec`` is the renderer-neutral presentation contract
    shared with the video renderer.
    """
    resolved_spec = chart_spec or ChartSpec.for_time_series(series, title=series.label)
    render_line_chart(resolved_spec, [series], highlight, output_path)


def _unit_label(series: PriceSeries) -> str:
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
