# Source-neutral data contract proposal

**Status:** approved

This document defines the next contract boundary for CSV files, pasted tables,
Polymarket data, time series, category comparisons, pie charts, scatter plots,
and common numeric units. It is a design proposal only; it does not change the
current Python or Remotion contracts.

## Goals

The contract must:

- represent source-neutral tabular data,
- retain each source value alongside its interpreted value,
- support deterministic type and unit validation,
- make data-quality findings and transformations visible,
- support renderer-neutral chart specifications,
- preserve the current Polymarket pipeline during migration.

The contract does not yet define story candidates, generated text, project
persistence, APIs, or renderer-specific animation settings.

## Contract family

The proposal introduces two independently versioned top-level contracts:

```text
Dataset
  -> validated source-neutral rows and columns

ChartSpecification
  -> a renderer-neutral view over one Dataset revision
```

`DataQualityFinding` and `TransformationRecord` are contained by `Dataset`.
They are explicit records, not logs or hidden mutations.

## Dataset

Conceptual model:

```text
Dataset
|- schema
|- schema_version
|- dataset_id
|- revision
|- title
|- source
|- columns
|- rows
|- quality_findings
`- transformations
```

Proposed fields:

| Field | Type | Purpose |
| --- | --- | --- |
| `schema` | literal `datareel.dataset` | Contract identity. |
| `schema_version` | string | Independently versioned dataset schema, initially `1.0`. |
| `dataset_id` | string | Stable identifier across revisions. |
| `revision` | positive integer | Increases when an approved transformation changes interpreted data. |
| `title` | string or null | User-facing dataset name. |
| `source` | `SourceMetadata` | Origin and reproducibility metadata. |
| `columns` | non-empty list of `Column` | Ordered schema. |
| `rows` | list of `DataRow` | Source-order rows keyed by column ID. |
| `quality_findings` | list of `DataQualityFinding` | Visible interpretation or quality issues. |
| `transformations` | list of `TransformationRecord` | Ordered proposed and applied changes. |

An empty row list is valid immediately after import if it carries an explicit
`empty_dataset` error finding. Chart specifications must reject empty datasets.

### Source metadata

`SourceMetadata` should contain:

| Field | Type | Purpose |
| --- | --- | --- |
| `type` | enum | `polymarket`, `csv`, `pasted_table`, or a later connector. |
| `name` | string or null | Original filename, table name, or source label. |
| `locator` | string or null | Non-secret source reference such as a URL or local filename. |
| `retrieved_at` | UTC datetime or null | Retrieval time for remote sources. |
| `snapshot_ref` | string or null | Reference to an immutable original file/text snapshot. |
| `snapshot_hash` | string | Hash of the original source snapshot when available. |
| `attributes` | object | Source identifiers that downstream generic code must not interpret. |

For Polymarket, `attributes` may retain event, market, outcome, and token IDs.
CSV and pasted-table imports should retain delimiter/header choices in this
metadata or in their import transformation record.

## Column

Proposed `Column` fields:

| Field | Type | Purpose |
| --- | --- | --- |
| `id` | string | Stable machine key used by rows and chart specs. |
| `name` | string | User-facing name. |
| `source_name` | string or null | Original header before any rename. |
| `primitive_type` | enum | Canonical stored type. |
| `semantic_role` | enum | Primary meaning inferred or confirmed for the column. |
| `unit` | `UnitSpecification` | Meaning and canonical storage convention for numeric values. |
| `nullable` | boolean | Whether missing interpreted values are valid. |
| `interpretation` | object | Whether type/role/unit was declared, inferred, or user-confirmed. |
| `display` | object or null | Precision, date style, currency style, and compact notation hints. |

### Primitive types

Initial primitive types:

- `string`
- `integer`
- `number`
- `decimal`
- `boolean`
- `date`
- `datetime`

Dates serialize as `YYYY-MM-DD`. Datetimes serialize as timezone-aware ISO-8601
strings normalized to UTC. JSON numbers must be finite. A `decimal` serializes
as a canonical base-10 string without exponent notation and is used when binary
floating-point storage could lose meaningful precision. Exact source text is
also retained in each cell.

### Semantic roles

Each column has one primary semantic role:

- `time`: date or datetime used for temporal ordering,
- `category`: discrete values used for grouping or comparison,
- `measure`: numeric values that can be plotted or aggregated,
- `identifier`: stable row/entity identity, not normally aggregated,
- `label`: descriptive text for display or tooltips,
- `unknown`: not yet interpreted or confirmed.

Chart encodings provide the precise visual role. For example, two `measure`
columns become scatter-plot `x` and `y` fields without adding those roles to the
dataset itself.

### Interpretation metadata

Type, semantic role, and unit inference must be visible:

```json
{
  "status": "inferred",
  "confidence": 0.96,
  "confirmed_by_user": false
}
```

`status` is `declared`, `inferred`, or `confirmed`. Confidence is optional for
declared and confirmed interpretations. A user correction creates a
transformation record rather than silently replacing the initial decision.

## Units

`UnitSpecification` separates numerical meaning from display formatting.

| Kind | Canonical stored value | Required metadata |
| --- | --- | --- |
| `none` | Finite number or decimal string | None; used for unitless absolute values. |
| `probability` | Number from `0.0` through `1.0` | None. |
| `percentage` | Percentage points, such as `42` for `42%` | None. |
| `currency` | Decimal string, such as `"19.95"` | ISO 4217 `currency_code`. |
| `count` | Integer | None; non-negativity is a separate constraint. |
| `duration` | Finite number | `base_unit`: milliseconds, seconds, minutes, hours, or days. |
| `custom` | Finite number or decimal string | Stable `key` and user-facing `label`; optional `symbol`. |

Probability and percentage remain distinct. Current Polymarket values stay
probabilities in the `0.0..1.0` range and may be displayed as percentages.
A CSV column containing `42%` is stored as `42` with unit `percentage` unless
the user confirms that it represents probability and approves conversion to
`0.42`.

Currency symbols without an unambiguous currency code create a quality finding;
the importer must not guess that `$` means USD. Counts are integers but may be
negative when the dataset represents a net change. Chart adapters must convert
decimal strings explicitly and reject values that cannot be represented safely
by the target renderer.

## Rows and cells

Rows are represented as ordered objects with stable IDs:

```json
{
  "id": "row_000001",
  "values": {
    "observed_at": {
      "raw": "2026-07-12 12:00 UTC",
      "value": "2026-07-12T12:00:00Z",
      "state": "valid"
    },
    "probability": {
      "raw": "42%",
      "value": 0.42,
      "state": "valid"
    }
  }
}
```

`values` is keyed by `Column.id`. Every `Cell` contains:

- `raw`: the original JSON scalar or null,
- `value`: the canonical interpreted JSON scalar or null,
- `state`: `valid`, `missing`, or `invalid`.

Invalid values remain in the dataset with `value: null` and an associated
finding. Row IDs are stable within a dataset and survive sorting, filtering,
and approved transformations. Row-oriented storage matches CSV and pasted-table
input; renderers may derive column arrays without changing the contract.

## Data-quality findings

Proposed `DataQualityFinding` fields:

| Field | Type | Purpose |
| --- | --- | --- |
| `id` | string | Stable finding identifier. |
| `type` | enum | Machine-readable finding category. |
| `severity` | enum | `info`, `warning`, or `error`. |
| `status` | enum | `open`, `accepted`, `resolved`, or `ignored`. |
| `message` | string | Clear user-facing explanation. |
| `column_ids` | list of strings | Affected columns. |
| `row_ids` | list of strings | Affected rows; may be empty for dataset-wide findings. |
| `evidence` | object | Counts and bounded sample values supporting the finding. |
| `proposed_action` | string or null | Optional user-facing next action; it never mutates data. |
| `proposed_transformation_id` | string or null | Optional visible remediation. |
| `resolution` | string or null | User decision or deterministic resolution note. |

Initial finding types:

- `empty_dataset`
- `missing_value`
- `invalid_type`
- `invalid_datetime`
- `duplicate_row`
- `duplicate_timestamp`
- `mixed_format`
- `inconsistent_unit`
- `ambiguous_currency`
- `non_unique_identifier`
- `unsorted_time`
- `outlier`
- `other`

An error blocks affected analysis or charting. A warning requires review but may
not block all charts. Findings never mutate rows by themselves.

## Transformation records

A transformation is an explicit, ordered proposal or applied operation.

Proposed `TransformationRecord` fields:

| Field | Type | Purpose |
| --- | --- | --- |
| `id` | string | Stable transformation identifier. |
| `type` | enum | Parse, cast, rename, sort, deduplicate, fill, scale, filter, or custom. |
| `status` | enum | `proposed`, `approved`, `applied`, `rejected`, or `failed`. |
| `description` | string | Human-readable operation. |
| `parameters` | object | Complete deterministic operation parameters. |
| `column_ids` | list of strings | Affected columns. |
| `row_ids` | list of strings | Affected rows, or empty for a dataset-wide operation. |
| `finding_ids` | list of strings | Findings addressed by the operation. |
| `input_revision` | integer | Dataset revision consumed. |
| `output_revision` | integer or null | Revision produced only when applied. |
| `requested_at` | UTC datetime | Creation time. |
| `applied_at` | UTC datetime or null | Application time. |
| `approval` | object or null | Explicit user/system approval identity and time. |
| `result_summary` | object or null | Counts changed, removed, rejected, or left invalid. |

Applied transformations create a new immutable dataset revision. `raw` cell
values continue to preserve the original source. Interpolation and smoothing,
if introduced later, require explicit transformation types and parameters.

## Chart specification

`ChartSpecification` references one immutable dataset revision and never embeds
or changes source data.

Proposed fields:

| Field | Type | Purpose |
| --- | --- | --- |
| `schema` | literal `datareel.chart-spec` | Contract identity. |
| `schema_version` | string | Independently versioned chart schema, initially `1.0`. |
| `id` | string | Stable chart identifier. |
| `dataset_id` | string | Referenced dataset. |
| `dataset_revision` | integer | Exact immutable revision. |
| `chart_type` | enum | `line`, `bar`, `horizontal_bar`, `pie`, `donut`, `scatter`, or `slope`. |
| `encodings` | object | Visual channels mapped to column IDs. |
| `filters` | list | Deterministic row filters. |
| `timeframe` | object or null | Inclusive UTC/date range over one time column. |
| `sort` | list | Ordered deterministic sort instructions. |
| `annotations` | list | Renderer-neutral annotations tied to rows or verified fact IDs. |
| `formatting` | object | Chart-level display overrides. |
| `presentation_profile` | enum | `social`, `report`, or `embed`. |

Each field encoding contains a `column_id`, optional aggregation, and optional
display override. Initial aggregations are `none`, `sum`, `mean`, `min`, `max`,
and `count`. Initial channels are `x`, `y`, `category`, `series`, `size`, and
`theta`.

Compatibility validation is deterministic:

| Chart type | Required channels and roles |
| --- | --- |
| `line` | `x`: time; `y`: one or more measures; optional category `series`. |
| `bar` | `x`: category or time; `y`: measure. |
| `horizontal_bar` | `x`: measure; `y`: category. |
| `pie` / `donut` | `category`: category; `theta`: non-negative measure. |
| `scatter` | `x`: measure; `y`: measure; optional measure `size` and category `series`. |
| `slope` | `x`: two-state time/category; `y`: measure; optional category `series`. |

Chart validation must also reject unresolved error findings affecting required
columns, invalid aggregation/type combinations, and negative pie values.
Recommendation may rank compatible specifications, but it cannot bypass these
rules.

Annotations reference row IDs and later verified fact IDs. They must not contain
an independently recalculated value that can disagree with the dataset.

## Current-model compatibility

### Models that remain

- `EventInfo`, `MarketInfo`, and `OutcomeInfo` remain Polymarket connector/domain
  models. They are source metadata, not generic datasets.
- `PricePoint`, `PriceSeries`, and `Highlight` remain the current deterministic
  probability-analysis models while that pipeline is active.
- `VideoInput` remains the accepted first Remotion renderer contract.

No current field or JSON output needs to change to introduce `Dataset`.

### Adapters and legacy contracts

- `PriceSeries` becomes a probability-specific typed view and an adapter source
  for `Dataset`: one UTC `time` column and one probability `measure` column.
- `Highlight` remains the legacy largest-movement result until generalized story
  candidates exist. It can reference the corresponding dataset row IDs during
  migration.
- `VideoInput` is an implicit version-0 legacy render contract. A deterministic
  adapter can continue producing it from current models, and later from a
  selected dataset/chart/story combination.
- `market.json`, `series.json`, `highlight.json`, and `video-input.json` remain
  supported outputs until replacement consumers are proven.

The Polymarket connector continues converting external responses into current
internal models. It must not expose Gamma or CLOB response dictionaries through
the new dataset boundary.

## Are new Python modules justified?

Yes, when implementation begins. `models.py` currently owns a compact set of
probability and renderer-input models. Adding tabular cells, quality findings,
transformation history, and chart encodings there would combine several stable
responsibilities and make migration harder.

The smallest justified module split is:

- `dataset.py`: `Dataset`, columns, rows/cells, units, findings, transformation
  records, and contract-level validation;
- `tabular.py`: CSV/pasted-table parsing, inference, and conversion into
  `Dataset` without chart decisions;
- `chart_spec.py`: chart specification models and deterministic compatibility
  validation.

Existing `analysis.py` remains the home for source-independent numerical
analysis. Existing `cli.py` remains orchestration. New modules should be added
only in the roadmap step that implements their named responsibility.

## Incremental migration

1. Add versioned dataset models, fixtures, and validation tests without changing
   current CLI output.
2. Add a pure `PriceSeries -> Dataset` adapter and verify that timestamps and
   probability values are unchanged.
3. Emit an optional `dataset.json` beside existing Polymarket outputs. Continue
   producing `series.json`, `highlight.json`, and `video-input.json`.
4. Add CSV and pasted-table import into revision 1 datasets. Report inference
   and quality findings; do not apply proposed transformations automatically.
5. Add chart-spec validation and compatibility rules over datasets.
6. Generate current `VideoInput` through a deterministic adapter from the
   selected dataset and existing highlight, keeping the Remotion renderer
   unchanged.
7. Introduce generalized story candidates and a separately versioned render
   contract only after dataset/chart behavior is stable.
8. Deprecate legacy outputs only after cross-language fixtures and end-to-end
   consumers support the replacement contract.

This sequence keeps the current Polymarket URL-to-MP4 workflow operational at
every step.

## Schema versioning

Every persisted top-level contract uses both:

```json
{
  "schema": "datareel.dataset",
  "schema_version": "1.0"
}
```

Contracts version independently. A major version changes field meaning, removes
fields, or otherwise requires an adapter. A minor version adds optional fields
or enum values while preserving existing meaning. Patch versions are code
releases, not serialized schema versions.

Rules:

- producers always emit an explicit schema identity and version,
- consumers reject unknown major versions with a clear error,
- consumers may accept a newer minor only when unknown optional fields are safe,
- adapters are pure, deterministic, and tested with committed JSON fixtures,
- Python and TypeScript validate the same cross-language fixtures,
- stored projects pin exact dataset and chart-spec versions,
- schema migration never overwrites an original source snapshot,
- the current unversioned `VideoInput` is documented as implicit legacy `v0`
  rather than changed in place.

Before implementation, the proposed literals, required fields, and enum values
should be recorded as an accepted architecture decision.
