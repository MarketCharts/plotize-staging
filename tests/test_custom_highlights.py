"""User-authored time ranges share story persistence/scheduling, not statistics."""

from datetime import timedelta
from pathlib import Path

import pytest
from test_api_project_editing import _client, _created_project
from test_project_highlights import _project

from datareel.project import (
    ProjectSpec,
    ResearchCitation,
    ResearchHighlightSpec,
    StoryMomentCopy,
)
from datareel.project_exports import (
    _line_story_moments,
    project_video_input,
    render_project_html,
    render_project_png,
)
from datareel.project_highlights import (
    delete_highlight,
    refresh_highlight_schedule,
    save_custom_highlight,
    select_detected_highlight,
)
from datareel.project_text import override_story_moment_copy
from datareel.project_workflow import set_project_chart


def create(project=None, *, series_id=None, title="My custom highlight"):
    project = project or _project()
    first = project.selected_series[0].points[0].timestamp
    return save_custom_highlight(
        project,
        title=title,
        start_timestamp=first + timedelta(days=3, minutes=7),
        end_timestamp=first + timedelta(days=5, minutes=11),
        series_id=series_id,
    )


def test_custom_highlight_has_no_invented_statistics_or_detected_classification():
    original = _project()
    project = create(original)
    item = project.custom_highlights[0]
    assert item.source_type == "manual"
    assert project.schema_version == "2.0"
    assert original.schema_version == "1.0"
    assert project_video_input(original).schema_version == "1.0"
    with pytest.raises(ValueError, match="schema version 2.0"):
        ProjectSpec.model_validate({**project.model_dump(), "schema_version": "1.0"})
    assert item.series_id is None
    assert item.active_copy.text == "My custom highlight"
    assert item.active_copy.source == "manual"
    assert item.enabled
    assert project.movement_candidates == original.movement_candidates
    assert project.highlights == []
    assert (
        not {"start_value", "end_value", "signed_change", "direction", "score"}
        & item.model_dump().keys()
    )
    assert project.highlight_timeline[0].highlight_id == item.id
    assert not project.highlight_schedule_warnings


@pytest.mark.parametrize(
    "case", ["reversed", "before", "after", "naive", "unknown_series", "blank"]
)
def test_custom_highlight_rejects_invalid_or_out_of_range_input(case):
    project = _project()
    start = project.selected_series[0].points[0].timestamp
    end = project.selected_series[0].points[-1].timestamp
    payload = {
        "title": "Important range",
        "start_timestamp": start,
        "end_timestamp": end,
    }
    if case == "reversed":
        payload["start_timestamp"] = end + timedelta(days=1)
    if case == "before":
        payload["start_timestamp"] = start - timedelta(seconds=1)
    if case == "after":
        payload["end_timestamp"] = end + timedelta(seconds=1)
    if case == "naive":
        payload["start_timestamp"] = start.replace(tzinfo=None)
    if case == "unknown_series":
        payload["series_id"] = "not-a-series"
    if case == "blank":
        payload["title"] = "   "
    with pytest.raises(ValueError):
        save_custom_highlight(project, **payload)


def test_edit_and_remove_keep_stable_ids_and_shared_title_persistence():
    project = create()
    item = project.custom_highlights[0]
    series_id = project.selected_series[1].source
    edited = save_custom_highlight(
        project,
        highlight_id=item.id,
        title="Edited\\ncustom title",
        start_timestamp=item.start_timestamp,
        end_timestamp=item.end_timestamp,
        series_id=series_id,
    )
    assert edited.custom_highlights[0].id == item.id
    assert edited.custom_highlights[0].series_id == series_id
    edited = override_story_moment_copy(
        edited, story_moment_id=item.id, text="Final title"
    )
    assert edited.custom_highlights[0].active_copy.text == "Final title"
    reloaded = ProjectSpec.model_validate_json(edited.model_dump_json(by_alias=True))
    assert reloaded == edited
    changed_chart = set_project_chart(reloaded, "bar")
    assert changed_chart.custom_highlights == edited.custom_highlights
    removed = delete_highlight(changed_chart, item.id)
    assert not removed.custom_highlights
    assert not removed.highlight_timeline


