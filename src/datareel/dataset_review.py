"""Explicit local review, approval, and cleaning for imported Datasets."""

from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from datareel.dataset import (
    Cell,
    DataQualityFinding,
    DataRow,
    Dataset,
    TransformationRecord,
)
from datareel.dataset_quality import analyze_dataset_quality


class ImportReview(BaseModel):
    """A self-contained local review package with unapproved proposals."""

    model_config = ConfigDict(populate_by_name=True)

    schema_: Literal["datareel.import-review"] = Field(
        default="datareel.import-review",
        alias="schema",
        serialization_alias="schema",
    )
    schema_version: Literal["1.0"] = "1.0"
    dataset: Dataset
    findings: list[DataQualityFinding]
    transformations: list[TransformationRecord]


def create_import_review(
    dataset: Dataset, *, now: datetime | None = None
) -> ImportReview:
    """Create deterministic proposals without mutating the imported Dataset."""
    findings = _merge_findings(
        dataset.quality_findings, analyze_dataset_quality(dataset)
    )
    requested_at = _timestamp(now)
    return ImportReview(
        dataset=dataset,
        findings=findings,
        transformations=[
            proposal
            for finding in findings
            for proposal in _proposals_for_finding(dataset, finding, requested_at)
        ],
    )


def apply_review_decisions(
    review: ImportReview,
    *,
    accepted_ids: set[str],
    rejected_ids: set[str],
    now: datetime | None = None,
) -> Dataset:
    """Apply explicitly accepted proposals and record all supplied decisions."""
    if accepted_ids & rejected_ids:
        raise ValueError("A transformation cannot be both accepted and rejected")
    proposals = {
        transformation.id: transformation for transformation in review.transformations
    }
    unknown_ids = (accepted_ids | rejected_ids) - set(proposals)
    if unknown_ids:
        raise ValueError(
            f"Unknown transformation ID(s): {', '.join(sorted(unknown_ids))}"
        )

    accepted = [proposals[identifier] for identifier in sorted(accepted_ids)]
    rows = list(review.dataset.rows)
    columns = list(review.dataset.columns)
    for transformation in accepted:
        rows, columns = _apply_transformation(rows, columns, transformation)

    changed = bool(accepted)
    output_revision = (
        review.dataset.revision + 1 if changed else review.dataset.revision
    )
    decision_time = _timestamp(now)
    records = [
        _record_decision(
            transformation,
            status=(
                "applied"
                if transformation.id in accepted_ids
                else "rejected"
                if transformation.id in rejected_ids
                else "proposed"
            ),
            output_revision=output_revision
            if transformation.id in accepted_ids
            else None,
            decision_time=decision_time,
        )
        for transformation in review.transformations
    ]
    candidate = review.dataset.model_copy(
        update={
            "revision": output_revision,
            "columns": columns,
            "rows": rows,
            "transformations": [*review.dataset.transformations, *records],
        }
    )
    return candidate.model_copy(
        update={"quality_findings": analyze_dataset_quality(candidate)}
    )


def _proposals_for_finding(
    dataset: Dataset, finding: DataQualityFinding, requested_at: str
) -> list[TransformationRecord]:
    if finding.type == "duplicate_row":
        row_ids = _duplicate_rows_to_remove(finding)
        if row_ids:
            return [
                _proposal(
                    identifier="remove-duplicate-rows",
                    type_="deduplicate",
                    description="Keep the first occurrence of each duplicate row.",
                    dataset=dataset,
                    finding=finding,
                    row_ids=row_ids,
                    requested_at=requested_at,
                )
            ]
    if finding.type in {"missing_value", "invalid_datetime"} and finding.row_ids:
        return [
            _proposal(
                identifier=f"exclude-{finding.id}",
                type_="filter",
                description="Exclude rows affected by this reviewed finding.",
                dataset=dataset,
                finding=finding,
                row_ids=finding.row_ids,
                requested_at=requested_at,
            )
        ]
    if finding.id.startswith("mixed-probability-formats-"):
        return [
            _proposal(
                identifier=f"normalize-{finding.id}",
                type_="normalize_probability_percentages",
                description=(
                    "Convert confirmed percentage cells to probability decimals."
                ),
                dataset=dataset,
                finding=finding,
                row_ids=finding.row_ids,
                requested_at=requested_at,
            )
        ]
    return [
        _proposal(
            identifier=f"acknowledge-{finding.id}",
            type_="acknowledge",
            description=(
                "Record that this finding was reviewed without altering source values."
            ),
            dataset=dataset,
            finding=finding,
            row_ids=finding.row_ids,
            requested_at=requested_at,
        )
    ]


def _proposal(
    *,
    identifier: str,
    type_: str,
    description: str,
    dataset: Dataset,
    finding: DataQualityFinding,
    row_ids: list[str],
    requested_at: str,
) -> TransformationRecord:
    return TransformationRecord(
        id=identifier,
        type=type_,
        status="proposed",
        description=description,
        parameters={},
        column_ids=finding.column_ids,
        row_ids=row_ids,
        finding_ids=[finding.id],
        input_revision=dataset.revision,
        requested_at=requested_at,
    )


def _apply_transformation(
    rows: list[DataRow], columns: list, transformation: TransformationRecord
) -> tuple[list[DataRow], list]:
    if transformation.type in {"deduplicate", "filter"}:
        excluded_ids = set(transformation.row_ids)
        return [row for row in rows if row.id not in excluded_ids], columns
    if transformation.type == "normalize_probability_percentages":
        column_id = transformation.column_ids[0]
        updated_rows = []
        for row in rows:
            cell = row.values[column_id]
            if row.id in transformation.row_ids and cell.raw is not None:
                normalized_value = _probability_value(cell.raw)
                values = dict(row.values)
                values[column_id] = Cell(
                    raw=cell.raw, value=normalized_value, state="valid"
                )
                updated_rows.append(row.model_copy(update={"values": values}))
            else:
                updated_rows.append(row)
        return updated_rows, columns
    return rows, columns


def _probability_value(raw: str) -> float:
    normalized = raw.strip()
    return (
        float(normalized[:-1]) / 100 if normalized.endswith("%") else float(normalized)
    )


def _record_decision(
    transformation: TransformationRecord,
    *,
    status: Literal["proposed", "applied", "rejected"],
    output_revision: int | None,
    decision_time: str,
) -> TransformationRecord:
    if status == "proposed":
        return transformation
    return transformation.model_copy(
        update={
            "status": status,
            "output_revision": output_revision,
            "applied_at": decision_time if status == "applied" else None,
            "approval": {"source": "local_cli", "decided_at": decision_time},
            "result_summary": {"affected_row_count": len(transformation.row_ids)},
        }
    )


def _duplicate_rows_to_remove(finding: DataQualityFinding) -> list[str]:
    groups = finding.evidence.get("duplicate_groups", [])
    return [
        row_id for group in groups if isinstance(group, list) for row_id in group[1:]
    ]


def _merge_findings(
    first: list[DataQualityFinding], second: list[DataQualityFinding]
) -> list[DataQualityFinding]:
    merged = {finding.id: finding for finding in first}
    merged.update({finding.id: finding for finding in second})
    return [merged[identifier] for identifier in sorted(merged)]


def _timestamp(value: datetime | None) -> str:
    return (
        (value or datetime.now(UTC)).astimezone(UTC).isoformat().replace("+00:00", "Z")
    )
