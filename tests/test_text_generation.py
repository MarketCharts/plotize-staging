# ruff: noqa: E501

import json
from datetime import UTC, date, datetime, timedelta

import httpx
import pytest
from agent_response import agent_response

from datareel.models import (
    GeneratedTextRecord,
    PolymarketRelatedMarket,
    PolymarketStoryContext,
    TimeSeries,
    TimeSeriesPoint,
    VerifiedStoryFacts,
)
from datareel.research_events import AutonomousResearchRequest
from datareel.text_events import (
    ChartTextContext,
    HighlightTextContext,
    VerifiedTextEvent,
    assess_raw_name,
    build_highlight_text_context,
    resolve_semantic_series_name,
)
from datareel.text_generation import (
    PerplexitySonarProvider,
    generate_presentation_text,
    select_generated_option,
)


def facts() -> VerifiedStoryFacts:
    start = datetime(2026, 1, 1, tzinfo=UTC)
    return VerifiedStoryFacts(
        series="Anthropic",
        start_value=24,
        end_value=40,
        signed_change=16,
        change_unit="percentage_points",
        duration_days=2,
        start_timestamp=start,
        end_timestamp=start + timedelta(days=2),
        formatted_claims={
            "start_value": "24%",
            "end_value": "40%",
            "signed_change": "+16 percentage points",
            "duration": "2 days",
        },
    )


def context(
    event_type="increase",
    tags=None,
    sources=None,
    polymarket=None,
    highlight_id="highlight-1",
) -> HighlightTextContext:
    result = HighlightTextContext(
        highlight_id=highlight_id,
        ai_context="AI model market shares",
        chart_context=ChartTextContext(
            chart_type="line",
            chart_title="Model shares",
            series_labels=["Anthropic", "OpenAI"],
            start_timestamp=datetime(2026, 1, 1, tzinfo=UTC),
            end_timestamp=datetime(2026, 1, 3, tzinfo=UTC),
        ),
        current_event=VerifiedTextEvent(
            event_type=event_type,
            series_label="Anthropic",
            other_series_label="OpenAI" if event_type == "crossover" else None,
            timestamp=datetime(2026, 1, 3, tzinfo=UTC),
        ),
        approved_formatted_facts={
            "series_label": "Anthropic",
            "other_series_label": "OpenAI",
            "signed_change": "+16 percentage points",
            "absolute_change": "16 percentage points",
            "relative_change": "+67%",
            "start_value": "24%",
            "end_value": "40%",
            "duration": "2 days",
            "rank": "",
            "start_date": "2026-01-01",
            "end_date": "2026-01-03",
        },
        verified_pattern_tags=tags or ["rise"],
        source_facts=sources or [],
        polymarket_context=polymarket,
    )
    if sources:
        result.approved_formatted_facts["source_title"] = "earnings"
    return result


class Provider:
    provider_id = "cheap-test"
    model_id = "cheap-test-model"

    def __init__(self, options=None):
        self.calls = 0
        self.options = options or [
            {
                "id": "one",
                "text": "{{series_label}} takes the lead",
                "style": "dramatic",
            },
            {
                "id": "two",
                "text": "Momentum shifts to {{series_label}}",
                "style": "contextual",
            },
            {
                "id": "three",
                "text": "{{series_label}} gains {{signed_change}}",
                "style": "precise",
            },
        ]

    def generate(self, context, mode, prompt_version):
        del context, mode, prompt_version
        self.calls += 1
        return {
            "recommended_option_id": self.options[0]["id"],
            "options": self.options,
            "used_fact_keys": ["series_label"],
            "used_pattern_tags": [],
            "source_ids": [],
        }


def polymarket_context() -> PolymarketStoryContext:
    return PolymarketStoryContext(
        event_title="Anthropic IPO timing",
        event_description="When will Anthropic go public?",
        selected_market_id="anthropic-ipo-december",
        selected_market_question="Will Anthropic IPO by December 31, 2026?",
        outcome="Yes",
        related_markets=[
            PolymarketRelatedMarket(
                market_id="anthropic-ipo-september",
                question="Will Anthropic IPO by September 30, 2026?",
                outcomes=["Yes"],
            ),
            PolymarketRelatedMarket(
                market_id="anthropic-ipo-december",
                question="Will Anthropic IPO by December 31, 2026?",
                outcomes=["Yes"],
            ),
        ],
        readable_series_label="Anthropic IPO by December - Yes",
    )


