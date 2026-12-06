from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest
from pydantic import ValidationError

from datareel.project_research import (
    discover_external_events,
    discover_research_highlights,
)
from datareel.project_workflow import create_csv_project, set_project_chart
from datareel.research_events import (
    AgentResearchEvent,
    AgentResearchEvidence,
    AgentResearchSource,
    AutonomousResearchRequest,
    AutonomousResearchResponse,
    EventExtraction,
    ResearchAgentResponse,
    SearchCandidate,
    adapt_research_agent_response,
    autonomous_research_instructions,
    research_agent_request_payload,
    source_quality,
    validate_event_extraction,
)

FIXTURES = Path(__file__).parent / "fixtures"


def _project():
    project = create_csv_project(
        path=FIXTURES / "csv_multi_wide.csv",
        title="Model shares",
        input_format="wide",
        time_column="timestamp",
        category_column=None,
        value_columns=["OpenAI", "Anthropic", "Google"],
        series_labels=None,
        unit="percent",
    )
    return set_project_chart(project, "bar").model_copy(
        update={"ai_context": "AI model market shares"}
    )


def _candidate(
    key: str,
    *,
    title: str = "Regulator approves model transparency rules",
    snippet: str = "The regulator approved the rules on January 14.",
    source: str = "Reuters",
    publication_date: date | None = date(2026, 1, 15),
) -> SearchCandidate:
    return SearchCandidate(
        url=f"https://example.com/{key}",
        title=title,
        snippet=snippet,
        source=source,
        publication_date=publication_date,
    )


def _extraction(
    *,
    event_date: date | None = date(2026, 1, 14),
    title: str = "Regulator approves model transparency rules",
    summary: str = "The regulator approved new transparency rules for AI models.",
    is_event: bool = True,
    is_data_observation: bool = False,
    event_type: str = "regulatory decision",
    relevance: float = 0.9,
    specificity: float = 0.9,
    confidence: str = "high",
) -> EventExtraction:
    return EventExtraction(
        is_event=is_event,
        is_data_observation=is_data_observation,
        event_type=event_type if is_event else None,
        event_date=event_date,
        title=title if is_event else None,
        summary=summary if is_event else None,
        publication_date=date(2026, 1, 15),
        evidence_text=summary if is_event else None,
        date_evidence=(
            f"On {event_date.strftime('%B')} {event_date.day}, the regulator approved "
            "the rules."
            if event_date is not None
            else None
        ),
        date_confidence=confidence,
        topic_relevance=relevance,
        event_specificity=specificity,
        significance=0.8,
        related_series_labels=["Anthropic"],
        reason_not_event=None if is_event else "No concrete event.",
    )


class StructuredProvider:
    provider_id = "structured-fixture"
    model_id = "fixture-agent"

    def __init__(
        self,
        candidates: list[SearchCandidate],
        extractions: dict[str, EventExtraction],
    ) -> None:
        self.candidates = candidates
        self.extractions = extractions
        self.research_calls = 0
        self.requests = []

    def research(self, request, *, recovery_feedback=None):
        self.research_calls += 1
        self.requests.append((request, recovery_feedback))
        return _agent_response(self.candidates, self.extractions)


class CorroboratingProvider:
    provider_id = "corroborating-fixture"
    model_id = "fixture-agent"

    def __init__(self) -> None:
        self.research_calls = 0
        self.requests = []
        self.initial = _candidate("initial", source="Reuters")
        self.official = _candidate(
            "official",
            title="Authority formally approves model transparency rules",
            source="US regulator",
        )

    def research(self, request, *, recovery_feedback=None):
        self.research_calls += 1
        self.requests.append((request, recovery_feedback))
        extraction = _extraction()
        response = _agent_response([self.official], {self.official.url: extraction})
        response.events[0].sources.append(
            AgentResearchSource(
                source_id="source_supporting",
                name=self.initial.source,
                title=self.initial.title,
                url=self.initial.url,
                publication_date=self.initial.publication_date,
                source_kind="news",
            )
        )
        return response


class ScriptedProvider:
    provider_id = "scripted-agent"
    model_id = "fixture-agent"

    def __init__(self, *responses) -> None:
        self.responses = list(responses)
        self.calls = []

    def research(self, request, *, recovery_feedback=None):
        self.calls.append((request, recovery_feedback))
        response = self.responses[min(len(self.calls) - 1, len(self.responses) - 1)]
        if isinstance(response, Exception):
            raise response
        return response


