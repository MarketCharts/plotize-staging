from datetime import UTC, datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from datareel.models import Movement


def timestamp_after(minutes: int) -> datetime:
    return datetime(2026, 7, 9, 12, 0, tzinfo=UTC) + timedelta(minutes=minutes)


def movement_data() -> dict[str, object]:
    return {
        "id": "movement-001",
        "series_id": "series-001",
        "start_timestamp": timestamp_after(0),
        "end_timestamp": timestamp_after(30),
        "start_value": 100.0,
        "end_value": 125.0,
        "change": 25.0,
        "absolute_change": 25.0,
        "relative_change": 0.25,
        "score": 0.9,
        "direction": "increase",
        "movement_type": "largest_absolute_change",
    }


def test_movement_derives_duration_and_preserves_optional_series_identifier() -> None:
    movement = Movement(**movement_data())

    assert movement.duration == timedelta(minutes=30)
    assert movement.series_id == "series-001"
    assert movement.model_dump()["duration"] == timedelta(minutes=30)


def test_movement_serializes_timestamps_as_utc() -> None:
    data = movement_data()
    plus_two_hours = timezone(timedelta(hours=2))
    data["start_timestamp"] = datetime(2026, 7, 9, 14, 0, tzinfo=plus_two_hours)
    data["end_timestamp"] = datetime(2026, 7, 9, 14, 30, tzinfo=plus_two_hours)

    movement = Movement(**data)

    assert '"start_timestamp":"2026-07-09T12:00:00Z"' in movement.model_dump_json()
    assert '"end_timestamp":"2026-07-09T12:30:00Z"' in movement.model_dump_json()


@pytest.mark.parametrize(
    ("field_name", "value", "message"),
    [
        ("start_timestamp", datetime(2026, 7, 9, 12, 0), "timezone-aware"),
        ("end_timestamp", timestamp_after(-1), "must not be earlier"),
        ("change", 24.0, "end_value minus start_value"),
        ("absolute_change", 24.0, r"abs\(change\)"),
        ("direction", "decrease", "direction must agree"),
    ],
)
def test_movement_rejects_inconsistent_facts(
    field_name: str, value: object, message: str
) -> None:
    data = movement_data()
    data[field_name] = value

    with pytest.raises(ValidationError, match=message):
        Movement(**data)


@pytest.mark.parametrize(
    ("change", "direction"),
    [(-25.0, "decrease"), (0.0, "unchanged")],
)
def test_movement_accepts_direction_matching_change(
    change: float, direction: str
) -> None:
    data = movement_data()
    data["end_value"] = 100.0 + change
    data["change"] = change
    data["absolute_change"] = abs(change)
    data["direction"] = direction

    movement = Movement(**data)

    assert movement.direction == direction


def test_movement_rejects_blank_identifiers_and_non_finite_values() -> None:
    blank_id_data = movement_data()
    blank_id_data["id"] = "  "

    with pytest.raises(ValidationError, match="identifier must not be blank"):
        Movement(**blank_id_data)

    non_finite_score_data = movement_data()
    non_finite_score_data["score"] = float("inf")

    with pytest.raises(ValidationError, match="movement values must be finite"):
        Movement(**non_finite_score_data)
