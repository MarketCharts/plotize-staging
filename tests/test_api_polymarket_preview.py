"""Guided Polymarket import preview coverage without live HTTP calls."""

import asyncio
from datetime import UTC, datetime, timedelta
from pathlib import Path
from time import monotonic

import httpx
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
from datareel.polymarket_client import PolymarketApiError, PolymarketClient
from datareel.project_workflow import (
    preview_polymarket_event,
    shared_polymarket_time_range,
)


class PreviewClient:
    """Stable event fixture with one unavailable and one intersecting outcome."""

    start = datetime(2026, 1, 1, tzinfo=UTC)

    async def resolve_event(self, slug: str) -> EventInfo:
        assert slug == "fixture-event"
        return EventInfo(
            title="Fixture event",
            slug=slug,
            markets=[
                MarketInfo(
                    title="Alpha",
                    slug="alpha",
                    outcomes=[
                        OutcomeInfo(label="Yes", token_id="alpha-yes"),
                        OutcomeInfo(label="No", token_id="alpha-no"),
                    ],
                ),
                MarketInfo(
                    title="Beta",
                    slug="beta",
                    outcomes=[
                        OutcomeInfo(label="Yes", token_id="beta-yes"),
                        OutcomeInfo(label="No", token_id="beta-no"),
                    ],
                ),
                MarketInfo(
                    title="Gamma",
                    slug="gamma",
                    outcomes=[OutcomeInfo(label="Yes", token_id="gamma-yes")],
                ),
            ],
        )

    async def fetch_price_history(self, *, token_id: str, **_: object) -> PriceSeries:
        if token_id == "beta-no":
            raise ValueError("Polymarket price history is empty")
        offset = (
            4
            if token_id.startswith("gamma")
            else 1
            if token_id.startswith("beta")
            else 0
        )
        return PriceSeries(
            source=f"fixture:{token_id}",
            label=token_id,
            unit="probability",
            points=[
                TimeSeriesPoint(
                    timestamp=self.start + timedelta(days=offset), value=0.2
                ),
                TimeSeriesPoint(timestamp=self.start + timedelta(days=3), value=0.6),
            ],
        )


class LongHistoryPreviewClient:
    """Preview fixture whose available history materially exceeds one month."""

    start = datetime(2025, 1, 1, tzinfo=UTC)

    async def resolve_event(self, slug: str) -> EventInfo:
        return EventInfo(
            title="Anthropic IPO fixture",
            slug=slug,
            markets=[
                MarketInfo(
                    title="Alpha",
                    slug="alpha",
                    outcomes=[OutcomeInfo(label="Yes", token_id="alpha-yes")],
                    history_start=self.start,
                ),
                MarketInfo(
                    title="Beta",
                    slug="beta",
                    outcomes=[OutcomeInfo(label="Yes", token_id="beta-yes")],
                    history_start=self.start + timedelta(days=45),
                ),
            ],
        )

    async def fetch_price_history(
        self, *, token_id: str, start: datetime, **_: object
    ) -> PriceSeries:
        offset = 45 if token_id == "beta-yes" else 0
        assert start == self.start + timedelta(days=offset)
        return PriceSeries(
            source=f"fixture:{token_id}",
            label=token_id,
            unit="probability",
            points=[
                TimeSeriesPoint(
                    timestamp=self.start + timedelta(days=offset), value=0.2
                ),
                TimeSeriesPoint(timestamp=self.start + timedelta(days=180), value=0.6),
            ],
        )

def _client(
    tmp_path: Path, polymarket_client: object | None = None
) -> TestClient:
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
            polymarket_client=polymarket_client or PreviewClient(),
        )
    )


