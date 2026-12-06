from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError

from datareel.models import (
    AxisSettings,
    BarDatum,
    CategoryTimelineFrame,
    ChartAnnotation,
    ChartDataReference,
    ChartLabels,
    ChartSpec,
    Movement,
    SelectedTimeframe,
    TimeSeries,
    TimeSeriesPoint,
)


def timestamp_after(minutes: int) -> datetime:
    return datetime(2026, 7, 9, 12, 0, tzinfo=UTC) + timedelta(minutes=minutes)


def probability_series() -> TimeSeries:
    return TimeSeries(
        source="fixture-series",
        label="Yes",
        unit="probability",
        points=[
            TimeSeriesPoint(timestamp=timestamp_after(0), value=0.2),
            TimeSeriesPoint(timestamp=timestamp_after(10), value=0.6),
        ],
    )


def movement() -> Movement:
    return Movement(
        id="rise",
        start_timestamp=timestamp_after(0),
        end_timestamp=timestamp_after(10),
        start_value=0.2,
        end_value=0.6,
        change=0.4,
        absolute_change=0.4,
        relative_change=2.0,
        score=0.8,
        direction="increase",
        movement_type="trend",
        series_id="fixture-series",
    )


def test_chart_spec_factory_creates_a_valid_line_contract() -> None:
    series = probability_series()
    chart_spec = ChartSpec.for_time_series(
        series,
        title="Probability movement",
        dataset_id="dataset-1",
        dataset_revision=2,
        movements=[movement()],
    )

    chart_spec.validate_for_time_series(series)

    assert chart_spec.model_dump(by_alias=True)["schema"] == "datareel.chart-spec"
    assert chart_spec.chart_type == "line"
    assert chart_spec.data.series_id == "fixture-series"
    assert chart_spec.y_fields == ["value"]
    assert chart_spec.axes.y_min == 0.0
    assert chart_spec.axes.y_max == 1.0
    assert chart_spec.movement_ids == ["rise"]
    assert chart_spec.annotations[0].movement_id == "rise"


def test_chart_spec_rejects_invalid_line_fields_and_annotation_references() -> None:
    with pytest.raises(ValidationError, match="line chart specs require"):
        ChartSpec(
            data=ChartDataReference(
                series_id="fixture-series", series_ids=["fixture-series"]
            ),
            x_field="observed_at",
            y_fields=["value"],
            title="Invalid",
            labels=ChartLabels(x="Time", y="Probability"),
            unit="probability",
            timeframe=SelectedTimeframe(
                start_timestamp=timestamp_after(0),
                end_timestamp=timestamp_after(10),
            ),
        )

    with pytest.raises(
        ValidationError, match="annotations must reference movement_ids"
    ):
        ChartSpec(
            data=ChartDataReference(
                series_id="fixture-series", series_ids=["fixture-series"]
            ),
            x_field="timestamp",
            y_fields=["value"],
            title="Invalid annotation",
            labels=ChartLabels(x="Time", y="Probability"),
            unit="probability",
            timeframe=SelectedTimeframe(
                start_timestamp=timestamp_after(0),
                end_timestamp=timestamp_after(10),
            ),
            annotations=[
                ChartAnnotation(id="selected", kind="movement", movement_id="missing")
            ],
        )


def test_chart_spec_rejects_incomplete_axis_bounds_and_incompatible_series() -> None:
    with pytest.raises(
        ValidationError, match="y_min and y_max must be supplied together"
    ):
        AxisSettings(y_min=0.0)

    chart_spec = ChartSpec.for_time_series(probability_series(), title="Probability")
    incompatible_series = probability_series().model_copy(update={"source": "other"})

    with pytest.raises(ValueError, match="series_ids must match"):
        chart_spec.validate_for_time_series(incompatible_series)


def test_chart_spec_accepts_multiple_compatible_series() -> None:
    first = probability_series()
    second = TimeSeries(
        source="second-series",
        label="No",
        unit="probability",
        points=[
            TimeSeriesPoint(timestamp=timestamp_after(0), value=0.8),
            TimeSeriesPoint(timestamp=timestamp_after(10), value=0.4),
        ],
    )

    chart_spec = ChartSpec.for_time_series(
        [first, second], title="Two probability series"
    )

    chart_spec.validate_for_time_series([first, second])
    assert chart_spec.data.series_ids == ["fixture-series", "second-series"]


def test_chart_spec_factory_preserves_configured_labels() -> None:
    chart_spec = ChartSpec.for_time_series(
        probability_series(),
        title="Configured title",
        labels=ChartLabels(x="Observed at", y="Chance", legend="Yes"),
    )

    assert chart_spec.title == "Configured title"
    assert chart_spec.labels == ChartLabels(x="Observed at", y="Chance", legend="Yes")


def test_pie_timeline_requires_a_positive_total_at_every_frame() -> None:
    first = probability_series().model_copy(
        update={"source": "first", "label": "First"}
    )
    second = probability_series().model_copy(
        update={"source": "second", "label": "Second"}
    )
    timeline = [
        CategoryTimelineFrame(
            timestamp=timestamp_after(0),
            values=[
                BarDatum(category="First", value=0.0),
                BarDatum(category="Second", value=0.0),
            ],
        ),
        CategoryTimelineFrame(
            timestamp=timestamp_after(10),
            values=[
                BarDatum(category="First", value=0.6),
                BarDatum(category="Second", value=0.4),
            ],
        ),
    ]

    with pytest.raises(ValidationError, match="positive total"):
        ChartSpec.for_category_time_series(
            [first, second],
            timeline,
            chart_type="pie",
            title="Invalid pie timeline",
        )
