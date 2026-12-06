"""Local tabular importers that convert source files into Dataset contracts."""

import csv
import hashlib
import io
import math
import re
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from datareel.dataset import (
    Cell,
    Column,
    DataQualityFinding,
    DataRow,
    Dataset,
    Interpretation,
    PrimitiveType,
    SourceMetadata,
)

_INTEGER_PATTERN = re.compile(r"[+-]?(?:0|[1-9][0-9]*)$")
_FLOAT_PATTERN = re.compile(
    r"[+-]?(?:(?:[0-9]+\.[0-9]*)|(?:[0-9]*\.[0-9]+)|(?:[0-9]+[eE][+-]?[0-9]+)|(?:[0-9]+\.[0-9]*[eE][+-]?[0-9]+)|(?:[0-9]*\.[0-9]+[eE][+-]?[0-9]+))$"
)
_MISSING_TOKENS = {"", "-", "n/a", "na", "null", ".", ".."}
_CURRENCY_SYMBOLS = {"$": "USD", "€": "EUR", "£": "GBP", "¥": "JPY"}
_MAGNITUDE_SUFFIXES = {
    "k": 1_000.0,
    "m": 1_000_000.0,
    "b": 1_000_000_000.0,
    "t": 1_000_000_000_000.0,
}
_HEADER_HINTS = {
    "date",
    "datetime",
    "timestamp",
    "time",
    "day",
    "month",
    "year",
    "observation_date",
    "value",
    "price",
    "close",
    "adj close",
    "open",
    "high",
    "low",
    "volume",
    "vol",
    "change",
    "category",
    "name",
    "country",
    "company",
    "region",
    "product",
    "series",
    "amount",
    "revenue",
    "population",
    "count",
    "rate",
    "index",
    "score",
}


class CsvImportError(ValueError):
    """Base error for local CSV import failures."""


class CsvFileNotFoundError(CsvImportError):
    """Raised when a requested CSV file does not exist."""


class EmptyCsvError(CsvImportError):
    """Raised when a CSV file has no content."""


class MalformedCsvError(CsvImportError):
    """Raised when CSV syntax or row widths are invalid."""


class DuplicateHeaderError(CsvImportError):
    """Raised when a CSV contains duplicate column names."""


class PastedTableError(ValueError):
    """Raised when pasted delimited text cannot be imported."""


@dataclass(frozen=True)
class TableParseOptions:
    """Optional explicit parsing choices used when automatic detection is ambiguous."""

    delimiter: str | None = None
    header_row: int | None = None
    date_format: Literal["mdy", "dmy"] | None = None


@dataclass(frozen=True)
class NormalizedNumber:
    """A numeric value plus formatting evidence retained for interpretation."""

    value: float
    is_percent: bool = False
    currency_code: str | None = None
    magnitude_suffix: str | None = None


@dataclass(frozen=True)
class _InferredColumn:
    primitive_type: PrimitiveType
    values: list[str | int | float | bool | None]
    states: list[Literal["valid", "missing", "invalid"]]
    findings: list[DataQualityFinding]


def import_csv(path: Path, *, options: TableParseOptions | None = None) -> Dataset:
    """Read a UTF-8 CSV file into a source-neutral Dataset.

    The importer preserves raw headers and cell values. It only converts a
    column when every non-empty cell has one unambiguous canonical type.
    """

    contents, encoding = _read_csv_text(path)
    resolved_options = options or TableParseOptions()
    delimiter, rows, delimiter_finding, delimiter_confidence = _detect_delimiter(
        contents,
        error_type=MalformedCsvError,
        source_description="uploaded table",
        explicit_delimiter=resolved_options.delimiter,
    )
    header_row, header_confidence = _detect_header_row(
        rows, explicit_header_row=resolved_options.header_row
    )
    raw_headers, raw_data_rows, structural_findings, structural_attributes = (
        _resolve_stacked_time_series_headers(
            rows[header_row],
            rows[header_row + 1 :],
            header_row=header_row,
        )
    )
    headers, source_headers, header_findings = _normalize_headers(raw_headers)
    headers, source_headers, data_rows, width_findings = _normalize_pasted_rows(
        headers, source_headers, raw_data_rows
    )
    findings = [*structural_findings, *header_findings, *width_findings]
    if delimiter_finding is not None:
        findings.append(delimiter_finding)
    return _build_dataset(
        contents=contents,
        headers=headers,
        source_headers=source_headers,
        data_rows=data_rows,
        dataset_id_prefix="csv",
        title=path.stem,
        source_type="csv",
        source_name=path.name,
        locator=str(path),
        delimiter=delimiter,
        delimiter_confidence=delimiter_confidence,
        header_row=header_row,
        header_confidence=header_confidence,
        date_format=resolved_options.date_format,
        additional_findings=findings,
        additional_source_attributes={**structural_attributes, "encoding": encoding},
    )


