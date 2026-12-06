import asyncio
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from datareel.models import (
    EventInfo,
    MarketInfo,
    OutcomeInfo,
    PriceSeries,
    TimeSeriesPoint,
)
from datareel.project import DesignProfile, project_for_presentation
from datareel.project_text import _polymarket_context
from datareel.project_workflow import (
    _detect_project_movements,
    create_csv_files_project,
    create_csv_project,
    create_polymarket_project,
    create_table_project,
    recommend_charts,
    set_project_chart,
    set_project_design,
)

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.mark.parametrize(
    ("filename", "column", "unit"),
    [
        ("csv_probability_series.csv", "probability", "probability"),
        ("csv_count_series.csv", "registrations", "number"),
        ("csv_currency_series.csv", "revenue", "currency"),
    ],
)
def test_single_series_requires_line_and_rejects_stale_bar_recommendations(
    filename: str,
    column: str,
    unit: str,
    tmp_path: Path,
) -> None:
    from datareel.project import ProjectSpec
    from datareel.project_exports import (
        project_video_input,
        render_project_html,
        render_project_png,
    )

    project = create_csv_project(
        path=FIXTURES / filename,
        title="One series",
        input_format="single",
        time_column="observed_at",
        category_column=None,
        value_columns=[column],
        series_labels=["Observed value"],
        unit=unit,
    )
    original = project.model_dump(mode="json")
    project = recommend_charts(project)
    assert {
        item.chart_type: item.compatible for item in project.chart_recommendations
    } == {"line": True, "bar": False, "pie": False, "donut": False}
    assert recommend_charts(project) is project
    legacy = project.model_copy(
        update={
            "chart_recommendations": [
                item.model_copy(update={"compatible": True})
                if item.chart_type == "bar"
                else item
                for item in project.chart_recommendations
            ]
        }
    )
    assert not next(
        item.compatible
        for item in recommend_charts(legacy).chart_recommendations
        if item.chart_type == "bar"
    )
    for candidate in (project, legacy):
        for kind in ("bar", "pie", "donut"):
            with pytest.raises(ValueError, match="incompatible"):
                set_project_chart(candidate, kind)
    line = set_project_chart(project, "line")
    line = ProjectSpec.model_validate_json(line.model_dump_json())
    assert line.model_dump(mode="json")["datasets"] == original["datasets"]
    assert (
        line.model_dump(mode="json")["selected_series"] == original["selected_series"]
    )
    assert project_video_input(line).chart_spec.chart_type == "line"
    render_project_png(line, tmp_path / "line.png")
    render_project_html(line, tmp_path / "line.html")
    assert (tmp_path / "line.png").read_bytes().startswith(b"\x89PNG")
    # Phase 5 documents remain readable; new selections must still be meaningful.
    from datareel.models import BarDatum, CategoryTimelineFrame, ChartSpec

    item = project.selected_series[0]
    stored_chart = ChartSpec.for_category_time_series(
        [item],
        [
            CategoryTimelineFrame(
                timestamp=point.timestamp,
                values=[BarDatum(category=item.label, value=point.value)],
            )
            for point in item.points
        ],
        chart_type="horizontal_bar",
        title=project.title,
    )
    stored = project.model_copy(update={"chart_spec": stored_chart})
    stored = ProjectSpec.model_validate_json(stored.model_dump_json())
    assert project_video_input(stored).chart_spec.chart_type == "horizontal_bar"
    refreshed = recommend_charts(stored)
    assert refreshed.chart_spec == stored_chart
    assert refreshed.datasets == stored.datasets
    assert (
        set_project_chart(refreshed, "line").selected_series == stored.selected_series
    )


def test_wide_csv_project_recommends_and_selects_temporal_charts() -> None:
    project = create_csv_project(
        path=FIXTURES / "csv_multi_wide.csv",
        title="Model shares",
        input_format="wide",
        time_column="timestamp",
        category_column=None,
        value_columns=["OpenAI", "Anthropic", "Google"],
        series_labels=None,
        unit="percent",
    )

    project = recommend_charts(project)
    compatibility = {
        item.chart_type: item.compatible for item in project.chart_recommendations
    }

    assert len(project.datasets) == 1
    assert len(project.selected_series) == 3
    assert project.movement_candidates
    assert compatibility == {
        "line": True,
        "bar": True,
        "pie": True,
        "donut": True,
    }
    assert set_project_chart(project, "line").chart_spec.chart_type == "line"
    assert set_project_chart(project, "bar").chart_spec.chart_type == "horizontal_bar"


