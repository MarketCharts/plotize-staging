"""Resolved final-frame visual regression anchors."""

# ruff: noqa: E501

import json
import math
import os
import shutil
import subprocess
from datetime import UTC, datetime
from pathlib import Path

import pytest

from datareel.models import UnitMetadata, ValueFormatSettings, format_value
from datareel.project import ProjectSpec, load_project, save_project
from datareel.project_exports import (
    _bar_svg,
    _draw_png_y_grid,
    _line_svg,
    _png_font_family,
    export_project,
    project_video_input,
)
from datareel.project_highlights import select_detected_highlight, update_highlight
from datareel.project_workflow import (
    create_csv_project,
    set_project_chart,
    set_project_design,
)
from datareel.visual_spec import (
    _time_ticks,
    fit_title_layout,
    measure_presentation_text,
    position_multiline_labels,
    resolve_chart_visual,
    resolve_upward_axis_scale,
    wrap_presentation_label,
)


def _clustered_line_project(aspect_ratio: str = "9:16") -> ProjectSpec:
    project = create_csv_project(
        path=FIXTURES / "csv_line_label_collisions.csv",
        title="Comparing artificial intelligence companies over a changing global market",
        input_format="wide",
        time_column="timestamp",
        category_column=None,
        value_columns=["Alpha", "Beta", "Gamma", "Delta"],
        series_labels=None,
        unit="percent",
    )
    return set_project_design(
        set_project_chart(project, "line"),
        aspect_ratio=aspect_ratio,
        series_labels=dict(
            zip(
                [series.source for series in project.selected_series],
                [
                    "Alpha",
                    "Beta\\nResearch",
                    "Gamma\nAdvanced\nSystems",
                    "Delta\nWorld\nTechnology\nGroup",
                ],
                strict=True,
            )
        ),
    )


@pytest.mark.parametrize("aspect_ratio", ["9:16", "16:9", "1:1", "4:5"])
def test_measured_line_boxes_and_title_share_export_plan(
    tmp_path: Path, aspect_ratio: str
) -> None:
    project = _clustered_line_project(aspect_ratio)
    visual = resolve_chart_visual(project)
    width, height = visual.canvas["width"], visual.canvas["height"]
    assert visual.title is not None
    box = visual.layout["title_box"]
    assert box.x == pytest.approx(1 - box.x - box.width)
    assert len(visual.title.lines) >= 2
    assert visual.title.first_baseline - visual.title.font_size >= 0.04 * height
    assert (
        visual.title.first_baseline
        + (len(visual.title.lines) - 1) * visual.title.line_height
        < visual.layout["plot_box"].y * height
    )
    for line in visual.title.lines:
        assert (
            measure_presentation_text(
                line, visual.title.font_size, visual.text_metrics["title"]
            )
            <= box.width * width - 12
        )
    assert len(visual.labels) == 4
    assert (
        visual.layout["legend_box"].y + visual.layout["legend_box"].height
        < visual.layout["current_date_box"].y
    )
    for label in visual.labels:
        assert label.x >= 0 and label.x + label.width <= 1
        assert 0 <= label.y - label.height / 2 < label.y + label.height / 2 <= 1
        for line in label.lines:
            assert (
                measure_presentation_text(
                    line,
                    float(visual.typography["label_size"]),
                    visual.text_metrics["label"],
                )
                <= label.width * width
            )
    for left, right in zip(visual.labels, visual.labels[1:], strict=False):
        assert (
            right.y - right.height / 2 - left.y - left.height / 2
        ) * height >= 12 - 1e-6
    assert sorted(len(label.lines) for label in visual.labels) == [1, 2, 3, 4]
    video = project_video_input(project)
    assert video.visual_spec.title == visual.title
    assert video.visual_spec.line_labels == visual.line_labels
    assert resolve_chart_visual(project) == visual
    artifact = export_project(
        project, export_format="html", output_path=tmp_path / "chart.html"
    )
    document = artifact.read_text(encoding="utf-8")
    for label in visual.labels:
        for line in label.lines:
            assert line in document
    assert document.count('class="endpoint-label"') == 4