def parse_pasted_table(
    text: str,
    *,
    title: str = "Pasted table",
    options: TableParseOptions | None = None,
) -> Dataset:
    """Parse pasted tabular text into a source-neutral Dataset.

    Tab, comma, and semicolon separators are considered. Original cell text is
    preserved, including cells from rows that contain more values than headers.
    """

    if not text.strip():
        raise PastedTableError("Pasted table is empty.")

    resolved_options = options or TableParseOptions()
    delimiter, rows, delimiter_finding, delimiter_confidence = _detect_delimiter(
        text,
        error_type=PastedTableError,
        source_description="pasted table",
        explicit_delimiter=resolved_options.delimiter,
    )
    header_row, header_confidence = _detect_header_row(
        rows, explicit_header_row=resolved_options.header_row
    )
    raw_headers, raw_data_rows, structural_findings, structural_attributes = (
        _resolve_stacked_time_series_headers(
            rows[header_row],
            rows[header_row + 1 :],
            header_row=header_row,
        )
    )
    headers, source_headers, header_findings = _normalize_headers(raw_headers)
    headers, source_headers, data_rows, width_findings = _normalize_pasted_rows(
        headers, source_headers, raw_data_rows
    )

    findings = [*structural_findings, *header_findings, *width_findings]
    if delimiter_finding is not None:
        findings.append(delimiter_finding)

    return _build_dataset(
        contents=text,
        headers=headers,
        source_headers=source_headers,
        data_rows=data_rows,
        dataset_id_prefix="pasted_table",
        title=title,
        source_type="pasted_table",
        source_name=title,
        locator=None,
        delimiter=delimiter,
        delimiter_confidence=delimiter_confidence,
        header_row=header_row,
        header_confidence=header_confidence,
        date_format=resolved_options.date_format,
        additional_findings=findings,
        additional_source_attributes=structural_attributes,
    )


def _build_dataset(
    *,
    contents: str,
    headers: list[str],
    source_headers: list[str],
    data_rows: list[list[str]],
    dataset_id_prefix: str,
    title: str,
    source_type: Literal["csv", "pasted_table"],
    source_name: str,
    locator: str | None,
    delimiter: str,
    delimiter_confidence: float,
    header_row: int,
    header_confidence: float,
    date_format: Literal["mdy", "dmy"] | None,
    additional_findings: list[DataQualityFinding] | None = None,
    additional_source_attributes: dict[str, object] | None = None,
) -> Dataset:
    column_ids = [f"column_{index + 1}" for index in range(len(headers))]
    raw_values_by_column = [
        [row[index] for row in data_rows] for index in range(len(headers))
    ]

    inferred_columns = [
        _infer_column(column_id, header, values, date_format=date_format)
        for column_id, header, values in zip(
            column_ids, headers, raw_values_by_column, strict=True
        )
    ]
    columns = [
        Column(
            id=column_id,
            name=header,
            source_name=source_header,
            primitive_type=inferred.primitive_type,
            nullable=any(is_missing_token(value) for value in raw_values),
            interpretation=Interpretation(status="inferred"),
        )
        for column_id, header, source_header, raw_values, inferred in zip(
            column_ids,
            headers,
            source_headers,
            raw_values_by_column,
            inferred_columns,
            strict=True,
        )
    ]
    quality_findings = list(additional_findings or [])
    quality_findings.extend(
        finding for inferred in inferred_columns for finding in inferred.findings
    )
    imported_rows = _build_rows(data_rows, column_ids, inferred_columns)

    if not imported_rows:
        quality_findings.append(
            DataQualityFinding(
                id="empty-dataset",
                type="empty_dataset",
                severity="error",
                message="Delimited text contains headers but no data rows.",
            )
        )

    snapshot_hash = hashlib.sha256(contents.encode("utf-8")).hexdigest()
    return Dataset(
        dataset_id=f"{dataset_id_prefix}:{snapshot_hash}",
        title=title,
        source=SourceMetadata(
            type=source_type,
            name=source_name,
            locator=locator,
            snapshot_ref=locator,
            snapshot_hash=snapshot_hash,
            attributes={
                "delimiter": delimiter,
                "has_header": True,
                "delimiter_confidence": delimiter_confidence,
                "header_row": header_row,
                "header_confidence": header_confidence,
                "ignored_preamble_rows": header_row,
                "date_format": date_format,
                **({"encoding": "utf-8"} if source_type == "csv" else {}),
                **(additional_source_attributes or {}),
            },
        ),
        columns=columns,
        rows=imported_rows,
        quality_findings=quality_findings,
    )


def decode_table_bytes(contents: bytes) -> tuple[str, str]:
    """Decode UTF-8 or BOM-identified Unicode, without guessing legacy encodings."""
    encoding = "utf-8-sig"
    if contents.startswith((b"\xff\xfe\x00\x00", b"\x00\x00\xfe\xff")):
        encoding = "utf-32"
    elif contents.startswith((b"\xff\xfe", b"\xfe\xff")):
        encoding = "utf-16"
    text = contents.decode(encoding)
    if encoding in {"utf-16", "utf-32"} and not text:
        raise UnicodeDecodeError(
            encoding, contents, 0, len(contents), "Unicode marker has no text"
        )
    return text, encoding.removesuffix("-sig")


def _read_csv_text(path: Path) -> tuple[str, str]:
    if not path.is_file():
        raise CsvFileNotFoundError("The selected table file does not exist.")

    try:
        contents, encoding = decode_table_bytes(path.read_bytes())
    except UnicodeDecodeError as exc:
        raise CsvImportError("Save the table as UTF-8 or BOM-marked Unicode.") from exc
    except OSError as exc:
        raise CsvImportError("Could not read the selected table file.") from exc

    if not contents.strip():
        raise EmptyCsvError("The selected table file is empty.")
    return contents, encoding


