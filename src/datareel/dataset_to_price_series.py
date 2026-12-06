"""Source-independent adapter from selected Dataset columns to PriceSeries."""

from datetime import UTC, datetime

from datareel.analysis import normalize_price_series
from datareel.dataset import Column, DataRow, Dataset
from datareel.models import (
    SeriesFormatting,
    SeriesUnit,
    TimeSeries,
    TimeSeriesPoint,
    UnitMetadata,
)


class DatasetToTimeSeriesError(ValueError):
    """A structured failure converting selected Dataset columns to a time series."""

    def __init__(
        self,
        message: str,
        *,
        code: str,
        column_name: str | None = None,
        row_ids: tuple[str, ...] = (),
    ) -> None:
        super().__init__(message)
        self.code = code
        self.column_name = column_name
        self.row_ids = row_ids


# Kept as an import-compatible name for callers of the initial CSV milestone.
DatasetToPriceSeriesError = DatasetToTimeSeriesError


def dataset_to_time_series(
    dataset: Dataset,
    *,
    time_column_name: str,
    value_column_name: str,
    label: str,
    unit: SeriesUnit,
    unit_metadata: UnitMetadata | None = None,
    formatting: SeriesFormatting | None = None,
    source: str | None = None,
    reject_duplicate_timestamps: bool = False,
) -> TimeSeries:
    """Return a normalized generic numeric time series from selected Dataset columns.

    The adapter deliberately knows nothing about CSV, pasted tables, or
    Polymarket. Unit-specific constraints are enforced by the time-series model;
    only probabilities are constrained to the inclusive ``0..1`` range.
    """

    if not label.strip():
        raise DatasetToTimeSeriesError(
            "Series label must not be empty.",
            code="empty_label",
        )
    time_column = _find_column(dataset, time_column_name, "time")
    value_column = _find_column(dataset, value_column_name, "value")
    if time_column.id == value_column.id:
        raise DatasetToTimeSeriesError(
            "Time and value columns must be different columns.",
            code="same_selected_column",
            column_name=time_column.name,
        )
    if time_column.primitive_type != "datetime":
        raise DatasetToTimeSeriesError(
            f"Time column '{time_column.name}' must contain unambiguous "
            "timezone-aware ISO-8601 datetimes.",
            code="incompatible_datetime_column",
            column_name=time_column.name,
        )
    if value_column.primitive_type not in {"integer", "number"}:
        raise DatasetToTimeSeriesError(
            f"Value column '{value_column.name}' must contain unambiguous numeric "
            "values.",
            code="incompatible_numeric_column",
            column_name=value_column.name,
        )

    points: list[TimeSeriesPoint] = []
    seen_timestamps: set[datetime] = set()
    for row in dataset.rows:
        if _selected_numeric_value_is_missing(row, value_column):
            continue
        timestamp = _timestamp_from_row(row, time_column)
        if reject_duplicate_timestamps and timestamp in seen_timestamps:
            raise DatasetToTimeSeriesError(
                "Selected time column contains duplicate timestamp "
                f"{timestamp.isoformat()}.",
                code="duplicate_observation",
                column_name=time_column.name,
                row_ids=(row.id,),
            )
        seen_timestamps.add(timestamp)
        value = _numeric_from_row(row, value_column, unit)
        points.append(TimeSeriesPoint(timestamp=timestamp, value=value))

    if not points:
        raise DatasetToTimeSeriesError(
            f"Value column '{value_column.name}' has no numeric observations after "
            "recognized missing values are omitted.",
            code="no_numeric_observations",
            column_name=value_column.name,
        )

    try:
        return normalize_price_series(
            TimeSeries(
                source=source or dataset.dataset_id,
                label=label.strip(),
                unit=unit,
                unit_metadata=unit_metadata or UnitMetadata(),
                formatting=formatting or SeriesFormatting(),
                points=points,
            )
        )
    except ValueError as exc:
        raise DatasetToTimeSeriesError(
            str(exc),
            code="normalization_failed",
        ) from exc


