"""Source-neutral dataset contracts for imported tabular data."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

PrimitiveType = Literal[
    "string", "integer", "number", "decimal", "boolean", "date", "datetime"
]
SemanticRole = Literal["time", "category", "measure", "identifier", "label", "unknown"]
CellState = Literal["valid", "missing", "invalid"]
FindingType = Literal[
    "empty_dataset",
    "missing_value",
    "invalid_type",
    "invalid_datetime",
    "duplicate_row",
    "duplicate_timestamp",
    "mixed_format",
    "mixed_type",
    "ambiguous_type",
    "inconsistent_unit",
    "ambiguous_currency",
    "non_unique_identifier",
    "unsorted_time",
    "outlier",
    "other",
]
FindingSeverity = Literal["info", "warning", "error"]
FindingStatus = Literal["open", "accepted", "resolved", "ignored"]
InferredUnitKind = Literal[
    "probability",
    "percent",
    "currency",
    "count",
    "duration",
    "number",
]


class SourceMetadata(BaseModel):
    """Origin metadata for a source-neutral dataset."""

    type: Literal["polymarket", "csv", "pasted_table"]
    name: str | None = None
    locator: str | None = None
    retrieved_at: str | None = None
    snapshot_ref: str | None = None
    snapshot_hash: str | None = None
    attributes: dict[str, object] = Field(default_factory=dict)


class UnitSpecification(BaseModel):
    """Numerical meaning and storage metadata for a column."""

    kind: Literal[
        "none", "probability", "percentage", "currency", "count", "duration", "custom"
    ] = "none"
    currency_code: str | None = None
    base_unit: Literal["milliseconds", "seconds", "minutes", "hours", "days"] | None = (
        None
    )
    key: str | None = None
    label: str | None = None
    symbol: str | None = None

    @model_validator(mode="after")
    def validate_metadata(self) -> "UnitSpecification":
        if self.kind == "currency" and not self.currency_code:
            raise ValueError("currency units require a currency_code")
        if self.kind == "duration" and not self.base_unit:
            raise ValueError("duration units require a base_unit")
        if self.kind == "custom" and (not self.key or not self.label):
            raise ValueError("custom units require key and label")
        return self


class Interpretation(BaseModel):
    """Visible type, role, and unit interpretation state."""

    status: Literal["declared", "inferred", "confirmed"] = "inferred"
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    confirmed_by_user: bool = False


class Column(BaseModel):
    """Schema for one ordered dataset column."""

    id: str = Field(min_length=1)
    name: str
    source_name: str | None = None
    primitive_type: PrimitiveType
    semantic_role: SemanticRole = "unknown"
    unit: UnitSpecification = Field(default_factory=UnitSpecification)
    nullable: bool = False
    interpretation: Interpretation = Field(default_factory=Interpretation)
    display: dict[str, object] | None = None


class Cell(BaseModel):
    """One raw source value and its canonical interpreted value."""

    raw: str | None
    value: str | int | float | bool | None
    state: CellState


class DataRow(BaseModel):
    """One source-order row keyed by stable column IDs."""

    id: str = Field(min_length=1)
    values: dict[str, Cell]


class DataQualityFinding(BaseModel):
    """A visible, structured data-quality or inference finding."""

    id: str = Field(min_length=1)
    type: FindingType
    severity: FindingSeverity
    status: FindingStatus = "open"
    message: str
    column_ids: list[str] = Field(default_factory=list)
    row_ids: list[str] = Field(default_factory=list)
    evidence: dict[str, object] = Field(default_factory=dict)
    proposed_action: str | None = None
    proposed_transformation_id: str | None = None
    resolution: str | None = None


class RoleSuggestion(BaseModel):
    """One non-binding, deterministic semantic-role candidate for a column."""

    role: SemanticRole
    confidence: float = Field(ge=0.0, le=1.0)
    reasons: list[str] = Field(min_length=1)


class UnitSuggestion(BaseModel):
    """One non-binding, deterministic unit candidate for a numeric column."""

    unit: InferredUnitKind
    confidence: float = Field(ge=0.0, le=1.0)
    reasons: list[str] = Field(min_length=1)
    currency_code: str | None = None


class ColumnInference(BaseModel):
    """Ranked role and unit candidates for one unchanged Dataset column."""

    column_id: str = Field(min_length=1)
    role_suggestions: list[RoleSuggestion] = Field(default_factory=list)
    unit_suggestions: list[UnitSuggestion] = Field(default_factory=list)


class DatasetInference(BaseModel):
    """Deterministic, non-mutating interpretation suggestions for a Dataset."""

    dataset_id: str = Field(min_length=1)
    dataset_revision: int = Field(gt=0)
    columns: list[ColumnInference] = Field(default_factory=list)
    quality_findings: list[DataQualityFinding] = Field(default_factory=list)


class TransformationRecord(BaseModel):
    """An explicit proposed or applied dataset transformation."""

    id: str = Field(min_length=1)
    type: str
    status: Literal["proposed", "approved", "applied", "rejected", "failed"]
    description: str
    parameters: dict[str, object] = Field(default_factory=dict)
    column_ids: list[str] = Field(default_factory=list)
    row_ids: list[str] = Field(default_factory=list)
    finding_ids: list[str] = Field(default_factory=list)
    input_revision: int = Field(gt=0)
    output_revision: int | None = Field(default=None, gt=0)
    requested_at: str
    applied_at: str | None = None
    approval: dict[str, object] | None = None
    result_summary: dict[str, object] | None = None


class Dataset(BaseModel):
    """An immutable source-neutral dataset revision."""

    model_config = ConfigDict(populate_by_name=True)

    schema_: Literal["datareel.dataset"] = Field(
        default="datareel.dataset",
        alias="schema",
        serialization_alias="schema",
    )
    schema_version: Literal["1.0"] = "1.0"
    dataset_id: str = Field(min_length=1)
    revision: int = Field(default=1, gt=0)
    title: str | None = None
    source: SourceMetadata
    columns: list[Column] = Field(min_length=1)
    rows: list[DataRow] = Field(default_factory=list)
    quality_findings: list[DataQualityFinding] = Field(default_factory=list)
    transformations: list[TransformationRecord] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_rows(self) -> "Dataset":
        column_ids = [column.id for column in self.columns]
        if len(column_ids) != len(set(column_ids)):
            raise ValueError("dataset column IDs must be unique")

        expected_column_ids = set(column_ids)
        for row in self.rows:
            if set(row.values) != expected_column_ids:
                raise ValueError(
                    "each dataset row must contain exactly the dataset column IDs"
                )

        if not self.rows and not any(
            finding.type == "empty_dataset" and finding.severity == "error"
            for finding in self.quality_findings
        ):
            raise ValueError("empty datasets require an empty_dataset error finding")
        return self