def test_title_fits_by_wrapping_before_reducing_and_preserves_manual_breaks() -> None:
    visual = resolve_chart_visual(_clustered_line_project())
    box = visual.layout["title_box"]
    metrics = visual.text_metrics["title"]
    title = fit_title_layout("First line\\nSecond line", box, 72, metrics, 1080, 1920)
    assert title.lines == ["First line", "Second line"]
    assert title.font_size == 72
    fitted = fit_title_layout(
        "Extremely long title " * 30, box, 96, metrics, 1080, 1920
    )
    assert 10 <= fitted.font_size < 96
    assert (
        fitted.font_size + (len(fitted.lines) - 1) * fitted.line_height
        <= box.height * 1920 - 12
    )


def test_multiline_packing_uses_full_boxes_and_keeps_every_label() -> None:
    heights = [28, 60, 92, 124]
    positions = position_multiline_labels([200, 201, 202, 203], heights, 80, 600, 12)
    assert positions == position_multiline_labels(
        [200, 201, 202, 203], heights, 80, 600, 12
    )
    for index in range(1, len(positions)):
        assert (
            positions[index] - positions[index - 1]
            >= (heights[index] + heights[index - 1]) / 2 + 12
        )
    with pytest.raises(ValueError, match="cannot fit"):
        position_multiline_labels([200] * 4, heights, 80, 150, 12)


def test_long_line_names_wrap_automatically_into_measured_collision_boxes() -> None:
    project = _clustered_line_project()
    names = {
        series.source: f"{series.label} artificial intelligence research technology worldwide"
        for series in project.selected_series
    }
    visual = resolve_chart_visual(set_project_design(project, series_labels=names))
    assert all(len(plan.name_lines) >= 3 for plan in visual.line_labels)
    assert len(visual.labels) == 4
    for left, right in zip(visual.labels, visual.labels[1:], strict=False):
        assert (
            right.y - right.height / 2 - left.y - left.height / 2
            >= 12 / visual.canvas["height"] - 1e-6
        )


def test_new_line_defaults_preserve_explicit_saved_sizes() -> None:
    project = _clustered_line_project()
    assert project.design_profile.line_label_size == 28
    assert project.design_profile.axis_label_size == 26
    assert project.design_profile.axis_title_size == 24
    assert resolve_chart_visual(project).typography["current_date_size"] == 33.8
    saved = set_project_design(
        project, line_label_size=24, axis_label_size=20, axis_title_size=18
    )
    restored = ProjectSpec.model_validate(saved.model_dump())
    assert restored.design_profile.line_label_size == 24
    assert restored.design_profile.axis_label_size == 20
    assert restored.design_profile.axis_title_size == 18


