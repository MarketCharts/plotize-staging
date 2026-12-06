"""Source coverage and editorial importance, without live or paid services."""

from __future__ import annotations

import json
from datetime import date

import httpx
import pytest
from agent_response import agent_response, research_choice_response
from test_research_events import ScriptedProvider, _project

from datareel.api.logging import JsonFormatter
from datareel.api.schemas import ResearchDiscoveryRequest
from datareel.project import ProjectSpec
from datareel.project_research import (
    discover_external_events,
    discover_research_highlights,
)
from datareel.research_events import (
    AutonomousResearchRequest,
    ResearchAgentResponse,
    adapt_research_agent_response,
    autonomous_research_instructions,
)
from datareel.text_generation import PerplexityAgentProvider


def rich_events():
    return research_choice_response()["events"]


def request(topic="NVIDIA share price"):
    return AutonomousResearchRequest(
        ai_context=topic,
        allowed_start=date(2026, 1, 1),
        allowed_end=date(2026, 2, 1),
        max_events=8,
        mode="timeframe",
    )


def event(
    title,
    day,
    *,
    host="newsroom.example.com",
    kind="official",
    category="partnership",
    significance=0.3,
    prominence=0,
):
    return {
        "start_date": f"2026-01-{day:02d}",
        "end_date": f"2026-01-{day:02d}",
        "title": title,
        "primary_source": {
            "name": "Company Newsroom" if kind == "official" else "Independent News",
            "url": f"https://{host}/event-{day}",
            "source_kind": kind,
        },
        "supporting_sources": [],
        "assessment": {
            "topic_relevance": 0.95,
            "event_significance": significance,
            "event_specificity": 0.9,
            "news_prominence": prominence,
            "event_category": category,
        },
        "event_evidence": f"{title}. This development was confirmed.",
        "date_evidence": f"On January {day}, 2026, {title}.",
    }


def response(events, req=None):
    return adapt_research_agent_response(
        ResearchAgentResponse.model_validate({"events": events}),
        req or request(),
    )


def announcements():
    # Synthetic evidence fixtures, not claims that these events happened on these dates.
    return [
        event(title, day, host="newsroom.nvidia.com")
        for day, title in [
            (4, "NVIDIA announces telecom AI partnerships"),
            (10, "NVIDIA announces Rebellions partnership"),
            (17, "NVIDIA announces DSX POD platform"),
            (24, "Oracle expands NVIDIA cloud infrastructure"),
        ]
    ]


def test_one_month_newsroom_bias_gets_one_targeted_recovery(caplog):
    primary = response(announcements())
    major = event(
        "Report alleges NVIDIA leadership misconduct",
        20,
        host="independent.example.org",
        kind="news",
        category="investigation",
        significance=0.98,
        prominence=0.85,
    )
    provider = ScriptedProvider(primary, response([major]))
    with caplog.at_level("INFO", logger="datareel.project_research"):
        project = discover_research_highlights(
            _project().model_copy(update={"ai_context": request().ai_context}),
            scope="timeframe",
            provider=provider,
        )
    assert len(provider.calls) == 2
    feedback = provider.calls[1][1]
    assert "no independent reporting" in feedback
    assert "infer missing" in feedback and "ai_context" in feedback
    assert "independent news coverage" in feedback
    assert all(item["title"] in feedback for item in announcements())
    assert project.research_highlights[0].headline == major["title"]
    assert "alleges" in project.research_highlights[0].headline
    assert len(project.research_highlights) == 5
    assert project.research_highlights[0].score_components["news_prominence"] == 0.85
    log = next(
        record for record in caplog.records if record.message == "research_discovery"
    )
    diagnostics = json.loads(JsonFormatter().format(log))
    assert diagnostics["research_call_count"] == 2
    assert diagnostics["recovery_call_count"] == 1
    assert diagnostics["validated_event_count"] == 5
    assert diagnostics["distinct_source_organizations"] == 2
    assert diagnostics["dominant_source_share"] == 0.8
    assert diagnostics["independently_reported_events"] == 1