def _agent_response(
    candidates: list[SearchCandidate],
    extractions: dict[str, EventExtraction],
) -> AutonomousResearchResponse:
    events = []
    for index, candidate in enumerate(candidates):
        extraction = extractions[candidate.url]
        source_id = f"source_{index}"
        events.append(
            AgentResearchEvent(
                event_date=extraction.event_date,
                event_end_date=extraction.event_end_date,
                title=extraction.title or "",
                summary=extraction.summary or "",
                event_type=extraction.event_type or "",
                event_category=extraction.event_type or "external event",
                sources=[
                    AgentResearchSource(
                        source_id=source_id,
                        name=candidate.source,
                        url=candidate.url,
                        title=candidate.title,
                        publication_date=candidate.publication_date,
                        source_kind="news",
                    )
                ],
                primary_source_id=source_id,
                date_evidence=AgentResearchEvidence(
                    source_id=source_id,
                    text=extraction.date_evidence or "",
                ),
                event_evidence=AgentResearchEvidence(
                    source_id=source_id,
                    text=" ".join(
                        value
                        for value in (candidate.snippet, extraction.evidence_text)
                        if value
                    ),
                ),
                date_confidence=extraction.date_confidence,
                topic_relevance=extraction.topic_relevance,
                event_specificity=extraction.event_specificity,
                historical_significance=extraction.significance,
                related_series_labels=extraction.related_series_labels,
            )
        )
    return AutonomousResearchResponse(events=events)


def test_one_agent_call_can_return_primary_and_corroborating_sources() -> None:
    provider = CorroboratingProvider()

    report = discover_external_events(
        _project(), scope="timeframe", provider=provider, max_results=8
    )

    assert provider.research_calls == 1
    request, feedback = provider.requests[0]
    assert request.allowed_start == date(2026, 1, 1)
    assert request.allowed_end == date(2026, 2, 1)
    assert feedback is None
    assert len(report.events) == 1
    assert len(report.events[0].supporting_sources) == 1
    assert report.events[0].primary_source.source == "US regulator"


def test_cached_research_reuses_one_full_range_agent_result() -> None:
    provider = CorroboratingProvider()
    first = discover_research_highlights(
        _project(), scope="timeframe", provider=provider
    )
    request_count = len(provider.requests)

    cached = discover_research_highlights(
        first, scope="timeframe", provider=provider
    )

    assert cached.research_event_categories == []
    assert provider.research_calls == 1
    assert len(provider.requests) == request_count


@pytest.mark.parametrize(
    "title",
    [
        "BTC to USD Exchange Rate History",
        "Bitcoin Price Jan 2021 | Historical prices",
        "Crypto daily prices and historical chart",
        "Bitcoin price converter and calculator",
    ],
)
def test_bitcoin_history_pages_never_become_external_events(title: str) -> None:
    candidate = _candidate(
        "history",
        title=title,
        snippet="Date price table with daily prices and downloadable historical data.",
    )
    result = validate_event_extraction(
        candidate,
        _extraction(),
        allowed_start=date(2026, 1, 1),
        allowed_end=date(2026, 2, 1),
    )

    assert result.reason == "generic_history_page"


def test_history_page_title_is_rejected_without_extra_snippet_signals() -> None:
    candidate = _candidate(
        "history-title-only",
        title="Bitcoin price history",
        snippet="Browse the archive.",
    )

    result = validate_event_extraction(
        candidate,
        _extraction(),
        allowed_start=date(2026, 1, 1),
        allowed_end=date(2026, 2, 1),
    )

    assert result.reason == "generic_history_page"


def test_event_date_is_not_replaced_by_publication_date() -> None:
    candidate = _candidate("announcement", publication_date=date(2026, 1, 20))
    result = validate_event_extraction(
        candidate,
        _extraction(event_date=date(2026, 1, 14)),
        allowed_start=date(2026, 1, 1),
        allowed_end=date(2026, 2, 1),
    )

    assert result.extraction.event_date == date(2026, 1, 14)
    assert result.candidate.publication_date == date(2026, 1, 20)


def test_evidence_source_ids_must_reference_the_returned_sources() -> None:
    with pytest.raises(ValidationError, match="evidence source_id"):
        AgentResearchEvent(
            event_date=date(2026, 1, 14),
            title="Authority approves rules",
            summary="The authority approved new rules.",
            event_type="regulatory decision",
            event_category="regulation",
            sources=[
                AgentResearchSource(
                    source_id="official",
                    name="Authority",
                    url="https://example.com/authority",
                )
            ],
            primary_source_id="official",
            event_evidence=AgentResearchEvidence(
                source_id="official", text="The authority approved new rules."
            ),
            date_evidence=AgentResearchEvidence(
                source_id="missing", text="The rules were approved January 14."
            ),
        )