@pytest.mark.parametrize("aspect_ratio", ["9:16", "16:9", "1:1", "4:5"])
@pytest.mark.parametrize("count", [1, 2, 4, 8])
def test_vertical_slots_labels_and_preview_are_inside_safe_bounds(
    aspect_ratio: str, count: int, tmp_path: Path
) -> None:
    from matplotlib import pyplot as plt

    from datareel.project_exports import _draw_png_bar

    project = _clustered_line_project(aspect_ratio)
    sources = [
        project.selected_series[index % 4].model_copy(
            update={
                "source": f"bar-{index}",
                "label": f"Category {index} with a long multiline label",
            }
        )
        for index in range(max(2, count))
    ]
    project = project.model_copy(
        update={"selected_series": sources, "chart_spec": None}
    )
    project = set_project_design(
        set_project_chart(project, "bar"),
        bar_orientation="vertical",
        bar_race_enabled=count == 1,
        bar_race_top_n=1 if count == 1 else 5,
    )
    visual = resolve_chart_visual(project)
    plot = visual.layout["plot_box"]
    width, height = visual.canvas["width"], visual.canvas["height"]
    assert plot.x == pytest.approx(1 - plot.x - plot.width)
    assert visual.bar.slot_count == count
    assert visual.bar.value_label_gap == 12
    assert (
        all(len(lines) > 1 for lines in visual.bar.category_lines.values())
        if count > 2
        else True
    )
    figure = plt.figure(figsize=(width / 100, height / 100), dpi=100)
    try:
        _draw_png_bar(figure, project, visual)
        figure.canvas.draw()
        axes = figure.axes[0]
        assert axes.get_xlim() == pytest.approx((-0.5, count - 0.5))
        renderer = figure.canvas.get_renderer()
        for patch in axes.patches:
            bounds = patch.get_window_extent(renderer)
            assert bounds.x0 >= plot.x * width - 1
            assert bounds.x1 <= (plot.x + plot.width) * width + 1
            assert bounds.width == pytest.approx(
                plot.width * width / count * visual.bar.width_ratio, abs=1
            )
        for label in axes.texts:
            bounds = label.get_window_extent(renderer)
            assert bounds.x0 >= 0 and bounds.x1 <= width
            bar_top = axes.transData.transform(label.xy)[1]
            assert bounds.y0 - bar_top == pytest.approx(12, abs=1)
            assert bounds.x0 + bounds.width / 2 == pytest.approx(
                axes.transData.transform(label.xy)[0], abs=1
            )
        for label in figure.texts:
            bounds = label.get_window_extent(renderer)
            assert bounds.x0 >= 0 and bounds.x1 <= width
            assert bounds.y0 >= 0 and bounds.y1 <= height
    finally:
        plt.close(figure)
    assert project_video_input(project).visual_spec.bar == visual.bar
    path = export_project(
        project, export_format="html", output_path=tmp_path / "vertical.html"
    )
    document = path.read_text(encoding="utf-8")
    assert document.count('class="bar-value-label"') == count
    assert 'dominant-baseline="text-after-edge"' in document


@pytest.mark.parametrize("orientation", ["horizontal", "vertical"])
def test_new_bar_race_defaults_and_saved_false_are_preserved(orientation: str) -> None:
    project = set_project_design(
        set_project_chart(_clustered_line_project(), "bar"), bar_orientation=orientation
    )
    assert project.design_profile.bar_race_enabled is True
    assert resolve_chart_visual(project).bar.race_enabled is True
    fixed = set_project_design(project, bar_race_enabled=False)
    reloaded = ProjectSpec.model_validate(fixed.model_dump())
    assert reloaded.design_profile.bar_race_enabled is False
    assert resolve_chart_visual(reloaded).bar.race_enabled is False
    assert (
        set_project_design(
            reloaded, profile_name="dark"
        ).design_profile.bar_race_enabled
        is False
    )


FIXTURES = Path(__file__).parent / "fixtures"


