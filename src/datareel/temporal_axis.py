"""Map observation times to a display clock without altering source data."""

from bisect import bisect_right
from dataclasses import dataclass
from datetime import UTC, datetime
from statistics import median
from typing import Literal

from datareel.models import TimeSeries

TimeAxisMode = Literal["real", "compressed", "adaptive"]


@dataclass(frozen=True)
class TemporalAxis:
    source: tuple[float, ...]
    display: tuple[float, ...]

    def at(self, timestamp: float) -> float:
        index = bisect_right(self.source, timestamp) - 1
        lower = min(len(self.source) - 2, max(0, index))
        ratio = (timestamp - self.source[lower]) / (
            self.source[lower + 1] - self.source[lower]
        )
        return self.display[lower] + ratio * (
            self.display[lower + 1] - self.display[lower]
        )

    def date(self, value: datetime) -> datetime:
        return datetime.fromtimestamp(self.at(value.timestamp() * 1000) / 1000, UTC)


def _observations(series: list[TimeSeries]) -> list[float]:
    return sorted({point.timestamp.timestamp() * 1000
                   for item in series for point in item.points})


def _gaps(timestamps: list[float]) -> list[float]:
    return [end - start for start, end in zip(timestamps, timestamps[1:], strict=False)]


def resolve_temporal_axis(
    series: list[TimeSeries], mode: TimeAxisMode,
) -> TemporalAxis | None:
    if mode == "real":
        return None
    knots = _observations(series)
    if len(knots) < 2:
        return None
    gaps = _gaps(knots)
    typical = median(gaps)
    display = [knots[0]]
    for gap in gaps:
        step = typical if mode == "compressed" else min(gap, typical * 3)
        display.append(display[-1] + step)
    return TemporalAxis(tuple(knots), tuple(display))


def recommend_adaptive_axis(series: list[TimeSeries]) -> bool:
    gaps = _gaps(_observations(series))
    if len(gaps) < 3:
        return False
    cap = 3 * median(gaps)
    return sum(max(0, gap - cap) for gap in gaps) >= 0.25 * sum(gaps)