def test_bar_orientation_is_persisted_as_a_presentation_setting() -> None:
    project = create_csv_project(
        path=FIXTURES / "csv_multi_wide.csv",
        title="Model shares",
        input_format="wide",
        time_column="timestamp",
        category_column=None,
        value_columns=["OpenAI", "Anthropic", "Google"],
        series_labels=None,
        unit="percent",
    )
    project = set_project_chart(project, "bar")

    updated = set_project_design(project, bar_orientation="vertical")

    assert updated.design_profile.bar_orientation == "vertical"
    assert updated.chart_spec is not None
    assert updated.chart_spec.chart_type == "vertical_bar"


def test_bar_race_is_persisted_without_forcing_horizontal_orientation() -> None:
    project = create_csv_project(
        path=FIXTURES / "csv_multi_wide.csv",
        title="Race",
        input_format="wide",
        time_column="timestamp",
        category_column=None,
        value_columns=["OpenAI", "Anthropic", "Google"],
        series_labels=None,
        unit="percent",
    )
    project = set_project_chart(project, "bar")
    project = set_project_design(
        project,
        bar_orientation="vertical",
        bar_race_enabled=True,
        bar_race_top_n=2,
        show_bar_axes=False,
    )

    assert project.chart_spec.chart_type == "vertical_bar"
    assert project.design_profile.bar_orientation == "vertical"
    assert project.design_profile.bar_race_enabled is True
    assert project.design_profile.bar_race_top_n == 2
    assert project.design_profile.show_bar_axes is False


def test_visual_settings_are_persisted_without_changing_chart_facts() -> None:
    project = create_csv_project(
        path=FIXTURES / "csv_multi_wide.csv",
        title="Model shares",
        input_format="wide",
        time_column="timestamp",
        category_column=None,
        value_columns=["OpenAI", "Anthropic", "Google"],
        series_labels=None,
        unit="percent",
    )
    project = set_project_chart(project, "line")

    updated = set_project_design(
        project,
        background_color="#101820",
        show_grid=True,
        show_axis_titles=True,
        axis_label_size=24,
        axis_title_size=28,
        axis_label_color="#fafafa",
        line_label_size=26,
        line_label_color_mode="custom",
        line_label_color="#ffcc00",
        highlight_zone_color="#ff8800",
        highlight_text_color="#112233",
        line_thickness=4,
    )

    assert updated.chart_spec == project.chart_spec
    assert updated.design_profile.background == "#101820"
    assert updated.design_profile.show_grid is True
    assert updated.design_profile.show_axis_titles is True
    assert updated.design_profile.axis_label_size == 24
    assert updated.design_profile.axis_title_size == 28
    assert updated.design_profile.axis_label_color == "#fafafa"
    assert updated.design_profile.line_label_size == 26
    assert updated.design_profile.line_label_color_mode == "custom"
    assert updated.design_profile.line_label_color == "#ffcc00"
    assert updated.design_profile.highlight_visuals.zone_color == "#ff8800"
    assert updated.design_profile.highlight_visuals.text_color == "#112233"


def test_data_scaling_rebases_each_series_for_presentation_only() -> None:
    project = create_csv_project(
        path=FIXTURES / "csv_multi_wide.csv",
        title="Indexed model shares",
        input_format="wide",
        time_column="timestamp",
        category_column=None,
        value_columns=["OpenAI", "Anthropic"],
        series_labels=None,
        unit="percent",
    )
    project = set_project_chart(project, "line")
    original_values = [
        [point.value for point in series.points] for series in project.selected_series
    ]

    updated = set_project_design(project, data_scale_start=1000)
    presented = project_for_presentation(updated)

    assert updated.design_profile.data_scale_start == 1000
    assert [
        [point.value for point in series.points] for series in updated.selected_series
    ] == original_values
    assert [series.points[0].value for series in presented.selected_series] == [
        1000,
        1000,
    ]
    assert presented.selected_series[0].points[-1].value == pytest.approx(1050)
    assert presented.selected_series[1].points[-1].value == pytest.approx(1266.6666667)
    assert presented.chart_spec is not None
    assert presented.chart_spec.unit == "number"
    assert presented.chart_spec.labels.y == "Indexed value"

    reset = set_project_design(updated, data_scale_start=None)
    assert reset.design_profile.data_scale_start is None
    assert project_for_presentation(reset).selected_series == project.selected_series