@pytest.mark.parametrize(
    "chart_type,orientation,race",
    [
        ("line", None, False),
        ("bar", "horizontal", False),
        ("bar", "vertical", False),
        ("bar", "horizontal", True),
    ],
)
def test_probability_dynamic_axis_toggle_preserves_preview_and_export_plan(
    tmp_path: Path, chart_type: str, orientation: str | None, race: bool
) -> None:
    project = create_csv_project(
        path=FIXTURES / "csv_probability_bar_growth.csv",
        title="Probability leaders",
        input_format="wide",
        time_column="timestamp",
        category_column=None,
        value_columns=["Alpha", "Beta", "Gamma", "Delta"],
        series_labels=None,
        unit="probability",
    )
    project = set_project_chart(project, chart_type)
    if orientation:
        project = set_project_design(
            project,
            bar_orientation=orientation,
            bar_race_enabled=race,
            bar_race_top_n=2,
        )
    assert project.chart_spec.axes.y_min == 0
    assert project.chart_spec.axes.y_max == 1
    assert project.design_profile.dynamic_axis_scaling is True
    visual = resolve_chart_visual(project)
    assert visual.axes.upward_scale is not None
    assert visual.axes.upward_scale.padding == pytest.approx(0.04)
    assert visual.axes.y_domain == pytest.approx((0, 0.99))
    assert project_video_input(project).visual_spec.axes == visual.axes
    assert [point.value for point in project.selected_series[0].points] == [
        0.4,
        0.3,
        0.2,
        0.1,
    ]

    fixed = set_project_design(project, dynamic_axis_scaling=False)
    path = tmp_path / "project.json"
    save_project(fixed, path)
    reloaded = load_project(path)
    assert reloaded.design_profile.dynamic_axis_scaling is False
    fixed_visual = resolve_chart_visual(reloaded)
    assert fixed_visual.axes.upward_scale is None
    assert fixed_visual.axes.y_domain == (0, 1)
    assert project_video_input(reloaded).visual_spec.axes == fixed_visual.axes
    assert reloaded.selected_series == project.selected_series
    assert (
        set_project_design(
            reloaded, profile_name="dark"
        ).design_profile.dynamic_axis_scaling
        is False
    )

    legacy = project.model_dump()
    del legacy["design_profile"]["dynamic_axis_scaling"]
    assert (
        ProjectSpec.model_validate(legacy).design_profile.dynamic_axis_scaling is True
    )
    restored = set_project_design(reloaded, dynamic_axis_scaling=True)
    assert resolve_chart_visual(restored).axes == visual.axes


def test_upward_scale_uses_initial_magnitude_not_future_record_highs() -> None:
    first = resolve_upward_axis_scale([55000], [55000, 90000, 30000])
    second = resolve_upward_axis_scale([55000], [55000, 9000000, 30000])
    assert first.padding == second.padding == 5500
    assert first.minimum == second.minimum == 0
    negative = resolve_upward_axis_scale([-10], [-10, -50, -5])
    assert negative.padding == 11
    assert negative.minimum == -61


@pytest.mark.parametrize("chart_type", ["line", "bar"])
def test_temporal_preview_and_video_share_exact_final_axis_plan(
    chart_type: str,
) -> None:
    project = _project(chart_type, with_highlight=False)
    visual = resolve_chart_visual(project)
    video = project_video_input(project)
    assert visual.axes is not None and visual.axes.upward_scale is not None
    assert video.visual_spec.axes == visual.axes
    points = [point for series in project.selected_series for point in series.points]
    highest = max(point.value for point in points)
    assert visual.axes.y_domain[1] == pytest.approx(
        highest + visual.axes.upward_scale.padding
    )
    assert all(
        visual.axes.y_domain[0] <= float(tick.value) <= visual.axes.y_domain[1]
        for tick in visual.axes.y_ticks
    )


def test_html_line_and_bar_geometry_use_the_same_resolved_value_domain() -> None:
    import re

    plot = {"x": 100.0, "y": 200.0, "width": 600.0, "height": 800.0}
    line = _project("line", with_highlight=False)
    visual = resolve_chart_visual(line)
    lower, upper = visual.axes.y_domain
    first_value = line.selected_series[0].points[0].value
    first_y = plot["y"] + (1 - (first_value - lower) / (upper - lower)) * plot["height"]
    assert f"M100.00,{first_y:.2f}" in _line_svg(line, plot, visual=visual)

    bar = set_project_design(
        _project("bar", with_highlight=False), bar_orientation="horizontal"
    )
    visual = resolve_chart_visual(bar)
    lower, upper = visual.axes.y_domain
    first_value = bar.chart_spec.bar_data[0].value
    svg = _bar_svg(bar, plot, visual=visual)
    first_width = float(re.search(r'<rect class="mark"[^>]*width="([\d.]+)"', svg)[1])
    assert first_width == pytest.approx(
        abs(first_value) / (upper - lower) * plot["width"], abs=0.01
    )