def _parse_delimited_text(
    contents: str,
    *,
    delimiter: str,
    error_type: type[ValueError],
    source_description: str,
) -> list[list[str]]:
    try:
        rows = list(csv.reader(io.StringIO(contents), delimiter=delimiter, strict=True))
    except csv.Error as exc:
        raise error_type(
            "Malformed CSV quoting. Check the delimiter and "
            "that quoted cells are closed correctly."
        ) from exc

    rows = [row for row in rows if any(cell.strip() for cell in row)]
    if not rows:
        raise error_type(f"{source_description} is empty.")
    return rows


def _detect_delimiter(
    text: str,
    *,
    error_type: type[ValueError],
    source_description: str,
    explicit_delimiter: str | None = None,
) -> tuple[str, list[list[str]], DataQualityFinding | None, float]:
    nested = _decode_nested_table(text, explicit_delimiter)
    if nested is not None:
        delimiter, rows = nested
        return delimiter, rows, DataQualityFinding(
            id="decoded-outer-csv-layer", type="mixed_format", severity="info",
            message="Decoded an extra CSV quoting layer around each table row.",
            evidence={"delimiter": _display_delimiter(delimiter), "rows": len(rows)},
        ), 0.99
    if explicit_delimiter is not None:
        delimiter = _normalize_delimiter(explicit_delimiter)
        return (
            delimiter,
            _parse_with_delimiter(
                text,
                delimiter,
                error_type=error_type,
                source_description=source_description,
            ),
            None,
            1.0,
        )

    candidates: list[tuple[float, int, str, list[list[str]]]] = []
    for priority, delimiter in enumerate(("\t", ";", "|", ",")):
        try:
            rows = _parse_delimited_text(
                text,
                delimiter=delimiter,
                error_type=error_type,
                source_description=source_description,
            )
        except ValueError:
            continue
        widths = [len(row) for row in rows]
        useful_widths = [width for width in widths if width >= 2]
        if not useful_widths:
            continue
        mode_width = max(set(useful_widths), key=useful_widths.count)
        consistency = sum(width == mode_width for width in widths) / len(rows)
        score = consistency * 4.0 + min(mode_width, 12) * 0.08
        if delimiter == "\t" and "\t" in text:
            score += 0.8
        candidates.append((score, priority, delimiter, rows))

    whitespace_rows = _parse_repeated_whitespace(text)
    if whitespace_rows is not None:
        widths = [len(row) for row in whitespace_rows]
        consistency = max(widths.count(width) for width in set(widths)) / len(widths)
        candidates.append((consistency * 3.5, 10, "whitespace", whitespace_rows))

    if not candidates:
        single = _parse_delimited_text(
            text, delimiter=",", error_type=error_type,
            source_description=source_description,
        )
        if len(single) >= 2 and all(len(row) == 1 for row in single):
            return ",", single, None, 0.6
        raise error_type(
            "Could not detect the table separator. Choose a comma, semicolon, "
            "tab or pipe delimiter and check the header row."
        )

    candidates.sort(key=lambda item: (-item[0], item[1]))
    best = candidates[0]
    margin = best[0] - candidates[1][0] if len(candidates) > 1 else best[0]
    confidence = max(0.45, min(0.99, 0.62 + margin * 0.18))
    finding = None
    if len(candidates) > 1 and margin < 0.35:
        finding = DataQualityFinding(
            id="ambiguous-delimiter",
            type="mixed_format",
            severity="warning",
            message=(
                "More than one delimiter produced a plausible table; "
                f"'{_display_delimiter(best[2])}' was selected."
            ),
            evidence={
                "selected_delimiter": _display_delimiter(best[2]),
                "candidate_delimiters": [
                    _display_delimiter(candidate[2]) for candidate in candidates[:3]
                ],
            },
            proposed_action="Confirm the delimiter in Change interpretation.",
        )
    return best[2], best[3], finding, confidence


def _decode_nested_table(
    text: str, explicit_delimiter: str | None,
) -> tuple[str, list[list[str]]] | None:
    """Decode one proven transport layer, never arbitrary quoted single cells."""
    lines = [line for line in text.lstrip("\ufeff").splitlines() if line.strip()]
    if len(lines) < 2 or not all(
        line.startswith('"') and line.endswith('"') for line in lines
    ):
        return None
    # Escaped header quotes distinguish this from ordinary one-column text.
    if '""' not in lines[0]:
        return None
    try:
        outer = list(csv.reader(lines, delimiter=",", strict=True))
    except csv.Error:
        return None
    if any(len(row) != 1 for row in outer):
        return None
    delimiters = (
        [_normalize_delimiter(explicit_delimiter)] if explicit_delimiter
        else [",", ";", "\t", "|"]
    )
    candidates = []
    for delimiter in delimiters:
        if delimiter == "whitespace":
            continue
        try:
            rows = [next(csv.reader([row[0]], delimiter=delimiter, strict=True))
                    for row in outer]
        except (csv.Error, StopIteration):
            continue
        width = len(rows[0])
        if width < 2 or any(len(row) != width for row in rows):
            continue
        if not any(cell.strip().casefold() in _HEADER_HINTS for cell in rows[0]):
            continue
        candidates.append((delimiter, rows))
    return candidates[0] if len(candidates) == 1 else None


def _parse_with_delimiter(
    text: str,
    delimiter: str,
    *,
    error_type: type[ValueError],
    source_description: str,
) -> list[list[str]]:
    if delimiter == "whitespace":
        rows = _parse_repeated_whitespace(text)
        if rows is None:
            raise error_type(
                f"Repeated whitespace is not unambiguous in {source_description}."
            )
        return rows
    return _parse_delimited_text(
        text,
        delimiter=delimiter,
        error_type=error_type,
        source_description=source_description,
    )


