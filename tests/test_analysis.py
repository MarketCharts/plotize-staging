import json
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest
from pydantic import ValidationError

from datareel.analysis import find_largest_movement, normalize_price_series
from datareel.charting import render_price_chart
from datareel.cli import (
    _parse_iso_datetime,
    _parse_market_filter,
    _parse_outcome_filter,
    _result_output_dir,
    _run_demo,
    _select_markets,
    _select_outcome,
    _select_outcomes,
    _write_json_outputs,
)
from datareel.models import (
    ChartSpec,
    EventInfo,
    Highlight,
    MarketInfo,
    OutcomeInfo,
    PricePoint,
    PriceSeries,
    TimeSeries,
    VideoInput,
)
from datareel.polymarket_client import (
    InvalidPolymarketResponseError,
    PolymarketApiError,
    PolymarketClient,
    PolymarketNotFoundError,
    top_probability_markets,
)


def aware_timestamp() -> datetime:
    return datetime(2026, 7, 9, 12, 0, tzinfo=UTC)


def later_timestamp() -> datetime:
    return datetime(2026, 7, 10, 12, 0, tzinfo=UTC)


def timestamp_after(minutes: int) -> datetime:
    return aware_timestamp() + timedelta(minutes=minutes)


def price_series(points: list[PricePoint]) -> PriceSeries:
    return PriceSeries(
        source="test",
        label="Yes",
        unit="probability",
        points=points,
    )


def test_price_point_accepts_timezone_aware_timestamp() -> None:
    point = PricePoint(timestamp=aware_timestamp(), value=0.42)

    assert point.timestamp.tzinfo is not None
    assert point.value == 0.42


def test_price_point_rejects_naive_timestamp() -> None:
    with pytest.raises(ValidationError):
        PricePoint(timestamp=datetime(2026, 7, 9, 12, 0), value=0.42)


@pytest.mark.parametrize("value", [-0.01, 1.01])
def test_probability_series_rejects_values_outside_probability_range(
    value: float,
) -> None:
    with pytest.raises(ValidationError):
        TimeSeries(
            source="test",
            label="Probability",
            unit="probability",
            points=[PricePoint(timestamp=aware_timestamp(), value=value)],
        )


def test_generic_time_series_accepts_values_outside_probability_range() -> None:
    series = TimeSeries(
        source="test",
        label="Revenue",
        unit="currency",
        unit_metadata={"currency_code": "USD"},
        points=[PricePoint(timestamp=aware_timestamp(), value=1250.5)],
    )

    assert series.points[0].value == 1250.5


@pytest.mark.parametrize(
    ("unit", "unit_metadata"),
    [
        ("percent", {}),
        ("currency", {"currency_code": "USD"}),
        ("count", {}),
        ("number", {}),
        ("custom", {"custom_label": "widgets"}),
    ],
)
def test_time_series_accepts_supported_generic_units(
    unit: str, unit_metadata: dict[str, str]
) -> None:
    series = TimeSeries(
        source="test",
        label="Generic",
        unit=unit,
        unit_metadata=unit_metadata,
        points=[PricePoint(timestamp=aware_timestamp(), value=42.0)],
    )

    assert series.unit == unit


def test_price_series_requires_points() -> None:
    with pytest.raises(ValidationError):
        PriceSeries(source="test", label="Yes", unit="probability", points=[])


def test_market_info_requires_at_least_one_outcome() -> None:
    with pytest.raises(ValidationError):
        MarketInfo(title="Example Market", slug="example-market", outcomes=[])


def test_highlight_rejects_naive_timestamps() -> None:
    with pytest.raises(ValidationError):
        Highlight(
            start_timestamp=datetime(2026, 7, 9, 12, 0),
            end_timestamp=aware_timestamp(),
            start_value=0.2,
            end_value=0.7,
            change=0.5,
            absolute_change=0.5,
        )


@pytest.mark.parametrize(
    ("field_name", "value"),
    [
        ("width", 0),
        ("height", 0),
        ("fps", 0),
        ("duration_seconds", 0),
    ],
)
def test_video_input_requires_positive_render_settings(
    field_name: str, value: int
) -> None:
    point = PricePoint(timestamp=aware_timestamp(), value=0.42)
    highlight = Highlight(
        start_timestamp=aware_timestamp(),
        end_timestamp=aware_timestamp(),
        start_value=0.2,
        end_value=0.7,
        change=0.5,
        absolute_change=0.5,
    )
    data = {
        "title": "Example Market",
        "label": "Yes",
        "unit": "probability",
        "points": [point],
        "highlight": highlight,
        field_name: value,
    }

    with pytest.raises(ValidationError):
        VideoInput(**data)


