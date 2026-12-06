"""A template is public data; a copy and its revision belong to one owner."""

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

import pytest
from test_api_ownership import A, B, _client

from datareel.api.auth import get_principal
from datareel.project_exports import project_video_input
from datareel.public_templates import PALETTES, build_template_project

ROUTE = "/v1/projects/from-template"
DEMO = Path(__file__).parents[1] / "apps/web/public/demo"


@pytest.mark.parametrize("style,index", [("paper", 0), ("original", 1), ("ink", 1)])
def test_palette_changes_every_series_without_touching_data(style, index):
    original = build_template_project("wind", project_id="fixture", style=style)
    colored = build_template_project(
        "wind", project_id="fixture", style=style, accent="blue",
    )
    assert colored.selected_series == original.selected_series
    assert [
        colored.design_profile.series_styles[series_id].color
        for series_id in colored.chart_spec.data.series_ids
    ] == list(PALETTES["blue"][index])


def test_template_requires_auth_and_rejects_manipulated_payload(tmp_path):
    client, store, _ = _client(tmp_path, ...)
    payload = {"template": "wind", "intent": str(uuid4())}
    assert client.post(ROUTE, json=payload).status_code == 401
    client.app.dependency_overrides[get_principal] = lambda: A
    for fields in (
        {"template": "../../private"},
        {"template": "https://example.test/a"},
        {"owner_id": B.user_id},
        {"storage_path": "my.csv"},
        {"project": {"title": "replacement"}},
        {"fps": 120},
        {"style": "unexpected"},
        {"accent": "#00847C"},
        {"highlights": "off"},
        {"intent": "wrong"},
        {"title": "Too big" * 10},
        {"title": "some\ntext"},
    ):
        assert client.post(ROUTE, json={**payload, **fields}).status_code == 422
    assert client.post(ROUTE, json={**payload, "extra": "a" * 4096}).status_code == 413
    assert store.list_projects() == []


def test_template_copy_is_owner_bound_and_concurrent_replays_are_idempotent(tmp_path):
    client, store, runner = _client(tmp_path)
    payload = {
        "template": "gpt5-market",
        "intent": str(uuid4()),
        "title": "Launch day",
        "style": "paper",
        "accent": "blue",
        "highlights": False,
    }
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda _: client.post(ROUTE, json=payload), range(2)))
    assert [response.status_code for response in responses] == [200, 200]
    copies = [response.json() for response in responses]
    assert sorted(copy["reused"] for copy in copies) == [False, True]
    project_id = copies[0]["project_id"]
    assert copies[1]["project_id"] == project_id
    assert client.post(ROUTE, json={**payload, "title": "Late retry"}).json()["reused"]
    project = store.load_project(project_id)
    assert store.get_project_owner(project_id) == A.user_id
    assert project.title == "Launch day"
    assert project.design_profile.background == "#F4EFE7"
    assert (
        project.design_profile.series_styles[
            project.chart_spec.data.series_ids[0]
        ].color
        == PALETTES["blue"][0][0]
    )
    assert project.selected_series[0].points[0].value == 0.505
    assert len(project.research_highlights) == 2
    assert not any(event.selected for event in project.research_highlights)
    assert all(event.citations for event in project.research_highlights)
    assert not runner.submitted

    client.app.dependency_overrides[get_principal] = lambda: B
    assert client.get(f"/v1/projects/{project_id}").status_code == 404
    assert client.post(ROUTE, json=payload).json()["project_id"] != project_id


@pytest.mark.parametrize(
    "template,chart",
    [
        ("wind", "line"),
        ("gpt5-market", "line"),
        ("chip-rally", "line"),
        ("ev-race", "horizontal_bar"),
        ("budget", "pie"),
        ("city", "donut"),
        ("reading-race", "horizontal_bar"),
    ],
)
def test_each_gallery_template_produces_a_valid_video_input(template, chart):
    project = build_template_project(template, project_id="fixture")
    video = project_video_input(project)
    assert video.chart_spec.chart_type == chart
    assert video.width == 480
    assert video.duration_seconds >= 6


@pytest.mark.parametrize("template", ["gpt5-market", "wind"])
@pytest.mark.parametrize("style", ["original", "paper", "ink"])
@pytest.mark.parametrize("enabled", [False, True])
def test_browser_seed_matches_the_saved_template(template, style, enabled):
    actual = json.loads((DEMO / f"{template}-{style}-{int(enabled)}.json").read_text())
    project = build_template_project(
        template, project_id=template, style=style, highlights=enabled
    )
    video = project_video_input(project).model_dump(
        mode="json", by_alias=True, exclude_none=True
    )
    typography = video["visual_spec"]["typography"]
    css = typography.pop("font_css", None)
    if css:
        assert css == (DEMO / f"font-{actual['font']}.css").read_text(encoding="utf-8")
    assert actual["video"] == video
