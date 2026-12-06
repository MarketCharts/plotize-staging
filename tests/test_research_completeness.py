"""Source-backed anchors and synthetic selection tests, never live/paid research."""

from __future__ import annotations

import json
import logging
from datetime import date, timedelta
from pathlib import Path

import httpx
import pytest
from agent_response import agent_response
from test_research_coverage import event, request, response
from test_research_events import ScriptedProvider, _project

from datareel.api.logging import JsonFormatter
from datareel.project_research import concise_research_title, discover_external_events
from datareel.research_events import (
    SearchCandidate,
    _date_evidence_supports,
    _looks_like_data_observation,
)
from datareel.text_generation import PerplexityAgentProvider

FIXTURES = Path(__file__).parent / "fixtures"


def nvidia():
    return json.loads((FIXTURES / "research-nvidia-2026.json").read_text())


def compact(anchor):
    item = event(
        anchor["title"], 12, category=anchor["category"],
        significance=anchor["significance"], kind=anchor["kind"],
    )
    item.update(
        start_date=anchor["date"], end_date=anchor["date"],
        event_evidence=anchor["event_evidence"],
        date_evidence=anchor["date_evidence"],
    )
    item["primary_source"]["url"] = anchor["source"]
    return item


def nvidia_request():
    case = nvidia()
    return request(case["ai_context"]).model_copy(update={
        "allowed_start": date.fromisoformat(case["start"]),
        "allowed_end": date.fromisoformat(case["end"]), "max_events": 12,
    })


@pytest.mark.parametrize("evidence", [
    "Nov. 12, 2026", "November 12th, 2026", "12th Nov. 2026",
    "12 November 2026", "2026/11/12", "2026-11-12T13:00:00Z",
    "The board announced this on Nov. 12, 2026, effective immediately.",
])
def test_explicit_source_date_forms_are_supported(evidence):
    assert _date_evidence_supports(date(2026, 11, 12), evidence)


@pytest.mark.parametrize("evidence", [
    "November 12, 2025", "12th Nov. 2025", "2025-11-12",
    "November 13, 2026", "Thursday", "Published today", "11/12/2026",
    "Nov. 12, 20260",
])
def test_wrong_or_ambiguous_dates_remain_rejected(evidence):
    assert not _date_evidence_supports(date(2026, 11, 12), evidence)


def test_reporting_action_is_distinct_from_reporting_a_price_observation():
    assert not _looks_like_data_observation(
        "Company reports third quarter fiscal 2027 financial results",
        "real-world development", "Company stock price",
    )
    assert _looks_like_data_observation(
        "Company reports its stock price stood at 200",
        "real-world development", "Company stock price",
    )


@pytest.mark.parametrize("title", [
    "U.S. tightens AI chip access rules",
    "U.K. approves new custody rules",
    "Dr. Chen announces clinical trial results",
    "Acme Inc. announces factory expansion",
    "Report alleges U.S. export violations",
])
def test_abbreviated_event_titles_keep_complete_meaning(title):
    assert concise_research_title(title, maximum_words=7) == title


@pytest.mark.parametrize("exhausted", [False, True])
def test_sparse_long_range_broad_material_gets_at_most_one_recovery(exhausted):
    from test_research_coverage import rich_events

    req = nvidia_request().model_copy(update={
        "ai_context": "Bitcoin price in USD",
        "allowed_start": date(2025, 10, 6),
        "allowed_end": date(2026, 11, 22),
    })
    primary = response(rich_events()[:3], req).model_copy(update={
        "budget_exhausted": exhausted,
        "retrieved_sources": [SearchCandidate(
            url=f"https://news{i % 5}.example.org/story-{i}", source="News",
            title="Retrieved reporting", snippet="Potential external event evidence.",
        ) for i in range(57)],
    })
    provider = ScriptedProvider(primary, response(rich_events()[3:], req))
    report = discover_external_events(
        _project(), scope="timeframe", request=req, provider=provider,
    )
    assert len(provider.calls) == (1 if exhausted else 2)
    if exhausted:
        assert report.metrics.recovery_skipped_for_budget
        assert len(report.events) == 3
    else:
        assert report.metrics.recovery_reason == "sparse_extraction"
        assert 8 <= len(report.events) <= 12
        assert "57 retrieved pages" in provider.calls[1][1]
        assert "2025-10-06" in provider.calls[1][1]
        assert "2026-11-22" in provider.calls[1][1]


def test_significance_and_diversity_outweigh_repeated_routine_announcements():
    items = [
        event(f"Agency {name} announces {name}system deployment", day,
              category="product launch", significance=0.3)
        for day, name in [(2, "amber"), (7, "birch"), (12, "cedar")]
    ]
    major = event("Court orders independent safety investigation", 15,
                  kind="news", category="investigation", significance=0.95,
                  prominence=0.9, host="independent.example.org")
    alternative = event("Regulator approves national safety law", 18,
                        category="legislation", significance=0.85)
    req = request().model_copy(update={"max_events": 2})
    report = discover_external_events(
        _project(), scope="timeframe", request=req, max_results=2,
        provider=ScriptedProvider(response([*items, major, alternative], req)),
    )
    assert [item.title for item in report.events] == [
        major["title"], alternative["title"]
    ]
    assert report.metrics.distinct_event_categories == 2