def test_source_published_before_event_requires_explicit_future_announcement() -> None:
    candidate = _candidate(
        "premature",
        publication_date=date(2026, 1, 10),
    )
    extraction = _extraction(event_date=date(2026, 1, 14))

    rejected = validate_event_extraction(
        candidate,
        extraction,
        allowed_start=date(2026, 1, 1),
        allowed_end=date(2026, 2, 1),
    )
    accepted = validate_event_extraction(
        candidate,
        extraction.model_copy(
            update={
                "evidence_text": "The authority announced the rules will take effect.",
                "date_evidence": "The rules will take effect on January 14, 2026.",
            }
        ),
        allowed_start=date(2026, 1, 1),
        allowed_end=date(2026, 2, 1),
        evidence_timing="prior_announcement",
    )

    assert rejected.reason == "implausible_source_chronology"
    assert accepted.extraction.event_date == date(2026, 1, 14)


def test_tracker_pages_are_discovery_sources_not_near_official_sources() -> None:
    tracker = _candidate(
        "policy-tracker",
        title="Policy tracker timeline",
        source="Policy Tracker",
    ).model_copy(update={"source_kind": "tracker"})
    official = _candidate(
        "official-action",
        source="Government authority",
    ).model_copy(update={"source_kind": "government"})

    assert source_quality(tracker) < source_quality(official)


def test_tracker_support_does_not_replace_evidence_owning_primary_source() -> None:
    official = _candidate(
        "direct-source",
        source="Government authority",
    ).model_copy(update={"source_kind": "government"})
    response = _agent_response([official], {official.url: _extraction()})
    response.events[0].sources.append(
        AgentResearchSource(
            source_id="tracker_source",
            name="Policy Tracker",
            url="https://example.net/policy-tracker",
            title="Policy tracker timeline",
            publication_date=date(2026, 1, 15),
            source_kind="tracker",
        )
    )

    report = discover_external_events(
        _project(),
        scope="timeframe",
        provider=ScriptedProvider(response),
        max_results=8,
    )

    assert report.events[0].primary_source.source == "Government authority"
    assert report.events[0].primary_source_id == "source_0"
    assert report.events[0].event_evidence_source_id == "source_0"


@pytest.mark.parametrize(
    ("extraction", "reason"),
    [
        (_extraction(event_date=None), "no_event_date"),
        (_extraction(event_date=date(2025, 12, 31)), "outside_date_range"),
        (_extraction(event_date=date(2026, 2, 2)), "outside_date_range"),
        (_extraction(confidence="low"), "low_date_confidence"),
        (_extraction(specificity=0.2), "low_event_specificity"),
        (_extraction(relevance=0.2), "low_topic_relevance"),
    ],
)
def test_invalid_or_ambiguous_event_dates_are_rejected(
    extraction: EventExtraction, reason: str
) -> None:
    result = validate_event_extraction(
        _candidate("candidate"),
        extraction,
        allowed_start=date(2026, 1, 1),
        allowed_end=date(2026, 2, 1),
    )

    assert result.reason == reason


def test_data_observation_is_not_an_external_event() -> None:
    result = validate_event_extraction(
        _candidate("price-observation"),
        _extraction(
            title="Bitcoin reached $70,000",
            summary="Bitcoin price rose to $70,000 on January 14.",
        ),
        allowed_start=date(2026, 1, 1),
        allowed_end=date(2026, 2, 1),
    )

    assert result.reason == "data_observation_not_external_event"


def test_explicit_extractor_data_observation_flag_is_authoritative() -> None:
    result = validate_event_extraction(
        _candidate("flagged-observation"),
        _extraction(is_data_observation=True),
        allowed_start=date(2026, 1, 1),
        allowed_end=date(2026, 2, 1),
        ai_context="AI model market shares",
    )

    assert result.reason == "data_observation_not_external_event"