def test_data_scaling_rejects_a_zero_start_without_changing_data() -> None:
    project = create_csv_project(
        path=FIXTURES / "csv_multi_wide.csv",
        title="Zero start",
        input_format="wide",
        time_column="timestamp",
        category_column=None,
        value_columns=["OpenAI", "Anthropic"],
        series_labels=None,
        unit="percent",
    )
    series = project.selected_series[0]
    zero_start = series.model_copy(
        update={
            "points": [
                series.points[0].model_copy(update={"value": 0}),
                *series.points[1:],
            ]
        }
    )
    project = project.model_copy(update={"selected_series": [zero_start]})

    with pytest.raises(ValueError, match="starts at zero"):
        set_project_design(project, data_scale_start=1000)


def test_new_projects_use_larger_line_labels_without_overriding_saved_values() -> None:
    project = create_csv_project(
        path=FIXTURES / "csv_multi_wide.csv",
        title="Default labels",
        input_format="wide",
        time_column="timestamp",
        category_column=None,
        value_columns=["OpenAI", "Anthropic"],
        series_labels=None,
        unit="percent",
    )

    assert project.design_profile.line_label_size == 28
    updated = set_project_design(project, line_label_size=26)
    assert updated.design_profile.line_label_size == 26
    legacy_design = project.design_profile.model_dump()
    legacy_design["line_label_size"] = 34
    assert DesignProfile.model_validate(legacy_design).line_label_size == 34


def test_title_controls_and_transparent_background_are_persisted() -> None:
    project = create_csv_project(
        path=FIXTURES / "csv_multi_wide.csv",
        title="Presentation settings",
        input_format="wide",
        time_column="timestamp",
        category_column=None,
        value_columns=["OpenAI", "Anthropic"],
        series_labels=None,
        unit="percent",
    )

    assert project.design_profile.title_size is None
    assert project.design_profile.transparent_background is False
    updated = set_project_design(
        project,
        text_weight=600,
        title_size=80,
        title_color="#123456",
        title_weight=900,
        title_stroke_size=1.5,
        title_stroke_color="#ffffff",
        transparent_background=True,
    )

    assert updated.design_profile.model_dump(
        include={
            "text_weight",
            "title_size",
            "title_color",
            "title_weight",
            "title_stroke_size",
            "title_stroke_color",
            "transparent_background",
        }
    ) == {
        "text_weight": 600,
        "title_size": 80,
        "title_color": "#123456",
        "title_weight": 900,
        "title_stroke_size": 1.5,
        "title_stroke_color": "#ffffff",
        "transparent_background": True,
    }


def test_new_project_defaults_do_not_override_saved_timing_or_bar_axes() -> None:
    project = create_csv_project(
        path=FIXTURES / "csv_multi_wide.csv",
        title="New defaults",
        input_format="wide",
        time_column="timestamp",
        category_column=None,
        value_columns=["OpenAI", "Anthropic"],
        series_labels=None,
        unit="percent",
    )

    assert project.design_profile.show_bar_axes is False
    assert project.export_settings.video_duration_seconds == 30
    assert project.design_profile.video_duration_seconds == 30

    saved = project.model_copy(
        update={
            "design_profile": project.design_profile.model_copy(
                update={"show_bar_axes": True, "video_duration_seconds": 15}
            ),
            "export_settings": project.export_settings.model_copy(
                update={"video_duration_seconds": 15}
            ),
        }
    )
    restyled = set_project_design(saved, "dark")

    assert restyled.design_profile.show_bar_axes is True
    assert restyled.export_settings.video_duration_seconds == 15
    assert restyled.design_profile.video_duration_seconds == 15