def dataset_to_wide_time_series(
    dataset: Dataset,
    *,
    time_column_name: str,
    value_column_names: list[str],
    unit: SeriesUnit,
    unit_metadata: UnitMetadata | None = None,
    formatting: SeriesFormatting | None = None,
) -> list[TimeSeries]:
    """Convert explicitly selected wide columns into an ordered series collection."""
    if len(value_column_names) < 2:
        raise DatasetToTimeSeriesError(
            "Wide format requires at least two selected value columns.",
            code="insufficient_value_columns",
        )
    if len(value_column_names) != len(set(value_column_names)):
        raise DatasetToTimeSeriesError(
            "Wide format value columns must be unique.",
            code="duplicate_value_column",
        )
    time_column = _find_column(dataset, time_column_name, "time")
    if time_column_name in value_column_names:
        raise DatasetToTimeSeriesError(
            "Time column must not also be a wide value column.",
            code="same_selected_column",
            column_name=time_column_name,
        )

    series: list[TimeSeries] = []
    for value_column_name in value_column_names:
        value_column = _find_column(dataset, value_column_name, "value")
        series.append(
            dataset_to_time_series(
                dataset,
                time_column_name=time_column.name,
                value_column_name=value_column.name,
                label=value_column.name,
                unit=unit,
                unit_metadata=unit_metadata,
                formatting=formatting,
                source=f"{dataset.dataset_id}:{value_column.id}",
                reject_duplicate_timestamps=True,
            )
        )
    return series


def dataset_to_long_time_series(
    dataset: Dataset,
    *,
    time_column_name: str,
    category_column_name: str,
    value_column_name: str,
    unit: SeriesUnit,
    unit_metadata: UnitMetadata | None = None,
    formatting: SeriesFormatting | None = None,
) -> list[TimeSeries]:
    """Convert explicit long-form time/category/value columns into series."""
    time_column = _find_column(dataset, time_column_name, "time")
    category_column = _find_column(dataset, category_column_name, "category")
    value_column = _find_column(dataset, value_column_name, "value")
    selected_ids = {time_column.id, category_column.id, value_column.id}
    if len(selected_ids) != 3:
        raise DatasetToTimeSeriesError(
            "Long format time, category, and value columns must be different.",
            code="same_selected_column",
        )
    if time_column.primitive_type != "datetime":
        raise DatasetToTimeSeriesError(
            f"Time column '{time_column.name}' must contain unambiguous "
            "timezone-aware ISO-8601 datetimes.",
            code="incompatible_datetime_column",
            column_name=time_column.name,
        )
    if category_column.primitive_type != "string":
        raise DatasetToTimeSeriesError(
            f"Category column '{category_column.name}' must contain text labels.",
            code="incompatible_category_column",
            column_name=category_column.name,
        )
    if value_column.primitive_type not in {"integer", "number"}:
        raise DatasetToTimeSeriesError(
            f"Value column '{value_column.name}' must contain unambiguous numeric "
            "values.",
            code="incompatible_numeric_column",
            column_name=value_column.name,
        )

    points_by_category: dict[str, list[TimeSeriesPoint]] = {}
    seen_observations: set[tuple[datetime, str]] = set()
    for row in dataset.rows:
        if _selected_numeric_value_is_missing(row, value_column):
            continue
        timestamp = _timestamp_from_row(row, time_column)
        category_cell = row.values[category_column.id]
        if category_cell.state != "valid" or not isinstance(category_cell.value, str):
            raise DatasetToTimeSeriesError(
                f"Row {row.id} has no valid category value in the selected column.",
                code="invalid_selected_cell",
                column_name=category_column.name,
                row_ids=(row.id,),
            )
        label = category_cell.value.strip()
        if not label:
            raise DatasetToTimeSeriesError(
                f"Row {row.id} has an empty category value.",
                code="invalid_selected_cell",
                column_name=category_column.name,
                row_ids=(row.id,),
            )
        observation_key = (timestamp, label)
        if observation_key in seen_observations:
            raise DatasetToTimeSeriesError(
                "Long format contains duplicate timestamp/category observations: "
                f"{timestamp.isoformat()} / {label!r}.",
                code="duplicate_observation",
                column_name=category_column.name,
                row_ids=(row.id,),
            )
        seen_observations.add(observation_key)
        points_by_category.setdefault(label, []).append(
            TimeSeriesPoint(
                timestamp=timestamp,
                value=_numeric_from_row(row, value_column, unit),
            )
        )
    if len(points_by_category) < 2:
        raise DatasetToTimeSeriesError(
            "Long format requires at least two distinct category labels.",
            code="insufficient_categories",
            column_name=category_column.name,
        )

    series: list[TimeSeries] = []
    for index, (label, points) in enumerate(points_by_category.items(), start=1):
        try:
            series.append(
                normalize_price_series(
                    TimeSeries(
                        source=f"{dataset.dataset_id}:category:{index}",
                        label=label,
                        unit=unit,
                        unit_metadata=unit_metadata or UnitMetadata(),
                        formatting=formatting or SeriesFormatting(),
                        points=points,
                    )
                )
            )
        except ValueError as exc:
            raise DatasetToTimeSeriesError(
                str(exc),
                code="normalization_failed",
                column_name=value_column.name,
            ) from exc
    return series


