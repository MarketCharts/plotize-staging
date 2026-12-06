"""Integration tests for revision-gated ProjectSpec editing endpoints."""

import json
from datetime import date
from pathlib import Path

from fastapi.testclient import TestClient
from test_project_highlights import _project
from test_temporal_axis import stock_project

from datareel.api.app import create_app
from datareel.api.config import ApiSettings
from datareel.api.persistence import SqliteFilesystemRepository
from datareel.project import BackgroundGradient, BackgroundImage, DesignImageRef
from datareel.project_highlights import save_custom_highlight
from datareel.project_workflow import set_project_design
from datareel.research_events import (
    AgentResearchEvent,
    AgentResearchEvidence,
    AgentResearchSource,
    AutonomousResearchResponse,
)
from datareel.text_generation import ProviderTextOptionSet

FIXTURES = Path(__file__).parent / "fixtures"


def _client(tmp_path: Path, *, text_provider: object | None = None) -> TestClient:
    settings = ApiSettings(
        environment="test",
        title="Plotize API test",
        api_version="1.0.0",
        datareel_version="0.1.0",
        openapi_url="/v1/openapi.json",
        docs_url=None,
        storage_root=tmp_path / "storage",
    )
    return TestClient(
        create_app(
            settings=settings,
            project_repository=SqliteFilesystemRepository(settings.storage_root),
            text_provider=text_provider,
        )
    )


def test_copy_design_preserves_target_data_and_checks_revision(tmp_path):
    client = _client(tmp_path)
    repository = SqliteFilesystemRepository(tmp_path / "storage")
    source = _project()
    source_id = source.selected_series[0].source
    source = set_project_design(
        source, "dark", font_family="Georgia", chart_title="Source chart",
        video_duration_seconds=45, video_short_edge=720, fps=24,
        series_colors={source_id: "#123456"},
        background_gradient=BackgroundGradient.model_validate({
            "kind": "linear",
            "stops": [{"position": 0, "color": "#111111"},
                      {"position": 1, "color": "#222222"}],
        }),
        background_image=BackgroundImage(
            asset=DesignImageRef(asset_id="a" * 32, sha256="a" * 64)
        ),
    )
    source = set_project_design(source, series_labels={source_id: "Source label"})
    target = stock_project()
    series = target.selected_series[0]
    target = set_project_design(
        target, chart_title="Target chart",
        series_labels={series.source: "Target label"},
        time_axis_mode="adaptive", custom_suffix=" target",
    )
    target = save_custom_highlight(
        target, title="Target event", start_timestamp=series.points[0].timestamp,
        end_timestamp=series.points[1].timestamp,
    )
    repository.create_project(source)
    repository.create_project(target)
    path = f"/v1/projects/{target.project_id}/design:copy"
    payload = {"expected_revision": 1, "source_project_id": source.project_id}
    result = client.put(path, json=payload)
    assert result.status_code == 200, result.text
    copied = repository.load_project(target.project_id)
    design = copied.design_profile
    assert design.name == "dark"
    assert design.font_family == "Georgia"
    assert design.background_gradient == source.design_profile.background_gradient
    assert design.background_image is None
    assert design.chart_title == "Target chart"
    assert design.series_styles[series.source].display_name == "Target label"
    assert design.series_styles[series.source].color == "#123456"
    assert source_id not in design.series_styles
    assert design.time_axis_mode == "adaptive"
    assert design.value_format.custom_suffix == " target"
    assert copied.datasets == target.datasets
    assert copied.selected_series == target.selected_series
    assert copied.chart_spec == target.chart_spec
    assert copied.custom_highlights == target.custom_highlights
    assert copied.export_settings == target.export_settings
    assert client.put(path, json=payload).status_code == 409

    result = client.put(path, json={
        **payload, "expected_revision": 2, "include_video_settings": True,
    })
    assert result.status_code == 200, result.text
    copied = repository.load_project(target.project_id)
    assert copied.export_settings.video_duration_seconds == 45
    assert copied.export_settings.fps == 24
    assert copied.export_settings.width == 720
    assert repository.load_project(source.project_id) == source


