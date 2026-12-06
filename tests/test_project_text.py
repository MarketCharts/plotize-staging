from datetime import date
from pathlib import Path

from datareel.project_highlights import add_manual_highlight, select_detected_highlight
from datareel.project_text import (
    ProjectTextError,
    _format_duration,
    generate_project_text,
    generate_story_moment_ai,
    override_project_text,
    override_story_moment_copy,
    select_project_text_option,
    select_story_moment_copy,
)
from datareel.project_workflow import (
    create_csv_project,
    set_project_chart,
    set_project_design,
)
from datareel.text_generation import ProviderTextOptionSet, ResearchSourceCandidate

FIXTURES = Path(__file__).parent / "fixtures"


def test_project_text_formats_durations_for_people_not_iso_strings() -> None:
    from datetime import timedelta

    assert _format_duration(timedelta(days=7, minutes=30, seconds=1)) == (
        "7 days 30 minutes"
    )
    assert _format_duration(timedelta(hours=2, minutes=15)) == "2 hours 15 minutes"


def project():
    result = create_csv_project(
        path=FIXTURES / "csv_multi_wide.csv",
        title="Text project",
        input_format="wide",
        time_column="timestamp",
        category_column=None,
        value_columns=["OpenAI", "Anthropic", "Google"],
        series_labels=None,
        unit="percent",
    )
    selected = select_detected_highlight(
        set_project_chart(result, "line"), rank=1, highlight_id="primary"
    )
    return selected.model_copy(update={"ai_context": "AI model market shares"})


class ResearchProvider:
    provider_id = "research-test"

    def search(self, context):
        assert context.highlight_id == "primary"
        assert context.ai_context == "AI model market shares"
        assert context.chart_context is not None
        assert "Anthropic" in context.chart_context.series_labels
        return [
            ResearchSourceCandidate(
                title="Quarterly update",
                publisher="Example",
                url="https://example.com/update",
                publication_date=date(2026, 1, 2),
                excerpt="Update published before the movement.",
                evidence_classification="timing_coincidence",
            )
        ]


class AiProvider:
    provider_id = "ai-test"
    model_id = "copy-test"

    def generate(self, context, _mode, _prompt_version):
        assert context.ai_context == "AI model market shares"
        assert context.chart_context is not None
        assert context.chart_context.chart_type == "line"
        templates = (
            [
                ("factual", "{{source_title}}"),
                ("editorial", "Update: {{source_title}}"),
                ("engaging", "{{source_title}} draws attention"),
                ("hook", "{{source_title}} enters the timeline"),
            ]
            if context.current_event.event_type == "external_event"
            else [
                ("factual", "{{series_label}} moves {{signed_change}}"),
                ("editorial", "{{series_label}} shifts by {{signed_change}}"),
                ("engaging", "A {{signed_change}} move for {{series_label}}"),
                ("hook", "{{series_label}} changes {{signed_change}}"),
            ]
        )
        return ProviderTextOptionSet(
            recommended_option_id="ai-1",
            options=[
                {"id": f"ai-{index}", "style": style, "text": text}
                for index, (style, text) in enumerate(templates, start=1)
            ],
        )


class FailingAiProvider:
    provider_id = "ai-failure"
    model_id = "copy-test"

    def generate(self, _context, _mode, _prompt_version):
        raise ValueError("provider unavailable")


class NaturalSubjectProvider:
    provider_id = "natural-subject-test"
    model_id = "natural-subject-test"

    def __init__(self) -> None:
        self.context = None

    def generate(self, context, _mode, _prompt_version):
        self.context = context
        return ProviderTextOptionSet(
            recommended_option_id="natural-1",
            options=[
                {
                    "id": "raw-name",
                    "text": "Bitcoin H23898 (1) completes the comeback",
                    "style": "bad",
                },
                {
                    "id": "natural-1",
                    "text": "Bitcoin rebounds sharply",
                    "style": "engaging",
                },
                {
                    "id": "natural-2",
                    "text": "BTC recovers strongly",
                    "style": "minimal",
                },
                {
                    "id": "natural-3",
                    "text": "A major Bitcoin rebound",
                    "style": "editorial",
                },
            ],
        )