def _project(chart_type: str, *, with_highlight: bool = True):
    project = create_csv_project(
        path=FIXTURES / "csv_multi_wide.csv",
        title="Visual parity",
        input_format="wide",
        time_column="timestamp",
        category_column=None,
        value_columns=["OpenAI", "Anthropic", "Google"],
        series_labels=None,
        unit="percent",
    )
    project = set_project_chart(project, chart_type)
    return (
        select_detected_highlight(project, rank=1, highlight_id="primary")
        if with_highlight
        else project
    )


def test_category_layout_reserves_fixed_worst_case_story_space() -> None:
    project = _project("bar")
    project = update_highlight(
        project,
        "primary",
        highlight_text=(
            "First verified movement line\nSecond verified movement line\n"
            "Third verified movement line\nFourth verified movement line"
        ),
    )

    first = resolve_chart_visual(project)
    second = resolve_chart_visual(project)
    story = first.layout["story_text_box"]
    plot = first.layout["plot_box"]

    assert story.height > 0.045
    assert plot.y >= story.y + story.height + 0.019
    assert first.layout == second.layout


@pytest.mark.parametrize("chart_type", ["line", "bar", "pie", "donut"])
def test_resolved_visual_spec_is_final_state_authority(chart_type: str) -> None:
    project = _project(chart_type, with_highlight=False)
    visual = resolve_chart_visual(project)

    assert visual.schema_ == "datareel.resolved-chart-visual"
    assert visual.layout["title_box"].x == pytest.approx(0.067)
    assert visual.source_text is None
    assert visual.current_date_text is not None
    assert [
        item.id for item in visual.series
    ] == visual.category_order or chart_type == "line"
    if chart_type == "line":
        assert visual.axes is not None
        assert visual.axes.x_ticks
        assert visual.labels
        assert all(
            any(label.text.endswith(item.formatted_value) for label in visual.labels)
            for item in visual.series
        )
    elif chart_type == "bar":
        assert visual.axes is not None
        assert visual.category_order == [
            item.category for item in project.chart_spec.bar_data
        ]
        assert all("$" not in category for category in visual.category_order)
    else:
        assert visual.axes is None
        assert visual.pie is not None
        assert visual.pie.start_angle == -90


@pytest.mark.parametrize("chart_type", ["line", "pie", "donut"])
def test_video_input_embeds_the_same_resolved_visual_spec(chart_type: str) -> None:
    project = _project(chart_type)

    assert project_video_input(project).visual_spec == resolve_chart_visual(project)


def test_explicit_title_style_resolves_renderer_neutral_typography() -> None:
    project = set_project_design(
        _project("line", with_highlight=False),
        font_family="Liberation Serif",
        text_weight=600,
        title_size=82,
        title_color="#224466",
        title_weight=900,
        title_stroke_size=2,
        title_stroke_color="#ffffff",
    )

    visual = resolve_chart_visual(project)
    video = project_video_input(project)

    assert visual.typography["font_family"] == "Liberation Serif"
    assert visual.typography["text_weight"] == 600
    assert visual.typography["title_size"] == 82
    assert visual.typography["title_color"] == "#224466"
    assert visual.typography["title_alignment"] == "center"
    assert visual.typography["title_weight"] == 900
    assert visual.typography["title_stroke_size"] == 2
    assert visual.typography["title_stroke_color"] == "#ffffff"
    assert video.visual_spec == visual
    assert video.design_profile["font_family"] == "Liberation Serif"


@pytest.mark.parametrize("aspect_ratio", ["9:16", "16:9", "1:1", "4:5"])
def test_resolved_visual_layout_scales_without_changing_semantic_anchors(
    aspect_ratio: str,
) -> None:
    project = set_project_design(_project("bar"), aspect_ratio=aspect_ratio)
    visual = resolve_chart_visual(project)

    assert visual.canvas["width"] == project.export_settings.width
    assert visual.canvas["height"] == project.export_settings.height
    assert 0.20 <= visual.layout["plot_box"].x <= 0.38
    assert visual.layout["plot_box"].x + visual.layout["plot_box"].width < 0.92
    assert 0.40 <= visual.layout["plot_box"].height <= 0.420001
    assert visual.category_order == [
        item.category for item in project.chart_spec.bar_data
    ]
    assert [item.formatted_value for item in visual.series] == ["42%", "38%", "29%"]