def test_preview_lists_stable_market_ids_and_disabled_outcomes(tmp_path: Path) -> None:
    response = _client(tmp_path).post(
        "/v1/imports/polymarket/preview",
        json={"url": "https://polymarket.com/event/fixture-event"},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["event_id"] == "fixture-event"
    assert [market["market_id"] for market in payload["markets"]] == [
        "alpha",
        "beta",
        "gamma",
    ]
    assert payload["markets"][1]["outcomes"][1]["enabled"] is False
    assert payload["markets"][1]["outcomes"][1]["disable_reason"]


def test_preview_fetches_only_top_ten_markets_by_current_probability() -> None:
    fetched: list[str] = []

    class RankedPreviewClient:
        async def resolve_event(self, slug: str) -> EventInfo:
            return EventInfo(
                title="Ranked fixture",
                slug=slug,
                markets=[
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
                ],
            )

        async def fetch_price_history(
            self, *, token_id: str, **_: object
        ) -> PriceSeries:
            fetched.append(token_id)
            return PriceSeries(
                source="fixture",
                label=token_id,
                unit="probability",
                points=[
                    TimeSeriesPoint(timestamp=PreviewClient.start, value=0.2),
                    TimeSeriesPoint(
                        timestamp=PreviewClient.start + timedelta(days=1), value=0.4
                    ),
                ],
            )

    preview = asyncio.run(
        preview_polymarket_event(
            url="https://polymarket.com/event/ranked-fixture",
            client=RankedPreviewClient(),
            history_end=PreviewClient.start + timedelta(days=2),
        )
    )

    expected = [f"market-{index}" for index in range(11, 1, -1)]
    assert [market.market_id for market in preview.markets] == expected
    assert fetched == [f"{market_id}-yes" for market_id in expected]


def test_selected_markets_use_their_shared_observed_range_and_ids(
    tmp_path: Path,
) -> None:
    client = _client(tmp_path)
    preview = client.post(
        "/v1/imports/polymarket/preview",
        json={"url": "https://polymarket.com/event/fixture-event"},
    ).json()
    shared = client.post(
        "/v1/imports/polymarket/range",
        json={
            "preview_id": preview["preview_id"],
            "selected_market_ids": ["alpha", "beta"],
            "outcome": "yes",
        },
    )

    assert shared.status_code == 200
    assert shared.json()["earliest_timestamp"].startswith("2026-01-02")
    assert shared.json()["latest_timestamp"].startswith("2026-01-04")

    created = client.post(
        "/v1/projects/polymarket",
        json={
            "event_id": preview["event_id"],
            "preview_id": preview["preview_id"],
            "selected_market_ids": ["alpha", "beta"],
            "outcome": "yes",
            "start": shared.json()["earliest_timestamp"],
            "end": shared.json()["latest_timestamp"],
        },
    )
    assert created.status_code == 201
    assert created.json()["project"]["sources"][0]["options"]["market_ids"] == [
        "alpha",
        "beta",
    ]


def test_final_revalidation_fetches_only_selected_outcomes(tmp_path: Path) -> None:
    class CountingClient(PreviewClient):
        def __init__(self) -> None:
            self.fetched: list[str] = []

        async def fetch_price_history(
            self, *, token_id: str, **kwargs: object
        ) -> PriceSeries:
            self.fetched.append(token_id)
            return await super().fetch_price_history(token_id=token_id, **kwargs)

    source = CountingClient()
    client = _client(tmp_path, source)
    preview = client.post(
        "/v1/imports/polymarket/preview",
        json={"url": "https://polymarket.com/event/fixture-event"},
    ).json()
    source.fetched.clear()

    response = client.post(
        "/v1/projects/polymarket",
        json={
            "event_id": preview["event_id"],
            "preview_id": preview["preview_id"],
            "selected_market_ids": ["alpha"],
            "outcome": "yes",
            "start": "2026-01-01T00:00:00Z",
            "end": "2026-01-04T00:00:00Z",
        },
    )

    assert response.status_code == 201
    # One authoritative availability check and one exact-range import are
    # required. Unselected markets and outcomes are not fetched again.
    assert source.fetched == ["alpha-yes", "alpha-yes"]


def test_polymarket_range_rejects_more_than_ten_markets(tmp_path: Path) -> None:
    client = _client(tmp_path)
    preview = client.post(
        "/v1/imports/polymarket/preview",
        json={"url": "https://polymarket.com/event/fixture-event"},
    ).json()

    response = client.post(
        "/v1/imports/polymarket/range",
        json={
            "preview_id": preview["preview_id"],
            "selected_market_ids": ["alpha"] * 11,
            "outcome": "yes",
        },
    )

    assert response.status_code == 422
    assert "at most 10" in response.json()["detail"]


def test_both_outcomes_and_no_overlap_fail_clearly(tmp_path: Path) -> None:
    client = _client(tmp_path)
    preview = client.post(
        "/v1/imports/polymarket/preview",
        json={"url": "https://polymarket.com/event/fixture-event"},
    ).json()
    response = client.post(
        "/v1/imports/polymarket/range",
        json={
            "preview_id": preview["preview_id"],
            "selected_market_ids": ["alpha", "beta"],
            "outcome": "both",
        },
    )

    assert response.status_code == 422
    assert response.json()["code"] == "invalid_market_selection"

    no_overlap = client.post(
        "/v1/imports/polymarket/range",
        json={
            "preview_id": preview["preview_id"],
            "selected_market_ids": ["alpha", "gamma"],
            "outcome": "yes",
        },
    )
    assert no_overlap.status_code == 422
    assert "do not share" in no_overlap.json()["detail"]


def test_preview_discovers_full_history_and_shared_range_beyond_one_month() -> None:
    preview = asyncio.run(
        preview_polymarket_event(
            url="https://polymarket.com/event/anthropic-ipo-fixture",
            client=LongHistoryPreviewClient(),
            history_end=datetime(2026, 1, 1, tzinfo=UTC),
        )
    )

    alpha = preview.markets[0].outcomes[0]
    assert alpha.earliest_timestamp == datetime(2025, 1, 1, tzinfo=UTC)
    assert alpha.latest_timestamp == datetime(2025, 6, 30, tzinfo=UTC)

    start, end = shared_polymarket_time_range(
        preview,
        market_ids=["alpha", "beta"],
        outcome="yes",
    )
    assert start == datetime(2025, 2, 15, tzinfo=UTC)
    assert end == datetime(2025, 6, 30, tzinfo=UTC)
    assert (end - start).days > 30


def test_preview_uses_metadata_seeded_bounded_requests_and_merges_chunks() -> None:
    alpha_start = datetime(2025, 1, 1, tzinfo=UTC)
    beta_start = alpha_start + timedelta(days=21)
    history_end = alpha_start + timedelta(days=70)
    requested: list[dict[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/events/slug/chunked-preview":
            return httpx.Response(
                200,
                json={
                    "title": "Chunked preview",
                    "slug": "chunked-preview",
                    "startDate": alpha_start.isoformat().replace("+00:00", "Z"),
                    "markets": [
                        {
                            "question": "Alpha",
                            "slug": "alpha",
                            "startDate": alpha_start.isoformat().replace(
                                "+00:00", "Z"
                            ),
                            "outcomes": '["Yes"]',
                            "clobTokenIds": '["alpha-yes"]',
                        },
                        {
                            "question": "Beta",
                            "slug": "beta",
                            "startDate": beta_start.isoformat().replace(
                                "+00:00", "Z"
                            ),
                            "outcomes": '["Yes"]',
                            "clobTokenIds": '["beta-yes"]',
                        },
                    ],
                },
            )

        assert request.url.path == "/prices-history"
        assert "interval" not in request.url.params
        assert request.url.params.get("interval") != "1m"
        requested.append(dict(request.url.params))
        chunk_start = int(request.url.params["startTs"])
        chunk_end = int(request.url.params["endTs"])
        if chunk_start == int(alpha_start.timestamp()) + 14 * 86_400:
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
        base_url="https://gamma.example.test",
        price_history_base_url="https://clob.example.test",
        transport=httpx.MockTransport(handler),
    )
    preview = asyncio.run(
        preview_polymarket_event(
            url="https://polymarket.com/event/chunked-preview",
            client=client,
            history_end=history_end,
        )
    )

    alpha = preview.markets[0].outcomes[0]
    beta = preview.markets[1].outcomes[0]
    assert alpha.earliest_timestamp == alpha_start
    assert beta.earliest_timestamp == beta_start
    assert alpha.latest_timestamp == history_end
    assert beta.latest_timestamp == history_end
    assert len(requested) == 9
    shared_start, shared_end = shared_polymarket_time_range(
        preview, market_ids=["alpha", "beta"], outcome="yes"
    )
    assert shared_start == beta_start
    assert shared_end == history_end
    assert (shared_end - shared_start).days > 30


def test_preview_exposes_polymarket_price_history_diagnostics() -> None:
    class FailingPreviewClient(PreviewClient):
        async def fetch_price_history(
            self, *, token_id: str, **_: object
        ) -> PriceSeries:
            if token_id == "alpha-yes":
                raise PolymarketApiError(
                    "Polymarket price-history request failed for token alpha-yes "
                    "(HTTP 400): invalid filters"
                )
            return await super().fetch_price_history(token_id=token_id)

    preview = asyncio.run(
        preview_polymarket_event(
            url="https://polymarket.com/event/fixture-event",
            client=FailingPreviewClient(),
            history_end=datetime(2026, 2, 1, tzinfo=UTC),
        )
    )

    alpha_yes = preview.markets[0].outcomes[0]
    assert alpha_yes.enabled is False
    assert alpha_yes.disable_reason is not None
    assert "alpha-yes" in alpha_yes.disable_reason
    assert "HTTP 400" in alpha_yes.disable_reason


def test_expired_preview_requires_a_fresh_event_load(tmp_path: Path) -> None:
    client = _client(tmp_path)
    preview = client.post(
        "/v1/imports/polymarket/preview",
        json={"url": "https://polymarket.com/event/fixture-event"},
    ).json()
    expiry, cached_preview = client.app.state.polymarket_preview_cache[
        preview["preview_id"]
    ]
    client.app.state.polymarket_preview_cache[preview["preview_id"]] = (
        0,
        cached_preview,
    )

    response = client.post(
        "/v1/imports/polymarket/range",
        json={
            "preview_id": preview["preview_id"],
            "selected_market_ids": ["alpha"],
            "outcome": "yes",
        },
    )
    assert expiry > 0
    assert response.status_code == 409
    assert response.json()["code"] == "stale_preview"


def test_expired_preview_auto_revalidates_during_project_creation(
    tmp_path: Path,
) -> None:
    client = _client(tmp_path)
    preview = client.post(
        "/v1/imports/polymarket/preview",
        json={"url": "https://polymarket.com/event/fixture-event"},
    ).json()
    expiry, cached_preview = client.app.state.polymarket_preview_cache[
        preview["preview_id"]
    ]
    client.app.state.polymarket_preview_cache[preview["preview_id"]] = (
        0,
        cached_preview,
    )

    response = client.post(
        "/v1/projects/polymarket",
        json={
            "url": preview["url"],
            "event_id": preview["event_id"],
            "preview_id": preview["preview_id"],
            "selected_market_ids": ["alpha", "beta"],
            "outcome": "yes",
            "start": "2026-01-02T00:00:00Z",
            "end": "2026-01-04T00:00:00Z",
        },
    )

    assert 9 * 60 <= expiry - monotonic() <= 10 * 60
    assert response.status_code == 201
    assert response.json()["project"]["sources"][0]["options"]["market_ids"] == [
        "alpha",
        "beta",
    ]