def _normalize_delimiter(value: str) -> str:
    aliases = {"tab": "\t", "comma": ",", "semicolon": ";", "pipe": "|"}
    delimiter = aliases.get(value.casefold(), value)
    if delimiter not in {"\t", ",", ";", "|", "whitespace"}:
        raise ValueError(f"Unsupported delimiter override: {value}")
    return delimiter


def _parse_repeated_whitespace(text: str) -> list[list[str]] | None:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if len(lines) < 2 or not all(re.search(r"\s{2,}", line) for line in lines):
        return None
    rows = [re.split(r"\s{2,}", line) for line in lines]
    widths = [len(row) for row in rows]
    if min(widths) < 2 or max(widths) != min(widths):
        return None
    return rows


def _detect_header_row(
    rows: list[list[str]], *, explicit_header_row: int | None
) -> tuple[int, float]:
    if explicit_header_row is not None:
        if explicit_header_row < 0 or explicit_header_row >= len(rows):
            raise ValueError("Header row override is outside the parsed table.")
        return explicit_header_row, 1.0
    if len(rows) >= 2 and all(len(row) == 1 for row in rows):
        return 0, 0.6

    candidates: list[tuple[float, int]] = []
    for index, row in enumerate(rows[: min(20, len(rows))]):
        width = len(row)
        if width < 2:
            continue
        following = rows[index + 1 : index + 7]
        if not following:
            continue
        width_ratio = sum(len(item) == width for item in following) / len(following)
        normalized = [cell.strip().casefold() for cell in row]
        text_ratio = sum(not _looks_like_data_value(cell) for cell in row) / width
        hint_ratio = (
            sum(
                cell in _HEADER_HINTS
                or any(token and token in cell for token in _HEADER_HINTS)
                for cell in normalized
            )
            / width
        )
        unique_ratio = len(set(normalized)) / width
        matching = [item for item in following if len(item) == width]
        following_data_ratio = sum(
            _looks_like_data_value(cell) for item in matching for cell in item
        ) / max(1, sum(len(item) for item in matching))
        score = (
            width_ratio * 0.4
            + text_ratio * 0.2
            + hint_ratio * 0.2
            + unique_ratio * 0.1
            + following_data_ratio * 0.1
        )
        candidates.append((score, index))
    if not candidates:
        raise ValueError("Could not identify a usable header row.")
    candidates.sort(key=lambda item: (-item[0], item[1]))
    best = candidates[0]
    margin = best[0] - candidates[1][0] if len(candidates) > 1 else best[0]
    return best[1], max(0.5, min(0.99, best[0] + margin * 0.25))


def _resolve_stacked_time_series_headers(
    raw_headers: list[str],
    rows_after_header: list[list[str]],
    *,
    header_row: int,
) -> tuple[
    list[str],
    list[list[str]],
    list[DataQualityFinding],
    dict[str, object],
]:
    """Resolve pandas-style column levels without treating them as observations.

    Multi-index table exports commonly place one or more column-metadata rows
    after the first header row, followed by a sparse row naming the datetime
    index. We only apply this interpretation when that sparse row is followed
    immediately by a run of dated rows containing numeric measures.
    """

    maximum_prefix = min(8, max(0, len(rows_after_header) - 2))
    index_row_offset: int | None = None
    for offset in range(maximum_prefix):
        candidate = rows_after_header[offset]
        if not _is_sparse_index_header(candidate):
            continue
        if not _starts_dated_numeric_observations(rows_after_header[offset + 1 :]):
            continue
        metadata_rows = rows_after_header[:offset]
        if not all(
            _is_stacked_header_metadata_row(row, len(raw_headers))
            for row in metadata_rows
        ):
            continue
        index_row_offset = offset
        break

    if index_row_offset is None:
        return list(raw_headers), rows_after_header, [], {}

    structural_rows = rows_after_header[: index_row_offset + 1]
    metadata_rows = structural_rows[:-1]
    index_name = structural_rows[-1][0].strip()
    resolved_headers = _flatten_stacked_headers(
        raw_headers,
        metadata_rows=metadata_rows,
        index_name=index_name,
    )
    data_rows = rows_after_header[index_row_offset + 1 :]
    data_start_line = header_row + len(structural_rows) + 2
    finding = DataQualityFinding(
        id="stacked-header-rows",
        type="mixed_format",
        severity="info",
        message=(
            f"Detected {len(structural_rows)} structural header row(s) before "
            "the observations; they were interpreted as column metadata."
        ),
        evidence={
            "original_header_rows": [list(raw_headers), *map(list, structural_rows)],
            "resolved_headers": resolved_headers,
            "data_start_line": data_start_line,
        },
    )
    attributes: dict[str, object] = {
        "structural_header_rows": len(structural_rows),
        "data_start_line": data_start_line,
        "original_header_rows": [list(raw_headers), *map(list, structural_rows)],
    }
    return resolved_headers, data_rows, [finding], attributes


def _is_sparse_index_header(row: list[str]) -> bool:
    populated = [index for index, value in enumerate(row) if value.strip()]
    if populated != [0]:
        return False
    value = row[0].strip()
    return bool(value) and not _looks_like_data_value(value)