def test_video_input_defaults_to_vertical_video_settings() -> None:
    point = PricePoint(timestamp=aware_timestamp(), value=0.42)
    highlight = Highlight(
        start_timestamp=aware_timestamp(),
        end_timestamp=aware_timestamp(),
        start_value=0.2,
        end_value=0.7,
        change=0.5,
        absolute_change=0.5,
    )

    video_input = VideoInput(
        title="Example Market",
        label="Yes",
        unit="probability",
        points=[point],
        highlight=highlight,
    )

    assert video_input.width == 1080
    assert video_input.height == 1920
    assert video_input.fps == 30
    assert video_input.duration_seconds == 15


def test_video_input_accepts_legacy_probability_shape_with_versioned_defaults() -> None:
    legacy_input = {
        "title": "Example Market",
        "label": "Yes",
        "unit": "probability",
        "points": [{"timestamp": "2026-07-09T12:00:00Z", "value": 0.42}],
        "highlight": {
            "start_timestamp": "2026-07-09T12:00:00Z",
            "end_timestamp": "2026-07-09T12:00:00Z",
            "start_value": 0.42,
            "end_value": 0.42,
            "change": 0.0,
            "absolute_change": 0.0,
        },
        "width": 1080,
        "height": 1920,
        "fps": 30,
        "duration_seconds": 15,
    }

    video_input = VideoInput.model_validate(legacy_input)

    assert video_input.schema_ == "datareel.video-input"
    assert video_input.schema_version == "1.0"
    assert video_input.unit_metadata.currency_code is None
    assert video_input.formatting.maximum_fraction_digits == 2


def test_video_input_accepts_generic_currency_values_with_metadata() -> None:
    video_input = VideoInput(
        title="Revenue",
        label="Monthly revenue",
        unit="currency",
        unit_metadata={"currency_code": "usd"},
        points=[PricePoint(timestamp=aware_timestamp(), value=1250.5)],
        highlight=Highlight(
            start_timestamp=aware_timestamp(),
            end_timestamp=aware_timestamp(),
            start_value=1250.5,
            end_value=1250.5,
            change=0.0,
            absolute_change=0.0,
        ),
    )

    assert video_input.unit_metadata.currency_code == "USD"


def test_market_info_accepts_internal_outcome_models() -> None:
    market = MarketInfo(
        title="Example Market",
        slug="example-market",
        outcomes=[OutcomeInfo(label="Yes", token_id="123")],
    )

    assert market.outcomes[0].label == "Yes"


def test_event_info_accepts_internal_market_models() -> None:
    event = EventInfo(
        title="Example Event",
        slug="example-event",
        markets=[
            MarketInfo(
                title="Example Market",
                slug="example-market",
                outcomes=[OutcomeInfo(label="Yes", token_id="yes-token")],
            )
        ],
    )

    assert event.markets[0].title == "Example Market"


@pytest.mark.anyio
async def test_polymarket_client_resolves_event_with_all_markets() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/events/slug/example-event"
        return httpx.Response(
            200,
            json={
                "title": "Example Event",
                "slug": "example-event",
                "markets": [
                    {
                        "question": "France",
                        "slug": "france",
                        "outcomes": '["Yes", "No"]',
                        "clobTokenIds": '["france-yes", "france-no"]',
                        "outcomePrices": '["0.62", "0.38"]',
                    },
                    {
                        "question": "Argentina",
                        "slug": "argentina",
                        "outcomes": '["Yes", "No"]',
                        "clobTokenIds": '["argentina-yes", "argentina-no"]',
                        "outcomePrices": '["0.28", "0.72"]',
                    },
                ],
            },
        )

    client = PolymarketClient(
        base_url="https://example.test",
        transport=httpx.MockTransport(handler),
    )

    event = await client.resolve_event("example-event")

    assert event == EventInfo(
        title="Example Event",
        slug="example-event",
        markets=[
            MarketInfo(
                title="France",
                slug="france",
                outcomes=[
                    OutcomeInfo(
                        label="Yes",
                        token_id="france-yes",
                        current_probability=0.62,
                    ),
                    OutcomeInfo(
                        label="No",
                        token_id="france-no",
                        current_probability=0.38,
                    ),
                ],
            ),
            MarketInfo(
                title="Argentina",
                slug="argentina",
                outcomes=[
                    OutcomeInfo(
                        label="Yes",
                        token_id="argentina-yes",
                        current_probability=0.28,
                    ),
                    OutcomeInfo(
                        label="No",
                        token_id="argentina-no",
                        current_probability=0.72,
                    ),
                ],
            ),
        ],
    )


