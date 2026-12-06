"""Display edits must not rewrite detected facts or external event evidence."""

from datetime import timedelta

import pytest
from test_api_project_editing import _client, _created_project
from test_custom_highlights import create
from test_project_highlights import _project
from test_project_research import FakeResearchProvider

from datareel.project import ProjectSpec
from datareel.project_exports import (
    _is_category_highlight_target,
    _line_story_moments,
    _minimum_highlight_envelope,
    project_video_input,
    render_project_html,
    render_project_png,
)
from datareel.project_highlights import (
    edit_story_moment_presentation,
    select_detected_highlight,
    story_moment_interval,
    story_moment_series_ids,
)
from datareel.project_research import (
    discover_research_highlights,
    set_research_highlight_selected,
)
from datareel.project_workflow import select_project_series, set_project_chart


def prepared(kind):
    project = _project()
    if kind == "movement":
        return select_detected_highlight(project, rank=1)
    if kind == "custom":
        return create(project)
    project = project.model_copy(update={"ai_context": "AI model market shares"})
    project = discover_research_highlights(project, provider=FakeResearchProvider())
    return set_research_highlight_selected(
        project, project.research_highlights[0].id, selected=True
    )


def moment(project, kind):
    return getattr(
        project,
        {
            "movement": "highlights",
            "custom": "custom_highlights",
            "research": "research_highlights",
        }[kind],
    )[0]


def adjusted(project, kind):
    item = moment(project, kind)
    start = project.selected_series[0].points[0].timestamp + timedelta(days=6, hours=2)
    end = start + timedelta(days=3, minutes=17)
    return edit_story_moment_presentation(
        project,
        item.id,
        title="User-adjusted story",
        start_timestamp=start,
        end_timestamp=end,
        series_ids=[project.selected_series[-1].source],
    )


@pytest.mark.parametrize("kind", ["movement", "research", "custom"])
def test_edit_retains_evidence_and_restores_original_timing(kind):
    project = prepared(kind)
    original = moment(project, kind)
    updated = adjusted(project, kind)
    edited = moment(updated, kind)
    ignored = {"presentation_override", "active_copy", "selected_text"}
    assert edited.model_dump(exclude=ignored) == original.model_dump(exclude=ignored)
    assert edited.active_copy.text == "User-adjusted story"
    assert edited.active_copy.source == "manual"
    assert story_moment_interval(edited) != story_moment_interval(original)
    assert updated.datasets == project.datasets
    assert updated.movement_candidates == project.movement_candidates
    assert updated.schema_version == "2.0"
    assert not updated.highlight_schedule_warnings
    assert updated.highlight_timeline != project.highlight_timeline
    reloaded = ProjectSpec.model_validate_json(updated.model_dump_json(by_alias=True))
    assert moment(reloaded, kind) == edited
    restored = edit_story_moment_presentation(reloaded, edited.id, restore=True)
    assert moment(restored, kind).presentation_override is None
    assert story_moment_interval(moment(restored, kind)) == story_moment_interval(
        original
    )
    assert moment(restored, kind).active_copy == edited.active_copy
    assert restored.highlight_timeline == project.highlight_timeline


@pytest.mark.parametrize("kind", ["movement", "research", "custom"])
def test_preview_html_video_use_display_interval_without_changing_facts(kind, tmp_path):
    original = prepared(kind)
    project = adjusted(original, kind)
    item = moment(project, kind)
    video = project_video_input(project)
    annotation = next(value for value in video.story_annotations if value.id == item.id)
    assert video.schema_version == "2.0"
    assert annotation.start_timestamp == item.start_timestamp
    assert annotation.end_timestamp == item.end_timestamp
    assert (
        annotation.display_start_timestamp == item.presentation_override.start_timestamp
    )
    assert annotation.display_end_timestamp == item.presentation_override.end_timestamp
    assert annotation.related_series_ids == item.presentation_override.series_ids
    region = next(
        value for value in _line_story_moments(project) if value[0] == item.id
    )
    assert region[1:3] == story_moment_interval(item)
    if kind == "movement":
        movement = video.movements[0]
        assert movement.start_timestamp == item.start_timestamp
        assert movement.end_timestamp == item.end_timestamp
        assert movement.change == item.signed_change
    render_project_png(project, tmp_path / "preview.png")
    render_project_html(project, tmp_path / "chart.html")
    assert (tmp_path / "preview.png").read_bytes().startswith(b"\x89PNG")
    assert 'class="story-highlight-region"' in (tmp_path / "chart.html").read_text(
        encoding="utf-8"
    )


def test_research_refresh_and_movement_regeneration_keep_adjustments():
    research = adjusted(prepared("research"), "research")
    original = moment(research, "research")
    refreshed = discover_research_highlights(
        research, provider=FakeResearchProvider(), refresh=True
    )
    assert (
        moment(refreshed, "research").presentation_override
        == original.presentation_override
    )
    assert moment(refreshed, "research").citations == original.citations
    assert moment(refreshed, "research").event_date == original.event_date
    assert moment(refreshed, "research").active_copy == original.active_copy
    project = adjusted(prepared("movement"), "movement")
    regenerated = select_project_series(
        project, [item.source for item in project.selected_series]
    )
    regenerated = set_project_chart(regenerated, "line")
    assert moment(regenerated, "movement") == moment(project, "movement")