@pytest.mark.parametrize(
    ("ai_context", "raw_name"),
    [
        ("US consumer price index", "fred_cpiaucsl_export_839201.csv"),
        ("National election polling", "poll-results-download (2).txt"),
        ("World Cup winner probabilities", "worldcup_H23898 (1)"),
        (
            "Company quarterly revenue",
            "revenue-550e8400-e29b-41d4-a716-446655440000",
        ),
        ("Population of European countries", "population historical data.csv"),
        ("Gold price in USD", "gold_export_20260811.csv"),
        ("Mobile technology usage", "usage-download (3).tsv"),
    ],
)
def test_noisy_source_names_fall_back_to_confirmed_semantic_context(
    ai_context: str, raw_name: str
) -> None:
    assert assess_raw_name(raw_name).quality == "noisy"
    assert (
        resolve_semantic_series_name(
            ai_context=ai_context,
            raw_source_name=raw_name,
            user_facing_series_name=None,
        )
        == ai_context
    )


def test_fact_mode_never_calls_provider_and_returns_short_options() -> None:
    provider = Provider()
    record = generate_presentation_text(
        facts(), mode="fact", context=context(), provider=provider
    )

    assert provider.calls == 0
    assert record.status == "generated"
    assert 3 <= len(record.options) <= 5
    assert all(len(option.text.split()) <= 8 for option in record.options)


def test_story_calls_provider_once_and_cache_prevents_duplicate_call() -> None:
    provider = Provider()
    first = generate_presentation_text(
        facts(), mode="story", context=context(), provider=provider
    )
    second = generate_presentation_text(
        facts(), mode="story", context=context(), provider=provider
    )

    assert provider.calls == 1
    assert first.status == second.status == "generated"
    assert len(first.options) >= 3


def test_question_form_market_names_are_allowed_without_retry() -> None:
    provider = Provider(
        [
            {"id": "one", "text": "Will Anthropic IPO moves higher", "style": "bad"},
            {
                "id": "two",
                "text": "Will Anthropic IPO gains momentum",
                "style": "contextual",
            },
            {
                "id": "three",
                "text": "Will Anthropic IPO rises",
                "style": "minimal",
            },
        ]
    )

    record = generate_presentation_text(
        facts(),
        mode="story",
        context=context(polymarket=polymarket_context()),
        provider=provider,
    )

    assert provider.calls == 1
    assert record.status == "generated"
    assert record.options[0].text == "Will Anthropic IPO moves higher"


def test_research_context_does_not_invent_an_entity_relationship() -> None:
    provider = Provider(
        [
            {
                "id": "one",
                "text": "Anthropic IPO reacts to OpenAI",
                "style": "bad",
            },
            {
                "id": "two",
                "text": "OpenAI launch caused Anthropic IPO rise",
                "style": "bad",
            },
            {
                "id": "three",
                "text": "Anthropic IPO follows OpenAI launch",
                "style": "bad",
            },
        ]
    )
    research_context = context(
        polymarket=polymarket_context(),
        highlight_id="research-highlight",
        sources=[
            {
                "id": "openai-launch",
                "title": "OpenAI product launch",
                "evidence_classification": "timing_coincidence",
            }
        ],
    )

    record = generate_presentation_text(
        facts(), mode="research", context=research_context, provider=provider
    )

    assert record.status == "generated"
    assert all("reacts to" not in option.text.lower() for option in record.options)
    assert all("caused" not in option.text.lower() for option in record.options)


