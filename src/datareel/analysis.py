"""Deterministic analysis helpers for market price series."""

from datetime import UTC, datetime, timedelta
from statistics import median

from datareel.models import (
    BarDatum,
    CategoryTimelineFrame,
    Highlight,
    Movement,
    MovementDetectionConfiguration,
    TimeSeries,
    TimeSeriesPoint,
)

# These are transparent reference scales, not eligibility cutoffs. They keep
# independently scored probability series comparable in a multi-line chart.
_PROBABILITY_POINT_REFERENCE = 0.25
_PROBABILITY_SPEED_PER_HOUR = 0.10
_PROBABILITY_ABSOLUTE_FLOOR = 0.01
_ROBUST_RANGE_FRACTION = 0.15
_LOCAL_NOISE_MULTIPLIER = 2.0
_MOVEMENT_SCORE_WEIGHTS = {
    "absolute_magnitude": 0.28,
    "probability_point_magnitude": 0.25,
    "relative_magnitude": 0.10,
    "speed": 0.18,
    "abruptness": 0.07,
    "rarity": 0.07,
    "visual_clarity": 0.05,
}


def normalize_price_series(series: TimeSeries) -> TimeSeries:
    """Return a sorted UTC numeric series with duplicate timestamps removed."""
    points_by_timestamp: dict[datetime, TimeSeriesPoint] = {}

    for point in series.points:
        timestamp = _to_utc_timestamp(point.timestamp)
        points_by_timestamp[timestamp] = TimeSeriesPoint(
            timestamp=timestamp,
            value=point.value,
        )

    normalized_points = [
        points_by_timestamp[timestamp] for timestamp in sorted(points_by_timestamp)
    ]
    if len(normalized_points) < 2:
        raise ValueError("normalized price series must contain at least two points")

    return TimeSeries(
        source=series.source,
        label=series.label,
        unit=series.unit,
        unit_metadata=series.unit_metadata,
        formatting=series.formatting,
        points=normalized_points,
    )


def align_category_time_series(
    series: list[TimeSeries],
) -> list[CategoryTimelineFrame]:
    """Align category series with a union timeline and last-known-value carry-forward.

    Frames begin at the latest first observation, then use every observed UTC
    timestamp after that point. Values are copied only from an observation at
    or before each frame; no interpolation, smoothing, or source mutation is
    performed.
    """
    if len(series) < 2:
        raise ValueError("at least two time series are required for category charts")
    normalized_series = [normalize_price_series(item) for item in series]
    if len({item.label for item in normalized_series}) != len(normalized_series):
        raise ValueError("category time series labels must be unique")
    first_complete_timestamp = max(
        item.points[0].timestamp for item in normalized_series
    )
    timestamps = sorted(
        {
            point.timestamp
            for item in normalized_series
            for point in item.points
            if point.timestamp >= first_complete_timestamp
        }
    )
    if not timestamps:
        raise ValueError("category time series have no shared observed timeline")

    point_indexes = [0] * len(normalized_series)
    latest_values: list[float | None] = [None] * len(normalized_series)
    frames: list[CategoryTimelineFrame] = []
    for timestamp in timestamps:
        values: list[BarDatum] = []
        for series_index, item in enumerate(normalized_series):
            while (
                point_indexes[series_index] < len(item.points)
                and item.points[point_indexes[series_index]].timestamp <= timestamp
            ):
                latest_values[series_index] = item.points[
                    point_indexes[series_index]
                ].value
                point_indexes[series_index] += 1
            value = latest_values[series_index]
            if value is None:
                raise ValueError("category time series lack a carried-forward value")
            values.append(BarDatum(category=item.label, value=value))
        frames.append(CategoryTimelineFrame(timestamp=timestamp, values=values))
    return frames


def find_largest_movement(series: TimeSeries, window_minutes: int) -> Highlight:
    """Find the largest absolute numeric movement within a time window."""
    if window_minutes <= 0:
        raise ValueError("window_minutes must be positive")

    best_highlight: Highlight | None = None
    window = timedelta(minutes=window_minutes)

    for start_index, start_point in enumerate(series.points):
        for end_point in series.points[start_index + 1 :]:
            elapsed = end_point.timestamp - start_point.timestamp
            if elapsed > window:
                break

            candidate = _highlight_from_points(start_point, end_point)
            if _is_better_highlight(candidate, best_highlight):
                best_highlight = candidate

    if best_highlight is None:
        raise ValueError("price series contains no valid point pair")

    return best_highlight