def test_project_fact_options_selection_and_manual_edit_are_export_active() -> None:
    generated = generate_project_text(project(), mode="fact")
    record = generated.generated_text[0]
    assert len(record.options) >= 3

    selected = select_project_text_option(
        generated, generation_index=0, option_id=record.options[-1].id
    )
    assert (
        selected.highlights[0].selected_text.highlight_text == record.options[-1].text
    )

    edited = override_project_text(
        selected, generation_index=0, highlight_text="OpenAI moves higher"
    )
    assert edited.generated_text[0].status == "edited"
    assert edited.highlights[0].selected_text.highlight_text == "OpenAI moves higher"


def test_generation_can_target_each_enabled_highlight_independently() -> None:
    initial = project()
    second_series = initial.selected_series[1]
    with_second = add_manual_highlight(
        initial,
        series_id=second_series.source,
        start_timestamp=second_series.points[0].timestamp,
        end_timestamp=second_series.points[-1].timestamp,
        highlight_id="second-highlight",
    )

    generated = generate_project_text(
        with_second, mode="fact", highlight_id="second-highlight"
    )

    assert generated.generated_text[0].highlight_id == "second-highlight"
    second = next(
        item for item in generated.highlights if item.id == "second-highlight"
    )
    primary = next(item for item in generated.highlights if item.id == "primary")
    assert (
        second.selected_text.highlight_text
        == generated.generated_text[0].generated_text.highlight_text
    )
    assert primary.active_copy is not None
    assert primary.active_copy.source == "default"


def test_selected_movement_has_verified_default_copy_without_an_llm() -> None:
    selected = project()
    highlight = selected.highlights[0]

    assert highlight.active_copy is not None
    assert highlight.active_copy.source == "default"
    assert len(highlight.default_copy_options) >= 3
    assert all(
        "cause" not in item.text.casefold()
        for item in highlight.default_copy_options
    )
    assert any(
        "percentage points" in item.text for item in highlight.default_copy_options
    )
    assert any("2026" in item.text for item in highlight.default_copy_options)


def test_normal_import_and_deterministic_fact_copy_do_not_require_ai_context() -> None:
    imported = project().model_copy(update={"ai_context": None})

    generated = generate_project_text(imported, mode="fact")

    assert generated.ai_context is None
    assert generated.generated_text[0].generation_mode == "fact"


def test_ai_title_requires_user_confirmed_context() -> None:
    imported = project().model_copy(update={"ai_context": None})

    from pytest import raises

    with raises(ProjectTextError, match="What is this data about"):
        generate_story_moment_ai(
            imported, story_moment_id="primary", provider=AiProvider()
        )


def test_ai_title_uses_confirmed_context_instead_of_noisy_raw_filename() -> None:
    current = project()
    series_id = current.highlights[0].series_id
    current = current.model_copy(
        update={
            "ai_context": "bitcoin price in usd",
            "selected_series": [
                item.model_copy(update={"label": "Bitcoin H23898 (1)"})
                if item.source == series_id
                else item
                for item in current.selected_series
            ],
        }
    )
    provider = NaturalSubjectProvider()

    generated = generate_story_moment_ai(
        current, story_moment_id="primary", provider=provider
    )

    assert provider.context.naming_context.ai_context == "bitcoin price in usd"
    assert provider.context.naming_context.user_facing_series_name is None
    assert provider.context.naming_context.raw_source_name == "Bitcoin H23898 (1)"
    assert provider.context.naming_context.raw_source_name_quality == "noisy"
    assert provider.context.current_event.series_label == "bitcoin price in usd"
    assert "Bitcoin H23898 (1)" not in provider.context.chart_context.series_labels
    options = generated.highlights[0].ai_copy_options
    assert any(item.text == "Bitcoin rebounds sharply" for item in options)
    assert all("H23898" not in item.text for item in options)


