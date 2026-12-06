"""Deterministic, non-mutating role and unit inference for Datasets."""

import math
import re
from collections.abc import Iterable

from datareel.dataset import (
    Column,
    ColumnInference,
    DataQualityFinding,
    Dataset,
    DatasetInference,
    InferredUnitKind,
    RoleSuggestion,
    SemanticRole,
    UnitSuggestion,
)
from datareel.dataset_quality import analyze_dataset_quality

_IDENTIFIER_NAMES = re.compile(r"(^|[_\s-])(id|uuid|code|key)([_\s-]|$)", re.I)
_LABEL_NAMES = re.compile(r"(name|title|label|description)", re.I)
_TIME_NAMES = re.compile(
    r"(time|date|timestamp|month|year|period|observed|created|recorded|updated)",
    re.I,
)
_PROBABILITY_NAMES = re.compile(r"(probability|chance|odds|likelihood)", re.I)
_PERCENT_NAMES = re.compile(r"(%|percent|percentage|rate|share)", re.I)
_CURRENCY_NAMES = re.compile(
    r"(price|revenue|cost|sales|amount|income|balance|salary|usd|eur|gbp|jpy)",
    re.I,
)
_COUNT_NAMES = re.compile(
    r"(count|total|number|quantity|qty|users|views|items|registrations)", re.I
)
_DURATION_NAMES = re.compile(
    r"(duration|elapsed|seconds|minutes|hours|days|ms)\b", re.I
)
_CURRENCY_SYMBOLS = {"$": "USD", "EUR": "EUR", "£": "GBP"}


def infer_dataset_columns(
    dataset: Dataset,
    *,
    quality_findings: list[DataQualityFinding] | None = None,
) -> DatasetInference:
    """Return ranked suggestions without changing ``dataset`` or selecting one.

    Existing importer types and deterministic quality findings are evidence, not
    transformations. Callers must explicitly choose a suggestion or use
    :func:`apply_inference_override`.
    """
    findings = (
        quality_findings
        if quality_findings is not None
        else analyze_dataset_quality(dataset)
    )
    return DatasetInference(
        dataset_id=dataset.dataset_id,
        dataset_revision=dataset.revision,
        quality_findings=findings,
        columns=[
            ColumnInference(
                column_id=column.id,
                role_suggestions=_role_suggestions(dataset, column, findings),
                unit_suggestions=_unit_suggestions(dataset, column, findings),
            )
            for column in dataset.columns
        ],
    )


def apply_inference_override(
    inference: DatasetInference,
    *,
    column_id: str,
    role: SemanticRole,
    unit: InferredUnitKind | None = None,
    currency_code: str | None = None,
) -> DatasetInference:
    """Return a new report with a visible, user-selected interpretation.

    The override intentionally changes only the report; applying an
    interpretation to a Dataset remains a separate, explicit future step.
    """
    matching = [column for column in inference.columns if column.column_id == column_id]
    if not matching:
        raise ValueError(f"Column '{column_id}' was not found in the inference report")
    if unit == "currency" and not currency_code:
        raise ValueError("currency overrides require currency_code")

    overridden_columns: list[ColumnInference] = []
    for column in inference.columns:
        if column.column_id != column_id:
            overridden_columns.append(column)
            continue
        overridden_columns.append(
            ColumnInference(
                column_id=column.column_id,
                role_suggestions=[
                    RoleSuggestion(
                        role=role,
                        confidence=1.0,
                        reasons=["Explicit user override."],
                    )
                ],
                unit_suggestions=(
                    [
                        UnitSuggestion(
                            unit=unit,
                            confidence=1.0,
                            reasons=["Explicit user override."],
                            currency_code=currency_code,
                        )
                    ]
                    if unit is not None
                    else column.unit_suggestions
                ),
            )
        )
    return inference.model_copy(update={"columns": overridden_columns})


def _role_suggestions(
    dataset: Dataset, column: Column, findings: Iterable[DataQualityFinding]
) -> list[RoleSuggestion]:
    name = column.name
    confidence_penalty = _quality_penalty(column.id, findings)
    candidates: list[RoleSuggestion] = []
    if column.primitive_type == "datetime":
        candidates.append(
            _role(
                "time",
                0.98,
                "Importer inferred timezone-aware datetime values.",
                confidence_penalty,
            )
        )
    elif _TIME_NAMES.search(name):
        candidates.append(
            _role(
                "time",
                0.55,
                "Column name suggests time, but values are not unambiguous datetimes.",
                confidence_penalty,
            )
        )

    is_numeric = column.primitive_type in {"integer", "number", "decimal"}
    is_identifier = bool(_IDENTIFIER_NAMES.search(name))
    if is_numeric and not is_identifier:
        candidates.append(
            _role(
                "measure", 0.9, "Importer inferred numeric values.", confidence_penalty
            )
        )
    elif is_numeric and is_identifier:
        candidates.append(
            _role(
                "identifier",
                0.9,
                "Column name identifies it as an ID rather than a measure.",
                confidence_penalty,
            )
        )
    elif column.primitive_type == "string":
        unique_ratio = _unique_ratio(dataset, column)
        if _IDENTIFIER_NAMES.search(name) or unique_ratio >= 0.98:
            candidates.append(
                _role(
                    "identifier",
                    0.82,
                    "Name or near-unique values suggest an identifier.",
                    confidence_penalty,
                )
            )
        if _LABEL_NAMES.search(name):
            candidates.append(
                _role(
                    "label",
                    0.84,
                    "Column name suggests display labels.",
                    confidence_penalty,
                )
            )
        if _is_low_cardinality(dataset, column):
            candidates.append(
                _role(
                    "category",
                    0.72,
                    "Low distinct-value count suggests categories.",
                    confidence_penalty,
                )
            )
    return _rank_roles(candidates)