def detect_movements(
    series: TimeSeries,
    configuration: MovementDetectionConfiguration,
) -> list[Movement]:
    """Detect ranked local-extrema movements with an absolute noise threshold.

    The detector makes one pass over a normalized series. It tracks the current
    directional extreme and commits that segment only after a reversal larger
    than ``noise_tolerance``. Accepted segments must meet
    ``minimum_movement_size`` and are ranked by absolute change.
    """
    points = normalize_price_series(series).points
    candidate_low_index = 0
    candidate_high_index = 0
    pivot_index = 0
    extreme_index = 0
    direction = 0
    movements: list[Movement] = []

    for index, point in enumerate(points[1:], start=1):
        if direction == 0:
            if point.value < points[candidate_low_index].value:
                candidate_low_index = index
            if point.value > points[candidate_high_index].value:
                candidate_high_index = index

            change_from_low = point.value - points[candidate_low_index].value
            change_from_high = points[candidate_high_index].value - point.value
            if change_from_low > configuration.noise_tolerance:
                direction = 1
                pivot_index = candidate_low_index
                extreme_index = index
            elif change_from_high > configuration.noise_tolerance:
                direction = -1
                pivot_index = candidate_high_index
                extreme_index = index
            continue

        if direction > 0:
            if point.value >= points[extreme_index].value:
                extreme_index = index
                continue
            reversal_size = points[extreme_index].value - point.value
            if reversal_size > configuration.noise_tolerance:
                _append_movement_if_large_enough(
                    movements,
                    points,
                    pivot_index,
                    extreme_index,
                    configuration.minimum_movement_size,
                )
                pivot_index = extreme_index
                extreme_index = index
                direction = -1
            continue

        if point.value <= points[extreme_index].value:
            extreme_index = index
            continue
        if point.value - points[extreme_index].value > configuration.noise_tolerance:
            _append_movement_if_large_enough(
                movements,
                points,
                pivot_index,
                extreme_index,
                configuration.minimum_movement_size,
            )
            pivot_index = extreme_index
            extreme_index = index
            direction = 1

    if direction != 0:
        _append_movement_if_large_enough(
            movements,
            points,
            pivot_index,
            extreme_index,
            configuration.minimum_movement_size,
        )

    return _rank_normalized_movements(points, movements, configuration, series.unit)


def rank_movements(
    series: TimeSeries,
    movements: list[Movement],
    configuration: MovementDetectionConfiguration,
) -> list[Movement]:
    """Score, deduplicate, and return the strongest Movement candidates."""
    return _rank_normalized_movements(
        normalize_price_series(series).points,
        movements,
        configuration,
        series.unit,
    )


def _to_utc_timestamp(timestamp: datetime) -> datetime:
    if timestamp.tzinfo is None or timestamp.utcoffset() is None:
        raise ValueError("price point timestamp must be timezone-aware")
    return timestamp.astimezone(UTC)


def _highlight_from_points(
    start_point: TimeSeriesPoint, end_point: TimeSeriesPoint
) -> Highlight:
    change = end_point.value - start_point.value
    return Highlight(
        start_timestamp=start_point.timestamp,
        end_timestamp=end_point.timestamp,
        start_value=start_point.value,
        end_value=end_point.value,
        change=change,
        absolute_change=abs(change),
    )


def _append_movement_if_large_enough(
    movements: list[Movement],
    points: list[TimeSeriesPoint],
    start_index: int,
    end_index: int,
    minimum_movement_size: float,
) -> None:
    movement = _movement_from_points(
        points[start_index],
        points[end_index],
        start_index,
        end_index,
    )
    if movement.absolute_change >= minimum_movement_size:
        movements.append(movement)


