from pathlib import Path

from datareel.dataset_to_price_series import dataset_to_time_series
from datareel.table_interpretation import interpret_table
from datareel.tabular import import_csv, parse_pasted_table

FIXTURES = Path(__file__).parent / "fixtures"


def test_fred_like_table_is_high_confidence_simple_time_series() -> None:
    dataset = import_csv(FIXTURES / "table_fred_like.csv")
    interpretation = interpret_table(dataset)

    assert interpretation.shape == "simple_time_series"
    assert interpretation.confidence_state == "high"
    assert interpretation.time is not None
    assert interpretation.time.column == "observation_date"
    assert interpretation.time.frequency == "monthly"
    assert [(value.column, value.selected) for value in interpretation.values] == [
        ("CPIAUCSL", True)
    ]

    series = dataset_to_time_series(
        dataset,
        time_column_name="observation_date",
        value_column_name="CPIAUCSL",
        label="US consumer price index",
        unit="number",
    )
    assert [point.value for point in series.points] == [21.48, 21.62, 22.0, 22.1]


def test_financial_table_prefers_price_and_exposes_other_metrics() -> None:
    dataset = import_csv(FIXTURES / "table_investing_like.csv")
    interpretation = interpret_table(dataset)

    assert interpretation.shape == "ohlc_time_series"
    assert (
        next(value for value in interpretation.values if value.selected).column
        == "Price"
    )
    assert {value.semantic_role for value in interpretation.values} >= {
        "price",
        "open",
        "high",
        "low",
        "volume",
        "change",
    }
    assert dataset.rows[0].values["column_2"].value == 64298.0
    assert dataset.rows[0].values["column_6"].value == 123070.0
    assert dataset.rows[0].values["column_7"].value == -1.01
    assert interpretation.time is not None
    assert interpretation.time.parsed_start == "2026-08-09T00:00:00Z"


def test_tab_copied_financial_table_preserves_commas_and_prefers_adjusted_close() -> (
    None
):
    dataset = parse_pasted_table(
        (FIXTURES / "table_yahoo_like.txt").read_text(encoding="utf-8")
    )
    interpretation = interpret_table(dataset)

    assert dataset.source.attributes["delimiter"] == "\t"
    assert dataset.rows[0].values["column_1"].raw == "Aug 11, 2026"
    assert dataset.rows[0].values["column_2"].value == 63912.5
    assert interpretation.shape == "ohlc_time_series"
    assert next(value for value in interpretation.values if value.selected).column == (
        "Adj Close"
    )


def test_stacked_financial_headers_are_not_imported_as_observations() -> None:
    dataset = import_csv(FIXTURES / "table_stacked_financial.csv")
    interpretation = interpret_table(dataset)

    assert [column.name for column in dataset.columns] == [
        "Datetime",
        "Close",
        "High",
        "Low",
        "Open",
        "Volume",
    ]
    assert len(dataset.rows) == 3
    assert all(
        cell.state == "valid"
        for row in dataset.rows
        for cell in row.values.values()
    )
    assert dataset.source.attributes["structural_header_rows"] == 2
    assert dataset.source.attributes["data_start_line"] == 4
    assert any(
        finding.id == "stacked-header-rows"
        for finding in dataset.quality_findings
    )
    assert not any(
        finding.type in {"invalid_datetime", "invalid_type"}
        for finding in dataset.quality_findings
    )
    assert interpretation.shape == "ohlc_time_series"
    assert interpretation.time is not None
    assert interpretation.time.column == "Datetime"
    assert next(value for value in interpretation.values if value.selected).column == (
        "Close"
    )


def test_stacked_headers_use_metadata_to_disambiguate_repeated_series() -> None:
    dataset = parse_pasted_table(
        "Field,Close,Close\n"
        "Symbol,Alpha,Beta\n"
        "Timestamp,,\n"
        "2026-01-01T00:00:00Z,10,20\n"
        "2026-01-02T00:00:00Z,12,18\n"
    )

    assert [column.name for column in dataset.columns] == [
        "Timestamp",
        "Close / Alpha",
        "Close / Beta",
    ]
    assert [row.values["column_2"].value for row in dataset.rows] == [10.0, 12.0]


