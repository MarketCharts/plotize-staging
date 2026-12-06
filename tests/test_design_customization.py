"""Constrained design mutations preserve content and verified data."""

import pytest
from test_research_events import _project

from datareel.project import ExportSettings, ProjectSpec
from datareel.project_exports import project_video_input, render_project_png
from datareel.project_workflow import set_project_design
from datareel.visual_spec import resolve_chart_visual


@pytest.mark.parametrize("seconds", [1, 3, 15, 30, 45, 60, 90, 12.25])
def test_line_reveal_tail_is_independent_of_selected_stories(seconds):
    from datareel.project_highlights import calculate_data_reveal_seconds
    from datareel.project_workflow import set_project_chart

    project = set_project_design(set_project_chart(_project(), "line"),
                                 video_duration_seconds=seconds)
    expected = seconds - min(1, seconds * 0.1)
    assert calculate_data_reveal_seconds(project) == expected
    assert project_video_input(project).data_timeline_seconds == expected


@pytest.mark.parametrize("dimensions", [(1080, 1920, "9:16"), (1920, 1080, "16:9"),
                                         (1080, 1080, "1:1"), (1080, 1350, "4:5")])
@pytest.mark.parametrize("width", [1, 3, 8])
def test_png_line_width_converts_shared_pixels_to_points(dimensions, width, tmp_path,
                                                        monkeypatch):
    import matplotlib.pyplot as plt

    from datareel.project_exports import _PNG_DPI
    from datareel.project_workflow import set_project_chart

    project = set_project_design(
        set_project_chart(_project(), "line"), line_thickness=width,
    )
    w, h, ratio = dimensions
    project = project.model_copy(update={
        "export_settings": project.export_settings.model_copy(
            update={"width": w, "height": h, "aspect_ratio": ratio},
        ),
    })
    original_close = plt.close
    figures = []
    monkeypatch.setattr(plt, "close", lambda figure: figures.append(figure)
                        if hasattr(figure, "axes") else original_close(figure))
    render_project_png(project, tmp_path / "width.png")
    figure = figures[-1]
    lines = figure.axes[0].lines[:len(project.selected_series)]
    assert len(lines) == len(project.selected_series)
    for line in lines:
        assert line.get_linewidth() * _PNG_DPI / 72 == pytest.approx(width)
    assert resolve_chart_visual(project).typography["line_width"] == width
    original_close(figure)


def test_template_patch_preserves_content_and_custom_controls():
    original = set_project_design(
        _project(), chart_title="My custom title", series_labels={
            _project().selected_series[0].source: "Custom name",
        }, line_thickness=6, axis_label_size=32, video_duration_seconds=22.5,
    )
    for name in ("dark", "editorial", "social", "minimal", "clean"):
        updated = set_project_design(original, name)
        assert updated.design_profile.chart_title == "My custom title"
        assert (
            updated.design_profile.series_styles
            == original.design_profile.series_styles
        )
        assert updated.design_profile.line_thickness == 6
        assert updated.design_profile.axis_label_size == 32
        assert updated.export_settings.video_duration_seconds == 22.5
        assert updated.selected_series == original.selected_series
        assert updated.highlights == original.highlights
        assert updated.ai_context == original.ai_context
        original = updated


@pytest.mark.parametrize("seconds", [1, 12.25, 30, 42.5, 600])
def test_fractional_duration_roundtrip(seconds):
    project = set_project_design(_project(), video_duration_seconds=seconds)
    restored = ProjectSpec.model_validate_json(project.model_dump_json())
    assert project_video_input(restored).duration_seconds == seconds


@pytest.mark.parametrize("seconds", [0, -1, 601, float("nan"), float("inf")])
def test_duration_rejects_invalid_values(seconds):
    with pytest.raises(ValueError):
        ExportSettings(video_duration_seconds=seconds)