def test_nvidia_announcement_survives_date_validation_and_final_selection(
    caplog, record_property,
):
    items = [compact(anchor) for anchor in nvidia()["events"]]
    items[0]["date_evidence"] = "Nov. 12, 2026: Jensen Huang Resigns"
    body = agent_response(
        {"events": items}, [item["primary_source"]["url"] for item in items]
    )
    body["usage"] = {"output_tokens": 2300, "cost": {"total_cost": 0.01}}
    calls = []

    def handler(req):
        payload = json.loads(req.content)
        calls.append(payload)
        assert json.loads(payload["input"])["max_candidates"] == 24
        assert payload["max_output_tokens"] == 12000
        return httpx.Response(200, json=body)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        with caplog.at_level(logging.DEBUG, logger="datareel"):
            report = discover_external_events(
                _project(), scope="timeframe", request=nvidia_request(),
                provider=PerplexityAgentProvider(
                    api_key="not-a-real-key", client=client,
                ),
            )
    assert len(calls) <= 2
    assert len(report.events) == 4
    assert report.events[0].title == items[0]["title"]
    assert report.events[0].event_date == date(2026, 11, 12)
    assert report.metrics.deterministic_rejects == 0
    assert report.metrics.selection_limit_omissions == 0
    records = [json.loads(JsonFormatter().format(record)) for record in caplog.records]
    candidate = next(item for item in records
                     if item["message"] == "research_candidate_validated")
    assert candidate["candidate_title"] and candidate["source_ids"]
    assert candidate["source_refs"][0].startswith("source-")
    usage = [item["research_usage"]["cost"]["total_cost"] for item in records
             if item["message"] == "research_provider_usage"]
    assert sum(usage) <= 0.02  # Mock usage, not an asserted live-provider price.
    assert "not-a-real-key" not in json.dumps(records)
    expected = {anchor["title"] for anchor in nvidia()["events"]}
    final = {item.title for item in report.events}
    extracted = {item["candidate_title"] for item in records
                 if item["message"] == "research_candidate_extracted"}
    record_property("candidate_recall", len(expected & extracted) / len(expected))
    record_property("validation_rejects", report.metrics.deterministic_rejects)
    record_property("final_anchor_recall", len(expected & final) / len(expected))
    record_property("top_ranked_anchor", report.events[0].title)
    record_property("source_diversity", report.metrics.distinct_source_organizations)
    record_property("temporal_span_fraction", report.metrics.temporal_span_fraction)
    record_property("mock_provider_cost_usd", sum(usage))
    record_property("calls", len(calls))


def test_effective_action_date_is_not_replaced_by_announcement_date():
    anchor = nvidia()["events"][0]
    item = compact(anchor)
    item.update(
        start_date=anchor["effective_date"], end_date=anchor["effective_date"],
        title="NVIDIA board accepts Jensen Huang resignation",
        date_evidence=anchor["effective_date_evidence"],
    )
    item["primary_source"].update(
        url=anchor["effective_date_source"], source_kind="government",
    )
    result = response([item], nvidia_request())
    result.events[0].sources[0].publication_date = date(2026, 11, 12)
    report = discover_external_events(
        _project(), scope="timeframe", request=nvidia_request(),
        provider=ScriptedProvider(result),
    )
    assert report.events[0].event_date == date(2026, 11, 11)
    assert report.events[0].primary_source.publication_date == date(2026, 11, 12)


def test_recovery_receives_date_rejection_not_just_a_generic_empty_result(caplog):
    anchor = nvidia()["events"][0]
    invalid = compact(anchor)
    invalid["date_evidence"] = "Thursday, effective immediately."
    provider = ScriptedProvider(
        response([invalid], nvidia_request()),
        response([compact(anchor)], nvidia_request()),
    )
    with caplog.at_level(logging.DEBUG, logger="datareel.project_research"):
        report = discover_external_events(
            _project(), scope="timeframe", request=nvidia_request(), provider=provider,
        )
    assert len(provider.calls) == 2 and len(report.events) == 1
    feedback = provider.calls[1][1]
    assert "2026-11-12" in feedback and "date evidence" in feedback
    assert anchor["title"] in feedback
    assert report.metrics.rejection_reasons == {"unsupported_event_claim": 1}
    diagnostic = next(record for record in caplog.records
                      if record.message == "research_date_evidence_rejected")
    assert diagnostic.date_evidence_excerpt == invalid["date_evidence"]


def test_generic_type_two_shared_words_do_not_merge_distinct_events():
    items = [
        event("NVIDIA board approves supply agreement", 17, category="agreement"),
        event("NVIDIA board appoints independent chairman", 17, category="leadership"),
    ]
    report = discover_external_events(
        _project(), scope="timeframe", request=request(),
        provider=ScriptedProvider(response(items)),
    )
    assert len(report.events) == 2
    assert report.metrics.duplicate_removals == 0