def test_bar_visual_resolves_axes_corners_race_and_fixed_slots() -> None:
    project = set_project_design(
        _project("bar", with_highlight=False),
        bar_corner_radius=14,
        show_bar_axes=False,
        bar_race_enabled=True,
        bar_race_top_n=2,
    )

    visual = resolve_chart_visual(project)

    assert visual.bar is not None
    assert visual.bar.orientation == "horizontal"
    assert visual.bar.corner_radius == 14
    assert visual.bar.show_axes is False
    assert visual.bar.race_enabled is True
    assert visual.bar.race_top_n == 2
    assert visual.bar.slot_count == 2
    assert visual == resolve_chart_visual(project)


def test_responsive_bar_lanes_shrink_plot_for_longer_labels() -> None:
    project = _project("bar", with_highlight=False)
    normal = resolve_chart_visual(project)
    long = resolve_chart_visual(
        set_project_design(
            project,
            series_labels={
                series_id: "A substantially longer category label for layout"
                for series_id in project.chart_spec.data.series_ids
            },
        )
    )

    assert long.layout["plot_box"].x > normal.layout["plot_box"].x
    assert long.layout["plot_box"].width < normal.layout["plot_box"].width


def test_long_category_labels_remain_category_text_not_value_axis_text() -> None:
    project = create_csv_project(
        path=FIXTURES / "csv_part_to_whole.csv",
        title="Long categories",
        input_format="static",
        time_column=None,
        category_column="segment",
        value_columns=["share"],
        series_labels=None,
        unit="currency",
    )
    visual = resolve_chart_visual(set_project_chart(project, "bar"))

    assert visual.category_order == ["Product", "Services", "Subscriptions", "Other"]
    assert [item.formatted_value for item in visual.series] == [
        "$42.00",
        "$28.00",
        "$18.00",
        "$12.00",
    ]


def test_line_layout_uses_the_vertical_canvas_and_reserves_endpoint_label_space() -> (
    None
):
    visual = resolve_chart_visual(_project("line"))
    plot = visual.layout["plot_box"]
    lane = visual.layout["legend_box"]

    assert plot.width >= 0.60
    assert plot.height >= 0.40
    assert plot.y >= 0.20
    assert lane.x >= plot.x + plot.width
    y_axis_title = visual.layout["y_axis_title_box"]
    x_axis_title = visual.layout["x_axis_title_box"]
    current_date = visual.layout["current_date_box"]
    assert y_axis_title.x + y_axis_title.width < plot.x
    assert x_axis_title.y >= plot.y + plot.height
    assert x_axis_title.y + x_axis_title.height < current_date.y
    assert all(plot.y <= label.y <= plot.y + plot.height for label in visual.labels)
    assert all(label.x + lane.width <= 1.001 for label in visual.labels)
    assert len({tick.label for tick in visual.axes.x_ticks}) == len(visual.axes.x_ticks)


def test_presentation_label_wrapping_preserves_long_words_and_manual_breaks() -> None:
    lines = wrap_presentation_label(
        "VeryLongMarketNameWithoutSpaces\\nsecond line", 80, 20
    )

    assert lines == ["VeryLong", "MarketNa", "meWithou", "tSpaces", "second", "line"]