class FakeTitleProvider:
    provider_id = "fake-title"
    model_id = "fake-title-model"

    def __init__(self) -> None:
        self.contexts = []

    def generate(self, context, _mode, _prompt_version):
        self.contexts.append(context)
        return ProviderTextOptionSet(
            recommended_option_id="title-1",
            options=[
                {
                    "id": "title-1",
                    "style": "factual",
                    "text": "{{series_label}} moves {{signed_change}}",
                },
                {
                    "id": "title-2",
                    "style": "editorial",
                    "text": "{{series_label}} shifts {{signed_change}}",
                },
                {
                    "id": "title-3",
                    "style": "engaging",
                    "text": "A {{signed_change}} move for {{series_label}}",
                },
            ],
        )


class FakeResearchProvider:
    provider_id = "fake-research"
    model_id = "fixture-agent"

    def __init__(self) -> None:
        self.contexts = []

    def research(self, request, *, recovery_feedback=None):
        self.contexts.append(request)
        assert request.ai_context == "AI model market shares"
        return _research_response(
            title="Model company announces a product",
            summary="The company announced a product during the chart timeframe.",
        )


class RecordingResearchProvider:
    provider_id = "recording-research"
    model_id = "fixture-agent"

    def __init__(self) -> None:
        self.contexts = []

    def research(self, request, *, recovery_feedback=None):
        self.contexts.append(request)
        return _research_response(
            title="Consumer price report released",
            summary="A consumer price report was released.",
        )


class OversizedFailureResearchProvider:
    provider_id = "oversized-failure-research"
    model_id = "fixture-agent"

    def research(self, request, *, recovery_feedback=None):
        del request, recovery_feedback
        raise ValueError("provider schema error: " + "x" * 3000 + " final detail")


def _research_response(*, title: str, summary: str) -> AutonomousResearchResponse:
    return AutonomousResearchResponse(
        events=[
            AgentResearchEvent(
                event_date=date(2026, 1, 15),
                title=title,
                summary=summary,
                event_type="report release",
                event_category="report release",
                sources=[
                    AgentResearchSource(
                        source_id="source_report",
                        name="Example publisher",
                        title=title,
                        url="https://example.com/research-event",
                        publication_date=date(2026, 1, 15),
                        source_kind="news",
                    )
                ],
                primary_source_id="source_report",
                date_evidence=AgentResearchEvidence(
                    source_id="source_report",
                    text="The report was released on January 15, 2026.",
                ),
                event_evidence=AgentResearchEvidence(
                    source_id="source_report", text=summary
                ),
                date_confidence="high",
                topic_relevance=0.9,
                event_specificity=0.9,
                historical_significance=0.7,
            )
        ]
    )


def _premium_client(
    tmp_path: Path,
    *,
    text_provider: object | None = None,
    research_provider: object | None = None,
) -> TestClient:
    settings = ApiSettings(
        environment="test",
        title="Plotize API test",
        api_version="1.0.0",
        datareel_version="0.1.0",
        openapi_url="/v1/openapi.json",
        docs_url=None,
        storage_root=tmp_path / "premium-storage",
        premium_research_enabled=True,
    )
    return TestClient(
        create_app(
            settings=settings,
            project_repository=SqliteFilesystemRepository(settings.storage_root),
            text_provider=text_provider,
            research_provider=research_provider or FakeResearchProvider(),
        )
    )


def _created_project(client: TestClient) -> tuple[str, int, dict[str, object]]:
    response = client.post(
        "/v1/projects/csv",
        data={
            "options": json.dumps(
                {
                    "title": "Model shares",
                    "input_format": "wide",
                    "time_column": "timestamp",
                    "value_columns": ["OpenAI", "Anthropic", "Google"],
                    "unit": "percent",
                }
            )
        },
        files={
            "file": (
                "models.csv",
                (FIXTURES / "csv_multi_wide.csv").read_bytes(),
                "text/csv",
            )
        },
    )
    assert response.status_code == 201
    payload = response.json()
    return payload["project_id"], payload["revision"], payload["project"]


