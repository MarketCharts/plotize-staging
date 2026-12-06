"""Deterministic data-quality checks for source-neutral Datasets.

Outliers use Tukey's 1.5 x IQR fences over at least four finite plain numeric
values. Columns with a zero IQR produce no outlier finding because a stable
fence cannot distinguish an exceptional value without a stronger policy.
"""

import math
import re
from collections import defaultdict
from datetime import UTC, datetime

from datareel.dataset import Column, DataQualityFinding, Dataset

_NUMBER_PATTERN = re.compile(
    r"[+-]?(?:(?:\d+\.\d*)|(?:\d*\.\d+)|(?:\d+)(?:[eE][+-]?\d+)?|(?:\d+\.\d*[eE][+-]?\d+)|(?:\d*\.\d+[eE][+-]?\d+))$"
)
_PERCENT_PATTERN = re.compile(r"([+-]?(?:\d+(?:\.\d*)?|\.\d+))%$")
_UNIT_PATTERNS = {
    "percentage": _PERCENT_PATTERN,
    "usd": re.compile(r"\$[+-]?(?:\d+(?:\.\d*)?|\.\d+)$"),
    "eur": re.compile(r"€[+-]?(?:\d+(?:\.\d*)?|\.\d+)$"),
    "gbp": re.compile(r"£[+-]?(?:\d+(?:\.\d*)?|\.\d+)$"),
}


def analyze_dataset_quality(dataset: Dataset) -> list[DataQualityFinding]:
    """Return deterministic findings without mutating ``dataset``.

    Findings are intentionally conservative: they report source inconsistencies
    but never cast, remove, sort, deduplicate, or repair cells.
    """

    findings = _duplicate_row_findings(dataset)
    for column in dataset.columns:
        findings.extend(_missing_value_findings(dataset, column))
        findings.extend(_datetime_findings(dataset, column))
        findings.extend(_mixed_value_findings(dataset, column))
        findings.extend(_unit_findings(dataset, column))
        findings.extend(_outlier_findings(dataset, column))
    return findings


def _duplicate_row_findings(dataset: Dataset) -> list[DataQualityFinding]:
    rows_by_values: dict[tuple[str | None, ...], list[str]] = defaultdict(list)
    column_ids = [column.id for column in dataset.columns]
    for row in dataset.rows:
        rows_by_values[
            tuple(row.values[column_id].raw for column_id in column_ids)
        ].append(row.id)

    duplicate_groups = [
        row_ids for row_ids in rows_by_values.values() if len(row_ids) > 1
    ]
    if not duplicate_groups:
        return []
    duplicate_row_ids = [row_id for group in duplicate_groups for row_id in group]
    return [
        DataQualityFinding(
            id="duplicate-rows",
            type="duplicate_row",
            severity="warning",
            message="Dataset contains rows with identical original cell values.",
            column_ids=column_ids,
            row_ids=duplicate_row_ids,
            evidence={"duplicate_groups": duplicate_groups},
            proposed_action="Review duplicate rows before aggregation or charting.",
        )
    ]


def _missing_value_findings(
    dataset: Dataset, column: Column
) -> list[DataQualityFinding]:
    row_ids = [
        row.id
        for row in dataset.rows
        if row.values[column.id].state == "missing"
        or row.values[column.id].raw in {None, ""}
    ]
    if not row_ids:
        return []
    return [
        DataQualityFinding(
            id=f"missing-values-{column.id}",
            type="missing_value",
            severity="warning",
            message=f"Column '{column.name}' contains missing values.",
            column_ids=[column.id],
            row_ids=row_ids,
            evidence={"count": len(row_ids)},
            proposed_action=(
                "Choose whether to exclude, fill, or retain missing values."
            ),
        )
    ]