def test_concentration_is_a_warning_not_a_quota_or_discard_rule():
    provider = ScriptedProvider(response(announcements()))
    report = discover_external_events(
        _project(),
        scope="timeframe",
        provider=provider,
        request=request(),
    )
    assert len(provider.calls) == 2
    assert len(report.events) == 4
    assert report.metrics.coverage_warning
    assert report.metrics.dominant_source_share == 1
    assert report.metrics.independently_reported_events == 0
    assert report.metrics.duplicate_removals == 4


def test_strong_independent_and_official_results_need_only_one_call():
    items = [
        event(
            "Regulator approves AI safety law",
            8,
            host="authority.gov",
            kind="government",
            category="law",
            significance=0.95,
        ),
        event(
            "University publishes AI safety trial",
            18,
            host="science.example.org",
            kind="news",
            category="science",
            significance=0.9,
            prominence=0.8,
        ),
        event(
            "Company launches accessible AI model",
            28,
            category="launch",
            significance=0.8,
        ),
    ]
    provider = ScriptedProvider(response(items))
    report = discover_external_events(
        _project(),
        scope="timeframe",
        provider=provider,
        request=request(),
    )
    assert len(provider.calls) == 1
    assert len(report.events) == 3
    assert report.metrics.distinct_event_categories == 3
    assert report.metrics.coverage_warning is None
    assert report.metrics.temporal_span_fraction == pytest.approx(20 / 31)


@pytest.mark.parametrize(
    "topic,title",
    [
        ("Bitcoin price in USD", "Government approves Bitcoin custody law"),
        ("US consumer price index", "Government approves energy relief law"),
        ("AI industry developments", "University launches open AI safety trial"),
        ("Political polling", "Court orders candidate eligibility hearing"),
        ("World Cup winner probabilities", "Federation announces tournament draw"),
    ],
)
def test_topics_use_the_same_broad_discovery_and_verification_rules(topic, title):
    req = request(topic)
    prompt = " ".join(autonomous_research_instructions(request=req).split())
    assert topic in prompt
    assert "independent news coverage" in prompt
    assert "primary/official sources" in prompt
    assert "not a quota" in prompt
    assert "knowledge only to form search hypotheses" in prompt
    assert "not separate required research topics" in prompt
    assert "do not need to correspond" in prompt
    assert "source_kind" in prompt and "event_significance" in prompt
    assert "NOT article counts" in prompt
    provider = ScriptedProvider(response([event(title, 15)], req))
    project = _project().model_copy(
        update={"movement_candidates": [], "highlights": []}
    )
    report = discover_external_events(
        project,
        scope="timeframe",
        provider=provider,
        request=req,
    )
    assert len(provider.calls) == 1  # One strong specialized source is acceptable.
    assert len(report.events) == 1
    assert not report.events[0].nearby_movement_ids


def test_prominence_cannot_be_manufactured_from_many_press_releases():
    official = event("Company announces routine AI partnership", 10, prominence=1)
    official["supporting_sources"] = [
        {
            "name": "Syndicated Press Release",
            "url": f"https://wire.example.org/{i}",
            "source_kind": "official",
        }
        for i in range(8)
    ]
    provider = ScriptedProvider(response([official]))
    report = discover_external_events(
        _project(),
        scope="timeframe",
        provider=provider,
        request=request(),
    )
    assert report.events[0].score.news_prominence == 0
    assert report.metrics.independently_reported_events == 0


def test_event_evidence_and_date_are_not_fabricated_from_assessment():
    invalid = event("Government passes AI transparency law", 15)
    invalid["date_evidence"] = "The vote occurred on January 16, 2026."
    provider = ScriptedProvider(response([invalid]))
    report = discover_external_events(
        _project(),
        scope="timeframe",
        provider=provider,
        request=request(),
    )
    assert not report.events
    assert all(item.reason == "unsupported_event_claim" for item in report.rejected)