def test_multiseries_probability_ranking_prefers_large_and_abrupt_changes() -> None:
    from datareel.models import TimeSeries

    def probability_series(
        source: str, values: list[float], minutes: list[int]
    ) -> TimeSeries:
        return TimeSeries(
            source=source,
            label=source,
            unit="probability",
            points=[
                TimeSeriesPoint(
                    timestamp=datetime(2026, 7, 9, 12, tzinfo=UTC)
                    + timedelta(minutes=minute),
                    value=value,
                )
                for value, minute in zip(values, minutes, strict=True)
            ],
        )

    candidates = _detect_project_movements(
        [
            probability_series("large-rise", [0.365, 0.59, 0.50], [0, 1_440, 2_880]),
            probability_series("fast-fall", [0.755, 0.615, 0.70], [0, 30, 1_440]),
            probability_series("low-exception", [0.065, 0.095], [0, 30]),
            probability_series("weak-drift", [0.50, 0.47, 0.51], [0, 2_880, 5_760]),
            probability_series("flat", [0.4, 0.4, 0.4], [0, 30, 60]),
        ],
        max_candidates=12,
    )

    sources = [item.series_id for item in candidates]
    assert sources.index("large-rise") < sources.index("low-exception")
    assert sources.index("fast-fall") < sources.index("low-exception")
    assert "flat" not in sources
    assert "weak-drift" not in sources or sources.index("weak-drift") > sources.index(
        "low-exception"
    )


def test_display_names_are_persisted_separately_from_series_identifiers() -> None:
    project = create_csv_project(
        path=FIXTURES / "csv_multi_wide.csv",
        title="Model shares",
        input_format="wide",
        time_column="timestamp",
        category_column=None,
        value_columns=["OpenAI", "Anthropic", "Google"],
        series_labels=None,
        unit="percent",
    )
    series_id = project.selected_series[0].source

    updated = set_project_design(project, series_labels={series_id: "OpenAI\\nLabs"})

    assert updated.selected_series[0].source == series_id
    assert updated.selected_series[0].label == "OpenAI"
    assert (
        updated.design_profile.series_styles[series_id].display_name == "OpenAI\nLabs"
    )


def test_project_uses_readable_series_labels_without_changing_source_ids() -> None:
    project = create_csv_project(
        path=FIXTURES / "csv_probability_series.csv",
        title="Probability",
        input_format="single",
        time_column="observed_at",
        category_column=None,
        value_columns=["probability"],
        series_labels=["000-line_probability"],
        unit="probability",
    )

    assert project.selected_series[0].label == "Line Probability"
    assert project.selected_series[0].source


def test_static_csv_project_rejects_line_and_allows_bar_and_pie() -> None:
    project = create_csv_project(
        path=FIXTURES / "csv_part_to_whole.csv",
        title="Revenue",
        input_format="static",
        time_column=None,
        category_column="segment",
        value_columns=["share"],
        series_labels=None,
        unit="percent",
    )

    project = recommend_charts(project)

    assert not project.selected_series
    assert project.chart_recommendations[0].chart_type == "bar"
    assert {
        item.chart_type: item.compatible for item in project.chart_recommendations
    } == {
        "line": False,
        "bar": True,
        "pie": True,
        "donut": True,
    }
    assert set_project_chart(project, "bar").chart_spec.chart_type in {
        "vertical_bar",
        "horizontal_bar",
    }
    assert set_project_chart(project, "pie").chart_spec.chart_type == "pie"
    assert set_project_chart(project, "donut").chart_spec.chart_type == "donut"


def test_long_table_and_multiple_files_share_the_series_contract() -> None:
    long_text = (FIXTURES / "csv_multi_long.csv").read_text(encoding="utf-8")
    table_project = create_table_project(
        text=long_text,
        locator="fixture",
        title="Long table",
        input_format="long",
        time_column="timestamp",
        category_column="category",
        value_columns=["value"],
        series_labels=None,
        unit="percent",
    )
    files_project = create_csv_files_project(
        paths=[
            FIXTURES / "csv_multi_openai.csv",
            FIXTURES / "csv_multi_anthropic.csv",
            FIXTURES / "csv_multi_google.csv",
        ],
        title="Files",
        time_column="timestamp",
        value_column="value",
        labels=None,
        unit="percent",
    )

    assert len(table_project.selected_series) == 3
    assert len(files_project.datasets) == 3
    assert [item.label for item in files_project.selected_series] == [
        "Csv Multi Openai",
        "Csv Multi Anthropic",
        "Csv Multi Google",
    ]