@pytest.mark.anyio
async def test_polymarket_client_resolves_market_metadata() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/events/slug/example-market"
        return httpx.Response(
            200,
            json={
                "title": "Example Market",
                "slug": "example-market",
                "outcomes": [
                    {"label": "Yes", "token_id": "yes-token"},
                    {"label": "No", "token_id": "no-token"},
                ],
            },
        )

    client = PolymarketClient(
        base_url="https://example.test",
        transport=httpx.MockTransport(handler),
    )

    market = await client.resolve_market("example-market")

    assert market == MarketInfo(
        title="Example Market",
        slug="example-market",
        outcomes=[
            OutcomeInfo(label="Yes", token_id="yes-token"),
            OutcomeInfo(label="No", token_id="no-token"),
        ],
    )


@pytest.mark.anyio
async def test_polymarket_client_raises_not_found() -> None:
    requests: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request.url.path)
        return httpx.Response(404)

    client = PolymarketClient(
        base_url="https://example.test",
        transport=httpx.MockTransport(handler),
    )

    with pytest.raises(PolymarketNotFoundError):
        await client.resolve_market("missing-market")

    assert requests == [
        "/events/slug/missing-market",
        "/markets/slug/missing-market",
    ]


@pytest.mark.anyio
async def test_polymarket_client_raises_api_error_for_http_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500)

    client = PolymarketClient(
        base_url="https://example.test",
        transport=httpx.MockTransport(handler),
    )

    with pytest.raises(PolymarketApiError):
        await client.resolve_market("example-market")


@pytest.mark.anyio
async def test_polymarket_client_raises_for_malformed_response() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "slug": "example-market",
                "outcomes": [{"label": "Yes", "token_id": "yes-token"}],
            },
        )

    client = PolymarketClient(
        base_url="https://example.test",
        transport=httpx.MockTransport(handler),
    )

    with pytest.raises(InvalidPolymarketResponseError):
        await client.resolve_market("example-market")


@pytest.mark.anyio
async def test_polymarket_client_raises_for_outcome_without_token_id() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "title": "Example Market",
                "slug": "example-market",
                "outcomes": [{"label": "Yes"}],
            },
        )

    client = PolymarketClient(
        base_url="https://example.test",
        transport=httpx.MockTransport(handler),
    )

    with pytest.raises(InvalidPolymarketResponseError):
        await client.resolve_market("example-market")


@pytest.mark.anyio
async def test_polymarket_client_fetches_price_history() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/prices-history"
        assert request.url.params["market"] == "yes-token"
        assert "interval" not in request.url.params
        assert request.url.params["startTs"] == str(int(aware_timestamp().timestamp()))
        assert request.url.params["endTs"] == str(int(later_timestamp().timestamp()))
        assert request.url.params["fidelity"] == "1"
        return httpx.Response(
            200,
            json={
                "history": [
                    {"t": 1783512000, "p": "0.12"},
                    {"t": 1783598400, "p": "0.42"},
                    {"t": 1783684800, "p": 0.55},
                ]
            },
        )

    client = PolymarketClient(
        base_url="https://example.test",
        transport=httpx.MockTransport(handler),
    )

    series = await client.fetch_price_history(
        token_id="yes-token",
        start=aware_timestamp(),
        end=later_timestamp(),
        label="Yes",
    )

    assert series == PriceSeries(
        source="polymarket",
        label="Yes",
        unit="probability",
        points=[
            PricePoint(timestamp=datetime(2026, 7, 9, 12, 0, tzinfo=UTC), value=0.42),
            PricePoint(timestamp=datetime(2026, 7, 10, 12, 0, tzinfo=UTC), value=0.55),
        ],
    )


@pytest.mark.parametrize(
    ("days", "expected_fidelity"),
    [(1, "1"), (7, "5")],
)
@pytest.mark.anyio
async def test_polymarket_fidelity_changes_density_not_requested_history_range(
    days: int, expected_fidelity: str
) -> None:
    start = datetime(2025, 1, 1, tzinfo=UTC)
    end = start + timedelta(days=days)

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.params["startTs"] == str(int(start.timestamp()))
        assert request.url.params["endTs"] == str(int(end.timestamp()))
        assert request.url.params["fidelity"] == expected_fidelity
        assert "interval" not in request.url.params
        return httpx.Response(
            200,
            json={
                "history": [
                    {"t": int(start.timestamp()), "p": 0.2},
                    {"t": int(end.timestamp()), "p": 0.4},
                ]
            },
        )

    client = PolymarketClient(
        base_url="https://example.test",
        transport=httpx.MockTransport(handler),
    )
    series = await client.fetch_price_history(
        token_id="yes-token", start=start, end=end, label="Yes"
    )

    assert [point.timestamp for point in series.points] == [start, end]