def _starts_dated_numeric_observations(rows: list[list[str]]) -> bool:
    sample = rows[: min(3, len(rows))]
    if len(sample) < 2:
        return False
    return all(
        bool(row)
        and parse_datetime_value(row[0]) is not None
        and any(parse_numeric_value(value) is not None for value in row[1:])
        for row in sample
    )


def _is_stacked_header_metadata_row(row: list[str], expected_width: int) -> bool:
    if len(row) > expected_width or not row or not row[0].strip():
        return False
    populated = [value.strip() for value in row if value.strip()]
    return bool(populated) and all(
        not _looks_like_data_value(value) for value in populated
    )


def _flatten_stacked_headers(
    raw_headers: list[str],
    *,
    metadata_rows: list[list[str]],
    index_name: str,
) -> list[str]:
    primary = [value.strip() for value in raw_headers]
    if not primary:
        return primary
    primary[0] = index_name
    if not metadata_rows:
        return primary

    source_counts = Counter(value.casefold() for value in primary[1:] if value)
    metadata_values = {
        value.strip().casefold()
        for row in metadata_rows
        for value in row[1:]
        if value.strip()
    }
    distinguish_series = len(metadata_values) > 1
    for column_index in range(1, len(primary)):
        base = primary[column_index]
        components = [
            row[column_index].strip()
            for row in metadata_rows
            if column_index < len(row) and row[column_index].strip()
        ]
        if not components:
            continue
        if source_counts.get(base.casefold(), 0) <= 1 and not distinguish_series:
            continue
        unique_components = list(dict.fromkeys(components))
        primary[column_index] = " / ".join([base, *unique_components])
    return primary


def _looks_like_data_value(value: str) -> bool:
    normalized = value.strip()
    return (
        is_missing_token(normalized)
        or parse_numeric_value(normalized) is not None
        or parse_datetime_value(normalized) is not None
        or _parse_boolean(normalized) is not None
    )


def _display_delimiter(delimiter: str) -> str:
    names = {"\t": "tab", ",": "comma", ";": "semicolon", "|": "pipe"}
    return names.get(delimiter, delimiter)


def _normalize_headers(
    raw_headers: list[str],
) -> tuple[list[str], list[str], list[DataQualityFinding]]:
    source_headers = [header.strip() for header in raw_headers]
    if source_headers:
        source_headers[0] = source_headers[0].lstrip("\ufeff")
    while source_headers and not source_headers[-1]:
        source_headers.pop()
    if not source_headers:
        raise MalformedCsvError("The detected header row is empty.")

    names: list[str] = []
    counts: dict[str, int] = {}
    findings: list[DataQualityFinding] = []
    for index, source_name in enumerate(source_headers, start=1):
        base = source_name or f"Column {index}"
        key = base.casefold()
        counts[key] = counts.get(key, 0) + 1
        name = base if counts[key] == 1 else f"{base} ({counts[key]})"
        names.append(name)
    duplicates = sorted(
        {name for name in source_headers if name and source_headers.count(name) > 1}
    )
    if duplicates:
        findings.append(
            DataQualityFinding(
                id="duplicate-headers",
                type="mixed_format",
                severity="warning",
                message=(
                    "Duplicate headers were given stable display suffixes: "
                    + ", ".join(duplicates)
                    + "."
                ),
                evidence={"source_headers": source_headers, "resolved_headers": names},
                proposed_action="Confirm which duplicate column should be used.",
            )
        )
    if any(not name for name in source_headers):
        findings.append(
            DataQualityFinding(
                id="empty-headers",
                type="mixed_format",
                severity="warning",
                message="Empty headers were assigned stable generated names.",
                evidence={"resolved_headers": names},
            )
        )
    return names, source_headers, findings


def _normalize_pasted_rows(
    headers: list[str], source_headers: list[str], data_rows: list[list[str]]
) -> tuple[list[str], list[str], list[list[str]], list[DataQualityFinding]]:
    while data_rows and all(not cell.strip() for cell in data_rows[-1]):
        data_rows.pop()
    for row in data_rows:
        while len(row) > len(headers) and not row[-1].strip():
            row.pop()
    widest_row = max((len(row) for row in data_rows), default=len(headers))
    normalized_headers = list(headers)
    normalized_source_headers = list(source_headers)
    while len(normalized_headers) < widest_row:
        generated = _extra_header_name(normalized_headers)
        normalized_headers.append(generated)
        normalized_source_headers.append("")

    expected_width = len(headers)
    irregular_row_ids = [
        f"row_{index:06d}"
        for index, row in enumerate(data_rows, start=1)
        if len(row) != expected_width
    ]
    normalized_rows = []
    for row in data_rows:
        trimmed = list(row)
        normalized_rows.append(
            trimmed + [""] * (len(normalized_headers) - len(trimmed))
        )
    findings: list[DataQualityFinding] = []
    if irregular_row_ids:
        findings.append(
            DataQualityFinding(
                id="inconsistent-row-width",
                type="mixed_format",
                severity="warning",
                message=(
                    "Delimited rows have inconsistent column counts; missing cells "
                    "were recorded explicitly and extra cells were preserved in "
                    "generated columns."
                ),
                row_ids=irregular_row_ids,
                evidence={
                    "header_width": expected_width,
                    "widest_row_width": widest_row,
                    "generated_columns": normalized_headers[expected_width:],
                },
            )
        )
    return normalized_headers, normalized_source_headers, normalized_rows, findings