def test_polymarket_project_converts_every_usable_outcome_to_dataset() -> None:
    start = datetime(2026, 7, 1, tzinfo=UTC)
    event = EventInfo(
        title="Example event",
        slug="example-event",
        description="A fixture event description.",
        markets=[
            MarketInfo(
                title="Alpha",
                slug="alpha",
                outcomes=[OutcomeInfo(label="Yes", token_id="alpha-yes")],
            ),
            MarketInfo(
                title="Beta",
                slug="beta",
                outcomes=[OutcomeInfo(label="Yes", token_id="beta-yes")],
            ),
        ],
    )

    class FakeClient:
        async def resolve_event(self, slug: str) -> EventInfo:
            assert slug == "example-event"
            return event

        async def fetch_price_history(
            self, *, token_id: str, start: datetime, end: datetime, label: str
        ) -> PriceSeries:
            offset = 0.1 if token_id == "alpha-yes" else 0.2
            return PriceSeries(
                source="fake",
                label=label,
                unit="probability",
                points=[
                    TimeSeriesPoint(timestamp=start, value=offset),
                    TimeSeriesPoint(
                        timestamp=start + timedelta(days=1),
                        value=offset + 0.2,
                    ),
                ],
            )

    project = asyncio.run(
        create_polymarket_project(
            url="https://polymarket.com/event/example-event",
            title=None,
            markets="all",
            outcome="yes",
            start=start,
            end=start + timedelta(days=2),
            client=FakeClient(),  # type: ignore[arg-type]
        )
    )

    assert len(project.datasets) == 2
    assert len(project.selected_series) == 2
    assert all(dataset.source.type == "polymarket" for dataset in project.datasets)
    assert project.sources[0].options["outcome"] == "yes"
    semantic_context = project.sources[0].options["polymarket_context"]
    assert semantic_context["event_title"] == "Example event"
    assert semantic_context["event_description"] == "A fixture event description."
    assert semantic_context["markets"] == [
        {
            "market_id": "alpha",
            "question": "Alpha",
            "outcome": "Yes",
            "series_id": "polymarket:alpha:alpha-yes",
        },
        {
            "market_id": "beta",
            "question": "Beta",
            "outcome": "Yes",
            "series_id": "polymarket:beta:beta-yes",
        },
    ]
    text_context = _polymarket_context(
        project, project.selected_series[0].source, project.selected_series[0].label
    )
    assert text_context is not None
    assert text_context.selected_market_question == "Alpha"
    assert text_context.outcome == "Yes"
    assert [item.market_id for item in text_context.related_markets] == [
        "alpha",
        "beta",
    ]


def test_polymarket_project_fetches_at_most_top_ten_markets() -> None:
    start = datetime(2026, 7, 1, tzinfo=UTC)
    event = EventInfo(
        title="Large event",
        slug="large-event",
        markets=[
            MarketInfo(
                title=f"Market {index}",
                slug=f"market-{index}",
                outcomes=[
                    OutcomeInfo(
                        label="Yes",
                        token_id=f"market-{index}-yes",
                        current_probability=index / 20,
                    )
                ],
            )
            for index in range(12)
        ],
    )
    fetched: list[str] = []

    class FakeClient:
        async def resolve_event(self, slug: str) -> EventInfo:
            assert slug == event.slug
            return event

        async def fetch_price_history(
            self, *, token_id: str, start: datetime, **_: object
        ) -> PriceSeries:
            fetched.append(token_id)
            return PriceSeries(
                source="fake",
                label=token_id,
                unit="probability",
                points=[
                    TimeSeriesPoint(timestamp=start, value=0.2),
                    TimeSeriesPoint(timestamp=start + timedelta(hours=1), value=0.4),
                ],
            )

    project = asyncio.run(
        create_polymarket_project(
            url="https://polymarket.com/event/large-event",
            title=None,
            markets="all",
            outcome="yes",
            start=start,
            end=start + timedelta(days=1),
            client=FakeClient(),  # type: ignore[arg-type]
        )
    )

    expected_ids = [f"market-{index}" for index in range(11, 1, -1)]
    assert fetched == [f"{market_id}-yes" for market_id in expected_ids]
    assert project.sources[0].options["market_ids"] == expected_ids
    assert len(project.selected_series) == 10