def test_point_highlight_is_supported_without_fake_duration_or_movement():
    project = _project()
    timestamp = project.selected_series[0].points[0].timestamp + timedelta(days=9)
    project = save_custom_highlight(
        project,
        title="A point in time",
        start_timestamp=timestamp,
        end_timestamp=timestamp,
    )
    annotation = project_video_input(project).story_annotations[0]
    assert annotation.start_timestamp == annotation.end_timestamp == timestamp
    assert annotation.display_start_timestamp == timestamp
    assert annotation.display_end_timestamp == timestamp
    assert project_video_input(project).movements == []


@pytest.mark.parametrize("chart", ["line", "bar", "pie", "donut"])
def test_custom_annotation_reaches_png_html_and_mp4_input(chart, tmp_path):
    base = set_project_chart(_project(), chart)
    project = create(base, series_id=base.selected_series[1].source)
    item = project.custom_highlights[0]
    video = project_video_input(project)
    assert video.schema_version == "2.0"
    assert video.movements == []
    assert video.primary_movement_id is None
    annotation = video.story_annotations[0]
    assert annotation.source_type == "manual"
    assert annotation.headline == item.active_copy.text
    assert annotation.related_series_ids == [item.series_id]
    assert video.highlight_timeline[0]["highlight_id"] == item.id
    assert video.highlight_overlays[0].annotation == item.active_copy.text
    assert video.data_timeline_seconds < project.export_settings.video_duration_seconds
    target = tmp_path / f"custom-{chart}.png"
    render_project_png(project, target)
    assert target.read_bytes().startswith(b"\x89PNG")
    html = tmp_path / f"custom-{chart}.html"
    render_project_html(project, html)
    assert item.active_copy.text in html.read_text(encoding="utf-8")
    if chart != "line":
        assert 'class="highlight-story"' in html.read_text(encoding="utf-8")
    if chart == "line":
        assert _line_story_moments(project)[0][0] == item.id


def test_manual_movement_and_research_share_chronological_nonoverlap_schedule():
    project = select_detected_highlight(_project(), rank=1)
    project = create(project)
    first = project.selected_series[0].points[0].timestamp
    research = ResearchHighlightSpec(
        id="research-test",
        start_timestamp=first + timedelta(days=2),
        end_timestamp=first + timedelta(days=2),
        headline="A sourced event",
        summary="Verified external event",
        citations=[
            ResearchCitation(
                title="A sourced event",
                publisher="Test source",
                url="https://example.com/source",
            )
        ],
        relevance=0.8,
        selected=True,
        active_copy=StoryMomentCopy(
            text="A sourced event",
            source="research",
            updated_at=project.updated_at,
        ),
    )
    project = refresh_highlight_schedule(
        project.model_copy(update={"research_highlights": [research]})
    )
    assert len(project.highlight_timeline) == 3
    assert all(
        a.end_seconds <= b.start_seconds
        for a, b in zip(
            project.highlight_timeline, project.highlight_timeline[1:], strict=False
        )
    )
    assert {
        item.source_type for item in project_video_input(project).story_annotations
    } == {"movement", "manual", "research"}


def test_api_custom_lifecycle_validates_revision_and_persists(tmp_path: Path):
    client = _client(tmp_path)
    identifier, revision, _ = _created_project(client)
    base = f"/v1/projects/{identifier}"
    payload = {
        "expected_revision": revision,
        "title": "My custom moment",
        "start_timestamp": "2026-01-05T03:07:00Z",
        "end_timestamp": "2026-01-09T11:14:00Z",
    }
    response = client.post(f"{base}/custom-highlights", json=payload)
    assert response.status_code == 201, response.text
    data = response.json()
    item = data["project"]["custom_highlights"][0]
    assert client.get(base).json()["project"]["custom_highlights"] == [item]
    assert client.post(f"{base}/custom-highlights", json=payload).status_code == 409
    payload.update(
        expected_revision=data["revision"],
        title="Changed title",
        series_id=data["project"]["selected_series"][1]["source"],
    )
    edited = client.put(f"{base}/custom-highlights/{item['id']}", json=payload)
    assert edited.status_code == 200, edited.text
    updated = edited.json()
    assert updated["project"]["custom_highlights"][0]["id"] == item["id"]
    payload.update(
        expected_revision=updated["revision"], start_timestamp="2025-01-01T00:00:00Z"
    )
    assert (
        client.put(f"{base}/custom-highlights/{item['id']}", json=payload).status_code
        == 422
    )
    removed = client.request(
        "DELETE",
        f"{base}/highlights/{item['id']}",
        json={"expected_revision": updated["revision"]},
    )
    assert removed.status_code == 200
    assert removed.json()["project"]["custom_highlights"] == []
