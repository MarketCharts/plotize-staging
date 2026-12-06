import asyncio
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from datareel.analysis import align_category_time_series
from datareel.cli import _run_polymarket_chart
from datareel.models import (
    EventInfo,
    MarketInfo,
    OutcomeInfo,
    PriceSeries,
    TimeSeriesPoint,
)
from datareel.polymarket_client import InvalidPolymarketResponseError


class FakePolymarketChartClient:
    def __init__(
        self, event: EventInfo, series_by_token: dict[str, PriceSeries]
    ) -> None:
        self.event = event
        self.series_by_token = series_by_token
        self.unavailable_tokens: set[str] = set()

    async def resolve_event(self, slug: str) -> EventInfo:
        assert slug == self.event.slug
        return self.event

    async def fetch_price_history(
        self,
        *,
        token_id: str,
        start: datetime,
        end: datetime,
        label: str,
    ) -> PriceSeries:
        assert start < end
        if token_id in self.unavailable_tokens:
            raise InvalidPolymarketResponseError("Polymarket price history is empty")
        return self.series_by_token[token_id].model_copy(update={"label": label})


def _series(label: str, points: list[tuple[int, float]]) -> PriceSeries:
    start = datetime(2026, 7, 9, 12, 0, tzinfo=UTC)
    return PriceSeries(
        source="fake-polymarket",
        label=label,
        unit="probability",
        points=[
            TimeSeriesPoint(timestamp=start + timedelta(minutes=minute), value=value)
            for minute, value in points
        ],
    )


def _event_and_client() -> tuple[EventInfo, FakePolymarketChartClient]:
    markets = [
        MarketInfo(
            title="Alpha",
            slug="alpha",
            outcomes=[OutcomeInfo(label="Yes", token_id="alpha-yes")],
        ),
        MarketInfo(
            title="Beta",
            slug="beta",
            outcomes=[OutcomeInfo(label="Yes", token_id="beta-yes")],
        ),
        MarketInfo(
            title="Gamma",
            slug="gamma",
            outcomes=[OutcomeInfo(label="Yes", token_id="gamma-yes")],
        ),
    ]
    event = EventInfo(title="Example event", slug="example-event", markets=markets)
    client = FakePolymarketChartClient(
        event,
        {
            "alpha-yes": _series("Alpha", [(0, 0.2), (20, 0.6)]),
            "beta-yes": _series("Beta", [(10, 0.5), (15, 0.4), (30, 0.8)]),
            "gamma-yes": _series("Gamma", [(0, 0.3), (30, 0.1)]),
        },
    )
    return event, client


def test_align_category_time_series_uses_union_and_carry_forward() -> None:
    _event, client = _event_and_client()
    frames = align_category_time_series(
        [
            client.series_by_token["alpha-yes"],
            client.series_by_token["beta-yes"],
            client.series_by_token["gamma-yes"],
        ]
    )

    assert [frame.timestamp.minute for frame in frames] == [10, 15, 20, 30]
    assert [value.value for value in frames[0].values] == [0.2, 0.5, 0.3]
    assert [value.value for value in frames[1].values] == [0.2, 0.4, 0.3]
    assert [value.value for value in frames[-1].values] == [0.6, 0.8, 0.1]


