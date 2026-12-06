"""Deterministic profiling and table-wide interpretation for imported datasets.

This module owns the stable boundary between source parsing and ProjectSpec
creation. It does not read files and it does not mutate or repair Dataset rows.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from datetime import datetime
from statistics import median
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from datareel.dataset import DataQualityFinding, Dataset
from datareel.tabular import parse_datetime_value, parse_numeric_value

ConfidenceState = Literal["high", "needs_confirmation", "ambiguous"]
TableShape = Literal[
    "simple_time_series",
    "wide_time_series",
    "long_time_series",
    "static_categorical",
    "ohlc_time_series",
    "multi_metric_time_series",
    "unknown",
]
Monotonicity = Literal["ascending", "descending", "constant", "none"]

HIGH_CONFIDENCE = 0.80
MEDIUM_CONFIDENCE = 0.55

_TIME_HINT = re.compile(
    r"(^|[\s_.-])(date|datetime|timestamp|time|day|month|year|period|observation_date)([\s_.-]|$)",
    re.I,
)
_CATEGORY_HINT = re.compile(
    r"(^|[\s_.-])(name|category|country|company|region|product|series)([\s_.-]|$)",
    re.I,
)
_PERCENT_HINT = re.compile(r"(%|percent|percentage|change|rate|share)", re.I)
_PROBABILITY_HINT = re.compile(r"(probability|chance|odds|likelihood)", re.I)
_CURRENCY_HINT = re.compile(r"(usd|eur|gbp|jpy|chf|cad|aud|cny|inr|\$|€|£)", re.I)
_COUNT_HINT = re.compile(
    r"(count|volume|vol\.?|quantity|qty|population|employees|users|views)", re.I
)
_OHLC_ROLES = {
    "open": "open",
    "high": "high",
    "low": "low",
    "close": "close",
    "adj close": "adjusted_close",
    "adjusted close": "adjusted_close",
    "price": "price",
    "volume": "volume",
    "vol": "volume",
    "vol.": "volume",
    "change %": "change",
}
_MULTI_METRIC_HINT = re.compile(
    r"(revenue|profit|employees|sales|cost|income|population|volume|open|high|low|close|price|change)",
    re.I,
)


class ParseInterpretation(BaseModel):
    delimiter: str
    delimiter_confidence: float = Field(ge=0.0, le=1.0)
    header_row: int = Field(ge=0)
    header_confidence: float = Field(ge=0.0, le=1.0)
    encoding: str | None = None
    date_format: Literal["mdy", "dmy"] | None = None
    ignored_preamble_rows: int = Field(ge=0)


class ColumnProfile(BaseModel):
    column_id: str
    name: str
    primitive_type: str
    sample_values: list[str]
    datetime_ratio: float = Field(ge=0.0, le=1.0)
    numeric_ratio: float = Field(ge=0.0, le=1.0)
    percent_ratio: float = Field(ge=0.0, le=1.0)
    currency_ratio: float = Field(ge=0.0, le=1.0)
    missing_ratio: float = Field(ge=0.0, le=1.0)
    unique_ratio: float = Field(ge=0.0, le=1.0)
    cardinality: int = Field(ge=0)
    monotonicity: Monotonicity
    repeated_category_ratio: float = Field(ge=0.0, le=1.0)
    integer_like_ratio: float = Field(ge=0.0, le=1.0)
    text_ratio: float = Field(ge=0.0, le=1.0)
    minimum: float | None = None
    maximum: float | None = None
    header_tokens: list[str] = Field(default_factory=list)
    semantic_hints: list[str] = Field(default_factory=list)
    role_confidence: dict[str, float] = Field(default_factory=dict)


class TimeInterpretation(BaseModel):
    column_id: str
    column: str
    confidence: float = Field(ge=0.0, le=1.0)
    confidence_state: ConfidenceState
    parsed_start: str | None = None
    parsed_end: str | None = None
    frequency: str | None = None
    reasons: list[str] = Field(default_factory=list)


class CategoryInterpretation(BaseModel):
    column_id: str
    column: str
    confidence: float = Field(ge=0.0, le=1.0)
    confidence_state: ConfidenceState
    reasons: list[str] = Field(default_factory=list)


class ValueInterpretation(BaseModel):
    column_id: str
    column: str
    semantic_role: str
    unit: Literal["probability", "percent", "currency", "count", "number", "custom"]
    currency_code: str | None = None
    confidence: float = Field(ge=0.0, le=1.0)
    confidence_state: ConfidenceState
    selected: bool
    reasons: list[str] = Field(default_factory=list)


class InterpretationAlternative(BaseModel):
    field: Literal[
        "delimiter",
        "header_row",
        "shape",
        "time",
        "category",
        "values",
        "unit",
        "date_format",
    ]
    value: str
    label: str
    confidence: float = Field(ge=0.0, le=1.0)
    reason: str


class TableInterpretation(BaseModel):
    """Canonical, renderer-independent interpretation proposed for one table."""

    model_config = ConfigDict(populate_by_name=True)

    schema_: Literal["datareel.table-interpretation"] = Field(
        default="datareel.table-interpretation",
        alias="schema",
        serialization_alias="schema",
    )
    schema_version: Literal["1.0"] = "1.0"
    dataset_id: str
    parse: ParseInterpretation
    profiles: list[ColumnProfile]
    shape: TableShape
    shape_confidence: float = Field(ge=0.0, le=1.0)
    time: TimeInterpretation | None = None
    category: CategoryInterpretation | None = None
    values: list[ValueInterpretation] = Field(default_factory=list)
    warnings: list[DataQualityFinding] = Field(default_factory=list)
    alternatives: list[InterpretationAlternative] = Field(default_factory=list)
    preview_rows: list[dict[str, object | None]] = Field(default_factory=list)
    row_count: int = Field(ge=0)
    overall_confidence: float = Field(ge=0.0, le=1.0)
    confidence_state: ConfidenceState
    requires_confirmation: bool


def interpret_table(dataset: Dataset) -> TableInterpretation:
    """Profile and propose one deterministic interpretation without mutation."""
    profiles = [_profile_column(dataset, column.id) for column in dataset.columns]
    time_profile, time_confidence, time_reasons, time_alternatives = _select_time(
        profiles
    )
    numeric_profiles = [profile for profile in profiles if profile.numeric_ratio >= 0.8]
    category_profile = _select_category(profiles, time_profile)
    shape, shape_confidence, selected_ids, shape_alternatives = _infer_shape(
        profiles,
        time_profile=time_profile,
        category_profile=category_profile,
        numeric_profiles=numeric_profiles,
    )

    time = (
        _time_interpretation(dataset, time_profile, time_confidence, time_reasons)
        if time_profile is not None
        else None
    )
    category = (
        CategoryInterpretation(
            column_id=category_profile.column_id,
            column=category_profile.name,
            confidence=category_profile.role_confidence.get("category", 0.6),
            confidence_state=_confidence_state(
                category_profile.role_confidence.get("category", 0.6)
            ),
            reasons=["Text/cardinality pattern supports category labels."],
        )
        if category_profile is not None
        and shape in {"long_time_series", "static_categorical"}
        else None
    )
    values = [
        _value_interpretation(
            dataset, profile, selected=profile.column_id in selected_ids
        )
        for profile in numeric_profiles
        if time_profile is None or profile.column_id != time_profile.column_id
    ]

    key_confidences = [shape_confidence]
    if time is not None:
        key_confidences.append(time.confidence)
    selected_values = [value for value in values if value.selected]
    selected_unit_signatures = {
        (value.unit, value.currency_code) for value in selected_values
    }
    mixed_selected_units = len(selected_unit_signatures) > 1
    key_confidences.extend(value.confidence for value in selected_values)
    overall = min(key_confidences) if key_confidences else 0.0
    unresolved = (
        shape == "unknown"
        or not selected_values
        or (shape != "static_categorical" and time is None)
        or any(value.confidence_state == "ambiguous" for value in selected_values)
        or mixed_selected_units
        or (
            time is not None
            and any(
                finding.type == "invalid_datetime"
                and time.column_id in finding.column_ids
                for finding in dataset.quality_findings
            )
        )
    )
    close_time_candidates = bool(time_alternatives) and (
        time_confidence - time_alternatives[0].confidence <= 0.1
    )
    state: ConfidenceState = (
        "ambiguous"
        if unresolved or close_time_candidates
        else _confidence_state(overall)
    )
    requires_confirmation = state != "high" or shape in {
        "ohlc_time_series",
        "multi_metric_time_series",
    }

    attrs = dataset.source.attributes
    return TableInterpretation(
        dataset_id=dataset.dataset_id,
        parse=ParseInterpretation(
            delimiter=str(attrs.get("delimiter", ",")),
            delimiter_confidence=float(attrs.get("delimiter_confidence", 1.0)),
            header_row=int(attrs.get("header_row", 0)),
            header_confidence=float(attrs.get("header_confidence", 1.0)),
            encoding=str(attrs["encoding"]) if attrs.get("encoding") else None,
            date_format=attrs.get("date_format"),  # type: ignore[arg-type]
            ignored_preamble_rows=int(attrs.get("ignored_preamble_rows", 0)),
        ),
        profiles=profiles,
        shape=shape,
        shape_confidence=shape_confidence,
        time=time,
        category=category,
        values=values,
        warnings=dataset.quality_findings,
        alternatives=[
            *time_alternatives,
            *shape_alternatives,
            *(
                [
                    InterpretationAlternative(
                        field="unit",
                        value="mixed",
                        label="Mixed units",
                        confidence=1.0,
                        reason=(
                            "The proposed value columns use different units and "
                            "must be confirmed before they share one chart."
                        ),
                    )
                ]
                if mixed_selected_units
                else []
            ),
        ],
        preview_rows=_preview_rows(dataset),
        row_count=len(dataset.rows),
        overall_confidence=overall,
        confidence_state=state,
        requires_confirmation=requires_confirmation,
    )


def _profile_column(dataset: Dataset, column_id: str) -> ColumnProfile:
    column = next(item for item in dataset.columns if item.id == column_id)
    cells = [row.values[column_id] for row in dataset.rows]
    raws = [cell.raw or "" for cell in cells]
    present = [
        raw for raw, cell in zip(raws, cells, strict=True) if cell.state != "missing"
    ]
    count = len(raws)
    numeric = [parse_numeric_value(raw) for raw in present]
    numeric_values = [item.value for item in numeric if item is not None]
    date_mdy = [parse_datetime_value(raw, date_format="mdy") for raw in present]
    date_dmy = [parse_datetime_value(raw, date_format="dmy") for raw in present]
    datetime_count = max(
        sum(item is not None for item in date_mdy),
        sum(item is not None for item in date_dmy),
    )
    unique = {raw.strip() for raw in present}
    numeric_ratio = (
        sum(item is not None for item in numeric) / len(present) if present else 0.0
    )
    datetime_ratio = datetime_count / len(present) if present else 0.0
    percent_ratio = (
        sum(bool(item and item.is_percent) for item in numeric) / len(present)
        if present
        else 0.0
    )
    currency_ratio = (
        sum(bool(item and item.currency_code) for item in numeric) / len(present)
        if present
        else 0.0
    )
    integer_ratio = (
        sum(bool(item and item.value.is_integer()) for item in numeric) / len(present)
        if present
        else 0.0
    )
    tokens = [
        token for token in re.split(r"[^a-z0-9%]+", column.name.casefold()) if token
    ]
    hints = _semantic_hints(column.name)
    role_confidence = _role_confidence(
        column.name,
        datetime_ratio=datetime_ratio,
        numeric_ratio=numeric_ratio,
        unique_ratio=len(unique) / len(present) if present else 0.0,
        cardinality=len(unique),
        row_count=len(present),
    )
    monotonic_values: list[float] = numeric_values
    if datetime_ratio >= 0.8:
        chosen = (
            date_mdy
            if sum(item is not None for item in date_mdy)
            >= sum(item is not None for item in date_dmy)
            else date_dmy
        )
        monotonic_values = [
            datetime.fromisoformat(item.replace("Z", "+00:00")).timestamp()
            for item in chosen
            if item is not None
        ]
    return ColumnProfile(
        column_id=column_id,
        name=column.name,
        primitive_type=column.primitive_type,
        sample_values=present[:5],
        datetime_ratio=datetime_ratio,
        numeric_ratio=numeric_ratio,
        percent_ratio=percent_ratio,
        currency_ratio=currency_ratio,
        missing_ratio=(
            sum(cell.state == "missing" for cell in cells) / count if count else 0.0
        ),
        unique_ratio=len(unique) / len(present) if present else 0.0,
        cardinality=len(unique),
        monotonicity=_monotonicity(monotonic_values),
        repeated_category_ratio=(1.0 - len(unique) / len(present) if present else 0.0),
        integer_like_ratio=integer_ratio,
        text_ratio=max(0.0, 1.0 - max(numeric_ratio, datetime_ratio)),
        minimum=min(numeric_values) if numeric_values else None,
        maximum=max(numeric_values) if numeric_values else None,
        header_tokens=tokens,
        semantic_hints=hints,
        role_confidence=role_confidence,
    )


def _role_confidence(
    name: str,
    *,
    datetime_ratio: float,
    numeric_ratio: float,
    unique_ratio: float,
    cardinality: int,
    row_count: int,
) -> dict[str, float]:
    roles: dict[str, float] = {}
    if datetime_ratio:
        roles["time"] = min(
            0.99, datetime_ratio * 0.85 + (0.12 if _TIME_HINT.search(name) else 0.0)
        )
    elif _TIME_HINT.search(name):
        roles["time"] = 0.45
    if numeric_ratio:
        roles["measure"] = min(0.98, numeric_ratio * 0.9 + 0.05)
    if numeric_ratio < 0.2 and row_count:
        category_score = 0.55
        if _CATEGORY_HINT.search(name):
            category_score += 0.25
        if 2 <= cardinality < row_count and unique_ratio <= 0.7:
            category_score += 0.15
        roles["category"] = min(0.95, category_score)
    return roles


def _select_time(
    profiles: list[ColumnProfile],
) -> tuple[
    ColumnProfile | None,
    float,
    list[str],
    list[InterpretationAlternative],
]:
    ranked = sorted(
        (
            (profile.role_confidence.get("time", 0.0), profile)
            for profile in profiles
            if profile.role_confidence.get("time", 0.0) >= 0.4
        ),
        key=lambda item: (-item[0], item[1].column_id),
    )
    if not ranked:
        return None, 0.0, [], []
    confidence, profile = ranked[0]
    reasons = [f"{profile.datetime_ratio:.0%} of sampled values parse as dates/times."]
    if _TIME_HINT.search(profile.name):
        reasons.append("The header also suggests a temporal field.")
    alternatives = [
        InterpretationAlternative(
            field="time",
            value=item.column_id,
            label=item.name,
            confidence=score,
            reason="Another column also contains date-like values.",
        )
        for score, item in ranked[1:3]
    ]
    return profile, confidence, reasons, alternatives


def _select_category(
    profiles: list[ColumnProfile], time_profile: ColumnProfile | None
) -> ColumnProfile | None:
    candidates = [
        profile
        for profile in profiles
        if profile.column_id != (time_profile.column_id if time_profile else None)
        and profile.role_confidence.get("category", 0.0) >= 0.5
    ]
    if not candidates:
        return None
    return max(
        candidates,
        key=lambda profile: (
            profile.role_confidence.get("category", 0.0),
            profile.repeated_category_ratio,
            -int(profile.column_id.split("_")[-1]),
        ),
    )


def _infer_shape(
    profiles: list[ColumnProfile],
    *,
    time_profile: ColumnProfile | None,
    category_profile: ColumnProfile | None,
    numeric_profiles: list[ColumnProfile],
) -> tuple[TableShape, float, set[str], list[InterpretationAlternative]]:
    numeric = [
        profile
        for profile in numeric_profiles
        if time_profile is None or profile.column_id != time_profile.column_id
    ]
    if time_profile is None:
        if category_profile is not None and len(numeric) == 1:
            return "static_categorical", 0.88, {numeric[0].column_id}, []
        return "unknown", 0.25, set(), []
    if not numeric:
        return "unknown", 0.25, set(), []
    if category_profile is not None and category_profile.repeated_category_ratio >= 0.2:
        return "long_time_series", 0.9, {numeric[0].column_id}, []
    if len(numeric) == 1:
        return "simple_time_series", 0.96, {numeric[0].column_id}, []

    semantic = {
        profile.column_id: _semantic_metric_role(profile.name) for profile in numeric
    }
    ohlc_count = sum(
        role in {"open", "high", "low", "close", "adjusted_close", "price"}
        for role in semantic.values()
    )
    if ohlc_count >= 3:
        preferred = _preferred_financial_metric(numeric, semantic)
        alternatives = [
            InterpretationAlternative(
                field="values",
                value=profile.column_id,
                label=profile.name,
                confidence=0.76,
                reason="Available numeric metric in the same financial table.",
            )
            for profile in numeric
            if profile.column_id != preferred.column_id
        ]
        return "ohlc_time_series", 0.93, {preferred.column_id}, alternatives

    named_metrics = [
        profile for profile in numeric if _MULTI_METRIC_HINT.search(profile.name)
    ]
    if len(named_metrics) >= 2:
        alternatives = [
            InterpretationAlternative(
                field="values",
                value=profile.column_id,
                label=profile.name,
                confidence=0.7,
                reason=(
                    "This is another compatible metric; user intent is not "
                    "knowable from structure alone."
                ),
            )
            for profile in numeric[1:]
        ]
        return "multi_metric_time_series", 0.72, {numeric[0].column_id}, alternatives
    return "wide_time_series", 0.9, {profile.column_id for profile in numeric}, []


def _semantic_metric_role(name: str) -> str:
    normalized = re.sub(r"\s+", " ", name.strip().casefold())
    return _OHLC_ROLES.get(normalized, "measure")


def _preferred_financial_metric(
    profiles: list[ColumnProfile], roles: dict[str, str]
) -> ColumnProfile:
    priority = [
        "adjusted_close",
        "close",
        "price",
        "open",
        "high",
        "low",
        "volume",
        "change",
    ]
    return min(
        profiles,
        key=lambda profile: (
            priority.index(roles[profile.column_id])
            if roles[profile.column_id] in priority
            else len(priority),
            profile.column_id,
        ),
    )


def _value_interpretation(
    dataset: Dataset, profile: ColumnProfile, *, selected: bool
) -> ValueInterpretation:
    unit, currency, confidence, reasons = _infer_unit(dataset, profile)
    role = _semantic_metric_role(profile.name)
    return ValueInterpretation(
        column_id=profile.column_id,
        column=profile.name,
        semantic_role=role,
        unit=unit,
        currency_code=currency,
        confidence=confidence,
        confidence_state=_confidence_state(confidence),
        selected=selected,
        reasons=reasons,
    )


def _infer_unit(
    dataset: Dataset, profile: ColumnProfile
) -> tuple[str, str | None, float, list[str]]:
    column = next(item for item in dataset.columns if item.id == profile.column_id)
    raws = [row.values[column.id].raw or "" for row in dataset.rows]
    normalized = [parse_numeric_value(raw) for raw in raws]
    currencies = Counter(
        item.currency_code for item in normalized if item and item.currency_code
    )
    if profile.percent_ratio >= 0.8 or _PERCENT_HINT.search(profile.name):
        confidence = 0.98 if profile.percent_ratio >= 0.8 else 0.84
        return (
            "percent",
            None,
            confidence,
            ["Percent formatting or header semantics are consistent."],
        )
    if profile.currency_ratio >= 0.8 or _CURRENCY_HINT.search(profile.name):
        currency = currencies.most_common(1)[0][0] if currencies else None
        confidence = 0.94 if currency is not None else 0.68
        return (
            "currency",
            currency,
            confidence,
            ["Currency formatting or header metadata was detected."],
        )
    if _PROBABILITY_HINT.search(profile.name):
        return (
            "probability",
            None,
            0.94,
            ["The header explicitly describes probability values."],
        )
    if _COUNT_HINT.search(profile.name) and profile.integer_like_ratio >= 0.8:
        return (
            "count",
            None,
            0.88,
            ["Integer-like values and the header suggest counts."],
        )
    values = [item.value for item in normalized if item is not None]
    if values and all(0.0 <= value <= 1.0 for value in values):
        return (
            "probability",
            None,
            0.6,
            ["Values fit 0..1, but no semantic probability hint is present."],
        )
    return (
        "number",
        None,
        0.82,
        ["The values are numeric and no stronger unit evidence is present."],
    )


def _time_interpretation(
    dataset: Dataset,
    profile: ColumnProfile,
    confidence: float,
    reasons: list[str],
) -> TimeInterpretation:
    values = [
        str(cell.value)
        for row in dataset.rows
        if (cell := row.values[profile.column_id]).state == "valid"
        and isinstance(cell.value, str)
    ]
    parsed = []
    for value in values:
        try:
            parsed.append(datetime.fromisoformat(value.replace("Z", "+00:00")))
        except ValueError:
            continue
    parsed.sort()
    return TimeInterpretation(
        column_id=profile.column_id,
        column=profile.name,
        confidence=confidence,
        confidence_state=_confidence_state(confidence),
        parsed_start=parsed[0].isoformat().replace("+00:00", "Z") if parsed else None,
        parsed_end=parsed[-1].isoformat().replace("+00:00", "Z") if parsed else None,
        frequency=_frequency(parsed),
        reasons=reasons,
    )


def _frequency(values: list[datetime]) -> str | None:
    if len(values) < 2:
        return None
    gaps = [
        (right - left).total_seconds()
        for left, right in zip(values, values[1:], strict=False)
        if right > left
    ]
    if not gaps:
        return None
    typical = median(gaps)
    if max(gaps) > min(gaps) * 2.5:
        return "irregular"
    day = 86_400
    if typical < 3_600:
        return "minute"
    if typical < day:
        return "hourly"
    if typical < day * 2:
        return "daily"
    if typical < day * 10:
        return "weekly"
    if typical < day * 45:
        return "monthly"
    if typical < day * 120:
        return "quarterly"
    return "yearly"


def _preview_rows(dataset: Dataset) -> list[dict[str, object | None]]:
    return [
        {column.name: row.values[column.id].value for column in dataset.columns}
        for row in dataset.rows[:5]
    ]


def _semantic_hints(name: str) -> list[str]:
    hints: list[str] = []
    if _TIME_HINT.search(name):
        hints.append("time")
    if _CATEGORY_HINT.search(name):
        hints.append("category")
    role = _semantic_metric_role(name)
    if role != "measure":
        hints.append(role)
    if _PERCENT_HINT.search(name):
        hints.append("percent")
    if _PROBABILITY_HINT.search(name):
        hints.append("probability")
    if _CURRENCY_HINT.search(name):
        hints.append("currency")
    if _COUNT_HINT.search(name):
        hints.append("count")
    return sorted(set(hints))


def _monotonicity(values: list[float]) -> Monotonicity:
    if len(values) < 2:
        return "none"
    if all(
        math.isclose(left, right)
        for left, right in zip(values, values[1:], strict=False)
    ):
        return "constant"
    if all(left <= right for left, right in zip(values, values[1:], strict=False)):
        return "ascending"
    if all(left >= right for left, right in zip(values, values[1:], strict=False)):
        return "descending"
    return "none"


def _confidence_state(confidence: float) -> ConfidenceState:
    if confidence >= HIGH_CONFIDENCE:
        return "high"
    if confidence >= MEDIUM_CONFIDENCE:
        return "needs_confirmation"
    return "ambiguous"
