"""Provider wire contracts and safe, actionable failure regressions."""

import json
import os
import subprocess
import sys
from datetime import date
from pathlib import Path

import httpx
import pytest
from agent_response import agent_response
from test_api_project_editing import _created_project, _premium_client
from test_multi_series_ai import election_project
from test_text_generation import context, facts

from datareel.project_research import (
    ProjectResearchProviderError,
    discover_research_highlights,
)
from datareel.research_events import AutonomousResearchRequest
from datareel.text_generation import (
    HttpJsonTextProvider,
    PerplexityAgentProvider,
    ProviderRequestError,
    ai_failure_message,
    generate_presentation_text,
)


def title_response(source_ids):
    return {
        "recommended_option_id": "one",
        "source_ids": source_ids,
        "used_fact_keys": ["signed_change"],
        "options": [
            {
                "id": "one",
                "text": "Anthropic gains {{signed_change}}",
                "style": "precise",
            }
        ],
    }


@pytest.mark.parametrize(
    "source_ids,valid", [([], True), (["movement-1"], False), (["source-1"], False)]
)
def test_movement_data_is_evidence_not_an_external_source(source_ids, valid):
    calls = []

    def handler(request):
        payload = json.loads(request.content)
        policy = json.loads(payload["messages"][1]["content"])["evidence_policy"]
        assert policy["allowed_source_ids"] == []
        assert "source_ids: []" in policy["source_ids_rule"]
        calls.append(payload)
        return httpx.Response(
            200,
            json={
                "choices": [
                    {"message": {"content": json.dumps(title_response(source_ids))}}
                ]
            },
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        provider = HttpJsonTextProvider(
            endpoint="https://example.com/chat",
            api_key="secret",
            model_id=f"source-test-{source_ids}",
            client=client,
        )
        result = generate_presentation_text(
            facts(),
            mode="story",
            context=context(highlight_id=f"source-case-{source_ids}"),
            provider=provider,
        )
    assert (result.status == "generated") is valid
    assert len(calls) == 1
    if not valid:
        assert "unknown source" in result.fallback_reason


def research_request():
    return AutonomousResearchRequest(
        ai_context="Renewable energy generation",
        chart_title="Generation by country",
        series_labels=["France", "Germany"],
        allowed_start=date(2024, 1, 1),
        allowed_end=date(2025, 1, 1),
        max_events=3,
        mode="timeframe",
    )


@pytest.mark.parametrize(
    "status,word",
    [
        (401, "API key"),
        (403, "permissions"),
        (404, "endpoint"),
        (429, "quota"),
        (500, "complete"),
    ],
)
def test_agent_failures_are_actionable_not_empty_and_never_retried(
    status, word, caplog
):
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(status, json={"error": "SECRET BODY"})

    original = election_project()
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        provider = PerplexityAgentProvider(api_key="SECRET KEY", client=client)
        with pytest.raises(ProjectResearchProviderError) as error:
            discover_research_highlights(original, provider=provider)
    assert word in str(error.value)
    assert "saved events were kept" in str(error.value)
    assert len(calls) == 1
    assert "SECRET" not in str(error.value) + caplog.text
    assert not original.research_highlights


@pytest.mark.parametrize(
    "kind", ["search_results", "fetch_url_results", "annotation", "nested_annotation"]
)
def test_agent_sources_and_citations_are_extracted_without_extra_llm_calls(kind):
    url = "https://example.com/renewable-energy-law"
    body = agent_response(
        {
            "events": [
                {
                    "start_date": "2024-06-03",
                    "end_date": "2024-06-03",
                    "title": "Government passes renewable energy law",
                    "primary_source": {"name": "Example News", "url": url},
                    "supporting_sources": [],
                }
            ]
        }
    )
    if kind.endswith("annotation"):
        citation = {"url": url, "title": "Renewable law report"}
        if kind == "nested_annotation":
            citation = {"type": "url_citation", "url_citation": citation}
        body["output"][1]["content"][0]["annotations"] = [citation]
    else:
        body["output"][0] = {
            "type": kind,
            "results": [
                {"url": url, "date": "2024-06-04", "title": "Renewable law report"}
            ],
        }
    calls = []

    def handler(request):
        calls.append(request)
        payload = json.loads(request.content)
        assert payload["preset"] == "low"
        assert payload["store"] is False
        assert payload["response_format"]["json_schema"]["name"] == "datareel_events"
        schema = payload["response_format"]["json_schema"]["schema"]
        assert schema["required"] == ["events"]
        assert "supporting_sources" in schema["$defs"]["ResearchAgentEvent"]["required"]
        assert payload["tools"] == [{"type": "web_search"}, {"type": "fetch_url"}]
        assert (
            not {"messages", "model", "max_tokens", "reasoning_effort"} & payload.keys()
        )
        assert (
            json.loads(payload["input"])["ai_context"] == "Renewable energy generation"
        )
        return httpx.Response(200, json=body)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result = PerplexityAgentProvider(api_key="test", client=client).research(
            research_request()
        )
    assert len(calls) == 1
    assert result.events[0].sources[0].url == url
    assert result.events[0].event_date == date(2024, 6, 3)
    assert result.events[0].sources[0].title == "Renewable law report"
    if not kind.endswith("annotation"):
        assert result.events[0].sources[0].publication_date == date(2024, 6, 4)


def test_ungrounded_source_and_incomplete_agent_response_are_not_accepted():
    body = agent_response(
        {
            "events": [
                {
                    "start_date": "2024-06-03",
                    "end_date": "2024-06-03",
                    "title": "Government passes renewable energy law",
                    "primary_source": {
                        "name": "Unverified",
                        "url": "https://example.com/invented",
                    },
                    "supporting_sources": [],
                }
            ]
        }
    )
    with httpx.Client(
        transport=httpx.MockTransport(lambda _: httpx.Response(200, json=body))
    ) as client:
        provider = PerplexityAgentProvider(api_key="test", client=client)
        result = provider.research(research_request())
        assert not result.events
        assert "unknown source" in result.parsing_rejections[0]
        body["status"] = "incomplete"
        with pytest.raises(ProviderRequestError, match="did not complete"):
            provider.research(research_request())


def test_agent_environment_and_compose_contract(monkeypatch):
    monkeypatch.delenv("DATAREEL_PERPLEXITY_API_KEY", raising=False)
    assert PerplexityAgentProvider.from_environment() is None
    monkeypatch.setenv("DATAREEL_PERPLEXITY_API_KEY", "test")
    monkeypatch.delenv("DATAREEL_PERPLEXITY_ENDPOINT", raising=False)
    monkeypatch.delenv("DATAREEL_PERPLEXITY_PRESET", raising=False)
    provider = PerplexityAgentProvider.from_environment()
    assert provider.endpoint == "https://api.perplexity.ai/v1/agent"
    assert provider.preset == "low"
    monkeypatch.setenv("DATAREEL_PERPLEXITY_PRESET", "medium")
    assert PerplexityAgentProvider.from_environment().preset == "medium"
    template = Path("deploy/settings.variables.example")
    if not template.is_file():
        template = Path("deploy/.env.example")
    for path in (Path("compose.yaml"), template):
        text = path.read_text(encoding="utf-8")
        assert "PLOTIZE_PERPLEXITY_PRESET" in text
        assert "PLOTIZE_PERPLEXITY_API_KEY" in text
        assert "sonar-deep-research" not in text
        assert "REASONING_EFFORT" not in text
    assert "API key" in ai_failure_message("No configured credentials")
    with pytest.raises(ProviderRequestError, match="configuration"):
        PerplexityAgentProvider(
            api_key="test", endpoint="https://api.perplexity.ai/v1/sonar"
        )


def test_provider_timeout_clearly_identified():
    def handler(request):
        raise httpx.ReadTimeout("secret-url", request=request)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        provider = PerplexityAgentProvider(api_key="test", client=client)
        with pytest.raises(ProviderRequestError, match="timed out"):
            provider.research(research_request())


def test_research_usage_cost_logging_is_allowlisted_and_survives_json_formatter(caplog):
    import logging

    from datareel.api.logging import JsonFormatter

    body = agent_response({"events": []})
    body["usage"] = {
        "input_tokens": 100,
        "output_tokens": 20,
        "total_tokens": 120,
        "secret": "NEVER LOG THIS",
        "cost": {
            "currency": "USD",
            "input_cost": 0.001,
            "output_cost": 0.002,
            "tool_calls_cost": 0.0025,
            "total_cost": 0.0055,
            "headers": "NEVER LOG THIS",
        },
    }
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(200, json=body)

    with caplog.at_level(logging.INFO, logger="datareel.text_generation"):
        with httpx.Client(transport=httpx.MockTransport(handler)) as client:
            provider = PerplexityAgentProvider(api_key="NEVER LOG THIS", client=client)
            assert provider.research(research_request()).events == []
    record = next(
        record for record in caplog.records if record.msg == "research_provider_usage"
    )
    logged = json.loads(JsonFormatter().format(record))
    assert logged["model_id"] == "preset:low"
    assert logged["research_usage"]["total_tokens"] == 120
    assert logged["research_usage"]["cost"]["total_cost"] == 0.0055
    assert logged["research_usage"]["cost"]["tool_calls_cost"] == 0.0025
    assert "NEVER LOG THIS" not in json.dumps(logged)
    assert len(calls) == 1


@pytest.mark.parametrize(
    "usage",
    [
        None,
        {},
        {"input_tokens": "SECRET", "cost": {"total_cost": "SECRET"}},
        {"total_tokens": True, "cost": {"total_cost": float("inf")}},
    ],
)
def test_missing_or_invalid_usage_never_breaks_research_or_logs_raw_metadata(
    usage, caplog
):
    import logging

    with caplog.at_level(logging.INFO, logger="datareel.text_generation"):
        PerplexityAgentProvider(api_key="test")._log_research_usage({"usage": usage})
    assert not [
        record for record in caplog.records if record.msg == "research_provider_usage"
    ]


def test_saved_research_highlights_survive_default_preset_change():
    from test_project_research import FakeResearchProvider, _project

    from datareel.project import ProjectSpec

    saved = discover_research_highlights(_project(), provider=FakeResearchProvider())
    assert saved.research_highlights
    restored = ProjectSpec.model_validate_json(saved.model_dump_json())
    assert restored.research_highlights == saved.research_highlights
    assert restored.research_cache_key == saved.research_cache_key
    assert PerplexityAgentProvider(api_key="test").model_id == "preset:low"


@pytest.mark.parametrize(
    "status,body,category",
    [
        (401, {"error": "Insufficient API credits"}, "billing_or_quota"),
        (
            401,
            {
                "error": {
                    "type": "authentication_error",
                    "code": "invalid_api_key",
                    "message": "Invalid API key SECRET",
                }
            },
            "invalid_credentials",
        ),
        (
            403,
            {"error": {"message": "Insufficient permissions for this project SECRET"}},
            "permission_denied",
        ),
        (401, {"error": {"message": "Unsupported model SECRET"}}, "configuration"),
    ],
)
def test_authentication_only_checks_classify_safe_error_body_without_retry(
    status, body, category
):
    calls = []

    def handler(request):
        calls.append(request)
        assert str(request.url) == "https://api.perplexity.ai/v1/agent"
        assert request.headers["Authorization"] == "Bearer SECRET"
        payload = json.loads(request.content)
        assert payload["preset"] == "low"
        assert payload["tool_choice"] == "none"
        assert payload["max_steps"] == 1
        assert payload["max_output_tokens"] == 128
        assert "events" not in payload["input"]
        return httpx.Response(status, json=body)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        provider = PerplexityAgentProvider(api_key="SECRET", client=client)
        with pytest.raises(ProviderRequestError) as error:
            provider.check_authentication()
    assert category in str(error.value)
    assert "SECRET" not in str(error.value)
    assert len(calls) == 1
    message = ai_failure_message(str(error.value), research=True)
    if category == "billing_or_quota":
        assert "billing" in message and "rejected the API key" not in message
    if category == "configuration":
        assert "endpoint" in message and "rejected the API key" not in message


@pytest.mark.parametrize("status", ["completed", "incomplete"])
def test_authentication_smoke_success_is_not_an_event_quality_result(status):
    def handler(request):
        body = agent_response("OK")
        body["status"] = status
        return httpx.Response(200, json=body)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result = PerplexityAgentProvider(
            api_key="test", client=client
        ).check_authentication()
    assert result == {
        "authenticated": True,
        "http_status": 200,
        "response_status": status,
    }


@pytest.mark.parametrize(
    "body",
    [
        None,
        [],
        {},
        {"status": "completed", "output": [None]},
        {
            "status": "completed",
            "output": [{"type": "message", "role": "assistant", "content": None}],
        },
    ],
)
def test_malformed_agent_envelope_has_safe_schema_failure(body):
    with pytest.raises(ProviderRequestError, match="Invalid provider response"):
        PerplexityAgentProvider._agent_output(body)


@pytest.mark.parametrize("status", [401, 403, 429])
def test_research_api_preserves_revision_and_prior_results_on_provider_error(
    tmp_path, status
):
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(status, json={"error": "private details"})

    with httpx.Client(transport=httpx.MockTransport(handler)) as transport:
        client = _premium_client(tmp_path)
        project_id, revision, _ = _created_project(client)
        updated = client.put(
            f"/v1/projects/{project_id}/ai-context",
            json={
                "expected_revision": revision,
                "ai_context": "AI model market shares",
            },
        )
        revision = updated.json()["revision"]
        first = client.post(
            f"/v1/projects/{project_id}/research-highlights:discover",
            json={"expected_revision": revision, "scope": "timeframe"},
        )
        assert first.status_code == 200
        revision = first.json()["revision"]
        saved = first.json()["project"]["research_highlights"]
        assert saved
        client.app.state.research_provider = PerplexityAgentProvider(
            api_key="secret", client=transport
        )
        response = client.post(
            f"/v1/projects/{project_id}/research-highlights:discover",
            json={"expected_revision": revision, "scope": "timeframe", "refresh": True},
        )
        assert response.status_code == 502
        assert response.json()["code"] == "ai_generation_failed"
        assert "private details" not in response.text
        current = client.get(f"/v1/projects/{project_id}").json()
        assert current["revision"] == revision
        assert current["project"]["research_highlights"] == saved
        assert len(calls) == 1


@pytest.mark.skipif(
    os.environ.get("DATAREEL_RUN_LIVE_AI_TESTS") != "1",
    reason="Opt-in paid authenticated smoke test",
)
@pytest.mark.parametrize("feature", ["titles", "research"])
@pytest.mark.parametrize("shape", ["single", "multi"])
def test_optional_authenticated_provider_smoke(feature, shape):
    key = (
        "DATAREEL_TEXT_API_KEY"
        if feature == "titles"
        else "DATAREEL_PERPLEXITY_API_KEY"
    )
    if not os.environ.get(key):
        pytest.skip("Provider credentials unavailable")
    result = subprocess.run(
        [
            sys.executable,
            "deploy/check_ai_providers.py",
            "--provider",
            feature,
            "--shape",
            shape,
        ],
        capture_output=True,
        text=True,
        timeout=410,
        check=False,
    )
    assert result.returncode == 0, result.stdout