@pytest.mark.parametrize(
    "case", ["reversed", "before", "after", "naive", "unknown_series", "blank"]
)
def test_invalid_presentation_is_rejected_without_mutating_source(case):
    project = prepared("movement")
    before = project.model_dump_json()
    start = project.selected_series[0].points[0].timestamp
    end = project.selected_series[0].points[-1].timestamp
    payload = {"title": "A title", "start_timestamp": start, "end_timestamp": end}
    if case == "reversed":
        payload["start_timestamp"] = end + timedelta(seconds=1)
    if case == "before":
        payload["start_timestamp"] = start - timedelta(seconds=1)
    if case == "after":
        payload["end_timestamp"] = end + timedelta(seconds=1)
    if case == "naive":
        payload["start_timestamp"] = start.replace(tzinfo=None)
    if case == "unknown_series":
        payload["series_ids"] = ["missing-series"]
    if case == "blank":
        payload["title"] = "   "
    with pytest.raises(ValueError):
        edit_story_moment_presentation(project, project.highlights[0].id, **payload)
    assert project.model_dump_json() == before


@pytest.mark.parametrize("chart", ["bar", "pie", "donut"])
def test_category_target_is_display_series_not_original_measurement(chart):
    project = set_project_chart(prepared("movement"), chart)
    project = adjusted(project, "movement")
    item = project.highlights[0]
    ids = story_moment_series_ids(item)
    video = project_video_input(project)
    category = next(
        label for label, series in video.category_series_ids.items() if series == ids[0]
    )
    assert _is_category_highlight_target(project, category, item)
    project = edit_story_moment_presentation(
        project,
        item.id,
        title=item.active_copy.text,
        start_timestamp=item.presentation_override.start_timestamp,
        end_timestamp=item.presentation_override.end_timestamp,
        series_ids=[],
    )
    assert project_video_input(project).story_annotations[0].related_series_ids == []
    assert not _is_category_highlight_target(project, category, project.highlights[0])


def test_point_override_is_visible_and_close_stories_do_not_overlap():
    project = select_detected_highlight(prepared("research"), rank=1)
    project = create(project)
    start = project.selected_series[0].points[0].timestamp + timedelta(days=9)
    for item in [
        *project.highlights, *project.custom_highlights, *project.research_highlights
    ]:
        project = edit_story_moment_presentation(
            project,
            item.id,
            start_timestamp=start,
            end_timestamp=start,
        )
    assert len(project.highlight_timeline) == 3
    assert all(
        earlier.end_seconds <= later.start_seconds
        for earlier, later in zip(
            project.highlight_timeline, project.highlight_timeline[1:], strict=False
        )
    )
    envelope = _minimum_highlight_envelope(
        start,
        start,
        (
            project.selected_series[0].points[0].timestamp,
            project.selected_series[0].points[-1].timestamp,
        ),
        plot_width=900,
    )
    assert envelope is not None and envelope[1] > envelope[0]


def test_adjusted_target_cannot_be_silently_removed_by_series_selection():
    project = adjusted(prepared("movement"), "movement")
    with pytest.raises(ValueError, match="Edit affected series"):
        select_project_series(
            project, [item.source for item in project.selected_series[:-1]]
        )


def test_v1_project_cannot_discard_a_presentation_override():
    project = adjusted(prepared("movement"), "movement")
    payload = project.model_dump(mode="json", by_alias=True)
    payload["schema_version"] = "1.0"
    with pytest.raises(ValueError, match="presentation overrides require ProjectSpec"):
        ProjectSpec.model_validate(payload)


def test_title_only_edit_keeps_v1_when_there_is_no_display_override():
    project = prepared("movement")
    item = project.highlights[0]
    updated = edit_story_moment_presentation(
        project,
        item.id,
        title="Only the wording changed",
        start_timestamp=item.start_timestamp,
        end_timestamp=item.end_timestamp,
        series_ids=[item.series_id],
    )
    assert updated.schema_version == "1.0"
    assert updated.highlights[0].presentation_override is None
    assert updated.highlights[0].active_copy.text == "Only the wording changed"


def test_regeneration_cannot_discard_adjusted_movement_evidence():
    project = adjusted(prepared("movement"), "movement")
    original_series = project.highlights[0].series_id
    with pytest.raises(ValueError, match="excluding their original series"):
        select_project_series(
            project,
            [item.source for item in project.selected_series
             if item.source != original_series],
        )


def test_edit_and_restore_api_are_revision_guarded(tmp_path):
    client = _client(tmp_path)
    identifier, revision, _ = _created_project(client)
    base = f"/v1/projects/{identifier}"
    selected = client.post(
        f"{base}/highlights:select-detected",
        json={"expected_revision": revision, "rank": 1},
    ).json()
    original = selected["project"]["highlights"][0]
    url = f"{base}/story-moments/{original['id']}/presentation"
    payload = {
        "expected_revision": selected["revision"],
        "title": "Edited story",
        "start_timestamp": "2026-01-07T03:00:00Z",
        "end_timestamp": "2026-01-12T03:00:00Z",
        "series_ids": [],
    }
    response = client.put(url, json=payload)
    assert response.status_code == 200, response.text
    data = response.json()
    item = data["project"]["highlights"][0]
    assert item["start_timestamp"] == original["start_timestamp"]
    assert item["signed_change"] == original["signed_change"]
    assert (
        item["presentation_override"]["start_timestamp"] == payload["start_timestamp"]
    )
    assert client.put(url, json=payload).status_code == 409
    restored = client.request(
        "DELETE", url, json={"expected_revision": data["revision"]}
    )
    assert restored.status_code == 200
    assert restored.json()["project"]["highlights"][0]["presentation_override"] is None
    assert (
        restored.json()["project"]["highlights"][0]["active_copy"]["text"]
        == "Edited story"
    )