@pytest.mark.parametrize("chart_type", ["pie", "donut"])
def test_pie_geometry_is_fixed_from_worst_case_labels(chart_type: str) -> None:
    project = set_project_design(
        _project(chart_type, with_highlight=False), line_label_size=24
    )
    normal = resolve_chart_visual(project)
    labels = {
        series_id: "A long Polymarket category label that remains fully readable"
        for series_id in project.chart_spec.data.series_ids
    }
    long_project = set_project_design(project, series_labels=labels)
    visual = resolve_chart_visual(long_project)

    assert normal.pie is not None and visual.pie is not None
    assert normal.pie.outer_radius == pytest.approx(0.2958)
    assert visual.pie == resolve_chart_visual(long_project).pie
    assert visual.pie.label_bounds is not None
    assert visual.pie.label_maximum_width is not None
    assert visual.pie.label_font_size is not None
    assert visual.pie.label_gap is not None
    assert visual.pie.outer_radius <= normal.pie.outer_radius
    # This representative long Polymarket-style label used to clamp the pie
    # to roughly 0.224. The lane optimizer must keep the mark visibly larger.
    assert visual.pie.outer_radius >= 0.28
    assert visual.pie.label_maximum_width * visual.canvas["width"] >= 135
    assert (
        visual.pie.label_font_size * 8 * 0.56
        <= visual.pie.label_maximum_width * visual.canvas["width"]
    )
    assert all(
        width >= 135 / visual.canvas["width"]
        for width in visual.pie.label_widths.values()
    )
    assert all(
        width <= visual.pie.label_maximum_width
        for width in visual.pie.label_widths.values()
    )
    assert set(visual.pie.label_heights) == {
        item.category for item in project.chart_spec.slice_data
    }


def test_many_long_line_labels_remain_inside_the_resolved_canvas() -> None:
    project = _project("line", with_highlight=False)
    selected_series = [
        series.model_copy(
            update={
                "source": f"series-{index}",
                "label": f"A very long selected Polymarket market label {index}",
            }
        )
        for index, series in enumerate(
            [
                project.selected_series[0],
                project.selected_series[1],
                project.selected_series[2],
                project.selected_series[0],
                project.selected_series[1],
            ]
        )
    ]

    visual = resolve_chart_visual(
        project.model_copy(update={"selected_series": selected_series})
    )

    assert len(visual.labels) == 5
    assert all(0 <= label.y <= 1 for label in visual.labels)
    assert all(
        visual.layout["plot_box"].y
        <= label.y
        <= visual.layout["plot_box"].y + visual.layout["plot_box"].height
        for label in visual.labels
    )


def test_png_grid_uses_resolved_ticks_when_custom_tick_text_is_drawn() -> None:
    class Axes:
        def __init__(self) -> None:
            self.values: list[float] = []

        def axhline(self, value: float, **_kwargs: object) -> None:
            self.values.append(value)

    project = set_project_design(_project("line"), show_grid=True)
    axes = Axes()
    visual = resolve_chart_visual(project)

    _draw_png_y_grid(axes, project, visual)

    assert axes.values == [float(tick.value) for tick in visual.axes.y_ticks]


def test_monthly_ticks_use_unique_calendar_boundaries() -> None:
    start = datetime(2025, 1, 12, tzinfo=UTC)
    end = datetime(2025, 4, 28, tzinfo=UTC)
    ticks = _time_ticks(start, end)

    assert [tick.label for tick in ticks] == [
        "Jan 2025",
        "Feb 2025",
        "Mar 2025",
        "Apr 2025",
    ]
    assert [tick.position for tick in ticks] == sorted(tick.position for tick in ticks)


@pytest.mark.parametrize("chart_type", ["pie", "donut"])
def test_pie_geometry_fills_the_chart_box_and_keeps_donut_date_inside(
    chart_type: str,
) -> None:
    project = _project(chart_type, with_highlight=False)
    visual = resolve_chart_visual(project)
    assert visual.pie is not None
    plot = visual.layout["plot_box"]

    assert 0 < visual.pie.outer_radius <= 0.2958
    assert plot.y < visual.pie.center_y < plot.y + plot.height
    assert visual.layout["legend_box"].y - visual.pie.center_y < 0.25
    if chart_type == "donut":
        assert visual.pie.inner_radius > 0
        assert (
            visual.layout["current_date_box"].y
            < visual.pie.center_y + visual.pie.inner_radius
        )
        font_size = float(visual.typography["current_date_size"])
        radius = visual.pie.inner_radius * visual.canvas["width"]
        for date in ("28 Sep, 23:59", "28 Sep 2026"):
            text_width = measure_presentation_text(date, font_size, visual.text_metrics["label"])
            assert math.hypot(text_width / 2, font_size * 1.25) < radius * 0.9
    else:
        assert visual.layout["current_date_box"].y > plot.y + plot.height


