import math
import re
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from subprocess import CompletedProcess

import pytest
from PIL import Image

from datareel.project import (
    BackgroundGradient,
    ProjectSpec,
    ResearchCitation,
    ResearchHighlightSpec,
    StoryMomentCopy,
)
from datareel.project_exports import (
    ProjectExportError,
    _bar_svg,
    _current_pie_slices,
    _draw_png_date,
    _enabled_highlights,
    _is_category_highlight_target,
    _layout_pie_direct_labels,
    _line_story_moments,
    _line_svg,
    _minimum_highlight_envelope,
    _pie_label_anchor,
    _pie_svg,
    _wrap_presentation_title,
    export_project,
    project_video_input,
    render_project_html,
    render_project_mp4,
    render_project_png,
)
from datareel.project_highlights import select_detected_highlight
from datareel.project_workflow import (
    built_in_design_profile,
    create_csv_project,
    set_project_chart,
    set_project_design,
)
from datareel.visual_spec import resolve_chart_visual

FIXTURES = Path(__file__).parent / "fixtures"


def test_short_png_highlight_gets_a_centered_minimum_width_envelope() -> None:
    start = datetime(2026, 1, 1, tzinfo=UTC)
    domain = (start, start + timedelta(days=100))
    exact_start = start + timedelta(days=50)
    exact_end = exact_start + timedelta(hours=1)

    envelope = _minimum_highlight_envelope(
        exact_start,
        exact_end,
        domain,
        plot_width=1000,
    )

    assert envelope is not None
    assert (envelope[1] - envelope[0]).total_seconds() == pytest.approx(
        timedelta(days=1.4).total_seconds()
    )
    assert envelope[0] + (envelope[1] - envelope[0]) / 2 == (
        exact_start + (exact_end - exact_start) / 2
    )


def test_png_highlight_envelope_clips_to_domain_and_skips_wide_zones() -> None:
    start = datetime(2026, 1, 1, tzinfo=UTC)
    domain = (start, start + timedelta(days=100))
    clipped = _minimum_highlight_envelope(
        start,
        start + timedelta(hours=1),
        domain,
        plot_width=1000,
    )
    wide = _minimum_highlight_envelope(
        start + timedelta(days=10),
        start + timedelta(days=20),
        domain,
        plot_width=1000,
    )

    assert clipped is not None and clipped[0] == domain[0]
    assert wide is None


@pytest.mark.parametrize("days", [2, 100])
def test_point_envelope_scales_to_full_timeframe_on_narrow_plot(days: int) -> None:
    start = datetime(2026, 1, 1, tzinfo=UTC)
    end = start + timedelta(days=days)
    point = start + (end - start) / 4
    region = _minimum_highlight_envelope(point, point, (start, end), plot_width=500)
    assert region is not None
    assert region[1] - region[0] == (end - start) * 0.02
    assert region[0] + (region[1] - region[0]) / 2 == point


def test_presentation_titles_wrap_on_centered_lines() -> None:
    value = "Anthropic and OpenAI model share changes through the summer"
    assert _wrap_presentation_title(value, 22) == (
        "Anthropic and OpenAI\nmodel share changes\nthrough the summer"
    )


def _temporal_project(chart_type: str):
    project = create_csv_project(
        path=FIXTURES / "csv_multi_wide.csv",
        title="Project export",
        input_format="wide",
        time_column="timestamp",
        category_column=None,
        value_columns=["OpenAI", "Anthropic", "Google"],
        series_labels=None,
        unit="percent",
    )
    project = set_project_chart(project, chart_type)
    project = select_detected_highlight(project, rank=1, highlight_id="primary")
    return project.model_copy(
        update={"design_profile": built_in_design_profile("dark")}
    )


@pytest.mark.parametrize("chart_type", ["line", "bar", "pie", "donut"])
def test_project_png_and_html_exports_support_every_chart_type(
    tmp_path: Path, chart_type: str
) -> None:
    project = _temporal_project(chart_type)
    png = tmp_path / chart_type / "chart.png"
    html = tmp_path / chart_type / "chart.html"

    export_project(project, output_path=png, export_format="png")
    export_project(project, output_path=html, export_format="html")

    assert png.read_bytes().startswith(b"\x89PNG")
    document = html.read_text(encoding="utf-8")
    assert "<!doctype html>" in document
    assert "datareel-project" in document
    assert project.project_id in document
    assert project.design_profile.background in document
    assert "https://api" not in document


@pytest.mark.parametrize(("chart_type", "kind", "aspect"), [
    ("line", "linear", "9:16"), ("bar", "radial", "16:9"),
    ("pie", "linear", "1:1"), ("donut", "radial", "4:5"),
])
def test_background_gradient_persists_and_reaches_all_renderers(
    tmp_path: Path, chart_type: str, kind: str, aspect: str,
) -> None:
    gradient = BackgroundGradient.model_validate({
        "kind": kind, "angle": 90, "center_x": 0, "center_y": 0, "spread": 0.5,
        "stops": [
            {"color": "#00ff00", "position": 0, "opacity": 0.5},
            {"color": "#0000ff", "position": 0.95},
        ],
    })
    project = set_project_design(
        _temporal_project(chart_type), aspect_ratio=aspect, video_short_edge=720,
        background_color="#000000", background_gradient=gradient,
    )
    saved = ProjectSpec.model_validate_json(project.model_dump_json(by_alias=True))
    assert saved.design_profile.background_gradient == gradient
    resolved = resolve_chart_visual(saved).background_gradient
    assert resolved is not None
    assert resolved.stops[0].color == "#008000"
    assert project_video_input(saved).visual_spec.background_gradient == resolved
    render_project_png(saved, tmp_path / "chart.png")
    with Image.open(tmp_path / "chart.png") as image:
        first = image.convert("RGB")
        assert first.getpixel((0, 0)) == pytest.approx((0, 128, 0), abs=1)
        assert first.getpixel((image.width - 1, image.height - 1)) == (0, 0, 255)
    render_project_html(saved, tmp_path / "chart.html")
    svg = (tmp_path / "chart.html").read_text(encoding="utf-8")
    assert f"<{kind}Gradient" in svg
    assert 'stop-color="#008000"' in svg
    assert 'fill="url(#plotize-background)"' in svg
    transparent = set_project_design(saved, transparent_background=True)
    assert resolve_chart_visual(transparent).background_gradient is None
    solid = set_project_design(saved, background_gradient=None)
    assert solid.design_profile.background_gradient is None