def _extra_header_name(headers: list[str]) -> str:
    index = 1
    while True:
        candidate = f"__extra_column_{index}"
        if candidate not in headers:
            return candidate
        index += 1


def _infer_column(
    column_id: str,
    header: str,
    raw_values: list[str],
    *,
    date_format: Literal["mdy", "dmy"] | None,
) -> _InferredColumn:
    non_empty_values = [value for value in raw_values if not is_missing_token(value)]
    missing_row_ids = [
        f"row_{index + 1:06d}"
        for index, value in enumerate(raw_values)
        if is_missing_token(value)
    ]
    findings = _missing_value_findings(column_id, header, missing_row_ids)

    if not non_empty_values:
        return _InferredColumn(
            "string",
            [None for _ in raw_values],
            ["missing" for _ in raw_values],
            findings,
        )

    effective_date_format = date_format or _infer_numeric_date_format(non_empty_values)
    datetime_values = [
        parse_datetime_value(value, date_format=effective_date_format)
        for value in non_empty_values
    ]
    datetime_ratio = sum(value is not None for value in datetime_values) / len(
        non_empty_values
    )
    ambiguous_dates = [
        value
        for value in non_empty_values
        if _is_ambiguous_numeric_date(value) and effective_date_format is None
    ]
    if ambiguous_dates:
        findings.append(
            DataQualityFinding(
                id=f"ambiguous-date-{column_id}",
                type="invalid_datetime",
                severity="warning",
                message=(
                    f"Column '{header}' contains dates whose day/month order is "
                    "ambiguous. Choose MDY or DMY before continuing."
                ),
                column_ids=[column_id],
                evidence={
                    "count": len(ambiguous_dates),
                    "examples": ambiguous_dates[:5],
                },
                proposed_action="Choose the date format in Change interpretation.",
            )
        )
    if datetime_ratio >= 0.8 and not ambiguous_dates:
        return _build_inferred_column(
            "datetime",
            raw_values,
            lambda value: parse_datetime_value(
                value, date_format=effective_date_format
            ),
            findings,
            column_id=column_id,
            header=header,
        )

    boolean_values = [_parse_boolean(value.strip()) for value in non_empty_values]
    if all(value is not None for value in boolean_values):
        return _build_inferred_column(
            "boolean",
            raw_values,
            lambda value: _parse_boolean(value.strip()),
            findings,
            column_id=column_id,
            header=header,
        )

    decimal_separator = _infer_numeric_decimal_separator(non_empty_values)
    numeric_values = [
        parse_numeric_value(value, decimal_separator=decimal_separator)
        for value in non_empty_values
    ]
    numeric_ratio = sum(value is not None for value in numeric_values) / len(
        non_empty_values
    )
    if numeric_ratio >= 0.8:
        parsed = [value.value for value in numeric_values if value is not None]
        primitive_type: PrimitiveType = (
            "integer"
            if parsed and all(value.is_integer() for value in parsed)
            else "number"
        )
        return _build_inferred_column(
            primitive_type,
            raw_values,
            lambda value: (
                normalized.value
                if (
                    normalized := parse_numeric_value(
                        value, decimal_separator=decimal_separator
                    )
                )
                else None
            ),
            findings,
            column_id=column_id,
            header=header,
        )

    findings.extend(_inference_warnings(column_id, header, non_empty_values))
    return _InferredColumn(
        "string",
        [None if is_missing_token(value) else value for value in raw_values],
        ["missing" if is_missing_token(value) else "valid" for value in raw_values],
        findings,
    )


def _missing_value_findings(
    column_id: str, header: str, row_ids: list[str]
) -> list[DataQualityFinding]:
    if not row_ids:
        return []

    return [
        DataQualityFinding(
            id=f"missing-value-{column_id}",
            type="missing_value",
            severity="warning",
            message=f"Column '{header}' contains missing values.",
            column_ids=[column_id],
            row_ids=row_ids,
            evidence={"count": len(row_ids)},
        )
    ]


def _build_inferred_column(
    primitive_type: PrimitiveType,
    raw_values: list[str],
    parser: object,
    findings: list[DataQualityFinding],
    *,
    column_id: str,
    header: str,
) -> _InferredColumn:
    values: list[str | int | float | bool | None] = []
    states: list[Literal["valid", "missing", "invalid"]] = []
    invalid_rows: list[str] = []
    for index, raw in enumerate(raw_values, start=1):
        if is_missing_token(raw):
            values.append(None)
            states.append("missing")
            continue
        parsed = parser(raw)  # type: ignore[operator]
        if parsed is None:
            values.append(None)
            states.append("invalid")
            invalid_rows.append(f"row_{index:06d}")
        else:
            values.append(parsed)
            states.append("valid")
    if invalid_rows:
        finding_type = (
            "invalid_datetime" if primitive_type == "datetime" else "invalid_type"
        )
        findings.append(
            DataQualityFinding(
                id=f"invalid-{primitive_type}-{column_id}",
                type=finding_type,
                severity="warning",
                message=(
                    f"Column '{header}' contains {len(invalid_rows)} value(s) that "
                    f"could not be parsed as {primitive_type}."
                ),
                column_ids=[column_id],
                row_ids=invalid_rows,
                evidence={"count": len(invalid_rows)},
                proposed_action="Review or explicitly transform the invalid cells.",
            )
        )
    return _InferredColumn(primitive_type, values, states, findings)