@pytest.mark.parametrize("chart_type", ["line", "bar", "pie", "donut"])
def test_current_date_box_is_centered_on_the_full_canvas(chart_type: str) -> None:
    current_date = resolve_chart_visual(
        _project(chart_type, with_highlight=False)
    ).layout["current_date_box"]

    assert current_date.x + current_date.width / 2 == pytest.approx(0.5)


def test_landscape_line_reserves_extra_clearance_below_the_x_axis() -> None:
    project = set_project_design(_project("line"), aspect_ratio="16:9")
    visual = resolve_chart_visual(project)
    date = visual.layout["current_date_box"]
    axis_title = visual.layout["x_axis_title_box"]
    assert date.y - axis_title.y - axis_title.height >= 0.06
    assert date.y + date.height < 1
    assert project_video_input(project).visual_spec.layout["current_date_box"] == date


def test_layout_diagnostics_are_disabled_in_normal_exports(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("DATAREEL_LAYOUT_DEBUG", raising=False)
    assert resolve_chart_visual(_project("line")).debug is False


def test_png_font_resolution_uses_a_stable_fallback() -> None:
    assert _png_font_family("Plotize Missing Font") == "DejaVu Sans"


@pytest.mark.skipif(
    os.environ.get("DATAREEL_RUN_VISUAL_REGRESSION") != "1",
    reason="set DATAREEL_RUN_VISUAL_REGRESSION=1 to render and compare MP4 frames",
)
@pytest.mark.parametrize("chart_type", ["line", "bar", "pie", "donut"])
def test_png_matches_the_rendered_final_frame_within_raster_tolerance(
    tmp_path: Path, chart_type: str
) -> None:
    """Opt-in real-render check; browsers and Matplotlib need anti-alias tolerance."""
    from PIL import Image, ImageChops, ImageStat

    if shutil.which("ffmpeg") is None:
        pytest.skip("ffmpeg is required for final-frame extraction")
    project = _project(chart_type, with_highlight=False)
    png = tmp_path / "chart.png"
    video_input = tmp_path / "video-input.json"
    mp4 = tmp_path / "chart.mp4"
    frame = tmp_path / "final-frame.png"
    export_project(project, output_path=png, export_format="png")
    video_input.write_text(
        project_video_input(project).model_dump_json(by_alias=True), encoding="utf-8"
    )
    renderer = Path(__file__).parents[1] / "apps" / "renderer"
    npm_command = "npm.cmd" if os.name == "nt" else "npm"
    subprocess.run(
        [npm_command, "run", "render", "--", str(video_input), str(mp4)],
        check=True,
        cwd=renderer,
        capture_output=True,
        text=True,
    )
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-sseof",
            "-0.1",
            "-i",
            str(mp4),
            "-frames:v",
            "1",
            str(frame),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    difference = ImageChops.difference(
        Image.open(png).convert("RGB"), Image.open(frame).convert("RGB")
    )
    # Matplotlib and Chromium use different text/vector rasterizers. Layout
    # anchors are asserted exactly above; this guards the rendered result.
    assert max(ImageStat.Stat(difference).mean) < 16


@pytest.mark.parametrize(
    "case", json.loads((FIXTURES / "visual-formatting-v1.json").read_text())
)
def test_visual_formatting_golden_cases(case: dict[str, object]) -> None:
    assert (
        format_value(
            float(case["value"]),
            case["unit"],
            UnitMetadata.model_validate(case["unit_metadata"]),
            ValueFormatSettings(decimal_places=case["decimal_places"]),
        )
        == case["expected"]
    )
