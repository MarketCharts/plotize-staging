from datetime import UTC, datetime, timedelta

import pytest

from datareel.analysis import detect_movements, rank_movements
from datareel.models import (
    Movement,
    MovementDetectionConfiguration,
    TimeSeries,
    TimeSeriesPoint,
)


def timestamp_after(minutes: int) -> datetime:
    return datetime(2026, 7, 9, 12, 0, tzinfo=UTC) + timedelta(minutes=minutes)


def series(
    values: list[float], minutes: list[int], unit: str = "number"
) -> TimeSeries:
    return TimeSeries(
        source="test",
        label="Test series",
        unit=unit,
        points=[
            TimeSeriesPoint(timestamp=timestamp_after(offset), value=value)
            for offset, value in zip(minutes, values, strict=True)
        ],
    )


def movement(
    movement_id: str,
    start_minute: int,
    end_minute: int,
    start_value: float,
    end_value: float,
) -> Movement:
    change = end_value - start_value
    return Movement(
        id=movement_id,
        start_timestamp=timestamp_after(start_minute),
        end_timestamp=timestamp_after(end_minute),
        start_value=start_value,
        end_value=end_value,
        change=change,
        absolute_change=abs(change),
        relative_change=change / abs(start_value) if start_value != 0 else None,
        score=0.0,
        direction="increase" if change > 0 else "decrease",
        movement_type="trend",
    )


def configuration(max_results: int = 10) -> MovementDetectionConfiguration:
    return MovementDetectionConfiguration(
        noise_tolerance=0.1,
        minimum_movement_size=0.2,
        max_results=max_results,
    )


def test_rank_movements_prioritizes_stronger_transparent_components() -> None:
    input_series = series([100.0, 120.0, 110.0, 140.0], [0, 10, 40, 50])
    movements = [
        movement("smaller", 0, 10, 100.0, 120.0),
        movement("larger", 40, 50, 110.0, 140.0),
    ]

    ranked = rank_movements(input_series, movements, configuration())

    assert [candidate.id for candidate in ranked] == ["larger", "smaller"]
    components = ranked[0].score_components
    assert set(components) == {
        "absolute_magnitude",
        "probability_point_magnitude",
        "relative_magnitude",
        "speed",
        "abruptness",
        "rarity",
        "visual_clarity",
        "baseline_weight",
    }
    assert components["absolute_magnitude"] == 0.75
    assert components["speed"] == 1.0
    assert 0 < ranked[0].score <= 1
    assert components["baseline_weight"] == 1


def test_rank_movements_removes_highly_overlapping_same_direction_candidates() -> None:
    input_series = series([0.0, 2.0, 5.0, 8.0, 10.0], [0, 5, 10, 15, 20])
    movements = [
        movement("full-rise", 0, 20, 0.0, 10.0),
        movement("overlapping-rise", 5, 20, 2.0, 10.0),
    ]

    ranked = rank_movements(input_series, movements, configuration())

    assert [candidate.id for candidate in ranked] == ["full-rise"]


def test_rank_movements_uses_stable_tie_breaking_and_top_n_limit() -> None:
    input_series = series([10.0, 20.0, 10.0, 20.0], [0, 10, 20, 30])
    movements = [
        movement("later", 20, 30, 10.0, 20.0),
        movement("earlier", 0, 10, 10.0, 20.0),
    ]

    ranked = rank_movements(input_series, movements, configuration(max_results=1))

    assert [candidate.id for candidate in ranked] == ["earlier"]


def test_probability_filter_keeps_exceptional_low_baseline_move() -> None:
    input_series = series([0.065, 0.095], [0, 30], unit="probability")

    ranked = detect_movements(
        input_series,
        MovementDetectionConfiguration(
            noise_tolerance=0.001,
            minimum_movement_size=0.001,
            max_results=12,
        ),
    )

    assert [(item.start_value, item.end_value) for item in ranked] == [(0.065, 0.095)]
    assert ranked[0].score_components["probability_point_magnitude"] == pytest.approx(
        0.12
    )
    assert ranked[0].score_components["baseline_weight"] < 0.8


def test_probability_filter_rejects_small_drift_when_series_range_is_large() -> None:
    input_series = series(
        [0.365, 0.59, 0.56, 0.53], [0, 30, 2_910, 5_790], unit="probability"
    )
    weak_drift = movement("weak-drift", 2_910, 5_790, 0.56, 0.53)

    ranked = rank_movements(
        input_series,
        [weak_drift],
        MovementDetectionConfiguration(
            noise_tolerance=0.001,
            minimum_movement_size=0.001,
            max_results=12,
        ),
    )

    assert ranked == []


def test_rank_movements_returns_more_than_five_strong_non_overlapping_candidates(
) -> None:
    input_series = series(
        [0.0 if index % 2 == 0 else 10.0 for index in range(15)],
        list(range(0, 150, 10)),
    )
    candidates = [
        movement(
            f"candidate-{index}",
            index * 20,
            index * 20 + 10,
            0.0,
            10.0,
        )
        for index in range(7)
    ]

    ranked = rank_movements(input_series, candidates, configuration(max_results=12))

    assert len(ranked) == 7