def test_shared_publisher_subdomains_do_not_inflate_diversity():
    items = [
        event(f"Organization announces AI trial {day}", day, host=host)
        for day, host in [
            (4, "www.example.com"),
            (10, "newsroom.example.com"),
            (24, "ir.example.com"),
        ]
    ]
    report = discover_external_events(
        _project(),
        scope="timeframe",
        provider=ScriptedProvider(response(items)),
        request=request(),
    )
    assert report.metrics.distinct_source_organizations == 1
    assert report.metrics.dominant_source_share == 1


def test_failed_recovery_keeps_verified_events_and_never_attempts_a_third_call():
    provider = ScriptedProvider(response(announcements()), httpx.ReadTimeout("timeout"))
    report = discover_external_events(
        _project(),
        scope="timeframe",
        provider=provider,
        request=request(),
    )
    assert len(provider.calls) == 2
    assert len(report.events) == 4
    assert report.metrics.recovery_call_count == 1
    assert not report.provider_failed


def test_recovery_merges_same_event_sources_despite_reused_local_source_ids():
    original = announcements()
    independent = event(
        original[0]["title"],
        4,
        host="independent.example.org",
        kind="news",
        significance=0.3,
        prominence=0.7,
    )
    report = discover_external_events(
        _project(),
        scope="timeframe",
        provider=ScriptedProvider(response(original), response([independent])),
        request=request(),
    )
    same_event = next(item for item in report.events if item.event_date.day == 4)
    sources = [same_event.primary_source, *same_event.supporting_sources]
    assert len(sources) == 2
    assert len({source.source_id for source in sources}) == 2
    assert same_event.event_evidence_source_id == same_event.primary_source_id
    assert same_event.date_evidence_source_id == same_event.primary_source_id
    assert report.metrics.independently_reported_events == 1


def test_narrow_weak_independent_results_trigger_targeted_coverage_not_source_quota():
    items = [
        event(
            f"Lab announces AI workshop {day}",
            day,
            kind="news",
            host=f"reporting{day}.example.org",
            category="workshop",
            significance=0.2,
        )
        for day in (4, 14, 24)
    ]
    provider = ScriptedProvider(response(items))
    report = discover_external_events(
        _project(),
        scope="timeframe",
        provider=provider,
        request=request(),
    )
    assert len(provider.calls) == 2
    assert "low assessed significance" in provider.calls[1][1]
    assert len(report.events) == 3


def test_syndicated_duplicates_do_not_increase_score_or_distinct_event_count():
    item = event(
        "Regulator approves AI transparency law",
        14,
        host="authority.gov",
        kind="government",
        significance=0.9,
    )
    duplicate = json.loads(json.dumps(item))
    duplicate["primary_source"]["url"] = "https://reprint.example.org/story"
    single = discover_external_events(
        _project(),
        scope="timeframe",
        provider=ScriptedProvider(response([item])),
        request=request(),
    )
    many = discover_external_events(
        _project(),
        scope="timeframe",
        provider=ScriptedProvider(response([item, duplicate, duplicate])),
        request=request(),
    )
    assert len(many.events) == 1
    assert many.metrics.validated_event_count == 1
    assert many.metrics.duplicate_removals == 2
    assert many.events[0].score == single.events[0].score


@pytest.mark.parametrize("qualified", [True, False])
def test_allegations_must_remain_qualified_after_tool_metadata_is_applied(qualified):
    title = "Report alleges company leadership misconduct"
    item = event(
        title if qualified else "Company leadership committed misconduct",
        20,
        kind="news",
        host="news.example.org",
        significance=0.9,
    )
    body = agent_response({"events": [item]}, [item["primary_source"]["url"]])
    body["output"][0]["results"][0]["title"] = title
    with httpx.Client(
        transport=httpx.MockTransport(lambda _: httpx.Response(200, json=body))
    ) as client:
        provider = PerplexityAgentProvider(api_key="mock", client=client)
        report = discover_external_events(
            _project(),
            scope="timeframe",
            provider=provider,
            request=request(),
        )
    assert bool(report.events) == qualified
    if not qualified:
        assert "allegation" in report.rejected[0].explanation


