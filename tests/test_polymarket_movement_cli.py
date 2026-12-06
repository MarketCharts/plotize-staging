import asyncio
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

from datareel.cli import _analyze_market_outcome
from datareel.models import (
    EventInfo,
    MarketInfo,
    OutcomeInfo,
    PriceSeries,
    TimeSeriesPoint,
)


class FakePolymarketClient:
    async def fetch_price_history(
        self,
        *,
        token_id: str,
        start: datetime,
        end: datetime,
        label: str,
    ) -> PriceSeries:
        assert token_id == "yes-token"
        assert start < end
        return PriceSeries(
            source="fake-polymarket",
            label=label,
            unit="probability",
            points=[
                TimeSeriesPoint(timestamp=start, value=0.2),
                TimeSeriesPoint(timestamp=start + timedelta(minutes=10), value=0.6),
                TimeSeriesPoint(timestamp=start + timedelta(minutes=20), value=0.3),
            ],
        )


def test_polymarket_analysis_writes_automatic_movement_candidates(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setattr(
        "datareel.cli.render_line_chart",
        lambda _chart_spec, _series, _highlight, output_path: output_path.write_bytes(
            b"png"
        ),
    )
    start = datetime(2026, 7, 9, 12, 0, tzinfo=UTC)

    asyncio.run(
        _analyze_market_outcome(
            client=FakePolymarketClient(),
            event=EventInfo(
                title="Example event",
                slug="example-event",
                markets=[
                    MarketInfo(
                        title="Example market",
                        slug="example-market",
                        outcomes=[OutcomeInfo(label="Yes", token_id="yes-token")],
                    )
                ],
            ),
            market=MarketInfo(
                title="Example market",
                slug="example-market",
                outcomes=[OutcomeInfo(label="Yes", token_id="yes-token")],
            ),
            outcome=OutcomeInfo(label="Yes", token_id="yes-token"),
            start=start,
            end=start + timedelta(hours=1),
            window_minutes=None,
            movement_mode="automatic",
            max_candidates=2,
            primary_movement_id=None,
            primary_movement_rank=None,
            output_dir=tmp_path,
        )
    )

    movements = json.loads((tmp_path / "movements.json").read_text(encoding="utf-8"))
    video_input = json.loads(
        (tmp_path / "video-input.json").read_text(encoding="utf-8")
    )
    assert len(movements) == 2
    assert video_input["primary_movement_id"] == movements[0]["id"]
    assert video_input["highlight"]["change"] == movements[0]["change"]
    assert video_input["chart_spec"]["data"]["series_ids"] == [
        video_input["series"][0]["source"]
    ]
    assert video_input["chart_spec"]["unit"] == video_input["series"][0]["unit"]