@pytest.mark.parametrize("stops", [
    [{"color": "#fff", "position": 0}, {"color": "#000000", "position": 1}],
    [{"color": "#ffffff", "position": 0}, {"color": "#000000", "position": 0}],
    [
        {"color": "#ffffff", "position": 0},
        {"color": "#000000", "position": 1, "opacity": 2},
    ],
])
def test_background_gradient_rejects_invalid_stops(stops) -> None:
    with pytest.raises(ValueError):
        BackgroundGradient.model_validate({"kind": "linear", "stops": stops})


def test_project_video_input_uses_highlights_timeline_and_design() -> None:
    project = _temporal_project("bar")

    video_input = project_video_input(project)

    assert video_input.primary_movement_id == "primary"
    assert video_input.highlight_timeline
    assert video_input.design_profile["name"] == "dark"
    assert video_input.design_profile["title_placement"] == "top"
    assert video_input.source_attribution is None
    assert video_input.width == project.design_profile.width
    assert video_input.duration_seconds == project.design_profile.video_duration_seconds
    assert video_input.highlight_overlays[0].highlight_id == "primary"


@pytest.mark.parametrize("chart_type", ["line", "bar", "pie", "donut"])
def test_data_scaling_is_shared_by_visual_and_video_without_mutating_facts(
    chart_type: str,
) -> None:
    project = _temporal_project(chart_type)
    original_points = [
        [point.value for point in series.points] for series in project.selected_series
    ]
    original_movements = project.movement_candidates
    project = set_project_design(project, data_scale_start=1000)

    visual = resolve_chart_visual(project)
    video_input = project_video_input(project)

    assert [
        [point.value for point in series.points] for series in project.selected_series
    ] == original_points
    assert project.movement_candidates == original_movements
    assert video_input.design_profile["data_scale_start"] == 1000
    assert video_input.chart_spec is not None
    assert video_input.chart_spec.unit == "number"
    if chart_type == "line":
        assert [series.points[0].value for series in video_input.series] == [
            1000,
            1000,
            1000,
        ]
        assert visual.series[0].formatted_value != "40%"
    else:
        first_frame = video_input.chart_spec.category_timeline[0]
        assert [item.value for item in first_frame.values] == pytest.approx(
            [1000, 1000, 1000]
        )
        assert [item.value for item in visual.series] == pytest.approx(
            [item.value for item in video_input.chart_spec.category_timeline[-1].values]
        )


def test_new_project_video_input_is_deterministic_and_uses_duration_times_fps() -> None:
    project = create_csv_project(
        path=FIXTURES / "csv_multi_wide.csv",
        title="Thirty second video",
        input_format="wide",
        time_column="timestamp",
        category_column=None,
        value_columns=["OpenAI", "Anthropic"],
        series_labels=None,
        unit="percent",
    )
    project = set_project_chart(project, "line")

    first = project_video_input(project)
    second = project_video_input(project)

    assert first == second
    assert first.duration_seconds == 30
    assert first.duration_seconds * first.fps == 900


def test_research_event_reaches_renderer_without_fake_movement() -> None:
    project = _temporal_project("bar")
    timestamp = project.selected_series[0].points[0].timestamp + timedelta(days=10)
    research = ResearchHighlightSpec(
        id="research-event",
        start_timestamp=timestamp,
        end_timestamp=timestamp,
        headline="A cited external event",
        summary="A source reported an event during the chart timeframe.",
        citations=[
            ResearchCitation(
                title="External event",
                publisher="Example News",
                url="https://example.com/external-event",
                publication_date=date(2026, 1, 11),
            )
        ],
        relevance=0.8,
        selected=True,
    )
    project = project.model_copy(
        update={
            "highlights": [],
            "primary_highlight_id": None,
            "highlight_timeline": [],
            "research_highlights": [research],
        }
    )

    video_input = project_video_input(project)

    assert video_input.movements == []
    assert video_input.story_annotations[0].id == "research-event"
    assert video_input.story_annotations[0].source_type == "research"
    assert video_input.story_annotations[0].start_timestamp == timestamp
    assert video_input.story_annotations[0].end_timestamp == timestamp
    assert video_input.story_annotations[0].display_start_timestamp < timestamp
    assert video_input.story_annotations[0].display_end_timestamp > timestamp
    assert video_input.highlight_timeline[0]["highlight_id"] == "research-event"


def test_selected_research_line_story_has_region_and_title_in_static_exports() -> None:
    project = _temporal_project("line")
    timestamp = project.selected_series[0].points[0].timestamp + timedelta(days=10)
    research = ResearchHighlightSpec(
        id="research-line-event",
        start_timestamp=timestamp,
        end_timestamp=timestamp,
        headline="Regulator approves new rules",
        summary="The regulator approved new rules for the represented market.",
        citations=[
            ResearchCitation(
                title="Regulator approves new rules",
                publisher="Example regulator",
                url="https://example.gov/new-rules",
                publication_date=timestamp.date(),
            )
        ],
        relevance=0.9,
        selected=True,
        active_copy=StoryMomentCopy(
            text="Regulator approves rules",
            source="research",
            updated_at=project.updated_at,
        ),
    )
    project = project.model_copy(
        update={
            "highlights": [],
            "primary_highlight_id": None,
            "research_highlights": [research],
        }
    )

    moments = _line_story_moments(project)
    svg = _line_svg(
        project,
        {"x": 110, "y": 140, "width": 620, "height": 300},
    )

    assert len(moments) == 1
    assert moments[0][1] == moments[0][2] == timestamp
    annotation = project_video_input(project).story_annotations[0]
    assert annotation.display_start_timestamp == timestamp
    assert annotation.display_end_timestamp == timestamp
    assert moments[0][3] == "Regulator approves rules"
    assert 'class="story-highlight-region"' in svg
    match = re.search(r'class="story-highlight-region"[^>]*\swidth="([0-9.]+)"', svg)
    assert match is not None and float(match[1]) == pytest.approx(12.4)
    assert 'class="story-highlight-title"' in svg
    assert "Regulator" in svg
    assert "approves" in svg
    assert "rules" in svg