def _rank_normalized_movements(
    points: list[TimeSeriesPoint],
    movements: list[Movement],
    configuration: MovementDetectionConfiguration,
    unit: str,
) -> list[Movement]:
    if not movements:
        return []

    movements = [
        movement
        for movement in movements
        if movement.absolute_change
        >= _meaningful_movement_threshold(movement, points, configuration, unit)
    ]
    if not movements:
        return []

    value_range = max(point.value for point in points) - min(
        point.value for point in points
    )
    volatility = _series_volatility(points)
    relative_magnitudes = [
        abs(movement.relative_change)
        for movement in movements
        if movement.relative_change is not None
    ]
    speeds = [_movement_speed(movement) for movement in movements]
    durations = [movement.duration.total_seconds() for movement in movements]
    rarity_values = [
        movement.absolute_change / volatility if volatility > 0 else 0.0
        for movement in movements
    ]
    max_relative_magnitude = max(relative_magnitudes, default=0.0)
    max_speed = max(speeds, default=0.0)
    max_duration = max(durations, default=0.0)
    max_rarity = max(rarity_values, default=0.0)

    scored_movements = [
        _with_score_components(
            movement,
            points,
            value_range,
            max_relative_magnitude,
            max_speed,
            max_duration,
            rarity_values[index],
            max_rarity,
            unit,
        )
        for index, movement in enumerate(movements)
    ]
    ranked_movements = sorted(scored_movements, key=_movement_rank_key)
    deduplicated_movements: list[Movement] = []

    for movement in ranked_movements:
        if any(
            _movements_highly_overlap(
                movement,
                selected,
                configuration.overlap_threshold,
            )
            for selected in deduplicated_movements
        ):
            continue
        deduplicated_movements.append(movement)
        if len(deduplicated_movements) == configuration.max_results:
            break

    return deduplicated_movements


def _with_score_components(
    movement: Movement,
    points: list[TimeSeriesPoint],
    value_range: float,
    max_relative_magnitude: float,
    max_speed: float,
    max_duration: float,
    rarity: float,
    max_rarity: float,
    unit: str,
) -> Movement:
    relative_magnitude = (
        _normalize(abs(movement.relative_change), max_relative_magnitude)
        if movement.relative_change is not None
        else None
    )
    components: dict[str, float | None] = {
        "absolute_magnitude": _normalize(movement.absolute_change, value_range),
        "probability_point_magnitude": (
            min(movement.absolute_change / _PROBABILITY_POINT_REFERENCE, 1.0)
            if unit == "probability"
            else None
        ),
        "relative_magnitude": relative_magnitude,
        "speed": _normalized_speed(movement, max_speed, unit),
        "abruptness": 1 - _normalize(
            movement.duration.total_seconds(), max_duration
        ),
        "rarity": _normalize(rarity, max_rarity),
        "visual_clarity": _movement_visual_clarity(movement, points),
    }
    baseline_weight = _baseline_weight(movement.start_value, unit)
    components["baseline_weight"] = baseline_weight
    weighted_components = [
        (name, value)
        for name, value in components.items()
        if value is not None and name in _MOVEMENT_SCORE_WEIGHTS
    ]
    score = baseline_weight * (
        sum(
            _MOVEMENT_SCORE_WEIGHTS[name] * value
            for name, value in weighted_components
        )
        / sum(_MOVEMENT_SCORE_WEIGHTS[name] for name, _ in weighted_components)
    )
    return movement.model_copy(update={"score": score, "score_components": components})


def _meaningful_movement_threshold(
    movement: Movement,
    points: list[TimeSeriesPoint],
    configuration: MovementDetectionConfiguration,
    unit: str,
) -> float:
    """Return one explainable candidate gate without repairing source data."""
    robust_range = _robust_value_range(points)
    absolute_floor = (
        _PROBABILITY_ABSOLUTE_FLOOR
        if unit == "probability"
        else max(1e-12, robust_range * 0.02)
    )
    return max(
        configuration.minimum_movement_size,
        absolute_floor,
        _local_noise(movement, points, robust_range) * _LOCAL_NOISE_MULTIPLIER,
        robust_range * _ROBUST_RANGE_FRACTION,
    )


def _robust_value_range(points: list[TimeSeriesPoint]) -> float:
    values = sorted(point.value for point in points)
    if len(values) < 4:
        return max(values) - min(values) if values else 0.0
    lower = values[round((len(values) - 1) * 0.1)]
    upper = values[round((len(values) - 1) * 0.9)]
    return max(0.0, upper - lower)


