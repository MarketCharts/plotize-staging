from datetime import UTC, datetime, timedelta

from datareel.analysis import detect_movements
from datareel.models import (
    MovementDetectionConfiguration,
    TimeSeries,
    TimeSeriesPoint,
)


def series(values: list[float], minutes: list[int] | None = None) -> TimeSeries:
    offsets = minutes if minutes is not None else list(range(0, len(values) * 10, 10))
    return TimeSeries(
        source="test",
        label="Test series",
        unit="number",
        points=[
            TimeSeriesPoint(
                timestamp=datetime(2026, 7, 9, 12, 0, tzinfo=UTC)
                + timedelta(minutes=offset),
                value=value,
            )
            for offset, value in zip(offsets, values, strict=True)
        ],
    )


def configuration(max_results: int = 10) -> MovementDetectionConfiguration:
    return MovementDetectionConfiguration(
        noise_tolerance=0.1,
        minimum_movement_size=0.2,
        max_results=max_results,
    )


def test_detect_movements_detects_a_monotonic_rise() -> None:
    movements = detect_movements(series([1.0, 1.3, 1.8]), configuration())

    facts = [
        (movement.start_value, movement.end_value, movement.direction)
        for movement in movements
    ]
    assert facts == [
        (1.0, 1.8, "increase")
    ]


def test_detect_movements_detects_a_monotonic_fall() -> None:
    movements = detect_movements(series([1.8, 1.3, 1.0]), configuration())

    facts = [
        (movement.start_value, movement.end_value, movement.direction)
        for movement in movements
    ]
    assert facts == [
        (1.8, 1.0, "decrease")
    ]


def test_detect_movements_ignores_a_small_temporary_reversal() -> None:
    movements = detect_movements(series([0.0, 0.3, 0.6, 0.55, 0.9]), configuration())

    assert len(movements) == 1
    assert movements[0].start_value == 0.0
    assert movements[0].end_value == 0.9
    assert movements[0].direction == "increase"


def test_detect_movements_ignores_a_noisy_flat_series() -> None:
    movements = detect_movements(
        series([10.0, 10.04, 9.97, 10.02, 9.98]), configuration()
    )

    assert movements == []


def test_detect_movements_returns_ranked_rises_and_falls_up_to_the_limit() -> None:
    movements = detect_movements(
        series([0.0, 0.3, 0.8, 0.6, 0.2, 0.5, 1.0]),
        configuration(max_results=3),
    )

    assert [(movement.start_value, movement.end_value) for movement in movements] == [
        (0.2, 1.0),
        (0.0, 0.8),
        (0.8, 0.2),
    ]
    assert [movement.direction for movement in movements] == [
        "increase",
        "increase",
        "decrease",
    ]


def test_detect_movements_uses_observed_irregular_timestamps_for_duration() -> None:
    movements = detect_movements(
        series([10.0, 15.0, 20.0], [0, 3, 19]), configuration()
    )

    assert len(movements) == 1
    assert movements[0].duration == timedelta(minutes=19)
    assert movements[0].start_timestamp == datetime(2026, 7, 9, 12, 0, tzinfo=UTC)
    assert movements[0].end_timestamp == datetime(2026, 7, 9, 12, 19, tzinfo=UTC)
