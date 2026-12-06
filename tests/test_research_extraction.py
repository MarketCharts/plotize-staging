"""Extraction, source ownership and bounded recovery, without paid requests."""

from __future__ import annotations

import json
from datetime import date

import httpx
import pytest
from agent_response import agent_response
from test_research_coverage import announcements, request, response, rich_events
from test_research_events import ScriptedProvider, _project

from datareel.project_research import discover_external_events
from datareel.research_events import (
    ResearchAgentResponse,
    SearchCandidate,
    adapt_research_agent_response,
    canonical_research_source_url,
    research_agent_request_payload,
)
from datareel.text_generation import PerplexityAgentProvider


def concentrated():
    items = announcements()
    for index, item in enumerate(items):
        item["assessment"].update(
            event_significance=0.8, event_category=f"category-{index}"
        )
    items[0]["supporting_sources"] = [
        {
            "name": "Independent News",
            "url": "https://independent.example.org/context",
            "source_kind": "news",
        }
    ]
    return items


def test_reported_one_independent_event_no_longer_suppresses_recovery():
    provider = ScriptedProvider(response(concentrated()))
    report = discover_external_events(
        _project(), scope="timeframe", provider=provider, request=request()
    )
    assert len(provider.calls) == 2
    assert report.metrics.recovery_call_count == 1
    assert report.metrics.dominant_primary_source_share == 1
    assert report.metrics.independently_reported_events == 1
    assert "independent reporting is a minority" in provider.calls[1][1]
    assert "available_sources" in provider.calls[1][1]
    assert all(item["title"] in provider.calls[1][1] for item in concentrated())
    assert len(report.events) == 4  # No filler when recovery adds nothing.


def test_thirty_retrieved_sources_five_candidates_recover_using_existing_material():
    primary = concentrated()
    extra = rich_events()[4:8]
    for index, item in enumerate(extra):
        item["primary_source"]["url"] = f"https://independent{index}.example.org/story"
    source_urls = [item["primary_source"]["url"] for item in primary]
    source_urls += [primary[0]["supporting_sources"][0]["url"]]
    source_urls += [item["primary_source"]["url"] for item in extra]
    source_urls += [f"https://unused{i}.example.org/story" for i in range(21)]
    assert len(source_urls) == 30
    unsupported = rich_events()[9]
    unsupported["primary_source"]["url"] = "https://unobserved.example.org/invented"
    calls = []

    def handler(req):
        payload = json.loads(req.content)
        calls.append(payload)
        data = json.loads(payload["input"])
        assert data["max_candidates"] == 24 and data["max_events"] == 12
        assert payload["max_output_tokens"] == 12000
        if len(calls) == 1:
            body = agent_response({"events": [*primary, unsupported]}, source_urls)
            body["output"][0]["queries"] = [f"search {i}" for i in range(6)]
            for source in body["output"][0]["results"]:
                source["snippet"] = "Previously retrieved reporting with event context."
        else:
            supplied = {item["url"] for item in data["available_sources"]}
            assert all(item["primary_source"]["url"] in supplied for item in extra)
            assert len(data["available_sources"]) <= 20
            assert "Do not repeat the entire original search" in payload["instructions"]
            body = agent_response({"events": [*extra, extra[0]]})
        body["usage"] = {"output_tokens": 2400, "cost": {"total_cost": 0.01}}
        return httpx.Response(200, json=body)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        report = discover_external_events(
            _project(),
            scope="timeframe",
            provider=PerplexityAgentProvider(api_key="mock", client=client),
        )
    assert len(calls) == 2
    assert report.metrics.primary_candidate_count == 5
    assert report.metrics.retrieved_source_count == 30
    assert report.metrics.candidate_yield_warning
    assert report.metrics.duplicate_removals == 1
    assert len(report.events) == 8
    assert report.metrics.selection_limit_omissions == 0
    assert report.metrics.dominant_primary_source_share < 0.75
    assert any(item.primary_source.source_kind == "news" for item in report.events)
    assert all(item.event_date.year == 2026 for item in report.events)


@pytest.mark.parametrize("exhausted,maximum", [(True, 12), (False, 4)])
def test_budget_or_sufficient_strong_results_do_not_force_recovery(exhausted, maximum):
    result = response(concentrated()).model_copy(update={"budget_exhausted": exhausted})
    provider = ScriptedProvider(result)
    report = discover_external_events(
        _project(),
        scope="timeframe",
        provider=provider,
        max_results=maximum,
        request=request().model_copy(update={"max_events": maximum}),
    )
    assert len(provider.calls) == 1
    assert len(report.events) == 4
    assert report.metrics.recovery_skipped_for_budget == exhausted


