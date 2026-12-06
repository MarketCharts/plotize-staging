from datetime import timedelta
from pathlib import Path

import pytest

from datareel.project import ResearchCitation, ResearchHighlightSpec
from datareel.project_highlights import (
    add_manual_highlight,
    calculate_data_reveal_seconds,
    calculate_minimum_video_duration,
    delete_highlight,
    movement_presentation,
    plan_highlight_schedule,
    reorder_highlights,
    save_custom_highlight,
    select_detected_highlight,
    update_highlight,
)
from datareel.project_workflow import (
    create_csv_project,
    set_project_chart,
    set_project_design,
)

FIXTURES = Path(__file__).parent / "fixtures"


def _project():
    project = create_csv_project(
        path=FIXTURES / "csv_multi_wide.csv",
        title="Highlights",
        input_format="wide",
        time_column="timestamp",
        category_column=None,
        value_columns=["OpenAI", "Anthropic", "Google"],
        series_labels=None,
        unit="percent",
    )
    return set_project_chart(project, "line")


def test_detected_and_manual_highlights_recalculate_verified_facts() -> None:
    project = _project()
    project = select_detected_highlight(project, rank=1, highlight_id="detected")
    series = project.selected_series[0]
    project = add_manual_highlight(
        project,
        highlight_id="manual",
        series_id=series.source,
        start_timestamp=series.points[0].timestamp,
        end_timestamp=series.points[-1].timestamp,
    )
    second_series = project.selected_series[1]
    project = update_highlight(
        project,
        "manual",
        series_id=second_series.source,
        start_timestamp=second_series.points[0].timestamp,
        end_timestamp=second_series.points[-1].timestamp,
        title="Manual title",
        annotation="Verified change",
    )

    manual = next(item for item in project.highlights if item.id == "manual")
    assert manual.start_value == second_series.points[0].value
    assert manual.end_value == second_series.points[-1].value
    assert manual.signed_change == manual.end_value - manual.start_value
    assert manual.duration == timedelta(days=31)
    assert manual.selected_text.title == "Manual title"


def test_reorder_delete_and_overlap_planning_are_deterministic() -> None:
    project = _project()
    series = project.selected_series[0]
    project = add_manual_highlight(
        project,
        highlight_id="first",
        series_id=series.source,
        start_timestamp=series.points[0].timestamp,
        end_timestamp=series.points[-1].timestamp,
    )
    project = add_manual_highlight(
        project,
        highlight_id="second",
        series_id=series.source,
        start_timestamp=series.points[0].timestamp,
        end_timestamp=series.points[-1].timestamp,
    )
    project = reorder_highlights(project, ["second", "first"])

    assert [item.id for item in project.highlights] == ["second", "first"]
    assert [entry.highlight_id for entry in project.highlight_timeline] == [
        "second",
        "first",
    ]
    assert (
        project.highlight_timeline[0].end_seconds
        <= project.highlight_timeline[1].start_seconds
    )
    assert not project.highlight_schedule_warnings

    project = delete_highlight(project, "first")
    assert project.primary_highlight_id == "second"
    assert [item.id for item in project.highlights] == ["second"]


def test_highlight_schedule_uses_configured_duration_and_blocks_short_exports() -> None:
    project = _project()
    series = project.selected_series[0]
    project = add_manual_highlight(
        project,
        highlight_id="story",
        series_id=series.source,
        start_timestamp=series.points[0].timestamp,
        end_timestamp=series.points[-1].timestamp,
    )
    project = update_highlight(
        project,
        "story",
        highlight_text=(
            "A deliberately longer verified story sentence that needs time to read."
        ),
    )
    entry = project.highlight_timeline[0]
    assert entry.start_seconds == calculate_data_reveal_seconds(project)
    assert entry.end_seconds == project.export_settings.video_duration_seconds

    short = project.model_copy(
        update={
            "export_settings": project.export_settings.model_copy(
                update={"video_duration_seconds": 3}
            )
        }
    )
    from datareel.project_highlights import plan_highlight_schedule

    schedule, warnings = plan_highlight_schedule(short)
    assert schedule == []
    assert warnings and "at least" in warnings[0]
    assert calculate_minimum_video_duration(project) > 3


def test_overlay_visibility_is_a_presentation_setting() -> None:
    project = _project()
    series = project.selected_series[0]
    project = add_manual_highlight(
        project,
        highlight_id="overlay",
        series_id=series.source,
        start_timestamp=series.points[0].timestamp,
        end_timestamp=series.points[-1].timestamp,
    )

    project = update_highlight(project, "overlay", overlay_enabled=False)

    highlight = project.highlights[0]
    assert highlight.selected_text.enabled is False
    assert highlight.start_value == series.points[0].value
    assert highlight.end_value == series.points[-1].value