@pytest.mark.anyio
async def test_polymarket_client_chunks_long_final_import_without_changing_range(
) -> None:
    start = datetime(2025, 1, 1, tzinfo=UTC)
    end = start + timedelta(days=45)
    observed_ranges: list[tuple[int, int]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert "interval" not in request.url.params
        assert request.url.params["fidelity"] == "15"
        chunk_start = int(request.url.params["startTs"])
        chunk_end = int(request.url.params["endTs"])
        observed_ranges.append((chunk_start, chunk_end))
        if len(observed_ranges) == 2:
            return httpx.Response(200, json={"history": []})
        return httpx.Response(
            200,
            json={
                "history": [
                    {"t": chunk_start, "p": 0.2},
                    {"t": chunk_end, "p": 0.4},
                ]
            },
        )

    client = PolymarketClient(
        base_url="https://example.test",
        transport=httpx.MockTransport(handler),
    )
    series = await client.fetch_price_history(
        token_id="yes-token", start=start, end=end, label="Yes"
    )

    boundaries = [start + timedelta(days=days) for days in (0, 14, 28, 42, 45)]
    assert observed_ranges == [
        (int(left.timestamp()), int(right.timestamp()))
        for left, right in zip(boundaries[:-1], boundaries[1:], strict=True)
    ]
    assert series.points[0].timestamp == start
    assert series.points[-1].timestamp == end


@pytest.mark.anyio
async def test_polymarket_history_chunks_reuse_one_http_client(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    start = datetime(2025, 1, 1, tzinfo=UTC)
    end = start + timedelta(days=45)
    real_async_client = httpx.AsyncClient
    opened_clients = 0

    class TrackingAsyncClient:
        def __init__(self, *args: object, **kwargs: object) -> None:
            self.client = real_async_client(*args, **kwargs)

        async def __aenter__(self):
            nonlocal opened_clients
            opened_clients += 1
            return await self.client.__aenter__()

        async def __aexit__(self, *args: object) -> None:
            await self.client.__aexit__(*args)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "history": [
                    {"t": int(request.url.params["startTs"]), "p": 0.2},
                    {"t": int(request.url.params["endTs"]), "p": 0.4},
                ]
            },
        )

    monkeypatch.setattr(
        "datareel.polymarket_client.httpx.AsyncClient", TrackingAsyncClient
    )
    client = PolymarketClient(
        price_history_base_url="https://clob.example.test",
        transport=httpx.MockTransport(handler),
    )

    series = await client.fetch_price_history(
        token_id="yes-token", start=start, end=end, label="Yes"
    )

    assert opened_clients == 1
    assert series.points[0].timestamp == start
    assert series.points[-1].timestamp == end


@pytest.mark.anyio
async def test_polymarket_client_surfaces_price_history_error_body(
    caplog: pytest.LogCaptureFixture,
) -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            400,
            json={
                "error": "invalid filters: 'startTs' and 'endTs' interval is too long"
            },
        )

    client = PolymarketClient(
        base_url="https://example.test",
        transport=httpx.MockTransport(handler),
    )

    with pytest.raises(PolymarketApiError, match="yes-token.*interval is too long"):
        await client.fetch_price_history(
            token_id="yes-token",
            start=aware_timestamp(),
            end=later_timestamp(),
            label="Yes",
        )

    assert "yes-token" in caplog.text
    assert "interval is too long" in caplog.text


@pytest.mark.anyio
async def test_polymarket_client_uses_clob_base_for_price_history() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "clob.example.test"
        return httpx.Response(
            200,
            json={"history": [{"t": 1783598400, "p": 0.42}]},
        )

    client = PolymarketClient(
        base_url="https://gamma.example.test",
        price_history_base_url="https://clob.example.test",
        transport=httpx.MockTransport(handler),
    )

    series = await client.fetch_price_history(
        token_id="yes-token",
        start=aware_timestamp(),
        end=later_timestamp(),
        label="Yes",
    )

    assert series.points == [
        PricePoint(timestamp=datetime(2026, 7, 9, 12, 0, tzinfo=UTC), value=0.42)
    ]


@pytest.mark.anyio
async def test_polymarket_client_raises_for_empty_price_history() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"history": []})

    client = PolymarketClient(
        base_url="https://example.test",
        transport=httpx.MockTransport(handler),
    )

    with pytest.raises(InvalidPolymarketResponseError):
        await client.fetch_price_history(
            token_id="yes-token",
            start=aware_timestamp(),
            end=later_timestamp(),
            label="Yes",
        )


@pytest.mark.anyio
async def test_polymarket_client_raises_for_invalid_price_timestamp() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"history": [{"t": "not-a-date", "p": 0.42}]})

    client = PolymarketClient(
        base_url="https://example.test",
        transport=httpx.MockTransport(handler),
    )

    with pytest.raises(InvalidPolymarketResponseError):
        await client.fetch_price_history(
            token_id="yes-token",
            start=aware_timestamp(),
            end=later_timestamp(),
            label="Yes",
        )