def test_single_series_api_rejects_unsupported_bars_without_modifying_project(
    tmp_path: Path,
) -> None:
    client = _client(tmp_path)
    created = client.post(
        "/v1/projects/csv",
        data={
            "options": json.dumps(
                {
                    "title": "Bitcoin prices",
                    "input_format": "single",
                    "time_column": "observed_at",
                    "value_columns": ["revenue"],
                    "unit": "currency",
                }
            )
        },
        files={
            "file": (
                "Bitcoin.csv",
                (FIXTURES / "csv_currency_series.csv").read_bytes(),
                "text/csv",
            )
        },
    )
    assert created.status_code == 201
    initial = created.json()
    project_id = initial["project_id"]
    recommended = client.post(
        f"/v1/projects/{project_id}/recommendations:refresh",
        json={"expected_revision": initial["revision"]},
    ).json()
    assert {
        item["chart_type"]: item["compatible"]
        for item in recommended["project"]["chart_recommendations"]
    } == {
        "line": True,
        "bar": False,
        "pie": False,
        "donut": False,
    }
    for chart_type in ("bar", "pie", "donut"):
        rejected = client.put(
            f"/v1/projects/{project_id}/chart",
            json={
                "expected_revision": recommended["revision"],
                "chart_type": chart_type,
            },
        )
        assert rejected.status_code == 422
    assert client.get(f"/v1/projects/{project_id}").json() == recommended


