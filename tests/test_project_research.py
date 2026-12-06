from datetime import date
from pathlib import Path

from datareel.project_research import (
    ProjectResearchError,
    concise_research_title,
    discover_research_highlights,
    set_research_highlight_selected,
)
from datareel.project_text import (
    generate_story_moment_ai,
    override_story_moment_copy,
    select_story_moment_copy,
)
from datareel.project_workflow import create_csv_project, set_project_chart
from datareel.research_events import (
    AgentResearchEvent,
    AgentResearchEvidence,
    AgentResearchSource,
    AutonomousResearchResponse,
)
from datareel.text_generation import ProviderTextOptionSet

FIXTURES = Path(__file__).parent / "fixtures"


class FakeResearchProvider:
    provider_id = "fake-research"
    model_id = "fixture-agent"

    def research(self, request, *, recovery_feedback=None):
        assert request.ai_context == "AI model market shares"
        assert request.series_labels == ["OpenAI", "Anthropic", "Google"]
        assert request.allowed_start == date(2026, 1, 1)
        assert request.allowed_end == date(2026, 2, 1)
        assert recovery_feedback is None
        return AutonomousResearchResponse(
            events=[
                AgentResearchEvent(
                    event_date=date(2026, 1, 14),
                    title="Anthropic announces enterprise launch",
                    summary="Anthropic announced a new enterprise product.",
                    event_type="company announcement",
                    event_category="company launch",
                    sources=[
                        AgentResearchSource(
                            source_id="source_reuters",
                            name="Reuters",
                            title="Anthropic announces enterprise launch",
                            url="https://reuters.com/example/anthropic-launch",
                            publication_date=date(2026, 1, 15),
                            source_kind="news",
                        ),
                        AgentResearchSource(
                            source_id="source_specialist",
                            name="Tech publication",
                            title="Anthropic announces its enterprise launch",
                            url="https://example.com/anthropic-enterprise-launch",
                            publication_date=date(2026, 1, 15),
                            source_kind="specialist",
                        )
                    ],
                    primary_source_id="source_reuters",
                    date_evidence=AgentResearchEvidence(
                        source_id="source_reuters",
                        text="Anthropic announced it on January 14, 2026.",
                    ),
                    event_evidence=AgentResearchEvidence(
                        source_id="source_reuters",
                        text="Anthropic announced a new enterprise product.",
                    ),
                    date_confidence="high",
                    topic_relevance=0.9,
                    event_specificity=0.9,
                    historical_significance=0.7,
                    related_series_labels=["Anthropic"],
                )
            ]
        )


class FakeResearchCopyProvider:
    provider_id = "research-copy-test"
    model_id = "research-copy-test"

    def generate(self, context, mode, _prompt_version):
        assert mode == "research"
        assert context.current_event.event_type == "external_event"
        return ProviderTextOptionSet(
            recommended_option_id="research-ai-1",
            options=[
                {"id": "research-ai-1", "text": "{{source_title}}", "style": "factual"},
                {
                    "id": "research-ai-2",
                    "text": "Update: {{source_title}}",
                    "style": "editorial",
                },
                {
                    "id": "research-ai-3",
                    "text": "{{source_title}} draws attention",
                    "style": "engaging",
                },
            ],
        )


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


def test_research_requires_context_without_changing_normal_project_creation() -> None:
    project = _project().model_copy(update={"ai_context": None})

    from pytest import raises

    with raises(ProjectResearchError, match="What is this data about"):
        discover_research_highlights(
            project, scope="timeframe", provider=FakeResearchProvider()
        )


def test_research_events_are_independent_clustered_and_unselected() -> None:
    project = discover_research_highlights(
        _project(), scope="timeframe", provider=FakeResearchProvider()
    )

    assert len(project.research_highlights) == 1
    event = project.research_highlights[0]
    assert event.source_type == "research"
    assert event.validation_status == "validated"
    assert event.event_category == "company launch"
    assert event.selected is False
    assert len(event.citations) == 2
    assert event.citations[0].publisher == "Reuters"
    assert event.primary_source_id == "source_reuters"
    assert event.event_evidence_source_id == "source_reuters"
    assert event.date_evidence_source_id == "source_reuters"
    assert next(
        citation
        for citation in event.citations
        if citation.id == event.event_evidence_source_id
    ).publisher == "Reuters"
    assert event.nearby_movement_ids == []
    assert "cause" not in event.summary.casefold()
    assert project.highlights == []