@pytest.mark.parametrize(
    ("ai_context", "title", "summary"),
    [
        (
            "US unemployment rate",
            "Unemployment rate was at 4.2%",
            "The unemployment rate was at 4.2% in January.",
        ),
        (
            "National election polling",
            "Candidate support stood at 52%",
            "The polling share stood at 52% on January 14.",
        ),
        (
            "World Cup winner probabilities",
            "Team probability rose to 60%",
            "The win probability rose to 60% on January 14.",
        ),
        (
            "Company quarterly revenue",
            "Company revenue reached $10 million",
            "Quarterly revenue reached $10 million on January 14.",
        ),
        (
            "Population of European countries",
            "Population reached 12 million",
            "The measured population reached 12 million.",
        ),
        (
            "Gold price in USD",
            "Gold traded around $2,400",
            "The gold price traded around $2,400 on January 14.",
        ),
        (
            "Mobile technology usage",
            "Technology usage reached 75%",
            "Measured usage reached 75% on January 14.",
        ),
    ],
)
def test_measured_values_never_masquerade_as_external_events(
    ai_context: str, title: str, summary: str
) -> None:
    result = validate_event_extraction(
        _candidate("self-observation", title=title, snippet=summary),
        _extraction(
            title=title,
            summary=summary,
            event_type="market update",
        ),
        allowed_start=date(2026, 1, 1),
        allowed_end=date(2026, 2, 1),
        ai_context=ai_context,
    )

    assert result.reason == "data_observation_not_external_event"


@pytest.mark.parametrize(
    ("ai_context", "title", "summary", "event_type"),
    [
        (
            "US consumer price index",
            "Federal Reserve announces a policy decision",
            "The Federal Reserve announced a new policy decision.",
            "policy decision",
        ),
        (
            "National election polling",
            "Candidate withdraws from the election",
            "The candidate withdrew from the national election.",
            "election development",
        ),
        (
            "World Cup winner probabilities",
            "Club appoints a new manager",
            "The club appointed a new manager before the tournament.",
            "appointment",
        ),
        (
            "Company quarterly revenue",
            "Company announces an acquisition",
            "The company announced the acquisition on January 14.",
            "acquisition announcement",
        ),
        (
            "Population of European countries",
            "Government adopts a migration policy",
            "The government adopted a new migration policy.",
            "policy decision",
        ),
        (
            "Gold price in USD",
            "Producer group announces an output cut",
            "The producer group announced an output reduction.",
            "supply decision",
        ),
        (
            "Mobile technology usage",
            "Company launches a new mobile platform",
            "The company launched a new mobile platform.",
            "product launch",
        ),
    ],
)
def test_domain_appropriate_actions_remain_valid_external_events(
    ai_context: str, title: str, summary: str, event_type: str
) -> None:
    result = validate_event_extraction(
        _candidate("external-event", title=title, snippet=summary),
        _extraction(title=title, summary=summary, event_type=event_type),
        allowed_start=date(2026, 1, 1),
        allowed_end=date(2026, 2, 1),
        ai_context=ai_context,
    )

    assert result.extraction.title == title


def test_unrelated_extracted_claim_is_rejected_as_unsupported() -> None:
    result = validate_event_extraction(
        _candidate(
            "unrelated",
            title="AI model usage dashboard",
            snippet="A dashboard showing monthly model usage.",
        ),
        _extraction(
            title="Government signs unrelated agricultural policy",
            summary="The government signed a new agricultural policy.",
        ),
        allowed_start=date(2026, 1, 1),
        allowed_end=date(2026, 2, 1),
    )

    assert result.reason == "unsupported_event_claim"


def test_pipeline_clusters_same_event_but_keeps_different_same_day_event() -> None:
    first = _candidate("reuters", source="Reuters")
    second = _candidate(
        "official",
        title="Authority approves AI model transparency rules",
        source="Example regulator",
    )
    third = _candidate(
        "launch",
        title="Anthropic launches a new enterprise model",
        source="Anthropic",
    )
    provider = StructuredProvider(
        [first, second, third],
        {
            first.url: _extraction(),
            second.url: _extraction(
                title="Authority approves AI model transparency rules"
            ),
            third.url: _extraction(
                title="Anthropic launches a new enterprise model",
                summary="Anthropic launched a new enterprise model.",
            ),
        },
    )

    report = discover_external_events(
        _project(), scope="timeframe", provider=provider, max_results=8
    )

    assert len(report.events) == 2
    clustered = next(item for item in report.events if "transparency" in item.title)
    assert len(clustered.supporting_sources) == 1
    assert clustered.primary_source.source == "Example regulator"