def test_design_api_persists_dynamic_axis_toggle_and_profile_changes(
    tmp_path: Path,
) -> None:
    client = _client(tmp_path)
    project_id, revision, created = _created_project(client)
    assert created["design_profile"]["dynamic_axis_scaling"] is True
    response = client.put(
        f"/v1/projects/{project_id}/design",
        json={"expected_revision": revision, "dynamic_axis_scaling": False},
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["revision"] == revision + 1
    assert payload["project"]["design_profile"]["dynamic_axis_scaling"] is False
    read = client.get(f"/v1/projects/{project_id}").json()
    assert read["project"]["design_profile"]["dynamic_axis_scaling"] is False
    restyled = client.put(
        f"/v1/projects/{project_id}/design",
        json={"expected_revision": payload["revision"], "profile": "dark"},
    ).json()
    assert restyled["project"]["design_profile"]["dynamic_axis_scaling"] is False
    enabled = client.put(
        f"/v1/projects/{project_id}/design",
        json={"expected_revision": restyled["revision"], "dynamic_axis_scaling": True},
    ).json()
    assert enabled["project"]["design_profile"]["dynamic_axis_scaling"] is True
    assert enabled["project"]["selected_series"] == created["selected_series"]


def test_design_api_persists_and_clears_presentation_data_scaling(
    tmp_path: Path,
) -> None:
    client = _client(tmp_path)
    project_id, revision, created = _created_project(client)
    original_start = created["selected_series"][0]["points"][0]["value"]

    scaled = client.put(
        f"/v1/projects/{project_id}/design",
        json={"expected_revision": revision, "data_scale_start": 1000},
    )

    assert scaled.status_code == 200, scaled.text
    payload = scaled.json()
    assert payload["project"]["design_profile"]["data_scale_start"] == 1000
    assert (
        payload["project"]["selected_series"][0]["points"][0]["value"] == original_start
    )

    reset = client.put(
        f"/v1/projects/{project_id}/design",
        json={
            "expected_revision": payload["revision"],
            "data_scale_start": None,
        },
    )
    assert reset.status_code == 200, reset.text
    assert reset.json()["project"]["design_profile"]["data_scale_start"] is None


def test_design_title_and_transparent_background_settings_persist(
    tmp_path: Path,
) -> None:
    client = _client(tmp_path)
    project_id, revision, _ = _created_project(client)

    response = client.put(
        f"/v1/projects/{project_id}/design",
        json={
            "expected_revision": revision,
            "text_weight": 600,
            "title_size": 82,
            "title_color": "#123456",
            "title_weight": 900,
            "title_stroke_size": 2,
            "title_stroke_color": "#ffffff",
            "transparent_background": True,
        },
    )

    assert response.status_code == 200, response.text
    design = response.json()["project"]["design_profile"]
    assert design["text_weight"] == 600
    assert design["title_size"] == 82
    assert design["title_color"] == "#123456"
    assert design["title_weight"] == 900
    assert design["title_stroke_size"] == 2
    assert design["title_stroke_color"] == "#ffffff"
    assert design["transparent_background"] is True


def test_project_editing_routes_validate_and_persist_revisions(tmp_path: Path) -> None:
    client = _client(tmp_path)
    project_id, revision, created = _created_project(client)

    inspected = client.get(f"/v1/projects/{project_id}")
    movements = client.get(f"/v1/projects/{project_id}/movements")
    recommendations = client.post(
        f"/v1/projects/{project_id}/recommendations:refresh",
        json={"expected_revision": revision},
    )

    assert inspected.status_code == 200
    assert inspected.json()["revision"] == revision
    assert movements.status_code == 200
    assert movements.json()["movements"]
    assert movements.json()["presentations"][0]["series_label"]
    assert "score" not in movements.json()["presentations"][0]
    assert recommendations.status_code == 200
    revision = recommendations.json()["revision"]

    repeated = client.post(
        f"/v1/projects/{project_id}/recommendations:refresh",
        json={"expected_revision": revision},
    )
    assert repeated.status_code == 200
    assert repeated.json()["revision"] == revision
    assert repeated.json()["project"] == recommendations.json()["project"]
    stale = client.post(
        f"/v1/projects/{project_id}/recommendations:refresh",
        json={"expected_revision": revision - 1},
    )
    assert stale.status_code == 409

    chart = client.put(
        f"/v1/projects/{project_id}/chart",
        json={"expected_revision": revision, "chart_type": "line"},
    )
    assert chart.status_code == 200
    assert chart.json()["project"]["chart_spec"]["chart_type"] == "line"
    revision = chart.json()["revision"]

    detected = client.post(
        f"/v1/projects/{project_id}/highlights:select-detected",
        json={"expected_revision": revision, "rank": 1, "highlight_id": "detected"},
    )
    assert detected.status_code == 200
    revision = detected.json()["revision"]
    detected_highlight = detected.json()["project"]["highlights"][0]
    assert detected_highlight["active_copy"]["source"] == "default"
    assert len(detected_highlight["default_copy_options"]) >= 3
    default_option = detected_highlight["default_copy_options"][1]
    selected_copy = client.put(
        f"/v1/projects/{project_id}/story-moments/detected/copy:select",
        json={
            "expected_revision": revision,
            "option_id": default_option["id"],
        },
    )
    assert selected_copy.status_code == 200
    assert (
        selected_copy.json()["project"]["highlights"][0]["active_copy"]["text"]
        == default_option["text"]
    )
    revision = selected_copy.json()["revision"]
    manual_copy = client.put(
        f"/v1/projects/{project_id}/story-moments/detected/copy",
        json={
            "expected_revision": revision,
            "text": "Manual first line\\nManual second line",
        },
    )
    assert manual_copy.status_code == 200
    assert manual_copy.json()["project"]["highlights"][0]["active_copy"] == {
        "text": "Manual first line\nManual second line",
        "source": "manual",
        "based_on": "default",
        "updated_at": manual_copy.json()["project"]["highlights"][0]["active_copy"][
            "updated_at"
        ],
    }
    revision = manual_copy.json()["revision"]
    second_series = created["selected_series"][1]

    edited = client.patch(
        f"/v1/projects/{project_id}/highlights/detected",
        json={
            "expected_revision": revision,
            "series_id": second_series["source"],
            "start_timestamp": second_series["points"][0]["timestamp"],
            "end_timestamp": second_series["points"][-1]["timestamp"],
            "title": "Verified Anthropic movement",
        },
    )
    assert edited.status_code == 200
    revision = edited.json()["revision"]
    updated = edited.json()["project"]["highlights"][0]
    assert updated["start_value"] == second_series["points"][0]["value"]
    assert updated["end_value"] == second_series["points"][-1]["value"]
    assert updated["signed_change"] == updated["end_value"] - updated["start_value"]

    disabled = client.post(
        f"/v1/projects/{project_id}/highlights/detected:disable",
        json={"expected_revision": revision},
    )
    assert disabled.status_code == 200
    assert disabled.json()["project"]["primary_highlight_id"] is None
    revision = disabled.json()["revision"]

    enabled = client.post(
        f"/v1/projects/{project_id}/highlights/detected:enable",
        json={"expected_revision": revision},
    )
    revision = enabled.json()["revision"]
    primary = client.put(
        f"/v1/projects/{project_id}/highlights:primary",
        json={"expected_revision": revision, "highlight_id": "detected"},
    )
    assert primary.status_code == 200
    revision = primary.json()["revision"]

    generated = client.post(
        f"/v1/projects/{project_id}/text-generations",
        json={
            "expected_revision": revision,
            "mode": "fact",
            "highlight_id": "detected",
        },
    )
    assert generated.status_code == 200
    revision = generated.json()["revision"]
    generated_record = generated.json()["project"]["generated_text"][0]
    assert generated_record["highlight_id"] == "detected"
    assert len(generated_record["options"]) >= 3
    selected_option = generated_record["options"][-1]
    selected = client.post(
        f"/v1/projects/{project_id}/text-generations/0:select-option",
        json={"expected_revision": revision, "option_id": selected_option["id"]},
    )
    assert selected.status_code == 200
    assert (
        selected.json()["project"]["generated_text"][0]["generated_text"][
            "highlight_text"
        ]
        == selected_option["text"]
    )
    revision = selected.json()["revision"]
    generated_text = selected.json()["project"]["generated_text"][0]["generated_text"]
    overridden = client.put(
        f"/v1/projects/{project_id}/text-generations/0",
        json={
            "expected_revision": revision,
            "highlight_text": generated_text["highlight_text"],
        },
    )
    assert overridden.status_code == 200
    assert overridden.json()["project"]["generated_text"][0]["provider_id"] == "manual"
    revision = overridden.json()["revision"]

    restored = client.post(
        f"/v1/projects/{project_id}/text-generations/0:restore-fallback",
        json={"expected_revision": revision},
    )
    assert restored.status_code == 200
    assert restored.json()["project"]["generated_text"][0]["status"] == "fallback"
    revision = restored.json()["revision"]

    rejected = client.request(
        "DELETE",
        f"/v1/projects/{project_id}/text-generations/0",
        json={"expected_revision": revision},
    )
    assert rejected.status_code == 200
    assert rejected.json()["project"]["generated_text"] == []
    revision = rejected.json()["revision"]

    design = client.put(
        f"/v1/projects/{project_id}/design",
        json={
            "expected_revision": revision,
            "profile": "editorial",
            "follow_threshold": 0.8,
            "show_grid": True,
            "show_bar_axes": False,
            "bar_race_top_n": 7,
            "series_labels": {created["selected_series"][0]["source"]: "OpenAI Labs"},
        },
    )
    assert design.status_code == 200
    revision = design.json()["revision"]
    assert design.json()["project"]["design_profile"]["name"] == "editorial"
    assert design.json()["project"]["design_profile"]["follow_threshold"] == 0.8
    assert design.json()["project"]["design_profile"]["show_grid"] is True
    assert design.json()["project"]["design_profile"]["show_bar_axes"] is False
    assert design.json()["project"]["design_profile"]["bar_race_top_n"] == 7
    assert (
        design.json()["project"]["design_profile"]["series_styles"][
            created["selected_series"][0]["source"]
        ]["display_name"]
        == "OpenAI Labs"
    )

    stale = client.put(
        f"/v1/projects/{project_id}/chart",
        json={"expected_revision": revision - 1, "chart_type": "line"},
    )
    assert stale.status_code == 409
    assert stale.json()["code"] == "project_revision_conflict"

    invalid_override = client.put(
        f"/v1/projects/{project_id}/text-generations/0",
        json={
            "expected_revision": revision,
            "generated_text": {**generated_text, "title": "Imagined 999 causes"},
        },
    )
    assert invalid_override.status_code == 422
    assert invalid_override.json()["code"] == "validation_failed"


def test_manual_highlight_reorder_delete_research_and_series_selection(
    tmp_path: Path,
) -> None:
    client = _client(tmp_path)
    project_id, revision, project = _created_project(client)
    series = project["selected_series"][0]

    manual = client.post(
        f"/v1/projects/{project_id}/highlights",
        json={
            "expected_revision": revision,
            "highlight_id": "manual",
            "series_id": series["source"],
            "start_timestamp": series["points"][0]["timestamp"],
            "end_timestamp": series["points"][-1]["timestamp"],
        },
    )
    assert manual.status_code == 201
    revision = manual.json()["revision"]

    research = client.post(
        f"/v1/projects/{project_id}/research",
        json={
            "expected_revision": revision,
            "highlight_id": "manual",
            "title": "A model release",
            "source": "Example News",
            "source_url": "https://example.com/release",
            "publication_date": "2026-02-01",
            "summary": "A release occurred during the selected timeframe.",
            "confidence": 0.8,
            "relationship": "occurred_during",
        },
    )
    assert research.status_code == 200
    revision = research.json()["revision"]

    legacy_research_text = client.post(
        f"/v1/projects/{project_id}/text-generations",
        json={"expected_revision": revision, "mode": "research"},
    )
    assert legacy_research_text.status_code == 422

    story_text = client.post(
        f"/v1/projects/{project_id}/text-generations",
        json={"expected_revision": revision, "mode": "story"},
    )
    assert story_text.status_code == 422
    context = client.put(
        f"/v1/projects/{project_id}/ai-context",
        json={
            "expected_revision": revision,
            "ai_context": "AI model market shares",
        },
    )
    assert context.status_code == 200
    revision = context.json()["revision"]
    story_text = client.post(
        f"/v1/projects/{project_id}/text-generations",
        json={"expected_revision": revision, "mode": "story"},
    )
    assert story_text.status_code == 200
    revision = story_text.json()["revision"]

    ordered = client.put(
        f"/v1/projects/{project_id}/highlights:order",
        json={"expected_revision": revision, "highlight_ids": ["manual"]},
    )
    assert ordered.status_code == 200
    revision = ordered.json()["revision"]

    deleted = client.request(
        "DELETE",
        f"/v1/projects/{project_id}/highlights/manual",
        json={"expected_revision": revision},
    )
    assert deleted.status_code == 200
    revision = deleted.json()["revision"]

    selected = client.put(
        f"/v1/projects/{project_id}/series",
        json={"expected_revision": revision, "series_ids": [series["source"]]},
    )
    assert selected.status_code == 200
    assert len(selected.json()["project"]["selected_series"]) == 1
    assert selected.json()["project"]["chart_spec"] is None


def test_premium_research_discovery_and_selection_are_independent(
    tmp_path: Path,
) -> None:
    client = _premium_client(tmp_path)
    project_id, revision, _ = _created_project(client)

    capability = client.get(f"/v1/projects/{project_id}/research-highlights")
    assert capability.status_code == 200
    assert capability.json()["capability"]["enabled"] is True

    discovered = client.post(
        f"/v1/projects/{project_id}/research-highlights:discover",
        json={"expected_revision": revision, "scope": "timeframe"},
    )
    assert discovered.status_code == 422
    assert "What is this data about" in discovered.json()["detail"]

    context = client.put(
        f"/v1/projects/{project_id}/ai-context",
        json={
            "expected_revision": revision,
            "ai_context": "AI model market shares",
        },
    )
    assert context.status_code == 200
    revision = context.json()["revision"]
    discovered = client.post(
        f"/v1/projects/{project_id}/research-highlights:discover",
        json={"expected_revision": revision, "scope": "timeframe"},
    )
    assert discovered.status_code == 200
    revision = discovered.json()["revision"]
    event = discovered.json()["project"]["research_highlights"][0]
    assert event["selected"] is False
    assert event["primary_source_id"] == "source_report"
    assert event["event_evidence_source_id"] == "source_report"
    assert event["date_evidence_source_id"] == "source_report"
    assert event["citations"][0]["id"] == "source_report"
    assert discovered.json()["project"]["highlights"] == []

    selected = client.patch(
        f"/v1/projects/{project_id}/research-highlights/{event['id']}",
        json={"expected_revision": revision, "selected": True},
    )
    assert selected.status_code == 200
    payload = selected.json()["project"]
    assert payload["research_highlights"][0]["selected"] is True
    assert payload["highlights"] == []
    assert payload["highlight_timeline"][0]["highlight_id"] == event["id"]


def test_oversized_research_provider_error_returns_bounded_diagnostic(
    tmp_path: Path,
) -> None:
    client = _premium_client(
        tmp_path, research_provider=OversizedFailureResearchProvider()
    )
    project_id, revision, _ = _created_project(client)
    context = client.put(
        f"/v1/projects/{project_id}/ai-context",
        json={
            "expected_revision": revision,
            "ai_context": "AI model market shares",
        },
    )
    assert context.status_code == 200

    discovered = client.post(
        f"/v1/projects/{project_id}/research-highlights:discover",
        json={"expected_revision": context.json()["revision"], "scope": "timeframe"},
    )

    assert discovered.status_code == 502
    assert discovered.json()["code"] == "ai_generation_failed"
    assert "Your saved events were kept" in discovered.json()["detail"]
    assert "provider schema error" not in discovered.text
    unchanged = client.get(f"/v1/projects/{project_id}")
    assert unchanged.json()["revision"] == context.json()["revision"]


def test_ai_context_is_saved_reused_edited_and_removed_project_wide(
    tmp_path: Path,
) -> None:
    provider = FakeTitleProvider()
    client = _client(tmp_path, text_provider=provider)
    project_id, revision, created = _created_project(client)
    assert created["ai_context"] is None

    selected = client.post(
        f"/v1/projects/{project_id}/highlights:select-detected",
        json={"expected_revision": revision, "rank": 1, "highlight_id": "ai-title"},
    )
    assert selected.status_code == 200
    revision = selected.json()["revision"]
    missing = client.post(
        f"/v1/projects/{project_id}/story-moments/ai-title/copy:generate-ai",
        json={"expected_revision": revision},
    )
    assert missing.status_code == 422
    assert "What is this data about" in missing.json()["detail"]

    saved = client.put(
        f"/v1/projects/{project_id}/ai-context",
        json={
            "expected_revision": revision,
            "ai_context": "  Bitcoin price in USD  ",
        },
    )
    assert saved.status_code == 200
    assert saved.json()["project"]["ai_context"] == "Bitcoin price in USD"
    revision = saved.json()["revision"]

    generated = client.post(
        f"/v1/projects/{project_id}/story-moments/ai-title/copy:generate-ai",
        json={"expected_revision": revision},
    )
    assert generated.status_code == 200
    assert provider.contexts[0].ai_context == "Bitcoin price in USD"
    assert "csv_multi_wide.csv" not in provider.contexts[0].ai_context
    revision = generated.json()["revision"]

    edited = client.put(
        f"/v1/projects/{project_id}/ai-context",
        json={"expected_revision": revision, "ai_context": "Bitcoin market price"},
    )
    assert edited.status_code == 200
    assert edited.json()["project"]["ai_context"] == "Bitcoin market price"
    removed = client.put(
        f"/v1/projects/{project_id}/ai-context",
        json={"expected_revision": edited.json()["revision"], "ai_context": None},
    )
    assert removed.status_code == 200
    assert removed.json()["project"]["ai_context"] is None


def test_title_and_research_share_the_same_confirmed_ai_context(
    tmp_path: Path,
) -> None:
    title_provider = FakeTitleProvider()
    research_provider = RecordingResearchProvider()
    client = _premium_client(
        tmp_path,
        text_provider=title_provider,
        research_provider=research_provider,
    )
    project_id, revision, _ = _created_project(client)
    selected = client.post(
        f"/v1/projects/{project_id}/highlights:select-detected",
        json={"expected_revision": revision, "rank": 1, "highlight_id": "shared"},
    )
    assert selected.status_code == 200
    revision = selected.json()["revision"]

    missing_title = client.post(
        f"/v1/projects/{project_id}/story-moments/shared/copy:generate-ai",
        json={"expected_revision": revision},
    )
    missing_research = client.post(
        f"/v1/projects/{project_id}/research-highlights:discover",
        json={"expected_revision": revision, "scope": "timeframe"},
    )
    assert missing_title.status_code == 422
    assert missing_research.status_code == 422
    assert "What is this data about" in missing_title.json()["detail"]
    assert "What is this data about" in missing_research.json()["detail"]

    saved = client.put(
        f"/v1/projects/{project_id}/ai-context",
        json={
            "expected_revision": revision,
            "ai_context": "US consumer price index",
        },
    )
    revision = saved.json()["revision"]
    generated = client.post(
        f"/v1/projects/{project_id}/story-moments/shared/copy:generate-ai",
        json={"expected_revision": revision},
    )
    assert generated.status_code == 200
    revision = generated.json()["revision"]
    discovered = client.post(
        f"/v1/projects/{project_id}/research-highlights:discover",
        json={"expected_revision": revision, "scope": "timeframe"},
    )
    assert discovered.status_code == 200
    revision = discovered.json()["revision"]
    assert title_provider.contexts[-1].ai_context == "US consumer price index"
    assert research_provider.contexts[-1].ai_context == "US consumer price index"
    assert "csv_multi_wide.csv" not in title_provider.contexts[-1].ai_context
    assert "csv_multi_wide.csv" not in research_provider.contexts[-1].ai_context

    edited = client.put(
        f"/v1/projects/{project_id}/ai-context",
        json={
            "expected_revision": revision,
            "ai_context": "US headline consumer price index",
        },
    )
    revision = edited.json()["revision"]
    regenerated = client.post(
        f"/v1/projects/{project_id}/story-moments/shared/copy:generate-ai",
        json={"expected_revision": revision},
    )
    revision = regenerated.json()["revision"]
    rediscovered = client.post(
        f"/v1/projects/{project_id}/research-highlights:discover",
        json={"expected_revision": revision, "scope": "timeframe"},
    )
    assert rediscovered.status_code == 200
    assert title_provider.contexts[-1].ai_context == (
        "US headline consumer price index"
    )
    assert research_provider.contexts[-1].ai_context == (
        "US headline consumer price index"
    )


def test_research_discovery_is_locked_without_capability(tmp_path: Path) -> None:
    client = _client(tmp_path)
    project_id, revision, _ = _created_project(client)

    capability = client.get(f"/v1/projects/{project_id}/research-highlights")
    assert capability.status_code == 200
    assert capability.json()["capability"]["enabled"] is False

    response = client.post(
        f"/v1/projects/{project_id}/research-highlights:discover",
        json={"expected_revision": revision, "scope": "both"},
    )
    assert response.status_code == 403
    assert response.json()["code"] == "premium_feature_required"