def test_crossover_context_and_fact_options_reference_both_series() -> None:
    start = datetime(2026, 1, 1, tzinfo=UTC)
    series = [
        TimeSeries(
            source="a",
            label="Alpha",
            unit="percent",
            points=[
                TimeSeriesPoint(timestamp=start, value=20),
                TimeSeriesPoint(timestamp=start + timedelta(days=1), value=40),
            ],
        ),
        TimeSeries(
            source="b",
            label="Beta",
            unit="percent",
            points=[
                TimeSeriesPoint(timestamp=start, value=30),
                TimeSeriesPoint(timestamp=start + timedelta(days=1), value=25),
            ],
        ),
    ]
    built = build_highlight_text_context(
        highlight_id="highlight-1",
        series_id="a",
        series=series,
        start_timestamp=start,
        end_timestamp=start + timedelta(days=1),
        start_value=20,
        end_value=40,
        approved_formatted_facts={
            "series_label": "Alpha",
            "other_series_label": "Beta",
            "signed_change": "+20%",
            "relative_change": "+100%",
            "duration": "1 day",
        },
        pattern_tags=["rise"],
        source_facts=[],
    )
    record = generate_presentation_text(facts(), mode="fact", context=built)

    assert built.current_event.event_type == "crossover"
    assert built.current_event.first_time_in_range is True
    assert any("Beta" in option.text for option in record.options)
    assert any("first lead" in option.text for option in record.options)


def test_unsupported_numbers_and_duplicates_are_rejected_then_filled() -> None:
    provider = Provider(
        [
            {"id": "one", "text": "{{series_label}} gains 99 points", "style": "bad"},
            {"id": "two", "text": "{{series_label}} moves higher", "style": "minimal"},
            {
                "id": "three",
                "text": "{{series_label}} moves higher",
                "style": "minimal",
            },
        ]
    )
    record = generate_presentation_text(
        facts(), mode="story", context=context(), provider=provider
    )

    assert record.status == "generated"
    assert len(record.options) >= 3
    assert all("99" not in option.text for option in record.options)


def test_comeback_requires_verified_tag() -> None:
    provider = Provider(
        [
            {
                "id": "one",
                "text": "{{series_label}} completes the comeback",
                "style": "dramatic",
            },
            {"id": "two", "text": "{{series_label}} moves higher", "style": "minimal"},
            {"id": "three", "text": "Rise for {{series_label}}", "style": "contextual"},
        ]
    )
    without_tag = generate_presentation_text(
        facts(), mode="story", context=context(), provider=provider
    )
    assert all("comeback" not in option.text.lower() for option in without_tag.options)

    with_tag = generate_presentation_text(
        facts(),
        mode="story",
        context=context(tags=["rise", "comeback"]),
        provider=Provider(),
    )
    assert with_tag.status == "generated"


def test_research_causal_wording_requires_confirmed_cause() -> None:
    options = [
        {"id": "one", "text": "Earnings caused {{series_label}} rise", "style": "bad"},
        {
            "id": "two",
            "text": "{{series_label}} rises after earnings",
            "style": "minimal",
        },
        {
            "id": "three",
            "text": "{{series_label}} follows earnings",
            "style": "contextual",
        },
    ]
    unsupported = generate_presentation_text(
        facts(),
        mode="research",
        context=context(
            sources=[
                {
                    "id": "earnings",
                    "evidence_classification": "timing_coincidence",
                    "title": "earnings",
                }
            ]
        ),
        provider=Provider(options),
    )
    assert all("caused" not in option.text for option in unsupported.options)

    supported = generate_presentation_text(
        facts(),
        mode="research",
        context=context(
            sources=[
                {
                    "id": "earnings",
                    "evidence_classification": "confirmed_cause",
                    "title": "earnings",
                }
            ]
        ),
        provider=Provider(options),
    )
    assert any("caused" in option.text for option in supported.options)


def test_placeholders_preserve_verified_currency_and_count_formats() -> None:
    currency = context()
    currency.approved_formatted_facts["signed_change"] = "+$1,200"
    currency.approved_formatted_facts["start_value"] = "$2,400"
    currency.approved_formatted_facts["end_value"] = "$3,600"
    record = generate_presentation_text(facts(), mode="fact", context=currency)
    assert any("+$1,200" in option.text for option in record.options)