def test_explicit_user_display_name_remains_authoritative_when_machine_like() -> None:
    current = project()
    series_id = current.highlights[0].series_id
    raw_name = "Bitcoin H23898 (1)"
    current = current.model_copy(
        update={
            "ai_context": "bitcoin price in usd",
            "selected_series": [
                item.model_copy(update={"label": raw_name})
                if item.source == series_id
                else item
                for item in current.selected_series
            ],
        }
    )
    current = set_project_design(
        current, None, series_labels={series_id: raw_name}
    )

    class ExplicitNameProvider:
        provider_id = "explicit-name-test"
        model_id = "explicit-name-test"

        def generate(self, context, _mode, _prompt_version):
            assert context.naming_context.user_facing_series_name == raw_name
            return ProviderTextOptionSet(
                recommended_option_id="one",
                options=[
                    {"id": "one", "text": f"{raw_name} rebounds", "style": "one"},
                    {"id": "two", "text": f"Rise for {raw_name}", "style": "two"},
                    {"id": "three", "text": f"{raw_name} moves", "style": "three"},
                ],
            )

    generated = generate_story_moment_ai(
        current, story_moment_id="primary", provider=ExplicitNameProvider()
    )

    assert any(
        raw_name in item.text for item in generated.highlights[0].ai_copy_options
    )


def test_ai_options_are_explicit_and_do_not_replace_active_copy() -> None:
    selected = project()
    original = selected.highlights[0].active_copy

    generated = generate_story_moment_ai(
        selected, story_moment_id="primary", provider=AiProvider()
    )
    highlight = generated.highlights[0]

    assert original is not None
    assert highlight.active_copy == original
    assert len(highlight.ai_copy_options) == 4
    chosen = select_story_moment_copy(
        generated,
        story_moment_id="primary",
        option_id=highlight.ai_copy_options[-1].id,
    )
    assert chosen.highlights[0].active_copy.source == "ai"
    assert chosen.highlights[0].active_copy.text == highlight.ai_copy_options[-1].text


def test_ai_failure_and_later_generation_preserve_manual_copy() -> None:
    selected = project()
    manual = override_story_moment_copy(
        selected,
        story_moment_id="primary",
        text="Manual first line\\nManual second line",
    )
    assert manual.highlights[0].active_copy.text == (
        "Manual first line\nManual second line"
    )
    assert manual.highlights[0].active_copy.source == "manual"

    from pytest import raises

    with raises(ValueError, match="Your current title was kept"):
        generate_story_moment_ai(
            manual, story_moment_id="primary", provider=FailingAiProvider()
        )
    generated = generate_story_moment_ai(
        manual, story_moment_id="primary", provider=AiProvider()
    )
    assert generated.highlights[0].active_copy == manual.highlights[0].active_copy


def test_active_copy_survives_round_trip_and_display_name_changes() -> None:
    selected = project()
    manual = override_story_moment_copy(
        selected,
        story_moment_id="primary",
        text="Frozen user wording",
    )
    renamed = set_project_design(
        manual,
        None,
        series_labels={manual.highlights[0].series_id: "A new display name"},
    )

    from datareel.project import ProjectSpec

    reloaded = ProjectSpec.model_validate_json(renamed.model_dump_json(by_alias=True))

    assert reloaded.highlights[0].active_copy is not None
    assert reloaded.highlights[0].active_copy.text == "Frozen user wording"
    assert reloaded.highlights[0].active_copy.source == "manual"


def test_research_retrieves_and_persists_classified_sources() -> None:
    generated = generate_project_text(
        project(), mode="research", research_provider=ResearchProvider()
    )
    record = generated.generated_text[0]

    assert generated.research_results[0].evidence_classification == "timing_coincidence"
    assert len(record.options) >= 3
    assert record.status == "fallback"