def test_low_yield_alone_does_not_force_filler_or_another_call():
    result = response(rich_events()[:4]).model_copy(
        update={
            "retrieved_sources": [
                SearchCandidate(
                    url=f"https://retrieved{i}.example.org/story",
                    title="Existing reporting",
                    source="News",
                )
                for i in range(30)
            ]
        }
    )
    provider = ScriptedProvider(result)
    report = discover_external_events(_project(), scope="timeframe", provider=provider)
    assert report.metrics.candidate_yield_warning
    assert len(provider.calls) == 1
    assert len(report.events) == 4


@pytest.mark.parametrize(
    "reference",
    [
        "https://EXAMPLE.org:443/news/report~story?id=3",
        "https://example.org/news/report%7Estory?id=3#evidence",
        "https://example.org/news/report~story?utm_source=email&id=3&utm_campaign=test",
    ],
)
def test_equivalent_observed_source_urls_preserve_the_tool_owned_citation(reference):
    observed = "https://example.org/news/report%7Estory?id=3"
    item = rich_events()[0]
    item["primary_source"]["url"] = reference
    body = agent_response({"events": [item]}, [observed])
    with httpx.Client(
        transport=httpx.MockTransport(lambda _: httpx.Response(200, json=body))
    ) as client:
        result = PerplexityAgentProvider(api_key="mock", client=client).research(
            request()
        )
    assert len(result.events) == 1 and result.parsing_rejections == []
    assert result.events[0].sources[0].url == observed


@pytest.mark.parametrize(
    "reference",
    [
        "https://example.org/news/another-story?id=3",
        "https://example.org/news/report~story?id=4",
        "https://example.org/news/report%2Fstory?id=3",
        "https://example.org:8443/news/report~story?id=3",
        "https://www.example.org/news/report~story?id=3",
        "http://example.org/news/report~story?id=3",
        "https://user:secret@example.org/news/report~story?id=3",
        "https://127.0.0.1/news/report~story?id=3",
    ],
)
def test_different_unobserved_or_unsafe_urls_are_not_citation_aliases(reference):
    item = rich_events()[0]
    item["primary_source"]["url"] = reference
    body = agent_response(
        {"events": [item]}, ["https://example.org/news/report~story?id=3"]
    )
    with httpx.Client(
        transport=httpx.MockTransport(lambda _: httpx.Response(200, json=body))
    ) as client:
        result = PerplexityAgentProvider(api_key="mock", client=client).research(
            request()
        )
    assert result.events == []
    assert "unknown source" in result.parsing_rejections[0]


@pytest.mark.parametrize(
    "own_evidence,predates", [(True, False), (False, False), (True, True)]
)
def test_primary_source_change_requires_independent_source_owned_evidence(
    own_evidence, predates
):
    item = rich_events()[1]
    item["primary_source"].update(
        name="Company Newsroom",
        source_kind="official",
        url="https://company.example.org/response",
    )
    item["supporting_sources"] = [
        {
            "name": "Independent News",
            "url": "https://news.example.org/hearing",
            "source_kind": "news",
            **(
                {
                    "event_evidence": "The court opened a competition hearing.",
                    "date_evidence": (
                        "On January 4, 2026, the court opened the hearing."
                    ),
                }
                if own_evidence
                else {}
            ),
        }
    ]
    body = agent_response(
        {"events": [item]},
        [item["primary_source"]["url"], item["supporting_sources"][0]["url"]],
    )
    for source in body["output"][0]["results"]:
        source["title"] = item["title"]
        source["date"] = (
            "2026-01-01" if predates and "news." in source["url"] else "2026-01-05"
        )
    with httpx.Client(
        transport=httpx.MockTransport(lambda _: httpx.Response(200, json=body))
    ) as client:
        report = discover_external_events(
            _project(),
            scope="timeframe",
            request=request(),
            provider=PerplexityAgentProvider(api_key="mock", client=client),
        )
    assert len(report.events) == 1
    event = report.events[0]
    expected = "news" if own_evidence and not predates else "company"
    assert f"https://{expected}.example.org" in event.primary_source.url
    assert event.primary_source_id == event.event_evidence_source_id
    assert event.primary_source_id == event.date_evidence_source_id
    assert event.event_date.isoformat() == "2026-01-04"
    assert len(event.supporting_sources) == (0 if predates else 1)


