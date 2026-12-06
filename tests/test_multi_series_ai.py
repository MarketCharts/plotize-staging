"""Deterministic multi-outcome title/research regressions; no API keys required."""

import asyncio
import json
import os
from pathlib import Path

import httpx
import pytest

from datareel.models import EventInfo, MarketInfo, OutcomeInfo
from datareel.project_highlights import add_manual_highlight
from datareel.project_research import ProjectResearchError, discover_research_highlights
from datareel.project_text import generate_story_moment_ai
from datareel.project_workflow import (
    create_csv_project,
    create_polymarket_project,
    create_table_project,
    set_project_chart,
)
from datareel.research_events import AutonomousResearchResponse
from datareel.text_events import project_semantic_series_names
from datareel.text_generation import HttpJsonTextProvider, PerplexitySonarProvider

NAMES = ["JD Vance", "Alexandria Ocasio-Cortez", "Jon Ossoff", "Gavin Newsom"]
CONTEXT = "Who will win the 2028 US presidential election?"
DISPLAY_NAMES = [name.replace("-", " ") for name in NAMES]


def election_project():
    project = create_csv_project(
        path=Path(__file__).parent / "fixtures/csv_election_outcomes.csv",
        title="Presidential Election Winner 2028",
        input_format="wide",
        time_column="timestamp",
        category_column=None,
        value_columns=[
            f"Will {name} win the 2028 US Presidential Election? Yes" for name in NAMES
        ],
        series_labels=None,
        unit="probability",
    )
    return set_project_chart(project, "line").model_copy(update={"ai_context": CONTEXT})


@pytest.mark.parametrize("index", range(4))
def test_selected_outcome_names_and_facts_reach_real_request_adapter(index):
    project = election_project()
    series = project.selected_series[index]
    project = add_manual_highlight(
        project,
        series_id=series.source,
        start_timestamp=series.points[0].timestamp,
        end_timestamp=series.points[-1].timestamp,
        highlight_id="selected",
    )
    original = project.highlights[0].active_copy

    def handle(request):
        payload = json.loads(request.content)
        assert payload["max_tokens"] >= 1024
        context = json.loads(payload["messages"][1]["content"])["context"]
        assert context["ai_context"] == CONTEXT
        assert context["current_event"]["series_label"] == DISPLAY_NAMES[index]
        assert context["chart_context"]["series_labels"] == DISPLAY_NAMES
        assert context["approved_formatted_facts"]["start_date"] == "2026-01-01"
        assert context["approved_formatted_facts"]["end_date"] == "2026-02-01"
        assert (
            str(round(series.points[-1].value * 100))
            in context["approved_formatted_facts"]["end_value"]
        )
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "recommended_option_id": "a",
                                    "options": [
                                        {
                                            "id": "a",
                                            "text": f"{NAMES[index]} odds shift",
                                            "style": "neutral",
                                        },
                                        {
                                            "id": "b",
                                            "text": (
                                                "{{series_label}} moves "
                                                "{{signed_change}}"
                                            ),
                                            "style": "precise",
                                        },
                                        {
                                            "id": "c",
                                            "text": (
                                                "{{series_label}} finishes "
                                                "at {{end_value}}"
                                            ),
                                            "style": "factual",
                                        },
                                    ],
                                }
                            )
                        }
                    }
                ]
            },
        )

    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        provider = HttpJsonTextProvider(
            endpoint="https://provider.example/chat",
            api_key="test",
            model_id=f"election-{index}",
            client=client,
        )
        result = generate_story_moment_ai(
            project, story_moment_id="selected", provider=provider
        )
    assert result.highlights[0].active_copy == original
    assert any(
        option.text == f"{NAMES[index]} odds shift"
        for option in result.highlights[0].ai_copy_options
    )
    assert all(
        "polymarket:" not in option.text and "csv:" not in option.text
        for option in result.highlights[0].ai_copy_options
    )
    assert [item.points for item in project.selected_series] == [
        item.points for item in result.selected_series
    ]


class ResearchMock:
    provider_id = "mock"
    model_id = "mock"

    def __init__(self, error=None):
        self.error = error

    def research(self, request, **kwargs):
        assert request.ai_context == CONTEXT
        assert request.series_labels == DISPLAY_NAMES
        if self.error:
            raise self.error
        return AutonomousResearchResponse(events=[])


@pytest.mark.parametrize("source", ["wide", "long", "polymarket"])
def test_all_temporal_sources_share_semantic_outcomes(source):
    project = election_project()
    if source == "long":
        text = "timestamp,category,value\n" + "\n".join(
            f"{point.timestamp.isoformat()},{series.label},{point.value}"
            for series in project.selected_series
            for point in series.points
        )
        project = create_table_project(
            text=text,
            locator="pasted table",
            title="Outcomes",
            input_format="long",
            time_column="timestamp",
            category_column="category",
            value_columns=["value"],
            series_labels=None,
            unit="probability",
        )
    if source == "polymarket":
        original = project

        class Connector:
            async def resolve_event(self, slug):
                return EventInfo(
                    title="Presidential Election Winner 2028",
                    slug=slug,
                    markets=[
                        MarketInfo(
                            title=f"Will {name} win the 2028 US Presidential Election?",
                            slug=f"candidate-{index}",
                            outcomes=[OutcomeInfo(label="Yes", token_id=str(index))],
                        )
                        for index, name in enumerate(NAMES)
                    ],
                )

            async def fetch_price_history(self, *, token_id, **kwargs):
                return original.selected_series[int(token_id)]

        project = asyncio.run(
            create_polymarket_project(
                url="https://polymarket.com/event/presidential-election-winner-2028",
                title="Election",
                start=project.selected_series[0].points[0].timestamp,
                end=project.selected_series[0].points[-1].timestamp,
                markets="all",
                outcome="yes",
                client=Connector(),
            )
        )
    project = project.model_copy(update={"ai_context": CONTEXT})
    assert list(project_semantic_series_names(project).values()) == DISPLAY_NAMES
    result = discover_research_highlights(project, provider=ResearchMock())
    assert result.ai_context == CONTEXT


