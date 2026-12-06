import math
import re
import shutil
import subprocess
from datetime import UTC, datetime
from pathlib import Path

import pytest
from PIL import Image

from datareel.project import ProjectSpec
from datareel.project_exports import (
    project_video_input,
    render_project_html,
    render_project_png,
)
from datareel.project_highlights import save_custom_highlight
from datareel.project_workflow import (
    create_csv_project,
    set_project_chart,
    set_project_design,
)
from datareel.temporal_axis import (
    TemporalAxis,
    recommend_adaptive_axis,
    resolve_temporal_axis,
)
from datareel.visual_spec import _compressed_time_ticks


def stock_project(kind="line"):
    return set_project_chart(create_csv_project(
        path=Path(__file__).parent / "fixtures" / "stock_intraday_gaps.csv",
        title="Intraday observations",
        input_format="wide",
        time_column="timestamp",
        category_column=None,
        value_columns=["Alpha", "Beta"],
        series_labels=None,
        unit="currency",
    ), kind)


def test_stock_gap_modes_use_median_and_share_one_union():
    project = stock_project()
    saved = project.model_dump(mode="json", by_alias=True)
    del saved["design_profile"]["time_axis_mode"]
    assert ProjectSpec.model_validate(saved).design_profile.time_axis_mode == "real"
    series = project.selected_series
    assert recommend_adaptive_axis(series)
    assert resolve_temporal_axis(series, "real") is None
    compressed = resolve_temporal_axis(series, "compressed")
    adaptive = resolve_temporal_axis(series, "adaptive")
    assert compressed.source == adaptive.source
    assert len(compressed.source) == 12
    assert compressed.display[-1] - compressed.display[0] == 55 * 60_000
    assert adaptive.display[-1] - adaptive.display[0] == 85 * 60_000
    assert adaptive.at(adaptive.source[3]) - adaptive.at(adaptive.source[2]) == 900_000
    assert adaptive.at(adaptive.source[4]) - adaptive.at(adaptive.source[3]) == 300_000
    separate = [
        item.model_copy(update={"points": item.points[index::2]})
        for index, item in enumerate(series)
    ]
    assert resolve_temporal_axis(separate, "compressed") == compressed
    assert not recommend_adaptive_axis([
        series[0].model_copy(update={"points": series[0].points[:3]})
    ])


@pytest.mark.parametrize("kind", ["line", "bar", "pie", "donut"])
def test_time_axis_persists_without_changing_source_or_highlight_evidence(kind):
    project = stock_project(kind)
    points = project.selected_series[0].points
    project = save_custom_highlight(
        project, title="Session opens",
        start_timestamp=points[3].timestamp, end_timestamp=points[4].timestamp,
    )
    changed = set_project_design(project, time_axis_mode="compressed")
    reloaded = ProjectSpec.model_validate_json(changed.model_dump_json(by_alias=True))
    assert reloaded.selected_series == project.selected_series
    assert reloaded.datasets == project.datasets
    assert reloaded.custom_highlights == project.custom_highlights
    video = project_video_input(reloaded)
    mapping = video.visual_spec.time_axis
    assert mapping["source"][3] == points[3].timestamp.timestamp() * 1000
    assert video.visual_spec.time_axis_label is None
    last_frame = (
        29 * video.fps if kind == "line"
        else round(video.data_timeline_seconds * video.fps) - 1
    )
    index = 4 if kind == "line" else 3
    assert video.highlight_timeline[0]["start_seconds"] * video.fps == pytest.approx(
        math.ceil(last_frame * index / 11)
    )


def test_compressed_line_has_even_geometry_and_original_ticks(tmp_path):
    project = set_project_design(stock_project(), time_axis_mode="compressed")
    render_project_png(project, tmp_path / "chart.png")
    render_project_html(project, tmp_path / "chart.html")
    with Image.open(tmp_path / "chart.png") as image:
        assert image.width == project.export_settings.width
    document = (tmp_path / "chart.html").read_text(encoding="utf-8")
    assert "Compressed time</text>" not in document
    path = re.search(r'<path class="mark"[^>]+ d="([^"]+)', document)[1]
    positions = [float(value) for value in re.findall(r"[ML]([0-9.]+),", path)]
    assert len(positions) == 12
    step = (positions[-1] - positions[0]) / 11
    for left, right in zip(positions, positions[1:], strict=False):
        assert right - left == pytest.approx(step, abs=.02)
    visual = project_video_input(project).visual_spec
    labels = visual.axes.x_ticks
    times = {point.timestamp for point in project.selected_series[0].points}
    assert all(tick.value in times for tick in labels)
    assert all(tick.label in document for tick in labels)


def test_adaptive_time_keeps_mapping_without_rendering_footer(tmp_path):
    project = set_project_design(stock_project(), time_axis_mode="adaptive")
    visual = project_video_input(project).visual_spec
    assert visual.time_axis["display"][-1] < visual.time_axis["source"][-1]
    assert visual.time_axis_label is None
    output_path = tmp_path / "adaptive.html"
    render_project_html(project, output_path)
    document = output_path.read_text(encoding="utf-8")
    assert "Adaptive time" not in document


@pytest.mark.parametrize(("middle_day", "expected"), [
    (24, ["23 Nov", "24 Nov", "27 Nov"]),
    (23, ["23 Nov 14:30", "23 Nov 17:30", "27 Nov 14:30"]),
])
def test_compressed_tick_dates_shorten_only_when_unambiguous(middle_day, expected):
    source = tuple(
        datetime(2026, 11, day, hour, 30, tzinfo=UTC).timestamp() * 1000
        for day, hour in [(23, 14), (middle_day, 17), (27, 14)]
    )
    ticks = _compressed_time_ticks(TemporalAxis(source, (0, 1, 2)), 565, 36)
    assert [tick.label for tick in ticks] == expected
    assert [tick.value.timestamp() * 1000 for tick in ticks] == list(source)


@pytest.mark.parametrize("show_title", [True, False])
def test_adaptive_1080p_minute_input_validates_in_remotion(show_title):
    node = shutil.which("node")
    renderer = Path(__file__).resolve().parents[1] / "apps" / "renderer"
    if not node or not (renderer / "node_modules" / "tsx").is_dir():
        pytest.skip("Renderer dependencies are not installed")
    project = set_project_design(
        stock_project(), time_axis_mode="adaptive",
        video_duration_seconds=60, fps=30, video_short_edge=1080,
        show_chart_title=show_title,
    )
    timestamps = [point.timestamp for point in project.selected_series[0].points]
    project = save_custom_highlight(
        project, title="Late session",
        start_timestamp=timestamps[-2], end_timestamp=timestamps[-1],
    )
    video = project_video_input(project)
    assert video.title.strip()
    assert video.design_profile["show_chart_title"] is show_title
    assert (video.width, video.height, video.fps, video.duration_seconds) == (
        1080, 1920, 30, 60,
    )
    result = subprocess.run(
        [node, "--import", "tsx", "-e",
         "require('./src/video-input.ts').parseVideoInput("
         "JSON.parse(require('node:fs').readFileSync(0, 'utf8')))"],
        cwd=renderer, input=video.model_dump_json(by_alias=True),
        encoding="utf-8", capture_output=True, timeout=30, check=False,
    )
    assert result.returncode == 0, result.stderr