def test_perplexity_agent_retrieves_cited_sources_and_research_options() -> None:
    calls = []

    def handler(request):
        assert str(request.url) == "https://api.perplexity.ai/v1/agent"
        assert request.headers["Authorization"] == "Bearer test-key"
        payload = json.loads(request.content)
        calls.append(payload)
        if len(calls) == 1:
            return httpx.Response(
                200,
                json=agent_response(
                    {
                        "events": [
                            {
                                "start_date": "2026-01-01",
                                "end_date": "2026-01-01",
                                "title": "Company releases quarterly earnings",
                                "primary_source": {
                                    "name": "Example News",
                                    "url": "https://example.com/earnings",
                                },
                                "supporting_sources": [],
                            }
                        ]
                    },
                    ["https://example.com/earnings"],
                ),
            )
        return httpx.Response(
            200,
            json=agent_response(
                {
                    "recommended_option_id": "one",
                    "options": [
                        {
                            "id": "one",
                            "text": "{{series_label}} rises after earnings",
                            "style": "minimal",
                        },
                        {
                            "id": "two",
                            "text": "{{series_label}} follows earnings",
                            "style": "contextual",
                        },
                        {
                            "id": "three",
                            "text": "Earnings precedes the move",
                            "style": "precise",
                        },
                    ],
                    "source_ids": ["source-1"],
                }
            ),
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        provider = PerplexitySonarProvider(api_key="test-key", client=client)
        research = provider.research(
            AutonomousResearchRequest(
                ai_context="AI model market shares",
                allowed_start=date(2026, 1, 1),
                allowed_end=date(2026, 1, 3),
                mode="timeframe",
                series_labels=["Anthropic", "OpenAI"],
                max_events=8,
            )
        )
        record = generate_presentation_text(
            facts(),
            mode="research",
            context=context(
                sources=[
                    {
                        "id": "source-1",
                        "title": research.events[0].title,
                        "evidence_classification": "timing_coincidence",
                    }
                ]
            ),
            provider=provider,
        )
    assert record.status == "generated"
    assert len(record.options) == 3
    assert research.events[0].event_date == date(2026, 1, 1)
    assert all(call["preset"] == "low" for call in calls)
    user = json.loads(calls[0]["input"])
    assert user["ai_context"] == "AI model market shares"
    assert user["allowed_event_range"] == {"start": "2026-01-01", "end": "2026-01-03"}
    assert user["series_labels"] == ["Anthropic", "OpenAI"]
    assert "up to `max_candidates`" in calls[0]["instructions"]
    assert user["max_events"] == 8
    assert user["max_candidates"] == 16
    assert (
        "check whether the result set is obviously incomplete"
        in calls[0]["instructions"]
    )
    assert calls[0]["tools"] == [{"type": "web_search"}, {"type": "fetch_url"}]
    assert "messages" not in calls[0] and "reasoning_effort" not in calls[0]
    assert calls[0]["response_format"]["json_schema"]["name"] == "datareel_events"
    assert "start_date" in json.dumps(calls[0]["response_format"])
    assert calls[1]["tool_choice"] == "none"


def test_perplexity_agent_receives_one_full_range_semantic_request() -> None:
    def handler(request):
        user = json.loads(json.loads(request.content)["input"])
        assert user["ai_context"] == "World Cup winner probabilities"
        assert user["allowed_event_range"] == {
            "start": "2020-01-01",
            "end": "2026-08-11",
        }
        assert user["series_labels"] == ["France", "Brazil"]
        assert "filename" not in user
        return httpx.Response(200, json=agent_response({"events": []}))

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        provider = PerplexitySonarProvider(api_key="test-key", client=client)
        response = provider.research(
            AutonomousResearchRequest(
                ai_context="World Cup winner probabilities",
                allowed_start=date(2020, 1, 1),
                allowed_end=date(2026, 8, 11),
                max_events=8,
                mode="timeframe",
                series_labels=["France", "Brazil"],
            )
        )
    assert response.events == []


def test_option_selection_updates_active_highlight_text() -> None:
    record = generate_presentation_text(facts(), mode="fact", context=context())
    selected = select_generated_option(record, record.options[-1].id)

    assert selected.generated_text.highlight_text == selected.options[-1].text
    assert selected.selected_option_id == selected.options[-1].id


def test_legacy_single_text_record_loads_as_one_option_set() -> None:
    record = GeneratedTextRecord.model_validate(
        {
            "provider_id": "legacy",
            "model_id": "legacy",
            "prompt_version": "v1",
            "generation_mode": "fact",
            "verified_facts": facts().model_dump(),
            "generated_text": {"chart_annotation": "Old annotation"},
        }
    )
    assert record.options[0].text == "Old annotation"
    assert record.generated_text.highlight_text == "Old annotation"
