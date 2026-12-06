"""Tests for non-persistent API import reviews used by the web workflow."""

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


def _client(tmp_path: Path, polymarket_client: object | None = None) -> TestClient:
    settings = ApiSettings(
        environment="test",
        title="Plotize API test",
        api_version="1.0.0",
        datareel_version="0.1.0",
        openapi_url="/v1/openapi.json",
        docs_url=None,
        storage_root=tmp_path / "storage",
    )
    return TestClient(
        create_app(
            settings=settings,
            project_repository=SqliteFilesystemRepository(settings.storage_root),
            polymarket_client=polymarket_client,
        )
    )


def test_csv_and_pasted_table_reviews_do_not_persist_projects(tmp_path: Path) -> None:
    client = _client(tmp_path)
    csv = client.post(
        "/v1/import-reviews/csv",
        files={
            "file": (
                "models.csv",
                (FIXTURES / "csv_multi_wide.csv").read_bytes(),
                "text/csv",
            )
        },
    )
    table = client.post(
        "/v1/import-reviews/table",
        json={
            "text": "timestamp,OpenAI\n2026-01-01T00:00:00Z,40\n",
        },
    )

    assert csv.status_code == 200
    assert csv.json()["datasets"][0]["columns"][0]["name"] == "timestamp"
    assert "findings" in csv.json()["reviews"][0]
    assert csv.json()["inferences"][0]["columns"]
    assert [item["label"] for item in csv.json()["series_suggestions"]] == [
        "OpenAI",
        "Anthropic",
        "Google",
    ]
    assert table.status_code == 200
    assert table.json()["datasets"][0]["source"]["locator"] == "inline://pasted-table"
    assert not client.app.state.project_repository.list_projects()


def test_multiple_csv_review_returns_each_dataset(tmp_path: Path) -> None:
    response = _client(tmp_path).post(
        "/v1/import-reviews/csv-files",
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
        ],
    )

    assert response.status_code == 200
    assert len(response.json()["datasets"]) == 2
    assert [item["source"]["locator"] for item in response.json()["datasets"]] == [
        "upload://openai.csv",
        "upload://anthropic.csv",
    ]


def test_review_returns_authoritative_high_confidence_interpretation(
    tmp_path: Path,
) -> None:
    response = _client(tmp_path).post(
        "/v1/import-reviews/csv",
        files={
            "file": (
                "observations.csv",
                (FIXTURES / "table_fred_like.csv").read_bytes(),
                "text/csv",
            )
        },
    )

    assert response.status_code == 200
    interpretation = response.json()["interpretations"][0]
    assert interpretation["shape"] == "simple_time_series"
    assert interpretation["confidence_state"] == "high"
    assert interpretation["time"]["column"] == "observation_date"
    assert [
        value["column"] for value in interpretation["values"] if value["selected"]
    ] == ["CPIAUCSL"]
    assert interpretation["preview_rows"][0]["CPIAUCSL"] == 21.48


def test_tsv_upload_uses_the_shared_table_interpreter(tmp_path: Path) -> None:
    response = _client(tmp_path).post(
        "/v1/import-reviews/csv",
        files={
            "file": (
                "history.tsv",
                b"when\tvalue\n2026-01-01\t10\n2026-01-02\t12\n",
                "text/tab-separated-values",
            )
        },
    )

    assert response.status_code == 200
    interpretation = response.json()["interpretations"][0]
    assert interpretation["parse"]["delimiter"] == "\t"
    assert interpretation["shape"] == "simple_time_series"
    assert interpretation["time"]["column"] == "when"


def test_stacked_financial_upload_excludes_structural_header_rows(
    tmp_path: Path,
) -> None:
    response = _client(tmp_path).post(
        "/v1/import-reviews/csv",
        files={
            "file": (
                "market export.csv",
                (FIXTURES / "table_stacked_financial.csv").read_bytes(),
                "text/csv",
            )
        },
    )

    assert response.status_code == 200, response.text
    payload = response.json()
    dataset = payload["datasets"][0]
    interpretation = payload["interpretations"][0]
    assert [column["name"] for column in dataset["columns"]] == [
        "Datetime",
        "Close",
        "High",
        "Low",
        "Open",
        "Volume",
    ]
    assert len(dataset["rows"]) == 3
    assert interpretation["time"]["column"] == "Datetime"
    assert interpretation["preview_rows"][0]["Close"] == 65.44000244140625
    assert all(
        row["Datetime"] is not None and row["Close"] is not None
        for row in interpretation["preview_rows"]
    )


def test_upload_accepts_normal_user_filenames(tmp_path: Path) -> None:
    client = _client(tmp_path)
    contents = b"when,value\n2026-01-01,10\n2026-01-02,12\n"

    for filename in (
        "Anthropic IPO (final) August.csv",
        "Umsätze 2026 – Überblick.tsv",
        "data export [version 2].txt",
    ):
        response = client.post(
            "/v1/import-reviews/csv",
            files={"file": (filename, contents, "text/plain")},
        )

        assert response.status_code == 200, response.text
        assert response.json()["datasets"][0]["source"]["locator"] == (
            f"upload://{filename}"
        )


def test_table_review_can_reparse_ambiguous_dates_with_explicit_override(
    tmp_path: Path,
) -> None:
    client = _client(tmp_path)
    ambiguous = client.post(
        "/v1/import-reviews/table",
        json={"text": "when,value\n03/04/2026,10\n04/05/2026,12\n"},
    )
    resolved = client.post(
        "/v1/import-reviews/table",
        json={
            "text": "when,value\n03/04/2026,10\n04/05/2026,12\n",
            "date_format": "dmy",
        },
    )

    assert ambiguous.status_code == 200
    assert ambiguous.json()["interpretations"][0]["confidence_state"] == "ambiguous"
    assert resolved.status_code == 200
    interpretation = resolved.json()["interpretations"][0]
    assert interpretation["time"]["parsed_start"] == "2026-04-03T00:00:00Z"
    assert interpretation["confidence_state"] == "high"


def test_polymarket_review_returns_backend_detected_series(tmp_path: Path) -> None:
    start = datetime(2026, 7, 1, tzinfo=UTC)

    class FakeClient:
        async def resolve_event(self, slug: str) -> EventInfo:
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

        async def fetch_price_history(self, **_: object) -> PriceSeries:
            return PriceSeries(
                source="fake",
                label="Alpha - Yes",
                unit="probability",
                points=[
                    TimeSeriesPoint(timestamp=start, value=0.2),
                    TimeSeriesPoint(timestamp=start + timedelta(hours=1), value=0.6),
                ],
            )

    response = _client(tmp_path, FakeClient()).post(
        "/v1/import-reviews/polymarket",
        json={
            "url": "https://polymarket.com/event/example-event",
            "start": start.isoformat(),
            "end": (start + timedelta(days=1)).isoformat(),
        },
    )

    assert response.status_code == 200
    assert response.json()["detected_series"][0]["label"] == "Alpha Yes"