def test_research_keeps_valid_events_when_one_structured_sibling_is_invalid():
    project = election_project()

    def handler(request):
        from agent_response import agent_response

        payload = json.loads(request.content)
        context = json.loads(payload["input"])
        assert context["ai_context"] == CONTEXT
        assert context["series_labels"] == DISPLAY_NAMES
        assert context["allowed_event_range"] == {
            "start": "2026-01-01",
            "end": "2026-02-01",
        }
        url = "https://example.com/presidential-debate-announcement"
        return httpx.Response(
            200,
            json=agent_response(
                {
                    "events": [
                        {
                            "start_date": "2026-01-14",
                            "end_date": "2026-01-14",
                            "title": (
                                "National party announces presidential debate schedule"
                            ),
                            "primary_source": {"name": "Example News", "url": url},
                            "supporting_sources": [],
                        },
                        {"title": "Incomplete event"},
                    ]
                },
                [url],
            ),
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        provider = PerplexitySonarProvider(api_key="test", client=client)
        result = discover_research_highlights(project, provider=provider)
        assert len(result.research_highlights) == 1
        assert "debate" in result.research_highlights[0].headline
        assert result.research_rejections

        class Broken:
            provider_id = "broken"
            model_id = "broken"

            def research(self, *args, **kwargs):
                raise TimeoutError("private detail")

        with pytest.raises(ProjectResearchError):
            discover_research_highlights(result, provider=Broken(), refresh=True)
        assert len(result.research_highlights) == 1
        empty = discover_research_highlights(
            result, provider=ResearchMock(), refresh=True
        )
        assert empty.research_highlights == result.research_highlights


@pytest.mark.parametrize(
    "error",
    [
        ValueError("malformed secret-token"),
        TimeoutError("secret-token"),
        httpx.ReadTimeout("secret-token"),
    ],
)
def test_research_provider_failures_are_not_successful_empty_results(error):
    project = election_project()
    with pytest.raises(ProjectResearchError, match="saved events were kept") as exc:
        discover_research_highlights(project, provider=ResearchMock(error))
    assert "secret-token" not in str(exc.value)
    assert project.research_cache_updated_at is None


def test_valid_empty_research_is_not_provider_failure():
    result = discover_research_highlights(election_project(), provider=ResearchMock())
    assert result.research_highlights == []
    assert result.research_rejections == []
    assert result.research_cache_updated_at is not None


def test_title_rejects_other_outcome_and_keeps_valid_siblings():
    project = election_project()
    series = project.selected_series[0]
    project = add_manual_highlight(
        project,
        series_id=series.source,
        start_timestamp=series.points[0].timestamp,
        end_timestamp=series.points[-1].timestamp,
        highlight_id="selected-sibling",
    )

    class Provider:
        provider_id = "sibling-test"
        model_id = "sibling-test"

        def generate(self, *args):
            return {
                "recommended_option_id": "bad",
                "options": [
                    {
                        "id": "valid",
                        "text": "Vance odds move higher",
                        "style": "neutral",
                    },
                    {
                        "id": "wrong",
                        "text": "Gavin Newsom odds move higher",
                        "style": "neutral",
                    },
                    {"id": "bad", "text": "x" * 170, "style": "neutral"},
                ],
            }

    result = generate_story_moment_ai(
        project, story_moment_id="selected-sibling", provider=Provider()
    )
    titles = [option.text for option in result.highlights[0].ai_copy_options]
    assert "Vance odds move higher" in titles
    assert not any("Newsom" in title for title in titles)
    assert result.highlights[0].active_copy == project.highlights[0].active_copy


def test_names_are_presentation_only_and_generic_not_polymarket_specific():
    project = election_project()
    original = [item.label for item in project.selected_series]
    assert list(project_semantic_series_names(project).values()) == DISPLAY_NAMES
    assert [item.label for item in project.selected_series] == original
    generic = project.model_copy(
        update={
            "selected_series": [
                s.model_copy(update={"label": f"Daily temperature in {city}"})
                for s, city in zip(
                    project.selected_series,
                    ["Paris", "Berlin", "London", "Madrid"],
                    strict=True,
                )
            ]
        }
    )
    assert list(project_semantic_series_names(generic).values()) == [
        "Paris",
        "Berlin",
        "London",
        "Madrid",
    ]


@pytest.mark.skipif(
    os.environ.get("DATAREEL_RUN_LIVE_AI_TESTS") != "1",
    reason="Optional paid provider integration",
)
def test_optional_live_election_research():
    provider = PerplexitySonarProvider.from_environment()
    if provider is None:
        pytest.skip("Research provider not configured")
    result = discover_research_highlights(election_project(), provider=provider)
    assert result.research_cache_updated_at is not None