@pytest.mark.parametrize(
    ("chart_type", "expected_chart_type"),
    [("line", "line"), ("bar", "vertical_bar"), ("pie", "pie")],
)
def test_polymarket_event_chart_writes_png_and_renderer_input(
    tmp_path: Path,
    monkeypatch,
    chart_type: str,
    expected_chart_type: str,
) -> None:
    _event, client = _event_and_client()
    monkeypatch.setattr(
        "datareel.cli.render_line_chart",
        lambda _spec, _series, _highlight, path: path.write_bytes(b"png"),
    )
    monkeypatch.setattr(
        "datareel.cli.render_bar_chart",
        lambda _spec, path: path.write_bytes(b"png"),
    )
    monkeypatch.setattr(
        "datareel.cli.render_pie_chart",
        lambda _spec, path: path.write_bytes(b"png"),
    )
    output_dir = tmp_path / chart_type
    start = datetime(2026, 7, 9, 12, 0, tzinfo=UTC)

    asyncio.run(
        _run_polymarket_chart(
            client=client,
            url="https://polymarket.com/event/example-event",
            market_filter="all",
            outcome="yes",
            chart_type=chart_type,
            start=start,
            end=start + timedelta(hours=1),
            output_dir=output_dir,
        )
    )

    expected_files = {
        "chart.png",
        "chart-spec.json",
        "event.json",
        "highlight.json",
        "movement-candidates.json",
        "series.json",
        "video-input.json",
    }
    if chart_type == "line":
        expected_files.add("chart.html")
    assert {path.name for path in output_dir.iterdir()} == expected_files
    video_input = json.loads((output_dir / "video-input.json").read_text("utf-8"))
    assert video_input["chart_spec"]["chart_type"] == expected_chart_type
    if chart_type == "line":
        assert (output_dir / "chart.html").exists()
        assert len(video_input["series"]) == 3
        assert video_input["highlight"] is not None
    else:
        assert video_input["series"] == []
        assert video_input["primary_movement_id"] is not None
        selected = next(
            movement
            for movement in video_input["movements"]
            if movement["id"] == video_input["primary_movement_id"]
        )
        assert selected["series_id"] in video_input["chart_spec"]["data"]["series_ids"]
        assert (
            video_input["chart_spec"]["category_timeline_alignment"]
            == "union-carry-forward"
        )
        assert len(video_input["chart_spec"]["category_timeline"]) == 4


def test_polymarket_event_chart_skips_empty_market_histories(
    tmp_path: Path, monkeypatch
) -> None:
    _event, client = _event_and_client()
    client.unavailable_tokens.add("gamma-yes")
    monkeypatch.setattr(
        "datareel.cli.render_bar_chart",
        lambda _spec, path: path.write_bytes(b"png"),
    )
    start = datetime(2026, 7, 9, 12, 0, tzinfo=UTC)

    asyncio.run(
        _run_polymarket_chart(
            client=client,
            url="https://polymarket.com/event/example-event",
            market_filter="all",
            outcome="yes",
            chart_type="bar",
            start=start,
            end=start + timedelta(hours=1),
            output_dir=tmp_path,
        )
    )

    series = json.loads((tmp_path / "series.json").read_text("utf-8"))
    assert [item["label"] for item in series] == ["Alpha", "Beta"]


def test_polymarket_chart_preserves_a_compressed_source_update_in_video_input(
    tmp_path: Path, monkeypatch
) -> None:
    event, client = _event_and_client()
    client.series_by_token = {
        "alpha-yes": _series("Alpha", [(0, 0.4), (1, 0.2)]),
        "beta-yes": _series("Beta", [(0, 0.6), (44_640, 0.8)]),
        "gamma-yes": _series("Gamma", [(0, 0.3), (44_640, 0.3)]),
    }
    monkeypatch.setattr(
        "datareel.cli.render_bar_chart",
        lambda _spec, path: path.write_bytes(b"png"),
    )
    start = datetime(2026, 7, 9, 12, 0, tzinfo=UTC)

    asyncio.run(
        _run_polymarket_chart(
            client=client,
            url=f"https://polymarket.com/event/{event.slug}",
            market_filter="all",
            outcome="yes",
            chart_type="bar",
            start=start,
            end=start + timedelta(days=32),
            output_dir=tmp_path,
        )
    )

    video_input = json.loads((tmp_path / "video-input.json").read_text("utf-8"))
    timeline = video_input["chart_spec"]["category_timeline"]
    alpha_values = [
        next(
            value["value"]
            for value in frame["values"]
            if value["category"] == "Alpha"
        )
        for frame in timeline
    ]

    assert (
        video_input["chart_spec"]["category_timeline_alignment"]
        == "union-carry-forward"
    )
    assert alpha_values == [0.4, 0.2, 0.2]
