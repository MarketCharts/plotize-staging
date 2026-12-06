"""Numeric facts and semantic identifiers must not share a blanket allowlist."""

import logging

import pytest
from test_multi_series_ai import election_project
from test_text_generation import Provider, context, facts, polymarket_context

from datareel.project_highlights import add_manual_highlight
from datareel.project_text import generate_story_moment_ai
from datareel.text_generation import (
    NumericClaimValidationError,
    generate_presentation_text,
    unsupported_numeric_tokens,
    validate_option_text,
)


def election_context():
    result = context(highlight_id="numeric-election")
    return result.model_copy(
        update={
            "ai_context": "Who will win the 2028 US presidential election?",
            "polymarket_context": polymarket_context().model_copy(
                update={
                    "event_title": "Presidential Election Winner 2028",
                    "selected_market_question": "Will Anthropic win in 2028?",
                }
            ),
        }
    )


@pytest.mark.parametrize(
    "text",
    [
        "Anthropic's 2028 election chances rise",
        "2028 odds rise for Anthropic",
        "Anthropic reaches 40% in 2028",
        "Anthropic gains +16 percentage points",
        "Anthropic gains +16 pp in 2028",
    "Anthropic election odds by 2028",
        "Anthropic rises on January 3, 2026",
        "Anthropic rises on 3 Jan 2026",
    ],
)
def test_topic_years_verified_probability_facts_and_dates_are_accepted(text):
    assert validate_option_text(text, election_context(), "story") == text


@pytest.mark.parametrize(
    "text",
    [
        "Anthropic gains 99% in 2028",
        "Anthropic reaches 140%",
        "Anthropic reaches -40%",
        "Anthropic reaches - 40%",
        "Anthropic gains 2028%",
        "Anthropic gains + 2028",
        "Anthropic gains 2028 votes",
    "Anthropic gains 2028 bps",
        "Anthropic reaches $2028",
        "Anthropic reaches 2028",
        "Anthropic's 2029 odds rise",
        "Anthropic gains +16%",  # Verified change is pp, not relative percent.
        "Anthropic gains 24 percentage points",  # 24% is a level, not a change.
        "Anthropic rises on 2026-01-02",  # Not a supplied movement boundary.
        "Anthropic rises on January 2, 2028",
    ],
)
def test_context_numbers_never_authorize_unverified_measurements(text):
    with pytest.raises(NumericClaimValidationError):
        validate_option_text(text, election_context(), "story")


@pytest.mark.parametrize(
    "subject,text",
    [
        ("GPT-5.2 usage", "GPT-5.2 usage rises"),
        ("Model 3 registrations", "Model 3 registrations rise"),
        ("v2.1 adoption", "v2.1 users increase"),
        ("COVID-19 cases", "COVID-19 cases rise"),
        ("Route 66 traffic", "Route 66 traffic increases"),
        ("S&P500 index", "S&P500 advances"),
    ],
)
def test_complete_known_model_version_and_numeric_names_are_identifiers(subject, text):
    current = context().model_copy(update={"ai_context": subject})
    assert validate_option_text(text, current, "story") == text


@pytest.mark.parametrize(
    "text",
    [
        "v2.2 usage rises",
        "v2.1% usage rises",
        "GPT-6 users increase",
        "Model 4 registrations rise",
        "Usage increases 2.1%",
    ],
)
def test_identifiers_do_not_authorize_new_versions_or_numeric_claims(text):
    current = context().model_copy(
        update={"ai_context": "GPT-5.2, v2.1 and Model 3 usage"}
    )
    with pytest.raises(NumericClaimValidationError):
        validate_option_text(text, current, "story")


def test_whole_fact_boundaries_prevent_partial_numeric_substitution():
    current = context()
    current.approved_formatted_facts["rank"] = "1"
    with pytest.raises(NumericClaimValidationError):
        validate_option_text("Anthropic reaches 140%", current, "story")
    assert validate_option_text("Anthropic reaches rank 1", current, "story")
    assert unsupported_numeric_tokens("Anthropic gains 2028%", election_context()) == [
        "2028"
    ]


def test_market_title_alone_can_supply_topic_year_without_numeric_measurement():
    current = election_context().model_copy(
        update={"ai_context": "Presidential election probabilities"}
    )
    assert validate_option_text("Anthropic's 2028 chances rise", current, "story")
    with pytest.raises(NumericClaimValidationError):
        validate_option_text("Anthropic's chances reach 2028%", current, "story")


def test_context_measurements_and_raw_filenames_are_not_approved_numeric_facts():
    current = context().model_copy(
        update={"ai_context": "A report mentions 99% and data2028.csv"}
    )
    with pytest.raises(NumericClaimValidationError):
        validate_option_text("Anthropic reaches 99%", current, "story")
    with pytest.raises(NumericClaimValidationError):
        validate_option_text("Anthropic's 2028 chances rise", current, "story")


@pytest.mark.parametrize("index", range(4))
def test_multi_series_election_keeps_valid_siblings_and_exact_selected_facts(index):
    project = election_project()
    series = project.selected_series[index]
    project = add_manual_highlight(
        project,
        series_id=series.source,
        start_timestamp=series.points[0].timestamp,
        end_timestamp=series.points[-1].timestamp,
        highlight_id=f"numeric-{index}",
    )
    original = project.highlights[0].active_copy

    class ElectionProvider:
        provider_id = "numeric-election"
        model_id = f"numeric-election-{index}"
        calls = 0

        def generate(self, supplied, _mode, _version):
            self.calls += 1
            name = supplied.current_event.series_label.split()[-1]
            return {
                "recommended_option_id": "year",
                "options": [
                    {
                        "id": "year",
                        "text": f"{name}'s 2028 odds shift",
                        "style": "neutral",
                    },
                    {
                        "id": "value",
                        "text": f"{name} finishes at {{{{end_value}}}}",
                        "style": "precise",
                    },
                    {"id": "bad", "text": f"{name} reaches 99%", "style": "bad"},
                    {"id": "bad-unit", "text": f"{name} reaches 2028%", "style": "bad"},
                ],
                "source_ids": [],
            }

    provider = ElectionProvider()
    result = generate_story_moment_ai(
        project, story_moment_id=f"numeric-{index}", provider=provider
    )
    assert provider.calls == 1
    assert result.highlights[0].active_copy == original
    titles = [option.text for option in result.highlights[0].ai_copy_options]
    assert any("2028 odds" in title for title in titles)
    assert not any("99%" in title or "2028%" in title for title in titles)


@pytest.mark.parametrize("debug", [False, True])
def test_rejection_diagnostics_are_opt_in_and_credentials_are_redacted(
    debug, monkeypatch, caplog
):
    monkeypatch.setenv("DATAREEL_AI_DEBUG_TITLES", str(debug).lower())
    monkeypatch.setenv("DATAREEL_TEXT_API_KEY", "secret123")
    provider = Provider(
        [
            {"id": "bad", "text": "Anthropic gains 99% secret123", "style": "bad"},
            {"id": "ok", "text": "Anthropic moves higher", "style": "neutral"},
        ]
    )
    current = context(highlight_id=f"debug-numeric-{debug}")
    with caplog.at_level(logging.INFO, logger="datareel.text_generation"):
        result = generate_presentation_text(
            facts(), mode="story", context=current, provider=provider
        )
    assert result.status == "generated"
    record = next(
        record for record in caplog.records if record.msg == "title_option_rejected"
    )
    assert "99" in record.unsupported_numeric_tokens
    assert hasattr(record, "rejected_title") == debug
    if debug:
        assert "secret123" not in record.rejected_title
        assert "[redacted]" in record.rejected_title