def _local_noise(
    movement: Movement, points: list[TimeSeriesPoint], robust_range: float
) -> float:
    """Use adjacent changes outside the candidate, avoiding self-inflation."""
    changes = [
        abs(next_point.value - point.value)
        for point, next_point in zip(points, points[1:], strict=False)
        if next_point.timestamp < movement.start_timestamp
        or point.timestamp > movement.end_timestamp
    ]
    noise_changes = [
        change for change in changes if change <= max(robust_range * 0.1, 1e-12)
    ]
    if len(noise_changes) < 2:
        return 0.0
    ordered = sorted(noise_changes)
    return ordered[(len(ordered) - 1) // 4]


def _normalized_speed(movement: Movement, maximum: float, unit: str) -> float:
    if unit != "probability":
        return _normalize(_movement_speed(movement), maximum)
    hours = movement.duration.total_seconds() / 3_600
    if hours <= 0:
        return 1.0
    return min(movement.absolute_change / (hours * _PROBABILITY_SPEED_PER_HOUR), 1.0)


def _baseline_weight(start_value: float, unit: str) -> float:
    """Apply a mild bounded probability baseline adjustment, never a cutoff."""
    if unit != "probability":
        return 1.0
    return 0.7 + 0.3 * min(max(abs(start_value), 0.0), 1.0) ** 0.5


def _normalize(value: float, maximum: float) -> float:
    return value / maximum if maximum > 0 else 0.0


def _series_volatility(points: list[TimeSeriesPoint]) -> float:
    changes = [
        abs(next_point.value - point.value)
        for point, next_point in zip(points, points[1:], strict=False)
    ]
    nonzero_changes = [change for change in changes if change > 0]
    return median(nonzero_changes) if nonzero_changes else 0.0


def _movement_speed(movement: Movement) -> float:
    duration_seconds = movement.duration.total_seconds()
    return movement.absolute_change / duration_seconds if duration_seconds > 0 else 0.0


def _movement_visual_clarity(
    movement: Movement,
    points: list[TimeSeriesPoint],
) -> float:
    segment_points = [
        point
        for point in points
        if movement.start_timestamp <= point.timestamp <= movement.end_timestamp
    ]
    path_length = sum(
        abs(next_point.value - point.value)
        for point, next_point in zip(segment_points, segment_points[1:], strict=False)
    )
    return movement.absolute_change / path_length if path_length > 0 else 0.0


def _movement_rank_key(
    movement: Movement,
) -> tuple[float, float, datetime, datetime, str]:
    return (
        -movement.score,
        -movement.absolute_change,
        movement.start_timestamp,
        movement.end_timestamp,
        movement.id,
    )


def _movements_highly_overlap(
    first: Movement,
    second: Movement,
    overlap_threshold: float,
) -> bool:
    if first.direction != second.direction:
        return False

    overlap_start = max(first.start_timestamp, second.start_timestamp)
    overlap_end = min(first.end_timestamp, second.end_timestamp)
    overlap_seconds = max((overlap_end - overlap_start).total_seconds(), 0.0)
    shorter_duration = min(
        first.duration.total_seconds(),
        second.duration.total_seconds(),
    )
    return (
        shorter_duration > 0 and overlap_seconds / shorter_duration >= overlap_threshold
    )


def _movement_from_points(
    start_point: TimeSeriesPoint,
    end_point: TimeSeriesPoint,
    start_index: int,
    end_index: int,
) -> Movement:
    change = end_point.value - start_point.value
    return Movement(
        id=f"movement-{start_index}-{end_index}",
        start_timestamp=start_point.timestamp,
        end_timestamp=end_point.timestamp,
        start_value=start_point.value,
        end_value=end_point.value,
        change=change,
        absolute_change=abs(change),
        relative_change=change / abs(start_point.value)
        if start_point.value != 0
        else None,
        score=abs(change),
        direction="increase" if change > 0 else "decrease",
        movement_type="trend",
    )


def _is_better_highlight(
    candidate: Highlight,
    best_highlight: Highlight | None,
) -> bool:
    if best_highlight is None:
        return True
    return candidate.absolute_change > best_highlight.absolute_change
