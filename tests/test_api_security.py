"""Failure and abuse-case coverage for the local HTTP boundary."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from datareel.api.app import create_app
from datareel.api.config import ApiSettings
from datareel.api.persistence import ProjectConflictError, SqliteFilesystemRepository
from datareel.models import ResearchTextFact
from datareel.project_workflow import create_csv_project

FIXTURES = Path(__file__).parent / "fixtures"


def _settings(tmp_path: Path, **overrides: int) -> ApiSettings:
    values = {
        "environment": "test",
        "title": "Plotize API test",
        "api_version": "1.0.0",
        "datareel_version": "0.1.0",
        "openapi_url": "/v1/openapi.json",
        "docs_url": None,
        "storage_root": tmp_path / "storage",
        "max_upload_bytes": 1_024,
        "max_total_upload_bytes": 1_024,
        "max_upload_files": 3,
        "max_table_characters": 1_024,
        "expensive_requests_per_minute": 20,
        "export_requests_per_minute": 10,
    }
    values.update(overrides)
    return ApiSettings(**values)


def _client(tmp_path: Path, **overrides: int) -> tuple[TestClient, ApiSettings]:
    settings = _settings(tmp_path, **overrides)
    repository = SqliteFilesystemRepository(settings.storage_root)
    return (
        TestClient(create_app(settings=settings, project_repository=repository)),
        settings,
    )


def test_upload_batch_limit_and_cleanup_rejects_partial_staging(tmp_path: Path) -> None:
    client, settings = _client(
        tmp_path, max_upload_bytes=64, max_total_upload_bytes=70
    )
    response = client.post(
        "/v1/import-reviews/csv-files",
        files=[
            ("files", ("one.csv", b"timestamp,value\n1,1\n" * 2, "text/csv")),
            ("files", ("two.csv", b"timestamp,value\n2,2\n" * 2, "text/csv")),
        ],
    )

    assert response.status_code == 413
    assert response.json()["code"] == "upload_batch_too_large"
    assert list((settings.storage_root / "temporary-imports").iterdir()) == []


def test_upload_count_content_type_and_malformed_csv_fail_clearly(
    tmp_path: Path,
) -> None:
    client, _ = _client(tmp_path)

    count = client.post(
        "/v1/import-reviews/csv-files",
        files=[
            ("files", (f"{index}.csv", b"a,b\n1,2\n", "text/csv"))
            for index in range(4)
        ],
    )
    content_type = client.post(
        "/v1/import-reviews/csv",
        files={"file": ("data.csv", b"a,b\n1,2\n", "application/pdf")},
    )
    malformed = client.post(
        "/v1/import-reviews/csv",
        files={"file": ("data.csv", b"a,b\n\"unterminated,2", "text/csv")},
    )

    assert count.status_code == 422
    assert count.json()["code"] == "invalid_file_count"
    assert content_type.status_code == 415
    assert content_type.json()["code"] == "unsupported_media_type"
    assert malformed.status_code == 422
    assert malformed.json()["code"] == "source_import_failed"


def test_expensive_import_requests_are_rate_limited_with_problem_response(
    tmp_path: Path,
) -> None:
    client, _ = _client(tmp_path, expensive_requests_per_minute=1)
    payload = {"text": "time,value\n2026-01-01T00:00:00Z,1\n"}

    first = client.post("/v1/import-reviews/table", json=payload)
    second = client.post("/v1/import-reviews/table", json=payload)

    assert first.status_code == 200
    assert second.status_code == 429
    assert second.headers["retry-after"] == "60"
    assert second.json()["code"] == "rate_limited"
    assert second.json()["request_id"].startswith("req_")


def test_research_urls_reject_credentials_and_private_hosts() -> None:
    base = {
        "title": "Context",
        "source": "Example",
        "summary": "Verified context.",
        "relationship": "occurred_during",
    }
    with pytest.raises(ValidationError, match="credentials"):
        ResearchTextFact(source_url="https://user:pass@example.com", **base)
    with pytest.raises(ValidationError, match="private address"):
        ResearchTextFact(source_url="http://127.0.0.1/private", **base)
    assert (
        ResearchTextFact(source_url="https://example.com/release", **base).source_url
        == "https://example.com/release"
    )


def test_concurrent_project_updates_allow_one_revision_and_reject_the_stale_writer(
    tmp_path: Path,
) -> None:
    repository = SqliteFilesystemRepository(tmp_path / "storage")
    project = create_csv_project(
        path=FIXTURES / "csv_multi_wide.csv",
        title="Concurrent project",
        input_format="wide",
        time_column="timestamp",
        category_column=None,
        value_columns=["OpenAI", "Anthropic", "Google"],
        series_labels=None,
        unit="percent",
    )
    repository.create_project(project)

    def update(title: str) -> str:
        candidate = project.model_copy(update={"title": title})
        try:
            return str(
                repository.update_project(candidate, expected_revision=1).revision
            )
        except ProjectConflictError:
            return "conflict"

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = sorted(executor.map(update, ["First", "Second"]))

    assert results == ["2", "conflict"]
    assert repository.list_projects()[0].revision == 2