@pytest.mark.anyio
async def test_polymarket_client_raises_for_invalid_price_value() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"history": [{"t": 1783598400, "p": 1.2}]})

    client = PolymarketClient(
        base_url="https://example.test",
        transport=httpx.MockTransport(handler),
    )

    with pytest.raises(InvalidPolymarketResponseError):
        await client.fetch_price_history(
            token_id="yes-token",
            start=aware_timestamp(),
            end=later_timestamp(),
            label="Yes",
        )


@pytest.mark.anyio
async def test_polymarket_client_raises_for_missing_price_fields() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"history": [{"t": 1783598400}]})

    client = PolymarketClient(
        base_url="https://example.test",
        transport=httpx.MockTransport(handler),
    )

    with pytest.raises(InvalidPolymarketResponseError):
        await client.fetch_price_history(
            token_id="yes-token",
            start=aware_timestamp(),
            end=later_timestamp(),
            label="Yes",
        )


@pytest.mark.anyio
async def test_polymarket_client_raises_for_invalid_price_date_range() -> None:
    client = PolymarketClient(
        base_url="https://example.test",
        transport=httpx.MockTransport(lambda request: httpx.Response(200)),
    )

    with pytest.raises(ValueError):
        await client.fetch_price_history(
            token_id="yes-token",
            start=later_timestamp(),
            end=aware_timestamp(),
            label="Yes",
        )


@pytest.mark.anyio
async def test_polymarket_client_raises_api_error_for_price_history_failure() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503)

    client = PolymarketClient(
        base_url="https://example.test",
        transport=httpx.MockTransport(handler),
    )

    with pytest.raises(PolymarketApiError):
        await client.fetch_price_history(
            token_id="yes-token",
            start=aware_timestamp(),
            end=later_timestamp(),
            label="Yes",
        )


def test_normalize_price_series_preserves_sorted_input() -> None:
    series = price_series(
        [
            PricePoint(timestamp=aware_timestamp(), value=0.42),
            PricePoint(timestamp=later_timestamp(), value=0.55),
        ]
    )

    normalized = normalize_price_series(series)

    assert normalized == series
    assert normalized is not series


def test_normalize_price_series_sorts_unsorted_input() -> None:
    series = price_series(
        [
            PricePoint(timestamp=later_timestamp(), value=0.55),
            PricePoint(timestamp=aware_timestamp(), value=0.42),
        ]
    )

    normalized = normalize_price_series(series)

    assert [point.value for point in normalized.points] == [0.42, 0.55]
    assert [point.timestamp for point in normalized.points] == [
        aware_timestamp(),
        later_timestamp(),
    ]


def test_normalize_price_series_keeps_last_duplicate_timestamp() -> None:
    series = price_series(
        [
            PricePoint(timestamp=aware_timestamp(), value=0.42),
            PricePoint(timestamp=later_timestamp(), value=0.55),
            PricePoint(timestamp=aware_timestamp(), value=0.7),
        ]
    )

    normalized = normalize_price_series(series)

    assert normalized.points == [
        PricePoint(timestamp=aware_timestamp(), value=0.7),
        PricePoint(timestamp=later_timestamp(), value=0.55),
    ]


def test_normalize_price_series_converts_non_utc_timestamps_to_utc() -> None:
    eastern = timezone(timedelta(hours=-4))
    series = price_series(
        [
            PricePoint(
                timestamp=datetime(2026, 7, 9, 8, 0, tzinfo=eastern),
                value=0.42,
            ),
            PricePoint(timestamp=later_timestamp(), value=0.55),
        ]
    )

    normalized = normalize_price_series(series)

    assert normalized.points[0].timestamp == aware_timestamp()
    assert normalized.points[0].timestamp.tzinfo == UTC


def test_normalize_price_series_rejects_naive_timestamp() -> None:
    naive_point = PricePoint.model_construct(
        timestamp=datetime(2026, 7, 9, 12, 0),
        value=0.42,
    )
    series = PriceSeries.model_construct(
        source="test",
        label="Yes",
        unit="probability",
        points=[
            naive_point,
            PricePoint(timestamp=later_timestamp(), value=0.55),
        ],
    )

    with pytest.raises(ValueError):
        normalize_price_series(series)


def test_normalize_price_series_requires_two_remaining_points() -> None:
    series = price_series(
        [
            PricePoint(timestamp=aware_timestamp(), value=0.42),
            PricePoint(timestamp=aware_timestamp(), value=0.55),
        ]
    )

    with pytest.raises(ValueError):
        normalize_price_series(series)