def test_final_highlight_has_a_visible_post_data_story_window() -> None:
    project = _project()
    series = project.selected_series[0]
    project = add_manual_highlight(
        project,
        highlight_id="final",
        series_id=series.source,
        start_timestamp=series.points[0].timestamp,
        end_timestamp=series.points[-1].timestamp,
    )

    data_seconds = calculate_data_reveal_seconds(project)
    entry = project.highlight_timeline[0]

    assert data_seconds < project.export_settings.video_duration_seconds
    assert entry.end_seconds > data_seconds
    assert entry.end_seconds == project.export_settings.video_duration_seconds
    assert not project.highlight_schedule_warnings


def test_three_final_stories_do_not_shorten_the_line_data_clock():
    project = set_project_design(_project(), video_duration_seconds=60)
    series = project.selected_series[0]
    for index in range(3):
        project = add_manual_highlight(
            project, highlight_id=f"late-{index}", series_id=series.source,
            start_timestamp=series.points[0].timestamp,
            end_timestamp=series.points[-1].timestamp,
        )
    assert calculate_data_reveal_seconds(project) == 59
    schedule, warnings = plan_highlight_schedule(project)
    assert not warnings
    assert len(schedule) == 3
    assert schedule[0].start_seconds == 59
    assert schedule[-1].end_seconds == 60
    for index, entry in enumerate(schedule):
        assert entry.end_seconds - entry.start_seconds == pytest.approx(1 / 3)
        if index:
            assert schedule[index - 1].end_seconds <= entry.start_seconds
    assert all(item.end_timestamp == series.points[-1].timestamp
               for item in project.highlights)


def test_short_highlight_receives_a_minimum_visual_interval() -> None:
    project = _project()
    series = project.selected_series[0]
    project = save_custom_highlight(
        project,
        title="Short story",
        start_timestamp=series.points[0].timestamp,
        end_timestamp=series.points[0].timestamp + timedelta(seconds=1),
    )

    entry = project.highlight_timeline[0]

    assert entry.start_seconds == 1 / project.export_settings.fps
    assert entry.end_seconds - entry.start_seconds == pytest.approx(3.0)


def test_category_highlight_starts_at_its_canonical_data_timestamp() -> None:
    project = set_project_chart(_project(), "bar")
    series = project.selected_series[0]
    project = add_manual_highlight(
        project,
        highlight_id="category",
        series_id=series.source,
        start_timestamp=series.points[0].timestamp,
        end_timestamp=series.points[-1].timestamp,
    )

    entry = project.highlight_timeline[0]
    assert entry.start_seconds == pytest.approx(0)
    assert entry.end_seconds == pytest.approx(3.0)
    assert not project.highlight_schedule_warnings


def test_movement_presentation_uses_display_name_without_exposing_score() -> None:
    project = _project()
    movement = project.movement_candidates[0]
    assert movement.series_id is not None
    project = set_project_design(
        project,
        None,
        series_labels={movement.series_id: "Readable model"},
    )

    presentation = movement_presentation(project, movement)

    assert presentation["series_label"] == "Readable model"
    assert presentation["type_label"] in {
        "Sharp rise",
        "Sharp drop",
        "Strong rise",
        "Strong decline",
        "New high",
        "New low",
        "Notable rise",
        "Notable decline",
    }
    assert presentation["strength_label"] in {"Very strong", "Strong", "Notable"}
    assert "score" not in presentation


def test_short_category_highlight_gets_a_readable_presentation_window(
    tmp_path: Path,
) -> None:
    csv_path = tmp_path / "short-category-movement.csv"
    csv_path.write_text(
        "timestamp,Alpha,Beta\n"
        "2026-01-01T00:00:00Z,40,60\n"
        "2026-01-01T00:01:00Z,55,45\n"
        "2026-02-01T00:00:00Z,58,42\n",
        encoding="utf-8",
    )
    project = create_csv_project(
        path=csv_path,
        title="Short category movement",
        input_format="wide",
        time_column="timestamp",
        category_column=None,
        value_columns=["Alpha", "Beta"],
        series_labels=None,
        unit="percent",
    )
    project = set_project_chart(project, "bar")
    series = project.selected_series[0]
    project = add_manual_highlight(
        project,
        highlight_id="short-category",
        series_id=series.source,
        start_timestamp=series.points[0].timestamp,
        end_timestamp=series.points[1].timestamp,
    )

    entry = project.highlight_timeline[0]

    assert entry.start_seconds == pytest.approx(0)
    assert entry.end_seconds - entry.start_seconds == pytest.approx(3.0)
    assert entry.end_seconds < calculate_data_reveal_seconds(project)