def test_european_numbers_percent_and_currency_are_normalized_consistently() -> None:
    dataset = import_csv(FIXTURES / "table_european_semicolon.csv")
    interpretation = interpret_table(dataset)

    assert dataset.source.attributes["delimiter"] == ";"
    assert dataset.rows[0].values["column_2"].value == 64298.0
    assert dataset.rows[0].values["column_3"].value == 12.4
    units = {
        value.column: (value.unit, value.currency_code)
        for value in interpretation.values
    }
    assert units["Umsatz EUR"] == ("currency", "EUR")
    assert units["Wachstum %"] == ("percent", None)


def test_header_detection_skips_metadata_rows_without_source_specific_rules() -> None:
    dataset = import_csv(FIXTURES / "table_with_preamble.csv")
    interpretation = interpret_table(dataset)

    assert [column.name for column in dataset.columns] == ["when", "whatever"]
    assert dataset.source.attributes["header_row"] == 2
    assert interpretation.shape == "simple_time_series"


def test_generic_renamed_wide_long_static_and_multi_metric_shapes() -> None:
    wide = interpret_table(
        parse_pasted_table("when,alpha,beta\n2026-01-01,10,20\n2026-01-02,12,22\n")
    )
    long = interpret_table(
        parse_pasted_table(
            "when,group,amount\n2026-01-01,A,10\n2026-01-01,B,20\n"
            "2026-01-02,A,12\n2026-01-02,B,22\n"
        )
    )
    static = interpret_table(parse_pasted_table("region,score\nNorth,10\nSouth,20\n"))
    metrics = interpret_table(
        parse_pasted_table(
            "Year,Revenue,Profit,Employees\n2024,100,10,50\n2025,120,12,55\n"
        )
    )

    assert wide.shape == "wide_time_series"
    assert [value.column for value in wide.values if value.selected] == [
        "alpha",
        "beta",
    ]
    assert long.shape == "long_time_series"
    assert long.category is not None and long.category.column == "group"
    assert static.shape == "static_categorical"
    assert metrics.shape == "multi_metric_time_series"
    assert metrics.requires_confirmation is True
    assert len([value for value in metrics.values if value.selected]) == 1


def test_ambiguous_numeric_dates_require_an_explicit_format() -> None:
    dataset = parse_pasted_table("when,value\n03/04/2026,10\n04/05/2026,12\n")
    interpretation = interpret_table(dataset)

    assert dataset.columns[0].primitive_type == "string"
    assert interpretation.confidence_state == "ambiguous"
    assert any(
        finding.id == "ambiguous-date-column_1" for finding in dataset.quality_findings
    )


def test_pipe_whitespace_bom_and_duplicate_headers_are_tolerated() -> None:
    pipe = parse_pasted_table("\ufeffwhen|value|value\n2026-01-01|10|11\n")
    whitespace = parse_pasted_table("when  value\n2026-01-01  10\n")

    assert pipe.source.attributes["delimiter"] == "|"
    assert [column.name for column in pipe.columns] == ["when", "value", "value (2)"]
    assert any(finding.id == "duplicate-headers" for finding in pipe.quality_findings)
    assert whitespace.source.attributes["delimiter"] == "whitespace"


def test_mixed_units_require_confirmation_instead_of_silent_charting() -> None:
    interpretation = interpret_table(
        parse_pasted_table(
            "when,Revenue USD,Conversion %\n"
            "2026-01-01,$100.00,12.4%\n"
            "2026-01-02,$125.00,13.1%\n"
        )
    )

    assert interpretation.shape == "wide_time_series"
    assert interpretation.confidence_state == "ambiguous"
    assert interpretation.requires_confirmation is True
    assert any(
        alternative.field == "unit" and alternative.value == "mixed"
        for alternative in interpretation.alternatives
    )


def test_formula_like_cells_remain_inert_text() -> None:
    dataset = parse_pasted_table(
        "when,value,note\n"
        "2026-01-01,10,=SUM(A1:A2)\n"
        "2026-01-02,12,+cmd|' /C calc'!A0\n"
    )

    assert dataset.rows[0].values["column_3"].raw == "=SUM(A1:A2)"
    assert dataset.rows[0].values["column_3"].value == "=SUM(A1:A2)"
    assert dataset.rows[1].values["column_3"].value == "+cmd|' /C calc'!A0"