def test_find_largest_movement_detects_largest_drop() -> None:
    series = price_series(
        [
            PricePoint(timestamp=timestamp_after(0), value=0.8),
            PricePoint(timestamp=timestamp_after(10), value=0.7),
            PricePoint(timestamp=timestamp_after(20), value=0.2),
        ]
    )

    highlight = find_largest_movement(series, window_minutes=30)

    assert highlight == Highlight(
        start_timestamp=timestamp_after(0),
        end_timestamp=timestamp_after(20),
        start_value=0.8,
        end_value=0.2,
        change=-0.6000000000000001,
        absolute_change=0.6000000000000001,
    )


def test_find_largest_movement_detects_largest_rise() -> None:
    series = price_series(
        [
            PricePoint(timestamp=timestamp_after(0), value=0.2),
            PricePoint(timestamp=timestamp_after(10), value=0.3),
            PricePoint(timestamp=timestamp_after(20), value=0.9),
        ]
    )

    highlight = find_largest_movement(series, window_minutes=30)

    assert highlight == Highlight(
        start_timestamp=timestamp_after(0),
        end_timestamp=timestamp_after(20),
        start_value=0.2,
        end_value=0.9,
        change=0.7,
        absolute_change=0.7,
    )


def test_find_largest_movement_ignores_points_outside_window() -> None:
    series = price_series(
        [
            PricePoint(timestamp=timestamp_after(0), value=0.1),
            PricePoint(timestamp=timestamp_after(10), value=0.3),
            PricePoint(timestamp=timestamp_after(90), value=0.9),
        ]
    )

    highlight = find_largest_movement(series, window_minutes=30)

    assert highlight == Highlight(
        start_timestamp=timestamp_after(0),
        end_timestamp=timestamp_after(10),
        start_value=0.1,
        end_value=0.3,
        change=0.19999999999999998,
        absolute_change=0.19999999999999998,
    )


def test_find_largest_movement_uses_deterministic_tie_handling() -> None:
    series = price_series(
        [
            PricePoint(timestamp=timestamp_after(0), value=0.1),
            PricePoint(timestamp=timestamp_after(10), value=0.5),
            PricePoint(timestamp=timestamp_after(20), value=0.9),
        ]
    )

    highlight = find_largest_movement(series, window_minutes=10)

    assert highlight == Highlight(
        start_timestamp=timestamp_after(0),
        end_timestamp=timestamp_after(10),
        start_value=0.1,
        end_value=0.5,
        change=0.4,
        absolute_change=0.4,
    )


def test_find_largest_movement_rejects_invalid_window() -> None:
    series = price_series(
        [
            PricePoint(timestamp=timestamp_after(0), value=0.1),
            PricePoint(timestamp=timestamp_after(10), value=0.5),
        ]
    )

    with pytest.raises(ValueError):
        find_largest_movement(series, window_minutes=0)


def test_find_largest_movement_raises_when_no_valid_pair_exists() -> None:
    series = price_series(
        [
            PricePoint(timestamp=timestamp_after(0), value=0.1),
            PricePoint(timestamp=timestamp_after(60), value=0.5),
        ]
    )

    with pytest.raises(ValueError):
        find_largest_movement(series, window_minutes=30)


def test_render_price_chart_writes_non_empty_png(tmp_path: Path) -> None:
    series = price_series(
        [
            PricePoint(timestamp=timestamp_after(0), value=0.2),
            PricePoint(timestamp=timestamp_after(10), value=0.5),
            PricePoint(timestamp=timestamp_after(20), value=0.4),
        ]
    )
    highlight = Highlight(
        start_timestamp=timestamp_after(0),
        end_timestamp=timestamp_after(10),
        start_value=0.2,
        end_value=0.5,
        change=0.3,
        absolute_change=0.3,
    )
    output_path = tmp_path / "charts" / "price.png"

    chart_spec = ChartSpec.for_time_series(series, title="Test probability chart")
    render_price_chart(series, highlight, output_path, chart_spec)

    assert output_path.exists()
    assert output_path.stat().st_size > 0


def test_cli_parse_iso_datetime_converts_to_utc() -> None:
    parsed = _parse_iso_datetime("2026-07-09T08:00:00-04:00")

    assert parsed == aware_timestamp()
    assert parsed.tzinfo == UTC


def test_cli_parse_iso_datetime_rejects_naive_datetime() -> None:
    with pytest.raises(ValueError):
        _parse_iso_datetime("2026-07-09T12:00:00")


def test_cli_select_outcome_matches_case_insensitively() -> None:
    market = MarketInfo(
        title="Example Market",
        slug="example-market",
        outcomes=[
            OutcomeInfo(label="Yes", token_id="yes-token"),
            OutcomeInfo(label="No", token_id="no-token"),
        ],
    )

    outcome = _select_outcome(market, "yes")

    assert outcome == OutcomeInfo(label="Yes", token_id="yes-token")


def test_cli_parse_market_filter_accepts_all() -> None:
    assert _parse_market_filter("all") is None