def test_cache_survives_reload_with_scores_and_no_repeated_search():
    provider = ScriptedProvider(response(announcements()))
    project = discover_research_highlights(
        _project().model_copy(update={"ai_context": request().ai_context}),
        provider=provider,
        scope="timeframe",
    )
    reloaded = ProjectSpec.model_validate_json(project.model_dump_json())
    cached = discover_research_highlights(
        reloaded, provider=provider, scope="timeframe"
    )
    assert len(provider.calls) == 2  # Primary + one coverage recovery, then zero.
    assert cached == reloaded


def test_real_adapter_receives_and_preserves_assessment_and_evidence(caplog):
    item = event(
        "Report alleges NVIDIA leadership misconduct",
        20,
        kind="news",
        host="news.example.org",
        significance=0.96,
        category="investigation",
        prominence=0.8,
    )
    calls = []

    def handler(req):
        payload = json.loads(req.content)
        calls.append(payload)
        assert payload["preset"] == "low"
        assert payload["max_output_tokens"] == 8000
        assert (
            not {"search_domain_filter", "model", "reasoning_effort"} & payload.keys()
        )
        schema = payload["response_format"]["json_schema"]["schema"]
        assert "assessment" in schema["$defs"]["ResearchAgentEvent"]["required"]
        body = agent_response({"events": [item]}, [item["primary_source"]["url"]])
        body["usage"] = {"total_tokens": 120, "cost": {"total_cost": 0.01}}
        return httpx.Response(200, json=body)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        with caplog.at_level("INFO", logger="datareel.text_generation"):
            provider = PerplexityAgentProvider(api_key="DO-NOT-LOG", client=client)
            result = provider.research(request())
    assert len(calls) == 1
    assert result.events[0].historical_significance == 0.96
    assert result.events[0].event_evidence.text == item["event_evidence"]
    assert result.events[0].date_evidence.text == item["date_evidence"]
    assert result.events[0].sources[0].source_kind == "news"
    assert "DO-NOT-LOG" not in caplog.text
    logs = [json.loads(JsonFormatter().format(record)) for record in caplog.records]
    assert any(log.get("discovered_source_count") == 1 for log in logs)
    assert any(
        log.get("research_usage", {}).get("cost", {}).get("total_cost") == 0.01
        for log in logs
    )


def test_twelve_choices_are_default_without_a_call_per_event():
    assert ResearchDiscoveryRequest(expected_revision=1).max_results == 12
    provider = ScriptedProvider(response(rich_events()))
    project = discover_research_highlights(_project(), provider=provider)
    assert len(project.research_highlights) == 12
    assert len(provider.calls) == 1
    assert provider.calls[0][0].max_events == 12
    assert project.research_highlights[0].headline == "Court opens competition hearing"
    assert project.research_highlights[0].significance == 0.96
    reloaded = ProjectSpec.model_validate_json(project.model_dump_json())
    assert discover_research_highlights(reloaded, provider=provider) == reloaded
    assert len(provider.calls) == 1


def test_diagnostics_distinguish_validation_dedupe_and_selection_limit(caplog):
    items = rich_events()
    invalid = event("Regulator announces future law", 30)
    invalid["start_date"] = invalid["end_date"] = "2027-01-30"
    provider = ScriptedProvider(response([*items, items[0], invalid]))
    with caplog.at_level("INFO", logger="datareel.project_research"):
        report = discover_external_events(
            _project(), scope="timeframe", provider=provider, max_results=10
        )
    assert report.metrics.events_returned == 14
    assert report.metrics.validated_before_ranking == 12
    assert report.metrics.duplicate_removals == 1
    assert report.metrics.selection_limit_omissions == 2
    assert report.metrics.rejection_reasons == {"outside_date_range": 1}
    logs = [json.loads(JsonFormatter().format(record)) for record in caplog.records]
    decisions = [log for log in logs if log["message"] == "research_event_selection"]
    assert len(decisions) == 12
    assert sum(log["reason"] == "result_limit" for log in decisions) == 2
    assert all(log["event_id"].startswith("research-") for log in decisions)


