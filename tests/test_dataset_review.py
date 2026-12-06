from datetime import UTC, datetime

from datareel.dataset_review import apply_review_decisions, create_import_review
from datareel.tabular import import_csv

FIXTURE_PATH = __import__("pathlib").Path(__file__).parent / "fixtures"


def test_import_review_proposes_explicit_fixes_without_mutating_dataset() -> None:
    dataset = import_csv(FIXTURE_PATH / "csv_import_review.csv")
    before = dataset.model_dump(mode="json", by_alias=True)

    review = create_import_review(dataset, now=datetime(2026, 7, 9, tzinfo=UTC))

    finding_types = {finding.type for finding in review.findings}
    proposal_types = {transformation.type for transformation in review.transformations}
    assert dataset.source.attributes["delimiter"] == ","
    assert dataset.source.attributes["has_header"] is True
    assert dataset.source.attributes["encoding"] == "utf-8"
    assert dataset.source.attributes["header_row"] == 0
    assert dataset.source.attributes["delimiter_confidence"] >= 0.8
    assert dataset.source.attributes["header_confidence"] >= 0.8
    assert "__extra_column_1" in [column.name for column in dataset.columns]
    assert {
        "duplicate_row",
        "invalid_datetime",
        "missing_value",
        "mixed_format",
        "outlier",
    } <= finding_types
    assert {
        "deduplicate",
        "filter",
        "normalize_probability_percentages",
    } <= proposal_types
    assert all(
        transformation.status == "proposed" for transformation in review.transformations
    )
    assert dataset.model_dump(mode="json", by_alias=True) == before


def test_apply_review_decisions_preserves_raw_values_and_records_audit() -> None:
    dataset = import_csv(FIXTURE_PATH / "csv_import_review.csv")
    review = create_import_review(dataset, now=datetime(2026, 7, 9, tzinfo=UTC))
    accepted_ids = {
        "remove-duplicate-rows",
        "normalize-mixed-probability-formats-column_2",
    }
    rejected_ids = {
        transformation.id
        for transformation in review.transformations
        if transformation.type == "acknowledge"
    }

    cleaned = apply_review_decisions(
        review,
        accepted_ids=accepted_ids,
        rejected_ids=rejected_ids,
        now=datetime(2026, 7, 10, tzinfo=UTC),
    )

    assert cleaned.revision == 2
    assert len(cleaned.rows) == len(dataset.rows) - 1
    percentage_cell = next(
        row.values["column_2"] for row in cleaned.rows if row.id == "row_000003"
    )
    assert percentage_cell.raw == "50%"
    assert percentage_cell.value == 0.5
    assert any(
        transformation.id == "remove-duplicate-rows"
        and transformation.status == "applied"
        and transformation.output_revision == 2
        for transformation in cleaned.transformations
    )
    assert any(
        transformation.status == "rejected"
        for transformation in cleaned.transformations
    )