@pytest.mark.parametrize("positions", [(0.42, 0.43, 0.44), (0.0, 0.01, 0.5, 0.99, 1.0)])
@pytest.mark.parametrize(
    "title",
    [
        "Project export",
        "Policy changes and market expectations across several important announcements",
    ],
)
def test_png_event_labels_use_measured_boxes_and_their_own_rectangles(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    positions: tuple[float, ...],
    title: str,
) -> None:
    from matplotlib.figure import Figure

    project = _temporal_project("line")
    project = set_project_design(project, chart_title=title)
    first, last = project.selected_series[0].points
    events = []
    for index, position in enumerate(positions):
        timestamp = first.timestamp + (last.timestamp - first.timestamp) * position
        events.append(
            ResearchHighlightSpec(
                id=f"event-{index}",
                start_timestamp=timestamp,
                end_timestamp=timestamp,
                headline=f"Event {index}",
                summary="A verified event in the fixture timeframe.",
                citations=[
                    ResearchCitation(
                        title="Fixture source",
                        publisher="Example",
                        url="https://example.org/event",
                        publication_date=timestamp.date(),
                    )
                ],
                relevance=0.9,
                selected=True,
                active_copy=StoryMomentCopy(
                    text=(
                        f"Event {index}: new rules approved\\n"
                        "Market participants review the announcement"
                    ),
                    source="research",
                    updated_at=project.updated_at,
                ),
            )
        )
    project = project.model_copy(
        update={
            "highlights": [],
            "primary_highlight_id": None,
            "research_highlights": events,
        }
    )
    video_before = project_video_input(project).model_dump(mode="json")
    visual_before = resolve_chart_visual(project).model_dump(mode="json")
    title_lines = resolve_chart_visual(project).title.lines
    original_save = Figure.savefig
    captured = []

    def inspect_and_save(figure, *args, **kwargs):
        figure.canvas.draw()
        renderer = figure.canvas.get_renderer()
        labels = [
            artist
            for artist in figure.texts
            if (artist.get_gid() or "").startswith("highlight-label:")
        ]
        assert len(labels) == len(events)
        bounds = [label.get_window_extent(renderer) for label in labels]
        title_bounds = [
            artist.get_window_extent(renderer)
            for artist in figure.texts
            if artist.get_text() in title_lines
        ]
        assert title_bounds
        patches = {
            patch.get_gid(): patch for axes in figure.axes for patch in axes.patches
        }
        for label, box in zip(labels, bounds, strict=True):
            identifier = label.get_gid().split(":", 1)[1]
            patch = patches.get(f"highlight-envelope:{identifier}")
            if patch is None:
                patch = patches[f"highlight-zone:{identifier}"]
            rectangle = patch.get_window_extent(renderer)
            assert (box.x0 + box.x1) / 2 == pytest.approx(
                (rectangle.x0 + rectangle.x1) / 2, abs=1
            )
            assert box.y0 >= rectangle.y1 + 11
            assert box.x0 >= figure.bbox.width * 0.04 - 1
            assert box.x1 <= figure.bbox.width * 0.96 + 1
            assert box.y1 <= min(bounds.y0 for bounds in title_bounds) - 15
            assert "\\n" not in label.get_text()
            assert len(label.get_text().splitlines()) >= 2
        for index, box in enumerate(bounds):
            for other in bounds[index + 1 :]:
                assert not box.expanded(1.01, 1.01).overlaps(other)
        captured.append(
            [
                (label.get_text(), tuple(box.bounds))
                for label, box in zip(labels, bounds, strict=True)
            ]
        )
        return original_save(figure, *args, **kwargs)

    monkeypatch.setattr(Figure, "savefig", inspect_and_save)
    output = tmp_path / "events.png"
    render_project_png(project, output)
    render_project_png(project, tmp_path / "events-repeat.png")
    assert captured[0] == captured[1]
    with Image.open(output) as image:
        assert image.size == (
            project.export_settings.width,
            project.export_settings.height,
        )
        assert image.convert("RGB").getextrema() != ((0, 0), (0, 0), (0, 0))
    assert project_video_input(project).model_dump(mode="json") == video_before
    assert resolve_chart_visual(project).model_dump(mode="json") == visual_before


def test_project_video_input_refreshes_a_stale_one_frame_category_timeline() -> None:
    project = _temporal_project("bar")
    entry = project.highlight_timeline[0]
    stale = project.model_copy(
        update={
            "highlight_timeline": [
                entry.model_copy(update={"end_seconds": entry.start_seconds + (1 / 30)})
            ]
        }
    )

    video_input = project_video_input(stale)
    refreshed = video_input.highlight_timeline[0]

    assert refreshed["end_seconds"] - refreshed["start_seconds"] == pytest.approx(3.0)


def test_line_project_video_input_does_not_require_a_highlight() -> None:
    project = create_csv_project(
        path=FIXTURES / "csv_multi_wide.csv",
        title="Unannotated line export",
        input_format="wide",
        time_column="timestamp",
        category_column=None,
        value_columns=["OpenAI", "Anthropic", "Google"],
        series_labels=None,
        unit="percent",
    )
    project = set_project_chart(project, "line")

    video_input = project_video_input(project)

    assert video_input.chart_spec is not None
    assert video_input.chart_spec.chart_type == "line"
    assert video_input.highlight is None
    assert video_input.movements == []
    assert video_input.primary_movement_id is None