def test_selected_research_event_schedules_without_movement_geometry() -> None:
    project = discover_research_highlights(
        _project(), scope="timeframe", provider=FakeResearchProvider()
    )
    event_id = project.research_highlights[0].id

    selected = set_research_highlight_selected(project, event_id, selected=True)

    assert selected.highlights == []
    assert selected.research_highlights[0].selected is True
    assert selected.research_highlights[0].active_copy is not None
    assert selected.research_highlights[0].active_copy.source == "research"
    assert (
        selected.research_highlights[0].active_copy.text
        == selected.research_highlights[0].headline
    )
    assert [item.highlight_id for item in selected.highlight_timeline] == [event_id]


def test_long_research_summary_uses_cited_headline_as_renderer_safe_copy() -> None:
    project = discover_research_highlights(
        _project(), scope="timeframe", provider=FakeResearchProvider()
    )
    event = project.research_highlights[0].model_copy(
        update={"summary": "Long cited summary. " * 40}
    )
    project = project.model_copy(update={"research_highlights": [event]})

    selected = set_research_highlight_selected(project, event.id, selected=True)

    assert selected.research_highlights[0].summary == event.summary
    assert selected.research_highlights[0].active_copy is not None
    assert selected.research_highlights[0].active_copy.text == event.headline


def test_research_chart_title_is_short_while_summary_remains_detailed() -> None:
    detailed = (
        "On January 10, 2024, the Securities and Exchange Commission approves "
        "the listing and trading of multiple spot exchange-traded products."
    )

    title = concise_research_title(detailed)

    assert 3 <= len(title.split()) <= 6
    assert "January" not in title
    assert title != detailed


def test_research_chart_title_removes_citation_suffix_and_caps_six_words() -> None:
    title = concise_research_title(
        "Authority approves landmark market structure reform [Source: Reuters]"
    )

    assert len(title.split()) <= 6
    assert "Source" not in title
    assert "Reuters" not in title


def test_research_stable_id_and_selection_survive_rediscovery() -> None:
    first = discover_research_highlights(
        _project(), scope="timeframe", provider=FakeResearchProvider()
    )
    selected = set_research_highlight_selected(
        first, first.research_highlights[0].id, selected=True
    )

    rediscovered = discover_research_highlights(
        selected, scope="timeframe", provider=FakeResearchProvider()
    )

    assert rediscovered.research_highlights[0].id == first.research_highlights[0].id
    assert rediscovered.research_highlights[0].selected is True


def test_research_ai_and_manual_copy_use_the_same_active_copy_contract() -> None:
    discovered = discover_research_highlights(
        _project(), scope="timeframe", provider=FakeResearchProvider()
    )
    event_id = discovered.research_highlights[0].id
    selected = set_research_highlight_selected(discovered, event_id, selected=True)
    original = selected.research_highlights[0].active_copy

    generated = generate_story_moment_ai(
        selected, story_moment_id=event_id, provider=FakeResearchCopyProvider()
    )
    assert generated.research_highlights[0].active_copy == original
    option = generated.research_highlights[0].ai_copy_options[-1]
    chosen = select_story_moment_copy(
        generated, story_moment_id=event_id, option_id=option.id
    )
    assert chosen.research_highlights[0].active_copy.source == "ai"

    edited = override_story_moment_copy(
        chosen, story_moment_id=event_id, text="Reviewed\nresearch wording"
    )
    assert edited.research_highlights[0].active_copy.source == "manual"
    assert edited.research_highlights[0].active_copy.text == (
        "Reviewed\nresearch wording"
    )
    assert (
        edited.research_highlights[0].citations
        == selected.research_highlights[0].citations
    )