def _unit_suggestions(
    dataset: Dataset, column: Column, findings: Iterable[DataQualityFinding]
) -> list[UnitSuggestion]:
    if column.primitive_type not in {"integer", "number", "decimal"}:
        return []
    values = _numeric_values(dataset, column)
    penalty = _quality_penalty(column.id, findings)
    candidates: list[UnitSuggestion] = []
    if _PROBABILITY_NAMES.search(column.name) or (
        values and all(0 <= value <= 1 for value in values)
    ):
        reason = (
            "Column name suggests probability."
            if _PROBABILITY_NAMES.search(column.name)
            else "All observed values are within 0 through 1."
        )
        candidates.append(
            _unit(
                "probability",
                0.9 if _PROBABILITY_NAMES.search(column.name) else 0.62,
                reason,
                penalty,
            )
        )
    if _PERCENT_NAMES.search(column.name):
        candidates.append(
            _unit("percent", 0.82, "Column name suggests percentage values.", penalty)
        )
    currency_code = _currency_code(dataset, column)
    if _CURRENCY_NAMES.search(column.name) or currency_code is not None:
        candidates.append(
            _unit(
                "currency",
                0.88 if currency_code else 0.72,
                "Name or values suggest currency.",
                penalty,
                currency_code,
            )
        )
    if _DURATION_NAMES.search(column.name):
        candidates.append(
            _unit("duration", 0.82, "Column name suggests duration.", penalty)
        )
    if column.primitive_type == "integer" and _COUNT_NAMES.search(column.name):
        candidates.append(
            _unit("count", 0.86, "Integer column name suggests a count.", penalty)
        )
    candidates.append(
        _unit(
            "number",
            0.5,
            "Numeric values support a generic number interpretation.",
            penalty,
        )
    )
    return _rank_units(candidates)


def _role(
    role: SemanticRole, confidence: float, reason: str, penalty: float
) -> RoleSuggestion:
    return RoleSuggestion(
        role=role, confidence=max(0.0, confidence - penalty), reasons=[reason]
    )


def _unit(
    unit: InferredUnitKind,
    confidence: float,
    reason: str,
    penalty: float,
    currency_code: str | None = None,
) -> UnitSuggestion:
    return UnitSuggestion(
        unit=unit,
        confidence=max(0.0, confidence - penalty),
        reasons=[reason],
        currency_code=currency_code,
    )


def _quality_penalty(column_id: str, findings: Iterable[DataQualityFinding]) -> float:
    ambiguous_types = {
        "ambiguous_type",
        "mixed_type",
        "mixed_format",
        "inconsistent_unit",
        "invalid_type",
    }
    return (
        0.25
        if any(
            finding.type in ambiguous_types and column_id in finding.column_ids
            for finding in findings
        )
        else 0.0
    )


def _numeric_values(dataset: Dataset, column: Column) -> list[float]:
    return [
        float(cell.value)
        for row in dataset.rows
        if (cell := row.values[column.id]).state == "valid"
        and isinstance(cell.value, (int, float))
        and not isinstance(cell.value, bool)
        and math.isfinite(float(cell.value))
    ]


def _unique_ratio(dataset: Dataset, column: Column) -> float:
    values = [
        row.values[column.id].raw
        for row in dataset.rows
        if row.values[column.id].state == "valid"
    ]
    return len(set(values)) / len(values) if values else 0.0


def _is_low_cardinality(dataset: Dataset, column: Column) -> bool:
    values = [
        row.values[column.id].raw
        for row in dataset.rows
        if row.values[column.id].state == "valid"
    ]
    return bool(values) and len(set(values)) <= min(
        20, max(2, int(math.sqrt(len(values))))
    )


def _currency_code(dataset: Dataset, column: Column) -> str | None:
    symbols = {
        raw[0]
        for row in dataset.rows
        if (raw := row.values[column.id].raw) and raw[0] in _CURRENCY_SYMBOLS
    }
    return _CURRENCY_SYMBOLS[next(iter(symbols))] if len(symbols) == 1 else None


def _rank_roles(candidates: list[RoleSuggestion]) -> list[RoleSuggestion]:
    return sorted(
        candidates, key=lambda candidate: (-candidate.confidence, candidate.role)
    )


def _rank_units(candidates: list[UnitSuggestion]) -> list[UnitSuggestion]:
    return sorted(
        candidates, key=lambda candidate: (-candidate.confidence, candidate.unit)
    )