def parse_datetime_value(
    value: str, *, date_format: Literal["mdy", "dmy"] | None = None
) -> str | None:
    """Return one canonical UTC ISO value when a date is deterministic."""
    normalized = value.strip()
    try:
        timestamp = datetime.fromisoformat(normalized.replace("Z", "+00:00"))
    except ValueError:
        timestamp = _parse_common_datetime(normalized, date_format=date_format)
    if timestamp is None:
        return None
    # Imported timezone-less values have an explicit deterministic local-import
    # policy: interpret them in UTC rather than rejecting otherwise usable data.
    if timestamp.tzinfo is None or timestamp.utcoffset() is None:
        timestamp = timestamp.replace(tzinfo=UTC)
    return timestamp.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _parse_common_datetime(
    value: str, *, date_format: Literal["mdy", "dmy"] | None
) -> datetime | None:
    """Parse common deterministic calendar forms; reject ambiguous numeric dates."""
    for pattern in (
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M",
        "%Y-%m-%d",
        "%d.%m.%Y %H:%M",
        "%d.%m.%Y",
        "%b %d, %Y",
        "%B %d, %Y",
        "%d %b %Y",
        "%d %B %Y",
        "%B %d %Y",
        "%b %Y",
        "%B %Y",
        "%Y-%m",
        "%Y",
    ):
        try:
            return datetime.strptime(value, pattern)
        except ValueError:
            continue
    if re.fullmatch(r"\d{2}/\d{2}/\d{4}", value):
        first, second, year = (int(part) for part in value.split("/"))
        if date_format == "dmy":
            try:
                return datetime(year, second, first)
            except ValueError:
                return None
        if date_format == "mdy":
            try:
                return datetime(year, first, second)
            except ValueError:
                return None
        if first > 12 and second <= 12:
            return datetime(year, second, first)
        if second > 12 and first <= 12:
            return datetime(year, first, second)
    return None


def _is_ambiguous_numeric_date(value: str) -> bool:
    if not re.fullmatch(r"\d{1,2}/\d{1,2}/\d{4}", value.strip()):
        return False
    first, second, _ = (int(part) for part in value.strip().split("/"))
    return 1 <= first <= 12 and 1 <= second <= 12


def _infer_numeric_date_format(
    values: list[str],
) -> Literal["mdy", "dmy"] | None:
    evidence: set[Literal["mdy", "dmy"]] = set()
    for value in values:
        if not re.fullmatch(r"\d{1,2}/\d{1,2}/\d{4}", value.strip()):
            continue
        first, second, _ = (int(part) for part in value.strip().split("/"))
        if first > 12 and second <= 12:
            evidence.add("dmy")
        elif second > 12 and first <= 12:
            evidence.add("mdy")
    return next(iter(evidence)) if len(evidence) == 1 else None


def _parse_boolean(value: str) -> bool | None:
    normalized_value = value.casefold()
    if normalized_value == "true":
        return True
    if normalized_value == "false":
        return False
    return None


def _parse_integer(value: str) -> int | None:
    if not _INTEGER_PATTERN.fullmatch(value):
        return None
    return int(value)


def _parse_float(value: str) -> float | None:
    if not _FLOAT_PATTERN.fullmatch(value):
        return None
    parsed = float(value)
    return parsed if math.isfinite(parsed) else None


def is_missing_token(value: str) -> bool:
    """Return whether a raw table cell explicitly represents missing data."""
    return value.strip().casefold() in _MISSING_TOKENS


def parse_numeric_value(
    value: str, *, decimal_separator: Literal[".", ","] | None = None
) -> NormalizedNumber | None:
    """Parse one common real-world numeric token without changing its raw text."""
    normalized = value.strip().replace("\u00a0", " ").replace("\u202f", " ")
    if is_missing_token(normalized):
        return None
    unsigned = normalized.removeprefix("+").removeprefix("-")
    if len(unsigned) > 1 and unsigned.startswith("0") and unsigned.isdigit():
        return None

    negative_parentheses = normalized.startswith("(") and normalized.endswith(")")
    if negative_parentheses:
        normalized = normalized[1:-1].strip()

    is_percent = normalized.endswith("%")
    if is_percent:
        normalized = normalized[:-1].strip()

    currency_code: str | None = None
    for symbol, code in _CURRENCY_SYMBOLS.items():
        if normalized.startswith(symbol):
            currency_code = code
            normalized = normalized[len(symbol) :].strip()
            break
    currency_match = re.match(
        r"^(USD|EUR|GBP|JPY|CHF|CAD|AUD|CNY|INR)\s*", normalized, re.I
    )
    if currency_match:
        currency_code = currency_match.group(1).upper()
        normalized = normalized[currency_match.end() :].strip()

    magnitude_suffix: str | None = None
    suffix_match = re.search(r"([KMBT])$", normalized, re.I)
    if suffix_match:
        magnitude_suffix = suffix_match.group(1).upper()
        normalized = normalized[: suffix_match.start()].strip()

    normalized = re.sub(r"(?<=\d)\s+(?=\d)", "", normalized)
    canonical = _canonical_numeric_token(
        normalized, decimal_separator=decimal_separator
    )
    if canonical is None:
        return None
    try:
        parsed = float(canonical)
    except ValueError:
        return None
    if negative_parentheses:
        parsed = -parsed
    if magnitude_suffix is not None:
        parsed *= _MAGNITUDE_SUFFIXES[magnitude_suffix.casefold()]
    if not math.isfinite(parsed):
        return None
    return NormalizedNumber(
        value=parsed,
        is_percent=is_percent,
        currency_code=currency_code,
        magnitude_suffix=magnitude_suffix,
    )