def test_specific_authoritative_event_ranks_above_weaker_topic_match() -> None:
    official = _candidate("official", source="US regulator")
    weak = _candidate(
        "blog",
        title="AI model market update",
        source="Topic blog",
        publication_date=date(2026, 1, 25),
    )
    provider = StructuredProvider(
        [weak, official],
        {
            official.url: _extraction(),
            weak.url: _extraction(
                event_date=date(2026, 1, 24),
                title="Trade group publishes a short market note",
                summary="A trade group published a short note about AI model markets.",
                relevance=0.95,
                specificity=0.62,
            ).model_copy(update={"significance": 0.25}),
        },
    )

    report = discover_external_events(
        _project(), scope="timeframe", provider=provider, max_results=8
    )

    assert report.events[0].title == "Regulator approves model transparency rules"
    assert (
        report.events[0].score.final_score > report.events[1].score.final_score
    )


def test_historical_significance_outweighs_minor_high_relevance_update() -> None:
    major = _candidate(
        "major",
        title="Authority approves structural market reform",
        publication_date=date(2026, 1, 20),
    )
    minor = _candidate(
        "minor",
        title="Authority publishes minor administrative update",
        publication_date=date(2026, 1, 25),
    )
    provider = StructuredProvider(
        [minor, major],
        {
            major.url: _extraction(
                event_date=date(2026, 1, 19),
                title=major.title,
                summary="The authority approved a structural market reform.",
                relevance=0.82,
                specificity=0.88,
            ).model_copy(update={"significance": 0.98}),
            minor.url: _extraction(
                event_date=date(2026, 1, 24),
                title=minor.title,
                summary="The authority published a minor administrative update.",
                relevance=0.98,
                specificity=0.8,
            ).model_copy(update={"significance": 0.25}),
        },
    )

    report = discover_external_events(
        _project(), scope="timeframe", provider=provider, max_results=8
    )

    assert report.events[0].title == major.title
    assert report.events[0].score.significance > report.events[1].score.significance


def test_diversity_rerank_limits_one_narrow_category_when_quality_is_comparable(
) -> None:
    candidates = [
        _candidate(
            f"regulation-{index}",
            title=f"Authority announces policy action {index}",
            publication_date=date(2026, 1, 2 + index * 3),
        )
        for index in range(3)
    ]
    launch = _candidate(
        "launch-diverse",
        title="Company launches major AI system",
        publication_date=date(2026, 1, 13),
    )
    all_candidates = [*candidates, launch]
    response = _agent_response(
        all_candidates,
        {
            candidate.url: _extraction(
                event_date=date(2026, 1, 1 + index * 3),
                title=candidate.title,
                summary=(
                    "The company launched a major AI system."
                    if candidate is launch
                    else f"The authority announced policy action {index}."
                ),
                event_type=(
                    "product launch" if candidate is launch else "policy action"
                ),
            )
            for index, candidate in enumerate(all_candidates)
        },
    )
    response.events[-1].event_category = "product launch"
    for event in response.events[:-1]:
        event.event_category = "regulation"

    report = discover_external_events(
        _project(),
        scope="timeframe",
        provider=ScriptedProvider(response),
        max_results=2,
    )

    assert {event.event_category for event in report.events} == {
        "regulation",
        "product launch",
    }


def test_research_cache_reuses_results_until_explicit_refresh() -> None:
    candidate = _candidate("cached")
    provider = StructuredProvider([candidate], {candidate.url: _extraction()})

    first = discover_research_highlights(
        _project(), scope="timeframe", provider=provider
    )
    first_call_count = provider.research_calls
    cached = discover_research_highlights(first, scope="timeframe", provider=provider)
    refreshed = discover_research_highlights(
        cached, scope="timeframe", provider=provider, refresh=True
    )

    assert cached.research_highlights == first.research_highlights
    assert provider.research_calls == first_call_count * 2
    assert refreshed.research_cache_updated_at is not None


def test_pipeline_returns_only_strong_results_without_filling_the_limit() -> None:
    valid = _candidate("valid")
    generic = _candidate(
        "history",
        title="AI model price history",
        snippet="Historical chart and statistics table.",
    )
    provider = StructuredProvider(
        [valid, generic],
        {valid.url: _extraction(), generic.url: _extraction()},
    )

    report = discover_external_events(
        _project(), scope="both", provider=provider, max_results=15
    )

    assert len(report.events) == 1
    assert any(item.reason == "generic_history_page" for item in report.rejected)
    assert provider.research_calls == 1


def test_research_rejection_reasons_are_persisted_for_debugging() -> None:
    generic = _candidate(
        "history-diagnostic",
        title="AI model historical data",
        snippet="A historical chart with a table of monthly values.",
    )
    provider = StructuredProvider([generic], {generic.url: _extraction()})

    project = discover_research_highlights(
        _project(), scope="timeframe", provider=provider
    )

    assert project.research_highlights == []
    assert project.research_rejections[0].reason == "generic_history_page"


