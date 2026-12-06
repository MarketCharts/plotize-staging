"""Integration tests for project-creation source imports through FastAPI."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

from fastapi.testclient import TestClient

from datareel.api.app import create_app
from datareel.api.config import ApiSettings
from datareel.api.persistence import SqliteFilesystemRepository
from datareel.models import (
    EventInfo,
    MarketInfo,
    OutcomeInfo,
    PriceSeries,
    TimeSeriesPoint,
)

FIXTURES = Path(__file__).parent / "fixtures"


def _client(tmp_path: Path, *, polymarket_client: object | None = None) -> TestClient:
    settings = ApiSettings(
        environment="test",
        title="Plotize API test",
        api_version="1.0.0",
        datareel_version="0.1.0",
        openapi_url="/v1/openapi.json",
        docs_url=None,
        storage_root=tmp_path / "storage",
        max_upload_bytes=1024 * 1024,
        max_upload_files=5,
        max_table_characters=10_000,
    )
    return TestClient(
        create_app(
            settings=settings,
            project_repository=SqliteFilesystemRepository(settings.storage_root),
            polymarket_client=polymarket_client,
        )
    )


def _wide_options() -> dict[str, object]:
    return {
        "title": "Model shares",
        "input_format": "wide",
        "time_column": "timestamp",
        "value_columns": ["OpenAI", "Anthropic", "Google"],
        "unit": "percent",
    }


def test_csv_project_import_returns_review_inference_and_persisted_project(
    tmp_path: Path,
) -> None:
    client = _client(tmp_path)
    response = client.post(
        "/v1/projects/csv",
        data={"options": json.dumps(_wide_options())},
        files={
            "file": (
                "models.csv",
                (FIXTURES / "csv_multi_wide.csv").read_bytes(),
                "text/csv",
            )
        },
    )

    assert response.status_code == 201
    payload = response.json()
    assert payload["revision"] == 1
    assert len(payload["project"]["selected_series"]) == 3
    assert (
        payload["project"]["datasets"][0]["source"]["locator"] == "upload://models.csv"
    )
    assert "transformations" in payload["reviews"][0]
    assert len(payload["inferences"][0]["columns"]) == 4
    assert (
        tmp_path
        / "storage"
        / "projects"
        / payload["project_id"]
        / "revisions"
        / "1.json"
    ).is_file()


def test_csv_project_accepts_and_preserves_a_normal_user_filename(
    tmp_path: Path,
) -> None:
    filename = "Forecast (final) – August 2026.csv"
    response = _client(tmp_path).post(
        "/v1/projects/csv",
        data={"options": json.dumps(_wide_options())},
        files={
            "file": (
                filename,
                (FIXTURES / "csv_multi_wide.csv").read_bytes(),
                "text/csv",
            )
        },
    )

    assert response.status_code == 201, response.text
    dataset = response.json()["project"]["datasets"][0]
    assert dataset["title"] == "Forecast (final) – August 2026"
    assert dataset["source"]["name"] == filename
    assert dataset["source"]["locator"] == f"upload://{filename}"


def test_fred_csv_project_omits_missing_observations(tmp_path: Path) -> None:
    response = _client(tmp_path).post(
        "/v1/projects/csv",
        data={
            "options": json.dumps(
                {
                    "title": "US consumer price index",
                    "input_format": "single",
                    "time_column": "observation_date",
                    "value_columns": ["CPIAUCSL"],
                    "unit": "number",
                }
            )
        },
        files={
            "file": (
                "CPI observations.csv",
                (FIXTURES / "table_fred_like.csv").read_bytes(),
                "text/csv",
            )
        },
    )

    assert response.status_code == 201, response.text
    series = response.json()["project"]["selected_series"][0]
    assert [point["value"] for point in series["points"]] == [
        21.48,
        21.62,
        22.0,
        22.1,
    ]


def test_stacked_financial_csv_creates_a_project(tmp_path: Path) -> None:
    response = _client(tmp_path).post(
        "/v1/projects/csv",
        data={
            "options": json.dumps(
                {
                    "title": "Example market close",
                    "input_format": "single",
                    "time_column": "Datetime",
                    "value_columns": ["Close"],
                    "unit": "currency",
                    "unit_metadata": {"currency_code": "USD"},
                }
            )
        },
        files={
            "file": (
                "market export.csv",
                (FIXTURES / "table_stacked_financial.csv").read_bytes(),
                "text/csv",
            )
        },
    )

    assert response.status_code == 201, response.text
    project = response.json()["project"]
    assert len(project["datasets"][0]["rows"]) == 3
    assert [point["value"] for point in project["selected_series"][0]["points"]] == [
        65.44000244140625,
        64.67500305175781,
        65.06999969482422,
    ]


def test_multiple_csv_uploads_create_one_multi_series_project(tmp_path: Path) -> None:
    client = _client(tmp_path)
    response = client.post(
        "/v1/projects/csv-files",
        data={
            "options": json.dumps(
                {
                    "title": "Model files",
                    "time_column": "timestamp",
                    "value_column": "value",
                    "unit": "percent",
                }
            )
        },
        files=[
            (
                "files",
                (
                    "openai.csv",
                    (FIXTURES / "csv_multi_openai.csv").read_bytes(),
                    "text/csv",
                ),
            ),
            (
                "files",
                (
                    "anthropic.csv",
                    (FIXTURES / "csv_multi_anthropic.csv").read_bytes(),
                    "text/csv",
                ),
            ),
            (
                "files",
                (
                    "google.csv",
                    (FIXTURES / "csv_multi_google.csv").read_bytes(),
                    "text/csv",
                ),
            ),
        ],
    )

    assert response.status_code == 201
    payload = response.json()
    assert len(payload["project"]["datasets"]) == 3
    assert [item["label"] for item in payload["project"]["selected_series"]] == [
        "Openai",
        "Anthropic",
        "Google",
    ]
    assert [item["locator"] for item in payload["project"]["sources"]] == [
        "upload://openai.csv",
        "upload://anthropic.csv",
        "upload://google.csv",
    ]


def test_pasted_table_import_returns_non_binding_ambiguity_information(
    tmp_path: Path,
) -> None:
    client = _client(tmp_path)
    response = client.post(
        "/v1/projects/table",
        json={
            "title": "Pasted models",
            "text": (
                "timestamp,OpenAI,Anthropic,notes\n"
                "2026-01-01T00:00:00Z,40,30,first\n"
                "2026-01-02T00:00:00Z,42,38,\n"
            ),
            "input_format": "wide",
            "time_column": "timestamp",
            "value_columns": ["OpenAI", "Anthropic"],
            "unit": "percent",
        },
    )

    assert response.status_code == 201
    payload = response.json()
    assert len(payload["project"]["selected_series"]) == 2
    assert payload["project"]["sources"][0]["locator"] == "inline://pasted-table"
    assert payload["reviews"][0]["transformations"]
    assert (
        payload["inferences"][0]["dataset_id"]
        == payload["project"]["datasets"][0]["dataset_id"]
    )


def test_polymarket_project_import_reuses_injected_connector(tmp_path: Path) -> None:
    start = datetime(2026, 7, 1, tzinfo=UTC)

    class FakeClient:
        async def resolve_event(self, slug: str) -> EventInfo:
            assert slug == "example-event"
            return EventInfo(
                title="Example event",
                slug=slug,
                markets=[
                    MarketInfo(
                        title="Alpha",
                        slug="alpha",
                        outcomes=[OutcomeInfo(label="Yes", token_id="alpha-yes")],
                    )
                ],
            )

        async def fetch_price_history(
            self, *, token_id: str, start: datetime, end: datetime, label: str
        ) -> PriceSeries:
            assert token_id == "alpha-yes"
            return PriceSeries(
                source="fake",
                label=label,
                unit="probability",
                points=[
                    TimeSeriesPoint(timestamp=start, value=0.2),
                    TimeSeriesPoint(timestamp=end - timedelta(hours=1), value=0.6),
                ],
            )

    client = _client(tmp_path, polymarket_client=FakeClient())
    response = client.post(
        "/v1/projects/polymarket",
        json={
            "url": "https://polymarket.com/event/example-event",
            "markets": "all",
            "outcome": "yes",
            "start": start.isoformat(),
            "end": (start + timedelta(days=1)).isoformat(),
        },
    )

    assert response.status_code == 201
    payload = response.json()
    assert payload["project"]["selection"]["unit"] == "probability"
    # Presentation labels are humanized; connector/source identities stay separate.
    assert payload["project"]["selected_series"][0]["label"] == "Alpha Yes"


def test_csv_upload_rejects_unsafe_names_invalid_utf8_and_size_limit(
    tmp_path: Path,
) -> None:
    client = _client(tmp_path)
    options = json.dumps(_wide_options())

    unsafe = client.post(
        "/v1/projects/csv",
        data={"options": options},
        files={"file": ("../models.csv", b"timestamp,OpenAI\n", "text/csv")},
    )
    invalid_encoding = client.post(
        "/v1/projects/csv",
        data={"options": options},
        files={"file": ("models.csv", b"\xff\xfe", "text/csv")},
    )
    too_large = client.post(
        "/v1/projects/csv",
        data={"options": options},
        files={
            "file": (
                "models.csv",
                b"timestamp,OpenAI\n" + b"1,1\n" * 300_000,
                "text/csv",
            )
        },
    )

    assert unsafe.status_code == 415
    assert unsafe.json()["code"] == "unsupported_filename"
    assert invalid_encoding.status_code == 422
    assert invalid_encoding.json()["code"] == "invalid_encoding"
    assert too_large.status_code == 413
    assert too_large.json()["code"] == "upload_too_large"