def test_nearby_movement_and_research_highlights_share_a_readable_queue(
    tmp_path: Path,
) -> None:
    csv_path = tmp_path / "nearby-stories.csv"
    csv_path.write_text(
        "timestamp,Alpha,Beta\n"
        "2026-01-01T00:00:00Z,40,60\n"
        "2026-01-01T00:00:10Z,55,45\n"
        "2026-02-01T00:00:00Z,58,42\n",
        encoding="utf-8",
    )
    project = create_csv_project(
        path=csv_path,
        title="Nearby stories",
        input_format="wide",
        time_column="timestamp",
        category_column=None,
        value_columns=["Alpha", "Beta"],
        series_labels=None,
        unit="percent",
    )
    project = set_project_chart(project, "bar")
    series = project.selected_series[0]
    project = add_manual_highlight(
        project,
        highlight_id="movement",
        series_id=series.source,
        start_timestamp=series.points[0].timestamp,
        end_timestamp=series.points[1].timestamp,
    )
    canonical_research_start = series.points[0].timestamp + timedelta(seconds=1)
    research = ResearchHighlightSpec(
        id="research",
        start_timestamp=canonical_research_start,
        end_timestamp=canonical_research_start,
        headline="Verified external event",
        summary="A cited event near the selected movement.",
        citations=[
            ResearchCitation(
                title="Source",
                publisher="Example",
                url="https://example.com/source",
            )
        ],
        relevance=0.8,
        selected=True,
    )
    project = project.model_copy(update={"research_highlights": [research]})

    schedule, warnings = plan_highlight_schedule(project)

    assert not warnings
    assert [entry.highlight_id for entry in schedule] == ["movement", "research"]
    assert schedule[0].end_seconds - schedule[0].start_seconds == pytest.approx(3.0)
    assert schedule[1].start_seconds == pytest.approx(schedule[0].end_seconds)
    assert research.start_timestamp == canonical_research_start


def test_custom_highlight_animation_duration_persists_and_replans() -> None:
    project = _project()
    series = project.selected_series[0]
    project = save_custom_highlight(
        project,
        title="Custom duration",
        start_timestamp=series.points[0].timestamp,
        end_timestamp=series.points[0].timestamp + timedelta(days=2),
    )

    project = set_project_design(project, highlight_animation_seconds=4.5)

    assert project.design_profile.highlight_visuals.animation_duration_seconds == 4.5
    entry = project.highlight_timeline[0]
    assert entry.end_seconds - entry.start_seconds == pytest.approx(4.5)


def test_late_line_events_reach_combined_window_fitting_without_losing_facts():
    project = _project()
    series = project.selected_series[0]
    end = series.points[-1].timestamp
    events = [
        ResearchHighlightSpec(
            id=f"late-event-{index}", start_timestamp=end - timedelta(hours=index),
            end_timestamp=end - timedelta(hours=index), headline=f"Event {index}",
            summary="Verified external development", selected=True, relevance=0.8,
            citations=[ResearchCitation(
                title="Evidence", publisher="Example", url="https://example.com/event",
            )],
        )
        for index in range(3)
    ]
    project = project.model_copy(update={"research_highlights": events})
    original = project.model_dump_json()
    schedule, warnings = plan_highlight_schedule(project)
    assert not warnings
    assert len(schedule) == 3
    assert [entry.highlight_id for entry in schedule] == [
        "late-event-2", "late-event-1", "late-event-0",
    ]
    by_id = {event.id: event for event in events}
    reveal = calculate_data_reveal_seconds(project)
    table_span = (end - series.points[0].timestamp).total_seconds()
    assert schedule[-1].end_seconds <= project.export_settings.video_duration_seconds
    for entry in schedule:
        event = by_id[entry.highlight_id]
        elapsed = event.end_timestamp - series.points[0].timestamp
        fraction = elapsed.total_seconds() / table_span
        assert entry.start_seconds >= reveal * fraction
        frames = (entry.end_seconds - entry.start_seconds) * project.export_settings.fps
        assert round(frames) >= 1
    for left, right in zip(schedule, schedule[1:], strict=False):
        assert left.end_seconds <= right.start_seconds
    assert plan_highlight_schedule(project) == (schedule, warnings)
    assert project.model_dump_json() == original
    too_short = project.model_copy(update={
        "export_settings": project.export_settings.model_copy(update={
            "video_duration_seconds": 5,
        }),
    })
    assert plan_highlight_schedule(too_short)[1]
