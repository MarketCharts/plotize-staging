"""Tests for the minimal FastAPI application boundary."""

import json
import logging

from fastapi.testclient import TestClient

from datareel.api.app import create_app
from datareel.api.config import ApiSettings, load_api_settings
from datareel.api.dependencies import CoreServices, get_core_services
from datareel.api.errors import DataReelApiError
from datareel.api.logging import JsonFormatter


def test_health_reports_core_versions_and_request_id() -> None:
    app = create_app(
        settings=ApiSettings(
            environment="test",
            title="Test Plotize API",
            api_version="1.0.0",
            datareel_version="0.1.0",
            openapi_url="/v1/openapi.json",
            docs_url=None,
        ),
        core_services=CoreServices(
            datareel_version="core-test",
            contract_catalog_version="1.0",
        ),
    )

    response = TestClient(app).get("/v1/health", headers={"X-Request-ID": "test-1"})

    assert response.status_code == 200
    assert response.headers["X-Request-ID"] == "test-1"
    assert response.json() == {
        "status": "ok",
        "service": "datareel-api",
        "environment": "test",
        "datareel_version": "core-test",
        "contract_catalog_version": "1.0",
    }


def test_structured_logging_keeps_internal_research_metrics() -> None:
    record = logging.LogRecord(
        name="datareel.project_research",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="research_discovery",
        args=(),
        exc_info=None,
    )
    record.project_id = "project-1"
    record.research_call_count = 2
    record.recovery_call_count = 1
    record.events_returned = 7
    record.deterministic_rejects = 2
    record.duplicate_removals = 1
    record.cache_hits = 0
    record.final_event_count = 4

    payload = json.loads(JsonFormatter().format(record))

    assert payload["project_id"] == "project-1"
    assert payload["research_call_count"] == 2
    assert payload["recovery_call_count"] == 1
    assert payload["events_returned"] == 7
    assert payload["deterministic_rejects"] == 2
    assert payload["duplicate_removals"] == 1
    assert payload["cache_hits"] == 0
    assert payload["final_event_count"] == 4


def test_version_and_openapi_metadata_are_versioned() -> None:
    app = create_app()
    client = TestClient(app)

    version = client.get("/v1/version")
    openapi = client.get("/v1/openapi.json")

    assert version.status_code == 200
    assert version.json()["api_version"] == "1.0.0"
    assert version.json()["datareel_version"] == "0.1.0"
    assert openapi.status_code == 200
    assert openapi.json()["info"]["title"] == "Plotize API"
    assert openapi.json()["info"]["version"] == "1.0.0"
    assert "/v1/health" in openapi.json()["paths"]


def test_settings_load_environment_values_and_validate_docs_flag() -> None:
    settings = load_api_settings(
        {
            "DATAREEL_API_ENVIRONMENT": "test",
            "DATAREEL_API_TITLE": "Custom API",
            "DATAREEL_API_DOCS_ENABLED": "false",
        }
    )

    assert settings.environment == "test"
    assert settings.title == "Custom API"
    assert settings.docs_url is None


def test_unknown_routes_return_a_structured_problem_with_request_id() -> None:
    response = TestClient(create_app()).get("/v1/missing")

    assert response.status_code == 404
    assert response.headers["content-type"].startswith("application/problem+json")
    assert response.json()["code"] == "not_found"
    assert response.json()["request_id"].startswith("req_")


def test_expected_api_errors_use_the_same_structured_response() -> None:
    app = create_app()

    @app.get("/test-error")
    def expected_error() -> None:
        raise DataReelApiError(
            status=400,
            code="invalid_request",
            title="Invalid request",
            detail="The test request is invalid.",
        )

    response = TestClient(app).get("/test-error")

    assert response.status_code == 400
    assert response.json()["code"] == "invalid_request"
    assert response.json()["request_id"].startswith("req_")


def test_dependencies_can_be_overridden_without_replacing_core_logic() -> None:
    app = create_app()
    app.dependency_overrides[get_core_services] = lambda: CoreServices(
        datareel_version="overridden-core",
        contract_catalog_version="9.9",
    )

    response = TestClient(app).get("/v1/version")

    assert response.status_code == 200
    assert response.json()["datareel_version"] == "overridden-core"
    assert response.json()["contract_catalog_version"] == "9.9"