def test_more_than_five_strong_events_can_be_returned() -> None:
    candidates = [
        _candidate(
            f"event-{index}",
            title=f"Company announces distinct initiative {index}",
            publication_date=date(2026, 1, 2 + index * 4),
        )
        for index in range(7)
    ]
    provider = StructuredProvider(
        candidates,
        {
            candidate.url: _extraction(
                event_date=date(2026, 1, 2 + index * 4),
                title=f"Company announces distinct initiative {index}",
                summary=f"The company announced distinct initiative {index}.",
            )
            for index, candidate in enumerate(candidates)
        },
    )

    report = discover_external_events(
        _project(), scope="timeframe", provider=provider, max_results=15
    )

    assert len(report.events) == 7


def test_both_mode_uses_one_full_range_request_with_movement_hints() -> None:
    candidate = _candidate("window")
    provider = StructuredProvider([candidate], {candidate.url: _extraction()})

    discover_external_events(_project(), scope="both", provider=provider, max_results=8)

    assert provider.research_calls == 1
    request, feedback = provider.requests[0]
    assert request.mode == "both"
    assert request.allowed_start == date(2026, 1, 1)
    assert request.allowed_end == date(2026, 2, 1)
    assert request.movement_windows
    assert feedback is None


def test_recovery_runs_once_only_after_an_empty_primary_result() -> None:
    candidate = _candidate("recovered")
    valid = _agent_response([candidate], {candidate.url: _extraction()})
    provider = ScriptedProvider(AutonomousResearchResponse(), valid)

    report = discover_external_events(
        _project(), scope="timeframe", provider=provider, max_results=8
    )

    assert len(provider.calls) == 2
    assert provider.calls[0][1] is None
    assert "first search" in provider.calls[1][1].casefold()
    assert len(report.events) == 1
    assert report.metrics.recovery_call_count == 1


def test_one_event_across_a_multi_year_range_triggers_one_coverage_recovery() -> None:
    project = _project()
    series = []
    for item in project.selected_series:
        points = list(item.points)
        points[0] = points[0].model_copy(
            update={"timestamp": points[0].timestamp.replace(year=2020)}
        )
        series.append(item.model_copy(update={"points": points}))
    project = project.model_copy(update={"selected_series": series})
    candidate = _candidate("only-event")
    response = _agent_response([candidate], {candidate.url: _extraction()})
    provider = ScriptedProvider(response)

    report = discover_external_events(
        project, scope="timeframe", provider=provider, max_results=8
    )

    assert len(provider.calls) == 2
    assert len(report.events) == 1
    feedback = provider.calls[1][1]
    assert feedback is not None
    assert "only 1 validated event" in feedback
    assert "full range" in feedback
    assert report.metrics.recovery_call_count == 1


def test_narrow_multi_year_result_triggers_one_diversity_recovery() -> None:
    project = _project()
    series = []
    for item in project.selected_series:
        points = list(item.points)
        points[0] = points[0].model_copy(
            update={"timestamp": points[0].timestamp.replace(year=2020)}
        )
        series.append(item.model_copy(update={"points": points}))
    project = project.model_copy(update={"selected_series": series})
    narrow_candidates = [
        _candidate(
            f"narrow-{index}",
            title=f"Authority announces regulation {index}",
            publication_date=date(2021 + index, 1, 16),
        )
        for index in range(3)
    ]
    first = _agent_response(
        narrow_candidates,
        {
            candidate.url: _extraction(
                event_date=date(2021 + index, 1, 15),
                title=candidate.title,
                summary=f"The authority announced regulation {index}.",
                event_type="regulatory action",
            )
            for index, candidate in enumerate(narrow_candidates)
        },
    )
    for event in first.events:
        event.event_category = "regulation"
    alternative = _candidate(
        "alternative-event",
        title="Company launches major model",
        publication_date=date(2024, 5, 14),
    )
    second = _agent_response(
        [alternative],
        {
            alternative.url: _extraction(
                event_date=date(2024, 5, 13),
                title=alternative.title,
                summary="The company launched a major model.",
                event_type="product launch",
            )
        },
    )
    second.events[0].event_category = "product launch"
    provider = ScriptedProvider(first, second)

    report = discover_external_events(
        project, scope="timeframe", provider=provider, max_results=8
    )

    assert len(provider.calls) == 2
    assert "overly concentrated" in provider.calls[1][1]
    assert {event.event_category for event in report.events} == {
        "regulation",
        "product launch",
    }
    assert report.metrics.research_call_count == 2