def test_four_strong_events_are_not_padded_or_retried():
    provider = ScriptedProvider(response(rich_events()[:4]))
    report = discover_external_events(_project(), scope="timeframe", provider=provider)
    assert len(report.events) == 4
    assert len(provider.calls) == 1


@pytest.mark.parametrize("count,budget", [(4, 8000), (12, 12000), (20, 16000)])
def test_budget_scales_with_result_limit_and_parses_twelve_choices(
    count, budget, caplog
):
    items = rich_events()[:count]
    calls = []

    def handler(req):
        payload = json.loads(req.content)
        calls.append(payload)
        assert payload["max_output_tokens"] == budget
        assert payload["preset"] == "low"
        assert json.loads(payload["input"])["max_events"] == count
        body = agent_response(
            {"events": items}, [item["primary_source"]["url"] for item in items]
        )
        body["output"][0]["queries"] = ["private topic search", "independent reports"]
        body["max_steps"] = 6
        body["usage"] = {"output_tokens": 7900, "cost": {"total_cost": 0.03}}
        return httpx.Response(200, json=body)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        with caplog.at_level("INFO", logger="datareel.text_generation"):
            provider = PerplexityAgentProvider(api_key="DO-NOT-LOG", client=client)
            result = provider.research(
                request().model_copy(update={"max_events": count})
            )
    assert len(calls) == 1 and len(result.events) == len(items)
    logs = [json.loads(JsonFormatter().format(record)) for record in caplog.records]
    diagnostic = next(log for log in logs if "output_token_budget" in log)
    assert diagnostic["search_query_count"] == 2
    assert len(diagnostic["search_query_fingerprints"]) == 2
    assert diagnostic["search_step_limit"] == 6
    extraction = next(log for log in logs if "extracted_event_count" in log)
    assert extraction["extracted_event_count"] == len(items)
    assert extraction["parsed_event_count"] == len(items)
    assert extraction["parse_reject_count"] == 0
    assert "private topic search" not in caplog.text
    assert "DO-NOT-LOG" not in caplog.text


def test_fetch_url_contents_is_valid_source_evidence_not_an_unknown_url():
    item = rich_events()[0]
    body = agent_response({"events": [item]})
    body["output"][0] = {"type": "fetch_url_results", "contents": [{
        "url": item["primary_source"]["url"],
        "title": item["title"], "date": item["start_date"],
        "snippet": item["event_evidence"],
    }]}
    with httpx.Client(
        transport=httpx.MockTransport(lambda _: httpx.Response(200, json=body))
    ) as client:
        provider = PerplexityAgentProvider(api_key="mock", client=client)
        result = provider.research(request())
    assert len(result.events) == 1
    assert result.parsing_rejections == []


def test_output_limit_is_diagnosed_and_not_blindly_retried(caplog):
    calls = []

    def handler(req):
        calls.append(req)
        return httpx.Response(200, json={
            "status": "incomplete", "output": [],
            "incomplete_details": {"reason": "max_output_tokens"},
            "usage": {"output_tokens": 12000},
        })

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        with caplog.at_level("INFO", logger="datareel.text_generation"):
            report = discover_external_events(
                _project(), scope="timeframe",
                provider=PerplexityAgentProvider(api_key="mock", client=client),
            )
    assert report.provider_failed and len(calls) == 1
    logs = [json.loads(JsonFormatter().format(record)) for record in caplog.records]
    assert any(log.get("response_limit_reason") == "max_output_tokens" for log in logs)


def test_untrusted_diagnostic_metadata_does_not_discard_good_events():
    item = rich_events()[0]
    body = agent_response({"events": [item]}, [item["primary_source"]["url"]])
    body["incomplete_details"] = {"reason": {"unexpected": "object"}}
    body["output"][0]["queries"] = "not-a-list"
    body["output"][0]["results"].append({"url": "https://[invalid"})
    with httpx.Client(
        transport=httpx.MockTransport(lambda _: httpx.Response(200, json=body))
    ) as client:
        provider = PerplexityAgentProvider(api_key="mock", client=client)
        result = provider.research(request())
    assert len(result.events) == 1