def _datetime_findings(dataset: Dataset, column: Column) -> list[DataQualityFinding]:
    if not _is_time_column(column):
        return []

    parsed_rows: dict[datetime, list[str]] = defaultdict(list)
    invalid_row_ids: list[str] = []
    for row in dataset.rows:
        cell = row.values[column.id]
        if cell.state == "missing" or cell.raw in {None, ""}:
            continue
        timestamp = _parse_timezone_aware_datetime(cell.raw)
        if cell.state == "invalid" or timestamp is None:
            invalid_row_ids.append(row.id)
        else:
            parsed_rows[timestamp].append(row.id)

    findings: list[DataQualityFinding] = []
    if invalid_row_ids:
        findings.append(
            DataQualityFinding(
                id=f"invalid-datetimes-{column.id}",
                type="invalid_datetime",
                severity="error",
                message=(
                    f"Time column '{column.name}' contains values that are not "
                    "timezone-aware ISO-8601 datetimes."
                ),
                column_ids=[column.id],
                row_ids=invalid_row_ids,
                evidence={"count": len(invalid_row_ids)},
                proposed_action=(
                    "Correct or explicitly exclude invalid datetime values."
                ),
            )
        )

    duplicate_groups = [row_ids for row_ids in parsed_rows.values() if len(row_ids) > 1]
    if duplicate_groups:
        findings.append(
            DataQualityFinding(
                id=f"duplicate-timestamps-{column.id}",
                type="duplicate_timestamp",
                severity="warning",
                message=f"Time column '{column.name}' contains duplicate timestamps.",
                column_ids=[column.id],
                row_ids=[row_id for group in duplicate_groups for row_id in group],
                evidence={"duplicate_groups": duplicate_groups},
                proposed_action="Choose a deterministic duplicate-timestamp policy.",
            )
        )
    return findings


def _mixed_value_findings(dataset: Dataset, column: Column) -> list[DataQualityFinding]:
    plain_probability_rows = [
        row.id
        for row in dataset.rows
        if _is_probability_decimal(row.values[column.id].raw)
    ]
    percentage_rows = [
        row.id for row in dataset.rows if _is_percentage(row.values[column.id].raw)
    ]
    findings: list[DataQualityFinding] = []
    if plain_probability_rows and percentage_rows:
        findings.append(
            DataQualityFinding(
                id=f"mixed-probability-formats-{column.id}",
                type="mixed_format",
                severity="warning",
                message=(
                    f"Column '{column.name}' mixes probability decimals such as "
                    "0.52 with percentages such as 52%."
                ),
                column_ids=[column.id],
                row_ids=_row_ids_in_source_order(
                    dataset, plain_probability_rows + percentage_rows
                ),
                evidence={
                    "decimal_row_count": len(plain_probability_rows),
                    "percentage_row_count": len(percentage_rows),
                },
                proposed_action=(
                    "Confirm one probability representation before analysis."
                ),
            )
        )

    numeric_rows = [
        row.id for row in dataset.rows if _is_numeric_like(row.values[column.id].raw)
    ]
    text_rows = [
        row.id
        for row in dataset.rows
        if row.values[column.id].raw not in {None, ""}
        and not _is_numeric_like(row.values[column.id].raw)
    ]
    if numeric_rows and text_rows:
        findings.append(
            DataQualityFinding(
                id=f"mixed-numeric-text-{column.id}",
                type="mixed_type",
                severity="warning",
                message=(
                    f"Column '{column.name}' mixes numeric-looking values with text."
                ),
                column_ids=[column.id],
                row_ids=numeric_rows + text_rows,
                evidence={
                    "numeric_row_count": len(numeric_rows),
                    "text_row_count": len(text_rows),
                },
                proposed_action=(
                    "Confirm whether text values are labels, missing data, "
                    "or invalid numbers."
                ),
            )
        )
    return findings


def _unit_findings(dataset: Dataset, column: Column) -> list[DataQualityFinding]:
    unit_rows: dict[str, list[str]] = defaultdict(list)
    for row in dataset.rows:
        raw = row.values[column.id].raw
        if raw in {None, ""}:
            continue
        unit_rows[_unit_marker(raw)].append(row.id)

    if len(unit_rows) < 2:
        return []
    return [
        DataQualityFinding(
            id=f"inconsistent-units-{column.id}",
            type="inconsistent_unit",
            severity="warning",
            message=f"Column '{column.name}' uses inconsistent obvious unit markers.",
            column_ids=[column.id],
            row_ids=[row_id for row_ids in unit_rows.values() for row_id in row_ids],
            evidence={"unit_markers": sorted(unit_rows)},
            proposed_action=(
                "Confirm a single unit before comparing or aggregating values."
            ),
        )
    ]


