from pathlib import Path

import pytest

from datareel.dataset_to_price_series import (
    DatasetToPriceSeriesError,
    dataset_to_probability_price_series,
    dataset_to_time_series,
)
from datareel.tabular import import_csv, parse_pasted_table

FIXTURE_PATH = Path(__file__).parent / "fixtures"


def test_dataset_to_probability_price_series_preserves_selected_values() -> None:
    dataset = import_csv(FIXTURE_PATH / "csv_probability_series.csv")

    series = dataset_to_probability_price_series(
        dataset,
        time_column_name="observed_at",
        value_column_name="probability",
        label="Approval probability",
    )

    assert series.source == dataset.dataset_id
    assert series.label == "Approval probability"
    assert [point.value for point in series.points] == [0.25, 0.6, 0.35]
    assert [point.timestamp.isoformat() for point in series.points] == [
        "2026-07-12T12:00:00+00:00",
        "2026-07-12T12:10:00+00:00",
        "2026-07-12T12:20:00+00:00",
    ]


def test_dataset_to_probability_price_series_rejects_missing_column() -> None:
    dataset = import_csv(FIXTURE_PATH / "csv_probability_series.csv")

    with pytest.raises(DatasetToPriceSeriesError, match="was not found") as error:
        dataset_to_probability_price_series(
            dataset,
            time_column_name="missing",
            value_column_name="probability",
            label="Approval probability",
        )

    assert error.value.code == "column_not_found"
    assert error.value.column_name == "missing"


def test_dataset_to_probability_price_series_rejects_non_probability_values(
    tmp_path: Path,
) -> None:
    csv_path = tmp_path / "out-of-range.csv"
    csv_path.write_text(
        "observed_at,value\n2026-07-12T12:00:00Z,42\n2026-07-12T12:10:00Z,41\n",
        encoding="utf-8",
    )
    dataset = import_csv(csv_path)

    with pytest.raises(DatasetToPriceSeriesError, match="outside the current"):
        dataset_to_probability_price_series(
            dataset,
            time_column_name="observed_at",
            value_column_name="value",
            label="Value",
        )


def test_dataset_to_time_series_normalizes_selected_rows() -> None:
    dataset = parse_pasted_table(
        "observed_at\tprobability\n"
        "2026-07-12T12:10:00Z\t0.2\n"
        "2026-07-12T12:00:00Z\t0.3\n"
        "2026-07-12T12:10:00Z\t0.6\n"
        "2026-07-12T12:20:00Z\t0.4\n"
    )

    series = dataset_to_time_series(
        dataset,
        time_column_name="observed_at",
        value_column_name="probability",
        label="Probability",
        unit="probability",
    )

    assert [point.timestamp.isoformat() for point in series.points] == [
        "2026-07-12T12:00:00+00:00",
        "2026-07-12T12:10:00+00:00",
        "2026-07-12T12:20:00+00:00",
    ]
    assert [point.value for point in series.points] == [0.3, 0.6, 0.4]


def test_dataset_to_time_series_omits_recognized_missing_observations() -> None:
    dataset = parse_pasted_table(
        "observed_at\tprobability\n"
        "2026-07-12T12:00:00Z\t0.2\n"
        "2026-07-12T12:10:00Z\t\n"
        "2026-07-12T12:20:00Z\t0.4\n"
    )

    series = dataset_to_time_series(
        dataset,
        time_column_name="observed_at",
        value_column_name="probability",
        label="Probability",
        unit="probability",
    )

    assert [point.value for point in series.points] == [0.2, 0.4]
    assert dataset.rows[1].values["column_2"].state == "missing"


@pytest.mark.parametrize("missing", ["", "   ", ".", "NA", "N/A"])
def test_dataset_to_time_series_omits_common_missing_markers(missing: str) -> None:
    dataset = parse_pasted_table(
        "observed_at,value\n"
        "2026-07-12T12:00:00Z,10\n"
        f"2026-07-12T12:10:00Z,{missing}\n"
        "2026-07-12T12:20:00Z,12\n"
    )

    series = dataset_to_time_series(
        dataset,
        time_column_name="observed_at",
        value_column_name="value",
        label="Values",
        unit="number",
    )

    assert [point.value for point in series.points] == [10.0, 12.0]
    assert dataset.rows[1].values["column_2"].state == "missing"


def test_dataset_to_time_series_rejects_malformed_selected_numeric_text() -> None:
    dataset = parse_pasted_table(
        "observed_at,value\n"
        "2026-07-12T12:00:00Z,10\n"
        "2026-07-12T12:10:00Z,11\n"
        "2026-07-12T12:20:00Z,not-a-number\n"
        "2026-07-12T12:30:00Z,12\n"
        "2026-07-12T12:40:00Z,13\n"
    )

    with pytest.raises(DatasetToPriceSeriesError) as error:
        dataset_to_time_series(
            dataset,
            time_column_name="observed_at",
            value_column_name="value",
            label="Values",
            unit="number",
        )

    assert error.value.code == "invalid_selected_cell"
    assert error.value.column_name == "value"
    assert error.value.row_ids == ("row_000003",)
    assert "malformed nonnumeric text" in str(error.value)


def test_dataset_to_time_series_accepts_generic_number_unit() -> None:
    dataset = import_csv(FIXTURE_PATH / "csv_probability_series.csv")

    series = dataset_to_time_series(
        dataset,
        time_column_name="observed_at",
        value_column_name="probability",
        label="Generic number",
        unit="number",
    )

    assert series.unit == "number"


def test_dataset_to_time_series_accepts_stacked_financial_export() -> None:
    dataset = import_csv(FIXTURE_PATH / "table_stacked_financial.csv")

    series = dataset_to_time_series(
        dataset,
        time_column_name="Datetime",
        value_column_name="Close",
        label="Example close",
        unit="currency",
    )

    assert [point.value for point in series.points] == [
        65.44000244140625,
        64.67500305175781,
        65.06999969482422,
    ]


def test_dataset_to_time_series_uses_imported_utc_datetime_policy() -> None:
    dataset = parse_pasted_table(
        "observed_at\tprobability\n"
        "2026-07-12T12:00:00\t0.2\n"
        "2026-07-12T12:10:00\t0.5\n"
    )

    series = dataset_to_time_series(
        dataset,
        time_column_name="observed_at",
        value_column_name="probability",
        label="Probability",
        unit="probability",
    )

    assert [point.timestamp.isoformat() for point in series.points] == [
        "2026-07-12T12:00:00+00:00",
        "2026-07-12T12:10:00+00:00",
    ]


def test_dataset_to_time_series_rejects_incompatible_numeric_column() -> None:
    dataset = parse_pasted_table(
        "observed_at\tprobability\n"
        "2026-07-12T12:00:00Z\tlow\n"
        "2026-07-12T12:10:00Z\thigh\n"
    )

    with pytest.raises(DatasetToPriceSeriesError) as error:
        dataset_to_time_series(
            dataset,
            time_column_name="observed_at",
            value_column_name="probability",
            label="Probability",
            unit="probability",
        )

    assert error.value.code == "incompatible_numeric_column"
