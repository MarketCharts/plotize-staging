from pathlib import Path

import pytest

from datareel.tabular import (
    CsvFileNotFoundError,
    EmptyCsvError,
    MalformedCsvError,
    import_csv,
    parse_pasted_table,
)

FIXTURE_PATH = Path(__file__).parent / "fixtures"


def test_import_csv_preserves_utf8_headers_and_values_and_infers_types() -> None:
    dataset = import_csv(FIXTURE_PATH / "csv_basic_types.csv")

    assert [column.name for column in dataset.columns] == [
        "Display Name",
        "count",
        "ratio",
        "observed_at",
        "active",
        "note",
    ]
    assert [column.source_name for column in dataset.columns] == [
        "Display Name",
        "count",
        "ratio",
        "observed_at",
        "active",
        "note",
    ]
    assert [column.primitive_type for column in dataset.columns] == [
        "string",
        "integer",
        "number",
        "datetime",
        "boolean",
        "string",
    ]
    assert dataset.rows[0].values["column_1"].raw == "Café"
    assert dataset.rows[1].values["column_1"].raw == "Björk"
    assert dataset.rows[0].values["column_2"].value == 7
    assert dataset.rows[1].values["column_3"].value == 2.0
    assert dataset.rows[1].values["column_4"].value == "2026-07-12T10:00:00Z"
    assert dataset.rows[0].values["column_5"].value is True
    assert dataset.rows[1].values["column_5"].value is False
    assert dataset.rows[0].values["column_6"].raw == ""
    assert dataset.rows[0].values["column_6"].value is None
    assert dataset.rows[0].values["column_6"].state == "missing"
    assert dataset.source.type == "csv"
    assert dataset.source.snapshot_hash is not None
    assert dataset.model_dump(by_alias=True)["schema"] == "datareel.dataset"
    assert [finding.type for finding in dataset.quality_findings] == ["missing_value"]


def test_import_csv_keeps_ambiguous_values_as_strings_and_reports_findings() -> None:
    dataset = import_csv(FIXTURE_PATH / "csv_ambiguous_values.csv")

    assert [column.primitive_type for column in dataset.columns] == [
        "string",
        "string",
        "string",
        "datetime",
    ]
    assert dataset.rows[0].values["column_1"].value == "001"
    assert dataset.rows[0].values["column_2"].value == "1"
    assert dataset.rows[0].values["column_3"].value == "yes"
    assert dataset.rows[0].values["column_4"].value == "2026-07-12T00:00:00Z"
    finding_types = {
        (finding.type, finding.column_ids[0]) for finding in dataset.quality_findings
    }
    assert finding_types == {
        ("ambiguous_type", "column_1"),
        ("mixed_type", "column_2"),
        ("ambiguous_type", "column_3"),
    }


def test_import_csv_rejects_missing_file(tmp_path: Path) -> None:
    with pytest.raises(CsvFileNotFoundError, match="does not exist"):
        import_csv(tmp_path / "missing.csv")


def test_import_csv_rejects_empty_file() -> None:
    with pytest.raises(EmptyCsvError, match="empty"):
        import_csv(FIXTURE_PATH / "csv_empty.csv")


def test_import_csv_rejects_malformed_csv() -> None:
    with pytest.raises(MalformedCsvError, match="Malformed CSV"):
        import_csv(FIXTURE_PATH / "csv_malformed.csv")


def test_import_csv_preserves_duplicate_headers_with_stable_names() -> None:
    dataset = import_csv(FIXTURE_PATH / "csv_duplicate_headers.csv")

    assert [column.name for column in dataset.columns] == ["name", "name (2)"]
    assert [column.source_name for column in dataset.columns] == ["name", "name"]
    assert any(
        finding.id == "duplicate-headers" for finding in dataset.quality_findings
    )


def test_parse_pasted_table_detects_tab_separator() -> None:
    dataset = parse_pasted_table("name\tcount\nCafÃ©\t7\n")

    assert [column.name for column in dataset.columns] == ["name", "count"]
    assert dataset.rows[0].values["column_1"].raw == "CafÃ©"
    assert dataset.rows[0].values["column_2"].value == 7
    assert dataset.source.type == "pasted_table"
    assert dataset.source.attributes["delimiter"] == "\t"


def test_parse_pasted_table_detects_comma_separator() -> None:
    dataset = parse_pasted_table("name,count\nalpha,2\n")

    assert [column.primitive_type for column in dataset.columns] == [
        "string",
        "integer",
    ]
    assert dataset.source.attributes["delimiter"] == ","


def test_parse_pasted_table_detects_semicolon_separator() -> None:
    dataset = parse_pasted_table("name;active\nalpha;true\n")

    assert [column.primitive_type for column in dataset.columns] == [
        "string",
        "boolean",
    ]
    assert dataset.source.attributes["delimiter"] == ";"


def test_parse_pasted_table_marks_missing_cells() -> None:
    dataset = parse_pasted_table("name\tcount\nalpha\t\n")

    cell = dataset.rows[0].values["column_2"]
    assert cell.raw == ""
    assert cell.value is None
    assert cell.state == "missing"
    assert any(
        finding.type == "missing_value" and finding.column_ids == ["column_2"]
        for finding in dataset.quality_findings
    )


def test_parse_pasted_table_preserves_inconsistent_row_widths_with_warning() -> None:
    dataset = parse_pasted_table("name\tcount\nalpha\t7\nbeta\ncharlie\t8\tnote\n")

    assert [column.name for column in dataset.columns] == [
        "name",
        "count",
        "__extra_column_1",
    ]
    assert dataset.rows[1].values["column_2"].state == "missing"
    assert dataset.rows[2].values["column_3"].raw == "note"
    width_finding = next(
        finding
        for finding in dataset.quality_findings
        if finding.id == "inconsistent-row-width"
    )
    assert width_finding.type == "mixed_format"
    assert width_finding.row_ids == ["row_000002", "row_000003"]