def test_research_does_not_recover_after_provider_failure() -> None:
    provider = ScriptedProvider(ValueError("provider unavailable"))

    report = discover_external_events(
        _project(), scope="timeframe", provider=provider, max_results=8
    )

    assert len(provider.calls) == 1
    assert report.events == []
    assert report.metrics.research_call_count == 1
    assert report.metrics.recovery_call_count == 0


def test_oversized_provider_error_is_safely_persisted() -> None:
    provider_error = "schema validation failed: " + "x" * 2500 + " final detail"

    project = discover_external_events(
        _project(),
        scope="timeframe",
        provider=ScriptedProvider(ValueError(provider_error)),
    )

    assert project.provider_failed is True
    assert project.events == []
    assert len(project.rejected) == 1
    diagnostic = project.rejected[0].explanation
    assert len(diagnostic) <= 1000
    assert diagnostic.startswith("Research agent failed: Invalid provider response")
    assert "final detail" not in diagnostic


def test_data_observation_from_agent_is_rejected() -> None:
    candidate = _candidate(
        "price",
        title="Bitcoin reached $70,000",
        snippet="Bitcoin price reached $70,000 on January 14.",
    )
    extraction = _extraction(
        title="Bitcoin reached $70,000",
        summary="Bitcoin price reached $70,000 on January 14.",
        event_type="market snapshot",
    )
    provider = ScriptedProvider(
        _agent_response([candidate], {candidate.url: extraction})
    )
    project = _project().model_copy(update={"ai_context": "Bitcoin price in USD"})

    report = discover_external_events(
        project, scope="timeframe", provider=provider, max_results=8
    )

    assert report.events == []
    assert any(
        item.reason == "data_observation_not_external_event"
        for item in report.rejected
    )


def test_noisy_raw_filename_is_not_sent_as_semantic_context() -> None:
    candidate = _candidate("semantic")
    provider = ScriptedProvider(
        _agent_response([candidate], {candidate.url: _extraction()})
    )
    project = _project().model_copy(update={"ai_context": "Bitcoin price in USD"})
    noisy = project.selected_series[0].model_copy(
        update={"label": "Bitcoin H23898 (1).csv"}
    )
    project = project.model_copy(
        update={"selected_series": [noisy, *project.selected_series[1:]]}
    )

    discover_external_events(
        project, scope="timeframe", provider=provider, max_results=8
    )

    request, _ = provider.calls[0]
    assert request.ai_context == "Bitcoin price in USD"
    assert "Bitcoin H23898 (1).csv" not in request.series_labels


@pytest.mark.parametrize(
    "topic",
    [
        "US consumer price index",
        "US presidential election polling",
        "AI model performance",
        "football championship probabilities",
        "company revenue",
        "European population",
        "copper price in USD",
    ],
)
def test_research_keeps_generic_user_context_without_finance_remapping(
    topic: str,
) -> None:
    candidate = _candidate("generic-topic")
    provider = ScriptedProvider(
        _agent_response([candidate], {candidate.url: _extraction()})
    )
    project = _project().model_copy(update={"ai_context": topic})

    discover_external_events(
        project, scope="timeframe", provider=provider, max_results=8
    )

    request, _ = provider.calls[0]
    assert len(provider.calls) == 1
    assert request.ai_context == topic
    assert "do not assume finance" in autonomous_research_instructions().casefold()


def test_autonomous_prompt_requires_full_range_expansion_and_strict_events() -> None:
    request = AutonomousResearchRequest(
        ai_context="bitcoin price in usd",
        allowed_start=date(2020, 1, 5),
        allowed_end=date(2026, 8, 9),
        max_events=8,
        mode="timeframe",
    )
    prompt = " ".join(
        autonomous_research_instructions(request=request).casefold().split()
    )

    assert "bitcoin price in usd" in prompt
    assert "2020-01-05" in prompt
    assert "2026-08-09" in prompt
    assert "not observations or alternative measurements of the data itself" in prompt
    assert "could this essentially be produced by observing, estimating" in prompt
    assert "forecasting, or restating the same thing this dataset measures" in prompt
    assert "check whether the result set is obviously incomplete" in prompt
    assert "search again within the same research task" in prompt
    assert "up to `max_candidates`" in prompt
    assert "not your extraction limit" in prompt
    assert "try to use the available slots" in prompt
    assert "open and inspect the source" in prompt
    assert "external to the **measured variable**" in prompt
    assert "opta gives spain highest win probability" in prompt
    assert "supporting_sources" in prompt
    assert "do not return summaries" in prompt
    assert "primary_source_id" not in prompt
    assert '{"events": []}' in prompt


