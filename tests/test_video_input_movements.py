from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError

from datareel.models import Highlight, Movement, TimeSeriesPoint, VideoInput


def timestamp_after(minutes: int) -> datetime:
    return datetime(2026, 7, 9, 12, 0, tzinfo=UTC) + timedelta(minutes=minutes)


def movement(
    movement_id: str, start: int, end: int, first: float, last: float
) -> Movement:
    change = last - first
    return Movement(
        id=movement_id,
        start_timestamp=timestamp_after(start),
        end_timestamp=timestamp_after(end),
        start_value=first,
        end_value=last,
        change=change,
        absolute_change=abs(change),
        relative_change=change / abs(first) if first else None,
        score=0.5,
        direction="increase" if change > 0 else "decrease",
        movement_type="trend",
    )


def video_input_data() -> dict[str, object]:
    movements = [
        movement("rise-one", 0, 20, 0.2, 0.7),
        movement("fall-one", 20, 40, 0.7, 0.3),
        movement("rise-two", 40, 60, 0.3, 0.9),
    ]
    return {
        "title": "Three movements",
        "label": "Yes",
        "unit": "probability",
        "points": [
            TimeSeriesPoint(timestamp=timestamp_after(0), value=0.2),
            TimeSeriesPoint(timestamp=timestamp_after(60), value=0.9),
        ],
        "highlight": Highlight(
            start_timestamp=timestamp_after(40),
            end_timestamp=timestamp_after(60),
            start_value=0.3,
            end_value=0.9,
            change=0.6,
            absolute_change=0.6,
        ),
        "movements": movements,
        "primary_movement_id": "rise-two",
        "visible_movement_ids": ["rise-one", "fall-one", "rise-two"],
    }


def test_video_input_accepts_selected_movements_and_serializes_duration() -> None:
    video_input = VideoInput(**video_input_data())

    assert video_input.primary_movement_id == "rise-two"
    assert video_input.movements[2].duration == timedelta(minutes=20)
    assert '"duration":"PT20M"' in video_input.model_dump_json()


@pytest.mark.parametrize(
    ("field_name", "value", "message"),
    [
        ("primary_movement_id", "missing", "must reference a movement"),
        ("primary_movement_id", None, "is required when movements are present"),
        ("visible_movement_ids", ["missing"], "must reference movements"),
    ],
)
def test_video_input_rejects_invalid_movement_selection(
    field_name: str, value: object, message: str
) -> None:
    data = video_input_data()
    data[field_name] = value

    with pytest.raises(ValidationError, match=message):
        VideoInput(**data)


def test_video_input_keeps_legacy_highlight_only_shape_valid() -> None:
    data = video_input_data()
    data.pop("movements")
    data.pop("primary_movement_id")
    data.pop("visible_movement_ids")

    video_input = VideoInput(**data)

    assert video_input.movements == []
    assert video_input.primary_movement_id is None