def _outlier_findings(dataset: Dataset, column: Column) -> list[DataQualityFinding]:
    numeric_rows = [
        (row.id, value)
        for row in dataset.rows
        if (value := _plain_numeric_value(row.values[column.id].raw)) is not None
    ]
    if len(numeric_rows) < 4:
        return []
    values = sorted(value for _, value in numeric_rows)
    first_quartile = _linear_quantile(values, 0.25)
    third_quartile = _linear_quantile(values, 0.75)
    interquartile_range = third_quartile - first_quartile
    if interquartile_range == 0:
        return []

    lower_fence = first_quartile - 1.5 * interquartile_range
    upper_fence = third_quartile + 1.5 * interquartile_range
    outliers = [
        (row_id, value)
        for row_id, value in numeric_rows
        if value < lower_fence or value > upper_fence
    ]
    if not outliers:
        return []
    return [
        DataQualityFinding(
            id=f"outliers-{column.id}",
            type="outlier",
            severity="warning",
            message=(
                f"Column '{column.name}' contains values outside Tukey's 1.5 x IQR "
                "fences."
            ),
            column_ids=[column.id],
            row_ids=[row_id for row_id, _ in outliers],
            evidence={
                "rule": "Tukey 1.5 x IQR",
                "lower_fence": lower_fence,
                "upper_fence": upper_fence,
                "values": {row_id: value for row_id, value in outliers},
            },
            proposed_action=(
                "Review whether the flagged values are expected observations."
            ),
        )
    ]


def _is_time_column(column: Column) -> bool:
    normalized_name = column.name.casefold()
    return (
        column.primitive_type == "datetime"
        or column.semantic_role == "time"
        or any(
            token in normalized_name
            for token in ("time", "date", "timestamp", "observed", "created", "updated")
        )
    )


def _parse_timezone_aware_datetime(raw: str | None) -> datetime | None:
    if raw is None:
        return None
    try:
        timestamp = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None
    if timestamp.tzinfo is None or timestamp.utcoffset() is None:
        return None
    return timestamp.astimezone(UTC)


def _is_probability_decimal(raw: str | None) -> bool:
    value = _plain_numeric_value(raw)
    return value is not None and 0.0 <= value <= 1.0


def _is_percentage(raw: str | None) -> bool:
    return raw is not None and _PERCENT_PATTERN.fullmatch(raw.strip()) is not None


def _is_numeric_like(raw: str | None) -> bool:
    return (
        _plain_numeric_value(raw) is not None
        or _is_percentage(raw)
        or any(
            raw is not None and pattern.fullmatch(raw.strip()) is not None
            for unit, pattern in _UNIT_PATTERNS.items()
            if unit != "percentage"
        )
    )


def _plain_numeric_value(raw: str | None) -> float | None:
    if raw is None or _NUMBER_PATTERN.fullmatch(raw.strip()) is None:
        return None
    value = float(raw)
    return value if math.isfinite(value) else None


def _unit_marker(raw: str) -> str:
    normalized_raw = raw.strip()
    for unit, pattern in _UNIT_PATTERNS.items():
        if pattern.fullmatch(normalized_raw):
            return unit
    return "none"


def _linear_quantile(values: list[float], probability: float) -> float:
    position = (len(values) - 1) * probability
    lower_index = math.floor(position)
    upper_index = math.ceil(position)
    if lower_index == upper_index:
        return values[lower_index]
    fraction = position - lower_index
    return values[lower_index] + fraction * (values[upper_index] - values[lower_index])


def _row_ids_in_source_order(dataset: Dataset, row_ids: list[str]) -> list[str]:
    selected_row_ids = set(row_ids)
    return [row.id for row in dataset.rows if row.id in selected_row_ids]