def test_compact_research_agent_response_adapts_to_internal_contract() -> None:
    request = AutonomousResearchRequest(
        ai_context="Bitcoin price in USD",
        allowed_start=date(2020, 1, 1),
        allowed_end=date(2021, 12, 31),
        max_events=8,
        mode="timeframe",
        series_labels=["Bitcoin"],
    )
    compact = ResearchAgentResponse.model_validate(
        {
            "events": [
                {
                    "start_date": "2021-02-08",
                    "end_date": "2021-02-08",
                    "title": "Tesla buys Bitcoin",
                    "primary_source": {
                        "name": "Tesla",
                        "url": "https://example.com/tesla-bitcoin",
                    },
                    "supporting_sources": [
                        {
                            "name": "Example News",
                            "url": "https://example.com/news",
                        }
                    ],
                }
            ]
        }
    )

    adapted = adapt_research_agent_response(compact, request)

    event = adapted.events[0]
    assert event.event_date == date(2021, 2, 8)
    assert event.event_end_date == date(2021, 2, 8)
    assert event.title == "Tesla buys Bitcoin"
    assert event.primary_source_id == "source_1"
    assert [source.source_id for source in event.sources] == ["source_1", "source_2"]
    assert event.date_evidence.source_id == "source_1"
    assert event.event_evidence.source_id == "source_1"
    assert event.related_series_labels == ["Bitcoin"]


def test_research_agent_request_uses_prompt_field_names() -> None:
    request = AutonomousResearchRequest(
        ai_context="World Cup winner probabilities",
        allowed_start=date(2022, 11, 20),
        allowed_end=date(2022, 12, 18),
        max_events=7,
        mode="timeframe",
        series_labels=["France", "Argentina"],
    )

    assert research_agent_request_payload(request) == {
        "ai_context": "World Cup winner probabilities",
        "chart_title": None,
        "event_title": None,
        "allowed_event_range": {"start": "2022-11-20", "end": "2022-12-18"},
        "series_labels": ["France", "Argentina"],
        "movement_windows": [],
        "max_events": 7,
        "max_candidates": 14,
        "available_sources": [],
    }


def test_autonomous_prompt_appends_specific_recovery_feedback() -> None:
    prompt = autonomous_research_instructions(
        "Search uncovered event classes.",
        request=AutonomousResearchRequest(
            ai_context="US consumer price index",
            allowed_start=date(2020, 1, 1),
            allowed_end=date(2025, 12, 31),
            max_events=8,
            mode="timeframe",
        ),
    )

    assert prompt.endswith(
        "Recovery instruction: Search uncovered event classes."
    )


def test_long_range_is_passed_once_and_can_cover_multiple_periods() -> None:
    project = _project()
    series = []
    for item in project.selected_series:
        points = list(item.points)
        points[0] = points[0].model_copy(
            update={"timestamp": points[0].timestamp.replace(year=2020)}
        )
        series.append(item.model_copy(update={"points": points}))
    project = project.model_copy(
        update={"selected_series": series}
    )
    candidates = [
        _candidate("early", title="Authority announces an early policy"),
        _candidate("late", title="Company launches a later product"),
    ]
    provider = ScriptedProvider(
        _agent_response(
            candidates,
            {
                candidates[0].url: _extraction(
                    event_date=date(2020, 4, 10),
                    title="Authority announces an early policy",
                    summary="The authority announced an early policy.",
                    event_type="policy announcement",
                ),
                candidates[1].url: _extraction(
                    event_date=date(2026, 1, 14),
                    title="Company launches a later product",
                    summary="The company launched a later product.",
                    event_type="product launch",
                ),
            },
        )
    )

    report = discover_external_events(
        project, scope="timeframe", provider=provider, max_results=8
    )

    request, _ = provider.calls[0]
    assert len(provider.calls) == 1
    assert request.allowed_start == date(2020, 1, 1)
    assert request.allowed_end == date(2026, 2, 1)
    assert {item.event_date.year for item in report.events} == {2020, 2026}


def test_empty_research_attempt_is_not_cached_as_success() -> None:
    provider = ScriptedProvider(AutonomousResearchResponse())

    project = discover_research_highlights(
        _project(), scope="timeframe", provider=provider
    )

    assert project.research_cache_key is None
    assert project.research_cache_updated_at is not None
    assert len(provider.calls) == 2
