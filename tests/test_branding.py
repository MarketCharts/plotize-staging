"""Plotize branding must not change saved contracts or legacy configuration."""

import json
import os
import tomllib
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from datareel import compatible_environment, environment_value
from datareel.api.app import create_app
from datareel.api.config import load_api_settings
from datareel.project import ProjectSpec
from datareel.project_exports import project_video_input, render_project_html
from datareel.text_generation import (
    HttpJsonTextProvider,
    PerplexityAgentProvider,
    _redact_ai_credentials,
)


@pytest.mark.parametrize("prefix", ["DATAREEL", "PLOTIZE"])
def test_settings_and_providers_accept_both_environment_prefixes(prefix, monkeypatch):
    for key in list(os.environ):
        if key.startswith(("DATAREEL_", "PLOTIZE_")):
            monkeypatch.delenv(key)
    settings = load_api_settings({
        f"{prefix}_API_STORAGE_ROOT": "existing-projects",
        f"{prefix}_API_DOCS_ENABLED": "false",
    })
    assert settings.storage_root == Path("existing-projects")
    assert settings.docs_url is None
    monkeypatch.setenv(f"{prefix}_TEXT_API_KEY", "fake-title-key")
    monkeypatch.setenv(f"{prefix}_TEXT_MODEL", "fixture-model")
    monkeypatch.setenv(f"{prefix}_PERPLEXITY_API_KEY", "fake-research-key")
    assert HttpJsonTextProvider.from_environment().model_id == "fixture-model"
    assert PerplexityAgentProvider.from_environment().preset == "low"
    assert "fake-title-key" not in _redact_ai_credentials("fake-title-key")


def test_new_settings_win_and_empty_values_do_not_resurrect_old_secrets(monkeypatch):
    monkeypatch.setenv("DATAREEL_TEXT_API_KEY", "old-secret")
    monkeypatch.setenv("PLOTIZE_TEXT_API_KEY", "")
    assert environment_value("PLOTIZE_TEXT_API_KEY") == ""
    monkeypatch.setenv("PLOTIZE_TEXT_API_KEY", "new-secret")
    assert environment_value("PLOTIZE_TEXT_API_KEY") == "new-secret"
    assert _redact_ai_credentials("old-secret new-secret") == "[redacted] [redacted]"
    assert compatible_environment({"DATAREEL_X": "old", "PLOTIZE_X": "new"})[
        "PLOTIZE_X"
    ] == "new"


def test_api_branding_does_not_rename_version_fields_or_contracts():
    client = TestClient(create_app(settings=load_api_settings({})))
    assert client.get("/v1/openapi.json").json()["info"]["title"] == "Plotize API"
    assert "datareel_version" in client.get("/v1/version").json()
    assert load_api_settings({}).storage_root == Path("datareel-api-storage")
    scripts = tomllib.loads(Path("pyproject.toml").read_text())["project"]["scripts"]
    assert scripts["plotize"] == scripts["datareel"]


def test_existing_projects_keep_user_text_and_reexport_with_legacy_schemas(tmp_path):
    from test_project_highlights import _project

    original = _project().model_copy(update={"title": "DataReel user-owned title"})
    restored = ProjectSpec.model_validate_json(original.model_dump_json())
    assert restored.title == original.title
    assert restored.schema_ == "datareel.project"
    assert project_video_input(restored).schema_ == "datareel.video-input"
    output = tmp_path / "chart.html"
    render_project_html(restored, output)
    assert original.title in output.read_text(encoding="utf-8")
    serialized = json.loads(restored.model_dump_json(by_alias=True))
    assert serialized["schema"] == "datareel.project"


def test_visible_frontend_sources_and_assets_use_plotize():
    import re

    for path in Path("apps/web/src").rglob("*.tsx"):
        assert not re.search(r"\bDataReel\b", path.read_text(encoding="utf-8")), path
    icon = Path("apps/web/src/app/icon.svg").read_bytes()
    assert icon == Path("apps/web/public/brand/plotize-icon.svg").read_bytes()
    for suffix in ("", "-dark"):
        asset = Path(f"apps/web/public/brand/plotize-wordmark{suffix}.svg")
        assert 'aria-label="Plotize"' in asset.read_text()