def test_cli_parse_market_filter_accepts_comma_separated_names() -> None:
    assert _parse_market_filter("JD Vance, Marco Rubio") == [
        "JD Vance",
        "Marco Rubio",
    ]


def test_cli_parse_outcome_filter_accepts_both() -> None:
    assert _parse_outcome_filter("both") == ["yes", "no"]


def test_cli_parse_outcome_filter_rejects_unknown_value() -> None:
    with pytest.raises(ValueError):
        _parse_outcome_filter("maybe")


def test_cli_select_markets_filters_event_markets_case_insensitively() -> None:
    event = EventInfo(
        title="Example Event",
        slug="example-event",
        markets=[
            MarketInfo(
                title="JD Vance",
                slug="jd-vance",
                outcomes=[OutcomeInfo(label="Yes", token_id="jd-yes")],
            ),
            MarketInfo(
                title="Marco Rubio",
                slug="marco-rubio",
                outcomes=[OutcomeInfo(label="Yes", token_id="marco-yes")],
            ),
        ],
    )

    selected_markets = _select_markets(event, "jd vance,Marco Rubio")

    assert [market.title for market in selected_markets] == [
        "JD Vance",
        "Marco Rubio",
    ]


def test_cli_select_markets_returns_all_event_markets() -> None:
    event = EventInfo(
        title="Example Event",
        slug="example-event",
        markets=[
            MarketInfo(
                title="JD Vance",
                slug="jd-vance",
                outcomes=[OutcomeInfo(label="Yes", token_id="jd-yes")],
            ),
            MarketInfo(
                title="Marco Rubio",
                slug="marco-rubio",
                outcomes=[OutcomeInfo(label="Yes", token_id="marco-yes")],
            ),
        ],
    )

    assert _select_markets(event, "all") == event.markets


def test_top_probability_markets_caps_and_ranks_by_yes_probability() -> None:
    markets = [
        MarketInfo(
            title=f"Market {index}",
            slug=f"market-{index}",
            outcomes=[
                OutcomeInfo(
                    label="Yes",
                    token_id=f"market-{index}-yes",
                    current_probability=index / 20,
                )
            ],
        )
        for index in range(12)
    ]
    event = EventInfo(title="Ranked event", slug="ranked", markets=markets)

    selected = top_probability_markets(event)

    assert [market.slug for market in selected] == [
        f"market-{index}" for index in range(11, 1, -1)
    ]
    assert _select_markets(event, "all") == selected


def test_top_probability_markets_preserves_order_when_prices_are_missing() -> None:
    markets = [
        MarketInfo(
            title=f"Market {index}",
            slug=f"market-{index}",
            outcomes=[OutcomeInfo(label="Yes", token_id=f"token-{index}")],
        )
        for index in range(12)
    ]
    event = EventInfo(title="Unpriced event", slug="unpriced", markets=markets)

    assert top_probability_markets(event) == markets[:10]


def test_cli_select_outcomes_supports_both_outcomes() -> None:
    market = MarketInfo(
        title="France",
        slug="france",
        outcomes=[
            OutcomeInfo(label="Yes", token_id="france-yes"),
            OutcomeInfo(label="No", token_id="france-no"),
        ],
    )

    selected_outcomes = _select_outcomes(market, ["yes", "no"])

    assert selected_outcomes == [
        OutcomeInfo(label="Yes", token_id="france-yes"),
        OutcomeInfo(label="No", token_id="france-no"),
    ]


def test_cli_result_output_dir_uses_subdirectories_for_multiple_results() -> None:
    market = MarketInfo(
        title="JD Vance",
        slug="jd-vance",
        outcomes=[OutcomeInfo(label="Yes", token_id="jd-yes")],
    )
    outcome = OutcomeInfo(label="Yes", token_id="jd-yes")

    assert _result_output_dir(Path("output/latest"), market, outcome, True) == Path(
        "output/latest/JD-Vance/Yes"
    )


def test_cli_select_outcome_raises_for_missing_label() -> None:
    market = MarketInfo(
        title="Example Market",
        slug="example-market",
        outcomes=[OutcomeInfo(label="Yes", token_id="yes-token")],
    )

    with pytest.raises(ValueError):
        _select_outcome(market, "No")