def dataset_to_probability_price_series(
    dataset: Dataset,
    *,
    time_column_name: str,
    value_column_name: str,
    label: str,
) -> TimeSeries:
    """Compatibility wrapper for the initial probability-only adapter API."""

    return dataset_to_time_series(
        dataset,
        time_column_name=time_column_name,
        value_column_name=value_column_name,
        label=label,
        unit="probability",
    )


def _find_column(dataset: Dataset, name: str, role: str) -> Column:
    for column in dataset.columns:
        if column.name == name:
            return column

    available_columns = ", ".join(column.name for column in dataset.columns)
    raise DatasetToTimeSeriesError(
        f"{role.capitalize()} column '{name}' was not found. "
        f"Available columns: {available_columns}",
        code="column_not_found",
        column_name=name,
    )


def _timestamp_from_row(row: DataRow, column: Column) -> datetime:
    cell = row.values[column.id]
    if cell.state != "valid" or not isinstance(cell.value, str):
        raise DatasetToTimeSeriesError(
            f"Row {row.id} has no valid datetime value in the selected time column.",
            code="invalid_selected_cell",
            column_name=column.name,
            row_ids=(row.id,),
        )

    try:
        timestamp = datetime.fromisoformat(cell.value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise DatasetToTimeSeriesError(
            f"Row {row.id} has an invalid datetime value: {cell.raw!r}.",
            code="invalid_selected_cell",
            column_name=column.name,
            row_ids=(row.id,),
        ) from exc
    if timestamp.tzinfo is None or timestamp.utcoffset() is None:
        raise DatasetToTimeSeriesError(
            f"Row {row.id} has a datetime without a timezone: {cell.raw!r}.",
            code="invalid_selected_cell",
            column_name=column.name,
            row_ids=(row.id,),
        )
    return timestamp.astimezone(UTC)


def _numeric_from_row(row: DataRow, column: Column, unit: SeriesUnit) -> float:
    cell = row.values[column.id]
    if (
        cell.state != "valid"
        or isinstance(cell.value, bool)
        or not isinstance(cell.value, (int, float))
    ):
        raise DatasetToTimeSeriesError(
            f"Row {row.id} contains malformed nonnumeric text in selected value "
            f"column '{column.name}': {cell.raw!r}.",
            code="invalid_selected_cell",
            column_name=column.name,
            row_ids=(row.id,),
        )

    value = float(cell.value)
    if unit == "probability" and not 0.0 <= value <= 1.0:
        raise DatasetToTimeSeriesError(
            f"Row {row.id} has value {value} outside the current probability range "
            "0 through 1.",
            code="value_out_of_range",
            column_name=column.name,
            row_ids=(row.id,),
        )
    return value


def _selected_numeric_value_is_missing(row: DataRow, column: Column) -> bool:
    """Return whether a parser-recognized missing observation should be omitted."""
    return row.values[column.id].state == "missing"