def clustered(*, material=True, exhausted=False):
    # Synthetic topic-independent coverage signal, not an actual provider recording.
    items = [compact(anchor) for anchor in nvidia()["events"][1:]]
    for index, item in enumerate(items):
        item["primary_source"].update(
            url=f"https://publisher{index}.example.org/story", source_kind="news",
        )
    result = response(items, nvidia_request())
    sources = [SearchCandidate(
        url=f"https://earlier{index}.example.org/story", source="News",
        title="Previously retrieved topic reporting", snippet="Dated reporting.",
        publication_date=date(2026, 10, 24) + timedelta(days=index),
    ) for index in range(2)] if material else []
    return result.model_copy(update={
        "retrieved_sources": sources, "budget_exhausted": exhausted,
    })


def test_temporal_cluster_with_unexplored_material_gets_one_targeted_recovery():
    provider = ScriptedProvider(
        clustered(), response([compact(nvidia()["events"][0])], nvidia_request()),
    )
    report = discover_external_events(
        _project(), scope="timeframe", request=nvidia_request(), provider=provider,
    )
    assert len(provider.calls) == 2
    assert report.metrics.recovery_reason == "temporal_coverage_gap"
    assert "2026-10-21" in provider.calls[1][1]
    assert "already retrieved material" in provider.calls[1][1]
    assert all(event.title in provider.calls[1][1] for event in clustered().events)
    assert len(report.events) == 4 and report.events[0].event_date.day == 12


@pytest.mark.parametrize("material,exhausted", [(False, False), (True, True)])
def test_temporal_cluster_alone_or_budget_exhaustion_does_not_force_more_calls(
    material, exhausted,
):
    provider = ScriptedProvider(clustered(material=material, exhausted=exhausted))
    report = discover_external_events(
        _project(), scope="timeframe", request=nvidia_request(), provider=provider,
    )
    assert len(provider.calls) == 1 and len(report.events) == 3


def test_major_earlier_development_survives_more_than_twelve_recent_candidates():
    items = [compact(nvidia()["events"][0])]
    # Explicitly synthetic distractors exercise final selection, not historical recall.
    words = ["amber", "birch", "cedar", "delta", "elm", "fir", "grove",
             "hazel", "iris", "jade", "kelp", "larch", "maple", "nutmeg", "oak"]
    for index, word in enumerate(words):
        item = event(
            f"Agency {word} announces {word}system {word}deployment", 17,
            category=f"routine-{word}", significance=0.25,
            host=f"publisher{index}.example.org", kind="news",
        )
        item.update(start_date="2026-11-17", end_date="2026-11-17",
                    date_evidence="Nov. 17, 2026")
        items.append(item)
    report = discover_external_events(
        _project(), scope="timeframe", request=nvidia_request(),
        provider=ScriptedProvider(response(items, nvidia_request())),
    )
    assert report.metrics.primary_candidate_count == 16
    assert report.metrics.validated_before_ranking == 16
    assert len(report.events) == 12 and report.metrics.selection_limit_omissions == 4
    assert report.events[0].title == items[0]["title"]


@pytest.mark.parametrize("index", [0, 1, 3, 4])
def test_generic_benchmark_events_survive_pipeline_without_topic_specific_rules(
    index, record_property,
):
    benchmark = json.loads(
        (FIXTURES / "research-quality-benchmark-v1.json").read_text()
    )
    case = benchmark["cases"][index]
    req = request(case["ai_context"]).model_copy(update={
        "allowed_start": date.fromisoformat(case["start"]),
        "allowed_end": date.fromisoformat(case["end"]), "max_events": 12,
    })
    items = []
    for anchor in case["representative_events"]:
        # Simulated extractions of benchmark events, not replayed web discovery.
        title = "Authority announces " + " ".join(anchor["terms"])
        item = event(title, 12, category=anchor["category"],
                     significance=anchor["historical_significance"])
        item.update(start_date=anchor["date"], end_date=anchor["date"],
                    date_evidence=f"The action occurred on {anchor['date']}.")
        items.append(item)
    report = discover_external_events(
        _project(), scope="timeframe", request=req,
        provider=ScriptedProvider(response(items, req)),
    )
    assert len(report.events) == len(items)
    assert report.metrics.deterministic_rejects == 0
    assert report.metrics.selection_limit_omissions == 0
    assert report.metrics.research_call_count <= 2
    expected = {item["title"] for item in items}
    final = {item.title for item in report.events}
    record_property("topic", case["ai_context"])
    record_property("simulated_candidate_recall", 1.0)
    record_property("final_anchor_recall", len(expected & final) / len(expected))
    record_property("validation_rejects", report.metrics.deterministic_rejects)
    record_property("source_diversity", report.metrics.distinct_source_organizations)
    record_property("temporal_span_fraction", report.metrics.temporal_span_fraction)
    record_property("calls", report.metrics.research_call_count)
    record_property("provider_cost", "not measured: deterministic test provider")
