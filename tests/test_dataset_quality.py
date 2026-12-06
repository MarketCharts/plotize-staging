from datareel.dataset import Cell, Column, DataRow, Dataset, SourceMetadata
from datareel.dataset_quality import analyze_dataset_quality


def test_analyze_dataset_quality_reports_structured_findings_without_mutation() -> None:
    dataset = _quality_dataset()
    before = dataset.model_dump(mode="json", by_alias=True)

    findings = analyze_dataset_quality(dataset)

    assert dataset.model_dump(mode="json", by_alias=True) == before
    findings_by_type = {finding.type: finding for finding in findings}
    assert set(findings_by_type) == {
        "duplicate_row",
        "duplicate_timestamp",
        "missing_value",
        "invalid_datetime",
        "mixed_type",
        "mixed_format",
        "inconsistent_unit",
        "outlier",
    }
    assert findings_by_type["duplicate_row"].row_ids == [
        "row_000001",
        "row_000003",
    ]
    assert findings_by_type["duplicate_timestamp"].column_ids == ["timestamp"]
    assert findings_by_type["invalid_datetime"].severity == "error"
    assert findings_by_type["invalid_datetime"].row_ids == ["row_000004"]
    assert findings_by_type["missing_value"].column_ids == ["note"]
    assert findings_by_type["mixed_type"].column_ids == ["mixed"]
    assert findings_by_type["mixed_format"].row_ids == [
        "row_000001",
        "row_000002",
        "row_000003",
        "row_000005",
        "row_000006",
        "row_000007",
        "row_000008",
        "row_000009",
    ]
    assert findings_by_type["inconsistent_unit"].column_ids == ["unit"]
    assert findings_by_type["outlier"].row_ids == ["row_000009"]
    assert findings_by_type["outlier"].evidence["rule"] == "Tukey 1.5 x IQR"
    assert all(finding.proposed_action is not None for finding in findings)


def test_analyze_dataset_quality_skips_outliers_when_iqr_is_zero() -> None:
    dataset = Dataset(
        dataset_id="quality-test-zero-iqr",
        source=SourceMetadata(type="csv"),
        columns=[Column(id="value", name="value", primitive_type="number")],
        rows=[
            _row(f"row_{index:06d}", {"value": ("1", 1.0, "valid")})
            for index in range(1, 6)
        ],
    )

    findings = analyze_dataset_quality(dataset)

    assert not any(finding.type == "outlier" for finding in findings)


def _quality_dataset() -> Dataset:
    columns = [
        Column(id="timestamp", name="timestamp", primitive_type="string"),
        Column(id="mixed", name="mixed", primitive_type="string"),
        Column(id="unit", name="unit", primitive_type="string"),
        Column(id="outlier", name="outlier", primitive_type="number"),
        Column(id="note", name="note", primitive_type="string", nullable=True),
    ]
    values = [
        (
            "2026-07-12T12:00:00Z",
            "0.52",
            "1",
            "1",
            "same",
        ),
        (
            "2026-07-12T12:00:00Z",
            "52%",
            "$2",
            "2",
            "other",
        ),
        (
            "2026-07-12T12:00:00Z",
            "0.52",
            "1",
            "1",
            "same",
        ),
        ("not-a-date", "unknown", "$3", "2", ""),
        ("2026-07-12T13:00:00Z", "0.4", "€4", "3", "fifth"),
        ("2026-07-12T14:00:00Z", "0.4", "1", "3", "sixth"),
        ("2026-07-12T15:00:00Z", "0.4", "1", "4", "seventh"),
        ("2026-07-12T16:00:00Z", "0.4", "1", "4", "eighth"),
        ("2026-07-12T17:00:00Z", "0.4", "1", "100", "ninth"),
    ]
    rows = [
        _row(
            f"row_{index:06d}",
            {
                column.id: (
                    raw,
                    float(raw) if column.id == "outlier" else raw,
                    "missing" if raw == "" else "valid",
                )
                for column, raw in zip(columns, row_values, strict=True)
            },
        )
        for index, row_values in enumerate(values, start=1)
    ]
    return Dataset(
        dataset_id="quality-test",
        source=SourceMetadata(type="csv"),
        columns=columns,
        rows=rows,
    )


def _row(row_id: str, values: dict[str, tuple[str, str | float, str]]) -> DataRow:
    return DataRow(
        id=row_id,
        values={
            column_id: Cell(raw=raw, value=value, state=state)
            for column_id, (raw, value, state) in values.items()
        },
    )