@pytest.mark.parametrize("dynamic", [True, False])
def test_manual_minimum_preserves_dynamic_scale_and_persistence(dynamic, tmp_path):
    project = set_project_design(
        _project(), axis_minimum=10, dynamic_axis_scaling=dynamic,
    )
    visual = resolve_chart_visual(project)
    assert visual.axes.y_domain[0] == 10
    if dynamic:
        assert visual.axes.upward_scale.minimum == 10
    restored = ProjectSpec.model_validate_json(project.model_dump_json())
    assert restored.design_profile.axis_minimum == 10
    render_project_png(restored, tmp_path / "manual-minimum.png")
    assert (tmp_path / "manual-minimum.png").is_file()
    automatic = set_project_design(restored, axis_minimum=None)
    assert automatic.design_profile.axis_minimum is None


def test_invalid_axis_minimum_is_rejected_before_save():
    with pytest.raises(ValueError, match="minimum"):
        set_project_design(_project(), axis_minimum=10000)


def test_manual_minimum_can_crop_one_lower_series_without_changing_source(tmp_path):
    from datareel.project_workflow import set_project_chart

    original = set_project_chart(_project(), "line")
    updated = set_project_design(original, axis_minimum=35)
    visual = resolve_chart_visual(updated)
    assert visual.axes.y_domain[0] == 35
    assert len(visual.labels) == 2
    assert updated.selected_series == original.selected_series
    from datareel.project_exports import render_project_html

    render_project_png(updated, tmp_path / "cropped.png")
    render_project_html(updated, tmp_path / "cropped.html")
    document = (tmp_path / "cropped.html").read_text(encoding="utf-8")
    assert 'clip-path="url(#plotize-line-plot)"' in document
    assert "data:font/ttf;base64," in document


@pytest.mark.parametrize("family", [
    "Barlow", "Barlow Condensed", "Spectral", "Crimson Text", "Space Mono",
    "Archivo Black", "Anton", "Bree Serif",
])
def test_bundled_fonts_resolve_without_fallback_and_embed_for_browser(family):
    from matplotlib.font_manager import FontProperties, findfont

    path = findfont(FontProperties(family=family), fallback_to_default=False)
    assert "assets" in path
    visual = resolve_chart_visual(set_project_design(_project(), font_family=family))
    assert visual.typography["font_family"] == family
    assert "data:font/ttf;base64," in visual.typography["font_css"]


def test_template_typography_requires_explicit_opt_in():
    project = set_project_design(_project(), font_family="Crimson Text", title_size=55)
    preserved = set_project_design(project, "social")
    assert preserved.design_profile.font_family == "Crimson Text"
    assert preserved.design_profile.title_size == 55
    replaced = set_project_design(project, "social", apply_template_typography=True)
    assert replaced.design_profile.font_family == "Archivo Black"
    assert replaced.design_profile.chart_title == project.design_profile.chart_title


def test_dark_palette_updates_inherited_axis_color_but_preserves_custom_color():
    project = _project()
    dark = set_project_design(project, "dark")
    assert dark.design_profile.axis_label_color == dark.design_profile.foreground
    custom = set_project_design(project, axis_label_color="#eab308")
    assert (
        set_project_design(custom, "dark").design_profile.axis_label_color == "#eab308"
    )


@pytest.mark.parametrize("chart_type", ["line", "vertical_bar", "horizontal_bar"])
@pytest.mark.parametrize("dynamic", [True, False])
def test_mixed_sign_manual_minimum_uses_one_verified_domain(chart_type, dynamic):
    from datareel.project_workflow import create_table_project, set_project_chart

    project = create_table_project(
        text="timestamp,a,b\n2026-01-01T00:00:00Z,-10,-5\n2026-01-02T00:00:00Z,5,-2",
        title="Mixed signs", locator="fixture://mixed", input_format="wide",
        time_column="timestamp",
        category_column=None, value_columns=["a", "b"], series_labels=None,
        unit="number",
    )
    project = set_project_chart(project, "line" if chart_type == "line" else "bar")
    options = {} if chart_type == "line" else {
        "bar_orientation": "vertical" if chart_type == "vertical_bar" else "horizontal"
    }
    project = set_project_design(project, axis_minimum=-20,
                                 dynamic_axis_scaling=dynamic, **options)
    axes = resolve_chart_visual(project).axes
    assert axes.y_domain[0] == -20
    assert axes.y_domain[1] >= 5
    if dynamic:
        assert axes.upward_scale.padding == 6.5
        assert -5 + axes.upward_scale.padding > 0