def test_more_candidates_than_final_results_are_validated_then_ranked():
    req = request().model_copy(update={"max_events": 6})
    assert research_agent_request_payload(req)["max_candidates"] == 12
    provider = ScriptedProvider(
        adapt_research_agent_response(
            ResearchAgentResponse.model_validate({"events": rich_events()}), req
        )
    )
    report = discover_external_events(
        _project(), scope="timeframe", provider=provider, request=req, max_results=6
    )
    assert len(provider.calls) == 1
    assert report.metrics.validated_before_ranking == 12
    assert report.metrics.selection_limit_omissions == 6
    assert len(report.events) == 6


def test_adapter_output_budget_exhaustion_keeps_primary_results_without_recovery():
    items = concentrated()
    urls = [item["primary_source"]["url"] for item in items]
    urls.append(items[0]["supporting_sources"][0]["url"])
    calls = []

    def handler(req):
        calls.append(req)
        body = agent_response({"events": items}, urls)
        body["usage"] = {"output_tokens": 11800}
        return httpx.Response(200, json=body)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        report = discover_external_events(
            _project(),
            scope="timeframe",
            provider=PerplexityAgentProvider(api_key="mock", client=client),
        )
    assert len(calls) == 1 and len(report.events) == 4
    assert report.metrics.recovery_skipped_for_budget
    assert report.metrics.recovery_reason == "provider_budget_exhausted"


def test_nonroot_trailing_slashes_and_content_queries_remain_distinct():
    assert (
        canonical_research_source_url("https://example.org") == "https://example.org/"
    )
    assert canonical_research_source_url(
        "https://example.org/a/"
    ) != canonical_research_source_url("https://example.org/a")
    assert canonical_research_source_url(
        "https://example.org/a?ref=1"
    ) != canonical_research_source_url("https://example.org/a?ref=2")


@pytest.mark.parametrize("refresh_date", [None, "not-a-date"])
def test_reused_source_keeps_known_publication_date_for_chronology_validation(
    refresh_date,
):
    item = rich_events()[1]
    known = SearchCandidate(
        url=item["primary_source"]["url"],
        title=item["title"],
        source="News",
        publication_date=date(2026, 1, 1),
        snippet="Earlier reporting.",
    )
    req = request().model_copy(update={"available_sources": [known]})
    body = agent_response({"events": [item]}, [known.url])
    body["output"][0]["results"][0]["date"] = refresh_date
    with httpx.Client(
        transport=httpx.MockTransport(lambda _: httpx.Response(200, json=body))
    ) as client:
        report = discover_external_events(
            _project(),
            scope="timeframe",
            request=req,
            provider=PerplexityAgentProvider(api_key="mock", client=client),
        )
    assert report.events == []
    assert any(
        item.reason == "implausible_source_chronology" for item in report.rejected
    )


def test_duplicate_selection_keeps_independent_evidence_not_newsroom_score_bias():
    official = rich_events()[1]
    official["primary_source"].update(
        source_kind="official", url="https://company.example.org/response"
    )
    independent = json.loads(json.dumps(official))
    independent["primary_source"].update(
        source_kind="news", url="https://independent.example.org/court-report"
    )
    independent["event_evidence"] = "The court opened the competition hearing."
    provider = ScriptedProvider(response([official, independent]))
    report = discover_external_events(_project(), scope="timeframe", provider=provider)
    assert len(provider.calls) == 1 and len(report.events) == 1
    event = report.events[0]
    assert event.primary_source.url == independent["primary_source"]["url"]
    assert event.evidence == independent["event_evidence"]
    assert event.event_evidence_source_id == event.primary_source_id
    assert event.event_date.isoformat() == "2026-01-04"
    assert any(
        item.url == official["primary_source"]["url"]
        for item in event.supporting_sources
    )


def test_fetched_page_text_and_publication_date_are_retained_for_recovery():
    item = rich_events()[1]
    url = item["primary_source"]["url"]
    body = agent_response({"events": [item]})
    body["output"][0] = {
        "type": "fetch_url_results", "contents": [{
            "url": url, "title": item["title"], "date": "2026-01-05",
            "text": "The court opened a competition hearing on January 4.",
        }],
    }
    with httpx.Client(
        transport=httpx.MockTransport(lambda _: httpx.Response(200, json=body))
    ) as client:
        provider = PerplexityAgentProvider(api_key="mock", client=client)
        result = provider.research(request())
    assert result.retrieved_sources[0].publication_date == date(2026, 1, 5)
    assert result.retrieved_sources[0].snippet.startswith("The court opened")