def test_cli_write_json_outputs_serializes_internal_models(tmp_path: Path) -> None:
    market = MarketInfo(
        title="Example Market",
        slug="example-market",
        outcomes=[OutcomeInfo(label="Yes", token_id="yes-token")],
    )
    series = price_series(
        [
            PricePoint(timestamp=timestamp_after(0), value=0.2),
            PricePoint(timestamp=timestamp_after(10), value=0.5),
        ]
    )
    highlight = Highlight(
        start_timestamp=timestamp_after(0),
        end_timestamp=timestamp_after(10),
        start_value=0.2,
        end_value=0.5,
        change=0.3,
        absolute_change=0.3,
    )
    video_input = VideoInput(
        title=market.title,
        label=series.label,
        unit=series.unit,
        points=series.points,
        highlight=highlight,
    )

    _write_json_outputs(tmp_path, market, series, highlight, video_input)

    expected_files = {
        "market.json",
        "series.json",
        "highlight.json",
        "video-input.json",
    }
    assert {path.name for path in tmp_path.iterdir()} == expected_files

    market_json = json.loads((tmp_path / "market.json").read_text(encoding="utf-8"))
    series_json = json.loads((tmp_path / "series.json").read_text(encoding="utf-8"))
    highlight_json = json.loads(
        (tmp_path / "highlight.json").read_text(encoding="utf-8")
    )
    video_input_json = json.loads(
        (tmp_path / "video-input.json").read_text(encoding="utf-8")
    )

    assert list(market_json) == ["title", "slug", "outcomes"]
    assert list(market_json["outcomes"][0]) == ["label", "token_id"]
    assert market_json["outcomes"][0]["token_id"] == "yes-token"

    assert list(series_json) == [
        "schema",
        "schema_version",
        "source",
        "label",
        "unit",
        "unit_metadata",
        "formatting",
        "points",
    ]
    assert series_json["schema"] == "datareel.time-series"
    assert list(series_json["points"][0]) == ["timestamp", "value"]
    assert series_json["points"][0]["timestamp"] == "2026-07-09T12:00:00Z"
    assert isinstance(series_json["points"][0]["value"], float)

    assert list(highlight_json) == [
        "start_timestamp",
        "end_timestamp",
        "start_value",
        "end_value",
        "change",
        "absolute_change",
    ]
    assert highlight_json["start_timestamp"] == "2026-07-09T12:00:00Z"
    assert isinstance(highlight_json["absolute_change"], float)

    assert list(video_input_json) == [
        "schema",
        "schema_version",
        "title",
        "label",
        "unit",
        "unit_metadata",
        "formatting",
        "chart_spec",
        "category_series_ids",
        "series",
        "points",
        "highlight",
        "movements",
        "primary_movement_id",
        "visible_movement_ids",
        "highlight_timeline",
        "highlight_overlays",
        "story_annotations",
        "data_timeline_seconds",
        "design_profile",
            "source_attribution",
            "visual_spec",
            "background_image_data_url",
            "width",
        "height",
        "fps",
        "duration_seconds",
    ]
    assert video_input_json["movements"] == []
    assert video_input_json["story_annotations"] == []
    assert video_input_json["chart_spec"] is None
    assert video_input_json["primary_movement_id"] is None
    assert video_input_json["visible_movement_ids"] is None
    assert video_input_json["schema"] == "datareel.video-input"
    assert video_input_json["points"][0]["timestamp"] == "2026-07-09T12:00:00Z"
    assert isinstance(video_input_json["points"][0]["value"], float)
    assert isinstance(video_input_json["fps"], int)

    combined_output = "\n".join(
        path.read_text(encoding="utf-8") for path in sorted(tmp_path.iterdir())
    )
    for raw_api_field in ("conditionId", "clobTokenIds", "liquidityClob"):
        assert raw_api_field not in combined_output
    assert (tmp_path / "video-input.json").read_text(encoding="utf-8").endswith("\n")


def test_cli_demo_writes_offline_pipeline_outputs(tmp_path: Path) -> None:
    _run_demo(tmp_path)

    expected_files = {
        "chart.html",
        "chart.png",
        "series.json",
        "highlight.json",
        "video-input.json",
    }
    assert {path.name for path in tmp_path.iterdir()} == expected_files
    assert (tmp_path / "chart.png").stat().st_size > 0

    series_json = json.loads((tmp_path / "series.json").read_text(encoding="utf-8"))
    highlight_json = json.loads(
        (tmp_path / "highlight.json").read_text(encoding="utf-8")
    )
    video_input_json = json.loads(
        (tmp_path / "video-input.json").read_text(encoding="utf-8")
    )

    assert [point["timestamp"] for point in series_json["points"]] == [
        "2026-07-12T12:00:00Z",
        "2026-07-12T12:15:00Z",
        "2026-07-12T12:30:00Z",
        "2026-07-12T12:45:00Z",
    ]
    assert highlight_json["start_timestamp"] == "2026-07-12T12:00:00Z"
    assert highlight_json["end_timestamp"] == "2026-07-12T12:30:00Z"
    assert highlight_json["absolute_change"] == 0.26000000000000006
    assert video_input_json["title"] == "Plotize Offline Demo"
    assert video_input_json["label"] == "Demo Market - Yes"