def _canonical_numeric_token(
    value: str, *, decimal_separator: Literal[".", ","] | None
) -> str | None:
    if _INTEGER_PATTERN.fullmatch(value):
        return value
    if _FLOAT_PATTERN.fullmatch(value) and decimal_separator in {None, "."}:
        return value
    if not re.fullmatch(r"[+-]?[0-9][0-9.,]*", value):
        return None
    sign = ""
    body = value
    if body[0] in "+-":
        sign, body = body[0], body[1:]
    if "," in body and "." in body:
        decimal = "," if body.rfind(",") > body.rfind(".") else "."
        grouping = "." if decimal == "," else ","
        whole, fraction = body.rsplit(decimal, 1)
        if not fraction.isdigit() or not _valid_grouped_integer(whole, grouping):
            return None
        return f"{sign}{whole.replace(grouping, '')}.{fraction}"
    separator = "," if "," in body else "." if "." in body else None
    if separator is None:
        return sign + body
    parts = body.split(separator)
    if len(parts) > 2:
        valid_groups = parts[0].isdigit() and all(
            len(part) == 3 and part.isdigit() for part in parts[1:]
        )
        if not valid_groups:
            return None
        return sign + "".join(parts)
    whole, fraction = parts
    if not whole.isdigit() or not fraction.isdigit():
        return None
    if decimal_separator is not None:
        if separator == decimal_separator:
            return f"{sign}{whole}.{fraction}"
        if len(fraction) == 3:
            return sign + whole + fraction
        return None
    if separator == "," and len(fraction) == 3 and len(whole) <= 3:
        return sign + whole + fraction
    return f"{sign}{whole}.{fraction}"


def _infer_numeric_decimal_separator(
    values: list[str],
) -> Literal[".", ","] | None:
    votes: list[Literal[".", ","]] = []
    for raw in values:
        value = raw.strip().rstrip("%").rstrip("KMBTkmbt").strip()
        value = value.lstrip("$€£¥").strip()
        if "," in value and "." in value:
            votes.append("," if value.rfind(",") > value.rfind(".") else ".")
        elif "," in value:
            fraction = value.rsplit(",", 1)[1]
            if len(fraction) in {1, 2}:
                votes.append(",")
        elif "." in value:
            fraction = value.rsplit(".", 1)[1]
            if len(fraction) in {1, 2}:
                votes.append(".")
    if not votes:
        return None
    counts = Counter(votes)
    winner, count = counts.most_common(1)[0]
    return winner if count > len(votes) / 2 else None


def _valid_grouped_integer(value: str, separator: str) -> bool:
    parts = value.split(separator)
    return (
        bool(parts[0])
        and parts[0].isdigit()
        and all(len(part) == 3 and part.isdigit() for part in parts[1:])
    )


def _inference_warnings(
    column_id: str, header: str, values: list[str]
) -> list[DataQualityFinding]:
    parsed_type_counts = {
        "datetime": sum(parse_datetime_value(value) is not None for value in values),
        "boolean": sum(_parse_boolean(value) is not None for value in values),
        "number": sum(parse_numeric_value(value) is not None for value in values),
    }
    findings: list[DataQualityFinding] = []

    if any(count > 0 for count in parsed_type_counts.values()):
        findings.append(
            DataQualityFinding(
                id=f"mixed-type-{column_id}",
                type="mixed_type",
                severity="warning",
                message=(
                    f"Column '{header}' contains mixed or incomplete typed values and "
                    "was kept as string."
                ),
                column_ids=[column_id],
                evidence=parsed_type_counts,
            )
        )
    elif _contains_ambiguous_values(values):
        findings.append(
            DataQualityFinding(
                id=f"ambiguous-type-{column_id}",
                type="ambiguous_type",
                severity="warning",
                message=(
                    f"Column '{header}' contains ambiguous values and was kept as "
                    "string."
                ),
                column_ids=[column_id],
                evidence={"sample_values": values[:5]},
            )
        )

    return findings


def _contains_ambiguous_values(values: list[str]) -> bool:
    return any(
        _has_leading_zero_integer(value)
        or value.casefold() in {"yes", "no"}
        or _is_date_only(value)
        for value in values
    )


def _has_leading_zero_integer(value: str) -> bool:
    normalized_value = value.removeprefix("+").removeprefix("-")
    return (
        len(normalized_value) > 1
        and normalized_value.startswith("0")
        and normalized_value.isdigit()
    )


def _is_date_only(value: str) -> bool:
    try:
        datetime.strptime(value, "%Y-%m-%d")
    except ValueError:
        return False
    return True


def _build_rows(
    raw_rows: list[list[str]],
    column_ids: list[str],
    inferred_columns: list[_InferredColumn],
) -> list[DataRow]:
    rows: list[DataRow] = []
    for row_index, raw_row in enumerate(raw_rows, start=1):
        values = {
            column_id: Cell(
                raw=raw_value,
                value=inferred.values[row_index - 1],
                state=inferred.states[row_index - 1],
            )
            for column_id, raw_value, inferred in zip(
                column_ids, raw_row, inferred_columns, strict=True
            )
        }
        rows.append(DataRow(id=f"row_{row_index:06d}", values=values))
    return rows