def test_all_enabled_highlights_are_kept_for_png_and_video_exports(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = _temporal_project("line")
    primary = project.highlights[0]
    highlights = [
        primary.model_copy(update={"id": identifier, "display_order": index})
        for index, identifier in enumerate(("first", "second", "third"))
    ]
    project = project.model_copy(
        update={"highlights": highlights, "primary_highlight_id": "first"}
    )

    import matplotlib.axes

    calls: list[object] = []
    original_axvspan = matplotlib.axes.Axes.axvspan

    def track_axvspan(self, *args, **kwargs):
        calls.append(args)
        return original_axvspan(self, *args, **kwargs)

    monkeypatch.setattr(matplotlib.axes.Axes, "axvspan", track_axvspan)
    render_project_png(project, tmp_path / "all-highlights.png")
    video_input = project_video_input(project)

    assert [item.id for item in _enabled_highlights(project)] == [
        "first",
        "second",
        "third",
    ]
    assert [item.id for item in video_input.movements] == ["first", "second", "third"]
    assert [item.highlight_id for item in video_input.highlight_overlays] == [
        "first",
        "second",
        "third",
    ]
    assert len(calls) == 3


def test_bar_orientation_is_shared_by_html_and_video_input(tmp_path: Path) -> None:
    project = set_project_design(_temporal_project("bar"), bar_orientation="vertical")
    html = tmp_path / "chart.html"

    export_project(project, output_path=html, export_format="html")
    video_input = project_video_input(project)

    assert 'width="' in html.read_text(encoding="utf-8")
    assert video_input.chart_spec is not None
    assert video_input.chart_spec.chart_type == "vertical_bar"


def test_html_bar_uses_resolved_corners_axes_and_race_top_n() -> None:
    project = set_project_design(
        _temporal_project("bar"),
        bar_corner_radius=12,
        show_bar_axes=False,
        bar_race_enabled=True,
        bar_race_top_n=2,
    )
    visual = resolve_chart_visual(project)
    svg = _bar_svg(
        project,
        {"x": 270, "y": 100, "width": 500, "height": 300},
        visual=visual,
    )

    assert svg.count('class="mark"') == 2
    assert 'rx="12.00"' in svg
    assert 'class="axis"' not in svg
    assert svg.count('class="label category-label"') == 2


def test_html_line_does_not_include_current_endpoint_marker() -> None:
    project = _temporal_project("line")
    svg = _line_svg(project, {"x": 110, "y": 100, "width": 620, "height": 300})

    assert 'class="line-endpoint"' not in svg


@pytest.mark.parametrize(
    ("chart_type", "expected_highlight_calls"),
    [("line", 1), ("bar", 0), ("pie", 0), ("donut", 0)],
)
def test_png_preview_only_draws_highlights_for_line(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    chart_type: str,
    expected_highlight_calls: int,
) -> None:
    highlight_calls: list[str] = []
    category_focus_calls: list[str] = []

    monkeypatch.setattr(
        "datareel.project_exports._draw_png_highlight_text",
        lambda _figure, project, _visual: highlight_calls.append(
            project.chart_spec.chart_type
        ),
    )
    monkeypatch.setattr(
        "datareel.project_exports._static_category_highlight",
        lambda project: category_focus_calls.append(project.chart_spec.chart_type),
    )

    render_project_png(_temporal_project(chart_type), tmp_path / f"{chart_type}.png")

    assert len(highlight_calls) == expected_highlight_calls
    assert category_focus_calls == []


@pytest.mark.parametrize("chart_type", ["line", "bar", "pie", "donut"])
def test_png_current_date_is_centered_on_the_canvas(chart_type: str) -> None:
    project = _temporal_project(chart_type)
    positions: list[float] = []

    class Figure:
        def text(self, x: float, *_args: object, **_kwargs: object) -> None:
            positions.append(x)

    _draw_png_date(Figure(), project, resolve_chart_visual(project))

    assert positions == [pytest.approx(0.5)]


@pytest.mark.parametrize("chart_type", ["line", "bar", "pie", "donut"])
def test_html_current_date_is_centered_on_the_canvas(
    tmp_path: Path, chart_type: str
) -> None:
    output = tmp_path / f"{chart_type}.html"

    render_project_html(_temporal_project(chart_type), output)

    document = output.read_text(encoding="utf-8")
    assert 'class="current-date" x="480.00"' in document


@pytest.mark.parametrize("chart_type", ["bar", "pie", "donut"])
def test_static_category_exports_emphasize_only_the_primary_series(
    chart_type: str,
) -> None:
    project = _temporal_project(chart_type)
    visual = resolve_chart_visual(project)
    plot = {"x": 180.0, "y": 200.0, "width": 600.0, "height": 500.0}

    svg = (
        _bar_svg(project, plot, visual=visual)
        if chart_type == "bar"
        else _pie_svg(project, plot, visual=visual)
    )

    assert 'stroke-width="3"' in svg
    assert (
        f'opacity="{project.design_profile.highlight_visuals.non_highlighted_opacity}"'
        in svg
    )
    assert "stroke-dasharray" not in svg

    highlight = next(
        item for item in project.highlights if item.id == project.primary_highlight_id
    )
    categories = [
        item.category for item in project.chart_spec.category_timeline[0].values
    ]
    assert (
        sum(
            _is_category_highlight_target(project, category, highlight)
            for category in categories
        )
        == 1
    )


@pytest.mark.parametrize("orientation", ["horizontal", "vertical"])
def test_category_highlight_mapping_survives_renaming_and_orientation(
    orientation: str,
) -> None:
    project = _temporal_project("bar")
    highlight = project.highlights[0]
    project = set_project_design(
        project,
        bar_orientation=orientation,
        series_labels={highlight.series_id: "Renamed highlighted series"},
    )

    video_input = project_video_input(project)

    assert video_input.chart_spec is not None
    assert video_input.chart_spec.chart_type == f"{orientation}_bar"
    assert "Renamed highlighted series" not in video_input.category_series_ids
    assert next(
        category
        for category, series_id in video_input.category_series_ids.items()
        if series_id == highlight.series_id
    ) in [item.category for item in video_input.chart_spec.category_timeline[0].values]


def test_static_category_color_uses_the_saved_category_style(tmp_path: Path) -> None:
    project = create_csv_project(
        path=FIXTURES / "csv_part_to_whole.csv",
        title="Static export",
        input_format="static",
        time_column=None,
        category_column="segment",
        value_columns=["share"],
        series_labels=None,
        unit="percent",
    )
    project = set_project_design(
        set_project_chart(project, "pie"),
        series_colors={"Product": "#123456"},
    )
    html = tmp_path / "chart.html"

    export_project(project, output_path=html, export_format="html")

    assert "#123456" in html.read_text(encoding="utf-8")


def test_project_video_input_binds_generated_text_to_its_highlight() -> None:
    from datareel.project_text import generate_project_text

    project = generate_project_text(_temporal_project("line"), mode="fact")

    video_input = project_video_input(project)

    assert (
        video_input.highlight_overlays[0].annotation
        == project.generated_text[-1].generated_text.chart_annotation
    )
    assert video_input.highlight_timeline[0]["end_seconds"] == (
        project.export_settings.video_duration_seconds
    )
    assert video_input.data_timeline_seconds is not None
    assert video_input.data_timeline_seconds < video_input.duration_seconds


@pytest.mark.parametrize("source", ["default", "ai", "manual", "research"])
def test_renderer_contract_uses_only_active_copy_source_independently(source) -> None:
    project = _temporal_project("line")
    highlight = project.highlights[0].model_copy(
        update={
            "active_copy": StoryMomentCopy(
                text="The same active copy",
                source=source,
                updated_at=project.updated_at,
            )
        }
    )
    project = project.model_copy(update={"highlights": [highlight]})

    video_input = project_video_input(project)

    assert video_input.highlight_overlays[0].annotation == "The same active copy"
    assert video_input.story_annotations[0].headline == "The same active copy"


def test_video_input_keeps_highlight_geometry_when_overlay_text_is_disabled() -> None:
    from datareel.project_highlights import update_highlight

    project = update_highlight(
        _temporal_project("line"), "primary", overlay_enabled=False
    )

    video_input = project_video_input(project)

    assert video_input.movements[0].id == "primary"
    assert video_input.highlight_timeline[0]["highlight_id"] == "primary"
    assert video_input.highlight_overlays[0].annotation is None


def test_display_names_are_used_by_video_and_html_exports(tmp_path: Path) -> None:
    project = _temporal_project("line")
    series_id = project.selected_series[0].source
    project = set_project_design(
        project, series_labels={series_id: "OpenAI\\nResearch"}
    )
    output = tmp_path / "chart.html"

    export_project(project, output_path=output, export_format="html")
    video_input = project_video_input(project)

    assert video_input.series[0].label == "OpenAI\nResearch"
    assert "OpenAI" in output.read_text(encoding="utf-8")
    assert "<tspan" in output.read_text(encoding="utf-8")


def test_html_label_layout_wraps_line_and_bar_text_without_pie_connectors() -> None:
    line_project = _temporal_project("line")
    series_id = line_project.selected_series[0].source
    line_project = set_project_design(
        line_project,
        series_labels={
            series_id: "A very long Polymarket-style market label that needs wrapping"
        },
    )
    line_svg = _line_svg(
        line_project, {"x": 110, "y": 100, "width": 620, "height": 300}
    )
    bar_svg = _bar_svg(
        _temporal_project("bar"), {"x": 270, "y": 100, "width": 500, "height": 300}
    )
    pie_svg = _pie_svg(
        _temporal_project("pie"), {"x": 110, "y": 100, "width": 760, "height": 300}
    )

    assert line_svg.count("<tspan") >= 2
    assert "<tspan" in bar_svg
    assert "<tspan" in pie_svg
    assert '<path class="axis" d="M' not in pie_svg


@pytest.mark.parametrize("chart_type", ["pie", "donut"])
def test_pie_direct_labels_are_wrapped_inside_safe_bounds_and_outside_the_mark(
    chart_type: str,
) -> None:
    center_x = 480.0
    center_y = 420.0
    radius = 150.0
    gap = 16.0
    labels = _layout_pie_direct_labels(
        [
            (
                "first",
                "A very long category label that must wrap without clipping",
                -105,
                -35,
            ),
            ("second", "Second long category label", -35, 45),
            ("third", "Third category", 120, 245),
        ],
        center_x=center_x,
        center_y=center_y,
        radius=radius,
        bounds=(32, 80, 928, 720),
        font_size=24,
        gap=gap,
    )

    assert len(labels) == 3
    assert any(len(label.lines) > 1 for label in labels)
    for label in labels:
        left = label.text_x - label.width / 2
        right = label.text_x + label.width / 2
        top = label.text_y - label.height / 2
        bottom = label.text_y + label.height / 2
        nearest_x = min(right, max(left, center_x))
        nearest_y = min(bottom, max(top, center_y))

        assert 32 <= left <= right <= 928
        assert 80 - 0.01 <= top <= bottom <= 720 + 0.01
        assert (
            math.hypot(nearest_x - center_x, nearest_y - center_y)
            >= radius + gap - 0.01
        )


def test_pie_label_anchors_follow_current_slice_mid_angles() -> None:
    first = _layout_pie_direct_labels(
        [("stable-alpha", "Alpha", -90, 30), ("renamed-beta", "Beta", 30, 270)],
        center_x=480,
        center_y=320,
        radius=180,
        bounds=(32, 80, 928, 610),
        font_size=24,
        gap=14,
    )
    second = _layout_pie_direct_labels(
        [("stable-alpha", "Alpha", -90, 150), ("renamed-beta", "Beta", 150, 270)],
        center_x=480,
        center_y=320,
        radius=180,
        bounds=(32, 80, 928, 610),
        font_size=24,
        gap=14,
    )
    first_alpha = first[0]
    second_alpha = second[0]
    _, expected_x, expected_y = _pie_label_anchor(480, 320, 180, -90, 150)

    assert second_alpha.mid_angle == 30
    assert (second_alpha.anchor_x, second_alpha.anchor_y) == pytest.approx(
        (expected_x, expected_y)
    )
    assert (first_alpha.anchor_x, first_alpha.anchor_y) != pytest.approx(
        (second_alpha.anchor_x, second_alpha.anchor_y)
    )
    box_center_x = second_alpha.text_x
    box_center_y = second_alpha.text_y
    anchor_vector = (second_alpha.anchor_x - 480, second_alpha.anchor_y - 320)
    label_vector = (box_center_x - 480, box_center_y - 320)
    assert (
        anchor_vector[0] * label_vector[1] - anchor_vector[1] * label_vector[0]
    ) == pytest.approx(0, abs=1e-8)
    assert (anchor_vector[0] * label_vector[0] + anchor_vector[1] * label_vector[1]) > 0
    assert first_alpha.lines == second_alpha.lines
    assert first_alpha.width == second_alpha.width


def test_html_pie_centers_direct_text_on_the_resolved_radial_anchor() -> None:
    svg = _pie_svg(
        _temporal_project("pie"),
        {"x": 110, "y": 100, "width": 760, "height": 300},
    )

    assert 'text-anchor="middle"' in svg
    assert 'text-anchor="start"' not in svg
    assert 'text-anchor="end"' not in svg


def test_pie_label_wrap_measurements_match_video_and_html_canvas_scales() -> None:
    project = _temporal_project("pie")
    visual = resolve_chart_visual(project)
    video_input = project_video_input(project)

    assert visual.pie is not None and video_input.visual_spec is not None
    assert video_input.visual_spec.pie == visual.pie
    assert visual.pie.label_maximum_width is not None
    assert visual.pie.label_font_size is not None
    html_width = 960.0
    html_font_size = (
        visual.pie.label_font_size * html_width / float(visual.canvas["width"])
    )
    for label_width in visual.pie.label_widths.values():
        video_characters = (
            label_width * float(visual.canvas["width"]) / visual.pie.label_font_size
        )
        html_characters = label_width * html_width / html_font_size

        assert html_characters == pytest.approx(video_characters)
        assert html_characters >= 8 * 0.56


@pytest.mark.parametrize("chart_type", ["pie", "donut"])
def test_long_stable_category_labels_fit_the_resolved_pie_geometry(
    chart_type: str,
) -> None:
    project = _temporal_project(chart_type)
    project = set_project_design(
        project,
        series_labels={
            series_id: "A long Polymarket category label that remains fully readable"
            for series_id in project.chart_spec.data.series_ids
        },
    )
    visual = resolve_chart_visual(project)
    assert visual.pie is not None and visual.pie.label_bounds is not None
    assert visual.pie.label_font_size is not None and visual.pie.label_gap is not None
    canvas_width = 960.0
    canvas_height = (
        canvas_width * project.export_settings.height / project.export_settings.width
    )
    radius = visual.pie.outer_radius * canvas_width
    cursor = -90.0
    total = sum(item.value for item in project.chart_spec.slice_data)
    entries = []
    for item, series in zip(project.chart_spec.slice_data, visual.series, strict=True):
        end = cursor + item.value / total * 360
        entries.append(
            (item.category, f"{series.label}\n{series.formatted_value}", cursor, end)
        )
        cursor = end
    bounds = visual.pie.label_bounds
    labels = _layout_pie_direct_labels(
        entries,
        center_x=visual.pie.center_x * canvas_width,
        center_y=visual.pie.center_y * canvas_height,
        radius=radius,
        bounds=(
            bounds.x * canvas_width,
            bounds.y * canvas_height,
            (bounds.x + bounds.width) * canvas_width,
            (bounds.y + bounds.height) * canvas_height,
        ),
        font_size=(
            visual.pie.label_font_size * canvas_width / float(visual.canvas["width"])
        ),
        gap=visual.pie.label_gap * canvas_width,
        fixed_label_widths={
            category: value * canvas_width
            for category, value in visual.pie.label_widths.items()
        },
        fixed_text_widths={
            category: value * canvas_width
            for category, value in visual.pie.label_text_widths.items()
        },
        fixed_label_heights={
            category: value * canvas_height
            for category, value in visual.pie.label_heights.items()
        },
    )

    assert any(len(label.lines) > 1 for label in labels)
    for label in labels:
        left = label.text_x - label.width / 2
        right = label.text_x + label.width / 2
        top = label.text_y - label.height / 2
        bottom = label.text_y + label.height / 2
        nearest_x = min(right, max(left, visual.pie.center_x * canvas_width))
        nearest_y = min(bottom, max(top, visual.pie.center_y * canvas_height))

        assert (
            bounds.x * canvas_width
            <= left
            <= right
            <= (bounds.x + bounds.width) * canvas_width
        )
        assert (
            bounds.y * canvas_height
            <= top
            <= bottom
            <= (bounds.y + bounds.height) * canvas_height
        )
        assert (
            math.hypot(
                nearest_x - visual.pie.center_x * canvas_width,
                nearest_y - visual.pie.center_y * canvas_height,
            )
            >= radius + visual.pie.label_gap * canvas_width - 0.01
        )


def test_png_pie_uses_the_resolved_full_canvas_geometry(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """PNG must not reinterpret resolved pixel geometry inside a plot box."""
    project = set_project_design(
        _temporal_project("pie"),
        series_labels={
            series_id: (
                "Will Anthropic have the best AI model at the end of July 2026? Yes"
            )
            for series_id in _temporal_project("pie").chart_spec.data.series_ids
        },
    )
    visual = resolve_chart_visual(project)
    assert visual.pie is not None
    captured: dict[str, object] = {}
    original = _layout_pie_direct_labels

    def capture(*args: object, **kwargs: object) -> object:
        captured["entries"] = args[0]
        captured.update(kwargs)
        return original(*args, **kwargs)

    monkeypatch.setattr("datareel.project_exports._layout_pie_direct_labels", capture)
    render_project_png(project, tmp_path / "preview.png")

    canvas_width = float(visual.canvas["width"])
    canvas_height = float(visual.canvas["height"])
    assert captured["center_x"] == pytest.approx(visual.pie.center_x * canvas_width)
    assert captured["center_y"] == pytest.approx(visual.pie.center_y * canvas_height)
    assert captured["radius"] == pytest.approx(visual.pie.outer_radius * canvas_width)
    assert captured["fixed_label_widths"] == {
        category: value * canvas_width
        for category, value in visual.pie.label_widths.items()
    }
    assert [entry[0] for entry in captured["entries"]] == [
        item.category for item in _current_pie_slices(project.chart_spec, visual)
    ]
    assert captured["bounds"] == pytest.approx(
        (
            visual.pie.label_bounds.x * canvas_width,
            visual.pie.label_bounds.y * canvas_height,
            (visual.pie.label_bounds.x + visual.pie.label_bounds.width) * canvas_width,
            (visual.pie.label_bounds.y + visual.pie.label_bounds.height)
            * canvas_height,
        )
    )


def test_png_pie_wedges_use_the_same_current_angles_as_label_anchors(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The inverted Matplotlib Y axis already provides SVG-style clockwise arcs."""
    import matplotlib.axes
    from matplotlib.patches import Wedge

    project = _temporal_project("pie")
    visual = resolve_chart_visual(project)
    assert visual.pie is not None
    captured_angles: list[tuple[float, float]] = []
    original_add_patch = matplotlib.axes.Axes.add_patch

    def capture_wedge(self, patch):
        if isinstance(patch, Wedge):
            captured_angles.append((patch.theta1, patch.theta2))
        return original_add_patch(self, patch)

    monkeypatch.setattr(matplotlib.axes.Axes, "add_patch", capture_wedge)
    render_project_png(project, tmp_path / "preview.png")

    expected = [
        (item.start_angle, item.end_angle)
        for item in _current_pie_slices(project.chart_spec, visual)
    ]
    assert captured_angles == pytest.approx(expected)


def test_html_pie_receives_the_resolved_visual_object(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    project = _temporal_project("pie")
    visual = resolve_chart_visual(project)
    captured: dict[str, object] = {}

    def capture(
        _project: object, _plot: object, *, visual: object | None = None
    ) -> str:
        captured["visual"] = visual
        return ""

    monkeypatch.setattr(
        "datareel.project_exports.resolve_chart_visual", lambda _: visual
    )
    monkeypatch.setattr("datareel.project_exports._pie_svg", capture)
    render_project_html(project, tmp_path / "chart.html")

    assert captured["visual"] is visual


def test_png_and_html_pies_pass_identical_current_slice_angles_to_labels(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    project = _temporal_project("pie")
    visual = resolve_chart_visual(project)
    calls: list[list[tuple[str, str, float, float]]] = []
    original = _layout_pie_direct_labels

    def capture(
        entries: list[tuple[str, str, float, float]], **kwargs: object
    ) -> list[object]:
        calls.append(entries)
        return original(entries, **kwargs)

    monkeypatch.setattr("datareel.project_exports._layout_pie_direct_labels", capture)
    render_project_png(project, tmp_path / "preview.png")
    _pie_svg(project, {"x": 110, "y": 100, "width": 760, "height": 300}, visual=visual)

    assert len(calls) == 2
    assert calls[0] == calls[1]


def test_png_and_html_exports_do_not_render_a_source_footer(tmp_path: Path) -> None:
    project = _temporal_project("line")
    html = tmp_path / "chart.html"

    export_project(project, output_path=html, export_format="html")

    assert "Source:" not in html.read_text(encoding="utf-8")
    assert project_video_input(project).source_attribution is None


def test_transparent_background_is_shared_by_png_html_and_video_input(
    tmp_path: Path,
) -> None:
    project = set_project_design(
        _temporal_project("line"),
        transparent_background=True,
        title_size=82,
        title_color="#224466",
        title_weight=900,
        title_stroke_size=2,
        title_stroke_color="#ffffff",
    )
    png = tmp_path / "chart.png"
    html_output = tmp_path / "chart.html"

    render_project_png(project, png)
    render_project_html(project, html_output)
    video = project_video_input(project)

    with Image.open(png) as image:
        assert image.mode == "RGBA"
        assert image.getpixel((0, 0))[3] == 0
    html_text = html_output.read_text(encoding="utf-8")
    assert "body { margin:0; background:transparent;" in html_text
    assert '<rect width="960" height="1707" fill=' not in html_text
    assert video.visual_spec.typography["title_size"] == 82
    assert video.visual_spec.typography["title_color"] == "#224466"
    assert video.visual_spec.typography["title_weight"] == 900
    assert video.visual_spec.typography["title_stroke_size"] == 2


def test_transparent_background_rejects_mp4_until_an_alpha_codec_is_available(
    tmp_path: Path,
) -> None:
    project = set_project_design(_temporal_project("line"), transparent_background=True)

    with pytest.raises(ProjectExportError, match="does not preserve alpha"):
        render_project_mp4(project, tmp_path / "chart.mp4")


def test_solid_background_remains_opaque_when_transparency_is_disabled(
    tmp_path: Path,
) -> None:
    project = _temporal_project("line")
    png = tmp_path / "solid.png"
    html_output = tmp_path / "solid.html"

    render_project_png(project, png)
    render_project_html(project, html_output)

    with Image.open(png) as image:
        assert image.getpixel((0, 0))[3] == 255
    assert f'fill="{project.design_profile.background}"' in html_output.read_text(
        encoding="utf-8"
    )


def test_png_axis_titles_follow_the_saved_visibility_setting(tmp_path: Path) -> None:
    project = set_project_design(
        _temporal_project("line"), show_axis_titles=True, show_chart_title=False
    )
    output = tmp_path / "preview.png"

    export_project(project, output_path=output, export_format="png")

    assert output.read_bytes().startswith(b"\x89PNG")


@pytest.mark.parametrize("aspect", ["9:16", "16:9", "1:1", "4:5"])
def test_portrait_line_moves_title_plot_and_date_together(aspect: str) -> None:
    project = set_project_design(_temporal_project("line"), aspect_ratio=aspect)
    visual = resolve_chart_visual(project)
    offset = 0.07 if aspect == "9:16" else 0
    for name, original_y in {
        "title_box": 0.04,
        "story_text_box": 0.19,
        "plot_box": 0.255,
        "legend_box": 0.255,
        "y_axis_title_box": 0.255,
        "x_axis_title_box": 0.705,
        "current_date_box": 0.8 if aspect == "16:9" else 0.755,
    }.items():
        box = visual.layout[name]
        assert box.y == pytest.approx(original_y + offset)
        assert box.y + box.height <= 1
    assert project_video_input(project).visual_spec.layout == visual.layout


def test_portrait_non_line_title_stays_at_original_position() -> None:
    visual = resolve_chart_visual(
        set_project_design(_temporal_project("bar"), aspect_ratio="9:16")
    )
    assert visual.layout["title_box"].y == pytest.approx(0.04)


def test_hidden_chart_title_remains_metadata_but_is_not_drawn(tmp_path: Path) -> None:
    project = set_project_design(
        _temporal_project("line"),
        chart_title="A hidden chart title",
        show_chart_title=False,
    )
    video = project_video_input(project)
    assert video.title == "A hidden chart title"
    assert video.design_profile["show_chart_title"] is False
    output = tmp_path / "hidden-title.html"
    render_project_html(project, output)
    document = output.read_text(encoding="utf-8")
    assert "<title>A hidden chart title</title>" in document
    assert 'paint-order="stroke fill"' not in document
    blank = set_project_design(project, chart_title=" \n ")
    assert project_video_input(blank).title == project.chart_spec.title


def test_pie_video_input_falls_back_to_category_focus_without_share_metadata() -> None:
    project = _temporal_project("pie")
    highlight = project.highlights[0].model_copy(
        update={"start_share": None, "end_share": None}
    )
    project = project.model_copy(update={"highlights": [highlight]})

    video_input = project_video_input(project)

    assert video_input.movements[0].start_value == highlight.start_value
    assert video_input.movements[0].end_value == highlight.end_value


@pytest.mark.parametrize("chart_type", ["bar", "pie", "donut"])
def test_static_category_projects_create_video_input_without_highlights(
    chart_type: str,
) -> None:
    project = create_csv_project(
        path=FIXTURES / "csv_part_to_whole.csv",
        title="Static export",
        input_format="static",
        time_column=None,
        category_column="segment",
        value_columns=["share"],
        series_labels=None,
        unit="percent",
    )
    project = set_project_chart(project, chart_type)

    video_input = project_video_input(project)

    assert video_input.movements == []
    assert video_input.primary_movement_id is None
    assert video_input.chart_spec is not None


def test_mp4_export_reports_missing_tools_and_remotion_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = _temporal_project("line")
    output = tmp_path / "video.mp4"
    monkeypatch.setattr("datareel.project_exports.shutil.which", lambda name: None)
    with pytest.raises(ProjectExportError, match="Node.js"):
        render_project_mp4(project, output)

    monkeypatch.setattr(
        "datareel.project_exports.shutil.which",
        lambda name: "C:/tools/node.exe" if name == "node" else None,
    )
    with pytest.raises(ProjectExportError, match="npm"):
        render_project_mp4(project, output)

    renderer = tmp_path / "renderer"
    renderer.mkdir()
    (renderer / "package.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(
        "datareel.project_exports.shutil.which",
        lambda name: f"C:/tools/{name}.cmd",
    )
    monkeypatch.setenv("DATAREEL_TEXT_API_KEY", "private-text-key")
    monkeypatch.setenv("OPENAI_API_KEY", "private-provider-key")
    monkeypatch.setattr(
        "datareel.project_exports.subprocess.run",
        lambda *args, **kwargs: CompletedProcess(args[0], 1, "", "render failed"),
    )
    with pytest.raises(ProjectExportError, match="render failed"):
        render_project_mp4(project, output, renderer_path=renderer)


@pytest.mark.parametrize(("exit_code", "stderr", "category"), [
    (31, "invalid fixture input", "render_input_rejected"),
    (33, "private renderer path", "renderer_dependencies_missing"),
    (34, "Failed to launch the browser process!", "browser_launch_failed"),
    (35, "private FFmpeg output", "frame_check_failed"),
    (36, "bad frames", "blank_frames_detected"),
])
def test_mp4_export_preserves_renderer_failure_category(
    tmp_path, monkeypatch, exit_code, stderr, category,
):
    renderer = tmp_path / "renderer"
    renderer.mkdir()
    (renderer / "package.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr("datareel.project_exports.shutil.which", lambda name: name)
    monkeypatch.setattr(
        "datareel.project_exports.subprocess.run",
        lambda command, **kwargs: CompletedProcess(command, exit_code, "", stderr),
    )
    with pytest.raises(ProjectExportError) as error:
        render_project_mp4(
            _temporal_project("line"), tmp_path / "video.mp4", renderer_path=renderer,
        )
    assert error.value.code == category


def test_mp4_export_command_is_argument_list_and_requires_created_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in (
        "PLOTIZE_STORAGE_SERVICE_KEY",
        "PLOTIZE_DATABASE_URL",
        "PLOTIZE_MIGRATION_DATABASE_URL",
        "PLOTIZE_STRIPE_SECRET_KEY",
        "PLOTIZE_STRIPE_WEBHOOK_SECRET",
        "PLOTIZE_BILLING_DATABASE_URL",
    ):
        monkeypatch.setenv(name, "private-fixture-only")
    project = _temporal_project("line")
    renderer = tmp_path / "renderer"
    renderer.mkdir()
    (renderer / "package.json").write_text("{}", encoding="utf-8")
    output = tmp_path / "video.mp4"
    captured = {}
    monkeypatch.setattr(
        "datareel.project_exports.shutil.which",
        lambda name: f"C:/tools/{name}.cmd",
    )

    def fake_run(command, **kwargs):
        captured["command"] = command
        captured["kwargs"] = kwargs
        output.write_bytes(b"mp4")
        return CompletedProcess(command, 0, "rendered", "")

    monkeypatch.setattr("datareel.project_exports.subprocess.run", fake_run)

    render_project_mp4(project, output, renderer_path=renderer)

    assert captured["command"][:4] == [
        "C:/tools/npm.cmd",
        "run",
        "render",
        "--",
    ]
    assert Path(captured["command"][4]).is_absolute()
    assert Path(captured["command"][5]).is_absolute()
    assert captured["kwargs"]["capture_output"] is True
    assert captured["kwargs"]["shell"] is False
    assert "DATAREEL_TEXT_API_KEY" not in captured["kwargs"]["env"]
    assert "OPENAI_API_KEY" not in captured["kwargs"]["env"]
    for name in (
        "PLOTIZE_STORAGE_SERVICE_KEY",
        "PLOTIZE_DATABASE_URL",
        "PLOTIZE_MIGRATION_DATABASE_URL",
        "PLOTIZE_STRIPE_SECRET_KEY",
        "PLOTIZE_STRIPE_WEBHOOK_SECRET",
        "PLOTIZE_BILLING_DATABASE_URL",
    ):
        assert name not in captured["kwargs"]["env"]
    assert output.with_suffix(".video-input.json").exists()
