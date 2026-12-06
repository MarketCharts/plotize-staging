# Data model

SaaS Phase 4 stores hosted ownership in `plotize.projects.owner_id` and profiles,
outside ProjectSpec. `plotize.project_revisions` stores immutable validated JSONB
snapshots with canonical checksums. RLS/composite foreign keys enforce parent
ownership. Portable versions/IDs and local SQLite remain unchanged; see
[postgresql.md](postgresql.md). The Phase 3 storage note below is historical.

Authentication (SaaS Phase 3): verified Supabase subjects become API Principals.
Ownership remains SQLite metadata outside ProjectSpec; session credentials and
tokens are never part of ProjectSpec/ChartSpec/VideoInput. Existing portable
schema versions and project IDs are unchanged. PostgreSQL/RLS is Phase 4.

Branding note (2026-11-25): the product is Plotize, but versioned `datareel.*`
schema identifiers and provenance/version fields remain stable. Existing saved
project data and user text are not renamed. New CLI/URL/environment aliases do
not require a schema or database migration. See [rebrand compatibility](rebranding.md).

Design additions (2026-11-24): `axis_minimum` is a nullable finite value, with
null preserving automatic scaling. Design/export/video durations accept finite
decimal seconds between 1 and 600; composition frames round to the nearest
integer. Legacy explicit durations and project defaults remain readable.
Resolved typography optionally carries `font_css`, containing licensed embedded
font faces shared by HTML/Remotion and measured in Python. It is presentation
metadata, not source data. Template typography replacement is an explicit API
option; ordinary template application patches only owned visual fields.

Temporal line/bar visual axes may include `upward_scale: {minimum, padding}`.
This optional, backward-compatible resolved-layout field fixes the lower bound
and initial data-unit padding once; the renderer derives the running record
high at the canonical timestamp. PNG/HTML consume the final full-range domain.
It changes presentation only, never stored values or movement facts.

`DesignProfile.dynamic_axis_scaling` is a boolean, defaulting to `true` for
existing and new projects that omit it. It controls line and horizontal/vertical
bar presentation, including bar races. `false` restores the fixed full-data
value range. The standard probability ChartSpec bounds `0..1` remain in the
contract for compatibility but do not disable dynamic presentation. Custom
numeric bounds continue to select a fixed domain.

## Unit interpretation and visual formatting

New projects expose five unit choices: `probability`, `percent`, `currency`,
`number`, and `custom`. Source cells remain plain finite numbers; the chosen
unit changes validation and presentation, never the raw stored value.

- `probability`: source scale `0..1`; `0.52` displays as `52%` and changes are
  expressed in percentage points.
- `percent`: percentage-point scale; `52` displays as `52%` without any hidden
  multiplication.
- `currency`: plain positive or negative amounts; the selected ISO code is
  presentation metadata. USD is the fallback when currency is unspecified.
- `number`: general integers and decimals, including former count data.
- `custom`: general finite numbers plus a required label such as `kg` or `MW`.

`DesignProfile.value_format` owns display-only settings: `decimal_places`
(`auto`, `0` through `4`) and optional custom prefix/suffix. It is used by PNG,
HTML, and MP4 adapters without changing the semantic unit or source values.
Legacy serialized `count` projects load as `number` with `decimal_places: 0`.

`DesignProfile.data_scale_start` is an optional positive presentation baseline.
When set, each temporal series is independently multiplied by the ratio between
that baseline and its earliest real value. For example, a series from `1` to
`2.4` displays as an index from `1000` to `2400`. Renderers label the result as
an indexed number; persisted points, units, movement facts, and timestamps stay
unchanged. A series starting at zero cannot use multiplicative scaling.

## Import normalization

CSV uploads and pasted tables use the same tolerant parser. It detects comma,
semicolon, tab, pipe, and unambiguous repeated-whitespace delimiters before it
parses cells. UTF-8 BOMs, quoted values, empty lines, trailing delimiters,
preamble rows, duplicate headers, and uneven rows are handled deterministically.
Duplicate display names receive stable suffixes while `Column.source_name`
retains the original header.

`Cell.raw` always retains source text. Canonical values recognize grouped US
and European numbers, currency symbols, percentages, `K/M/B/T` suffixes, and
explicit missing tokens. A percent token such as `12.4%` is stored as `12.4`
and interpreted as unit `percent`; it is never silently divided by 100.
Invalid values become `Cell.state = invalid`, never zero.

Empty or whitespace-only cells plus `.`, `NA`, `N/A`, `null`, `-`, and `..`
are recognized as missing rather than malformed. They remain unchanged in the
Dataset and are reported as quality findings. When a user selects a numeric
time-series column, rows with those recognized missing observations are omitted
from that series without interpolation or imputation. Unrecognized nonnumeric
text remains invalid and blocks conversion with its row and column identified.

Dates are detected from values and support ISO, timestamps, English month
names, day-month names, month-year, year-only, and unambiguous slash forms.
Timezone-less local imports use UTC. Ambiguous slash dates remain unresolved
until the user chooses `mdy` or `dmy`; surrounding unambiguous dates may settle
the format for the whole column.

Generated presentation text receives raw verified movement facts plus approved
formatted claims. Provider text may use those exact display tokens, while every
other numeric claim remains deterministically validated. An unavailable or
invalid provider response falls back to the local fact template.

The detailed proposal for the next generalized contract is in
`docs/source-neutral-data-contract.md`. It is currently design-only and does
not replace the probability-specific models below.

## Current models

The frozen future-API boundary list and compatibility rules are in
[`contracts.md`](contracts.md). New API work must use those versioned top-level
contracts instead of creating parallel request/response shapes.

### ProjectSpec

`ProjectSpec` (`datareel.project`, version `1.0`) is the local aggregate and
reproducibility contract. It stores source references and hashes, complete
Dataset revisions, explicit column/unit selections, selected TimeSeries,
ChartSpec, recommendations, movement candidates, editable HighlightSpecs,
the planned highlight timeline, active story-moment copy, legacy generated text
records, cited research,
DesignProfile, export settings, provenance, and UTC timestamps. Loading rejects
unsupported schema versions and dangling references; saving is atomic.

`ai_context` is an optional normalized project-level description of what the
data is about. It defaults to `null` and is not part of structural import.
Semantic AI actions require it and receive it with verified chart, series,
timeframe, and movement context. This additive default keeps existing version
`1.0` projects loadable.

`SemanticNamingContext` is an internal generation contract. It carries
`ai_context`, an optional explicit user-facing series name, the untouched raw
source name, a clean/noisy assessment, reasons, and detected machine tokens.
It does not rewrite source metadata. The provider may use a clean raw name as a
weak fallback, but confirmed context and user display names are authoritative.

`HighlightSpec` (`datareel.highlight-spec`, version `1.0`) keeps detected or
manual provenance, exact observed endpoints, derived duration, signed/absolute
change, direction, optional pie-share facts, one canonical active copy,
deterministic/AI alternatives, enabled/order
state, and renderer timing. Editing a timestamp or series looks up exact stored
observations and recalculates every dependent numeric fact.

`DesignProfile` (`datareel.design-profile`, version `1.0`) has five constrained
presets: `clean`, `dark`, `editorial`, `social`, and `minimal`. It changes
presentation only. PNG, HTML, and MP4 derive from the same project snapshot.
Bar presentation also stores `show_bar_axes`, `bar_race_enabled`, and
`bar_race_top_n`. Race mode is valid only for temporal horizontal bars; it
selects the canonical top N at each timestamp without changing source values.
The optional `data_scale_start` setting applies one render-only indexed baseline
consistently to PNG, HTML, preview, and MP4 output.

In Design, **Reuse a project design** applies an owned project's saved
appearance as one revision, without linking the projects. Custom series
colors follow chart order. Video size, aspect ratio, duration, and FPS are
optional. Data, titles and labels, highlights, uploaded images, units, and
data-specific settings such as time-axis mode, scaling baseline, and manual
axis bounds stay with the target project.

Temporal projects store `time_axis_mode` in the design profile. `real` is
the backward-compatible default. `compressed` gives each consecutive
observation on the selected series' shared timestamp union equal visual
spacing. `adaptive` caps any gap longer than three times the median
positive interval. The Chart tab recommends Adaptive when that cap would
remove at least 25% of elapsed time and at least four distinct timestamps
are present. The choice is never applied automatically. It remains visible in
the Chart tab without adding a footer to the rendered chart.

Line highlight geometry uses the selected timestamps. Point events and very
short ranges get a visual outline up to 2% of the full displayed data width,
capped at 14 export pixels. This does not extend the event or change its
scheduled screen time.

Both non-real modes use a monotonic, piecewise-linear display clock. An
event between observations retains its relative location within that gap.
Playback inverts the display clock before sampling the original series.
Dates, prices, research evidence, and verified highlight durations are not
edited. Existing frame interpolation remains a presentation effect; it
does not add observations to the project.
Compressed-axis ticks identify observed timestamps, and outputs disclose
the mode. Static outputs keep their existing final-state presentation;
category charts use the transformed clock for animation, not as a
replacement for their value axis.
`background_gradient` is optional. It stores a linear angle or radial center
and spread plus two to eight ordered sRGB stops with opacity. The resolved
visual contract contains canvas-space geometry and colors composited against
the solid background; no CSS or external URLs are stored. Transparency
takes precedence and older snapshots keep their solid background.

The highlight planner permits one active visual annotation at a time. Line
charts start display windows on or after the frame that reveals the complete
interval. A single-date highlight starts at its date; any visual padding
extends only into already revealed data. Temporal bar, pie, and donut
charts map each scheduled interval directly from the verified start and end
timestamps onto the canonical data clock. An earlier category interval is
clipped at the next exact start when necessary to avoid overlap. Category
renderers emphasize the complete targeted mark by stable series ID; they do
not recalculate or animate delta geometry. Chart animation continues
independently.

The current implementation uses:

- `EventInfo`
- `MarketInfo`
- `OutcomeInfo`
- `PricePoint`
- `PriceSeries`
- `Highlight`
- `VideoInput`

These models now expose a versioned generic numeric time-series contract through
`TimeSeries` and `TimeSeriesPoint`. The legacy `PriceSeries` and `PricePoint`
Python names remain compatibility aliases.

Supported units are `probability`, `percent`, `currency`, `count`, `number`,
and `custom`. Every series carries `unit_metadata` and `formatting` metadata.
Only probability series constrain values to `0.0..1.0`; currency requires a
three-letter `currency_code`, and custom units require a `custom_label`.

### Movement migration

`Movement` is the new source-neutral candidate model for an observed change in
one series. It contains a stable `id`, optional `series_id`, start/end
timestamps and values, signed and absolute change, optional relative change,
derived duration, direction, score, and movement type. Timestamps must be
timezone-aware; duration is derived from them and cannot be supplied
independently. Direction is `increase`, `decrease`, or `unchanged` and must
match the signed change.

`Highlight` remains the compatibility contract used by the current
largest-movement detector, diagnostic chart, `VideoInput`, and existing JSON
outputs. This milestone does not change detection or serialize `Movement` in
those paths. A later migration will have detection return `Movement` candidates
and adapt the user-selected movement to `Highlight` only where the current
renderer still requires it. Once `VideoInput` consumes `Movement` directly,
the compatibility adapter and legacy `highlight.json` output can be retired in
a versioned contract change.

`VideoInput` now also accepts `movements`, `primary_movement_id`, and optional
`visible_movement_ids`. Movement IDs must be unique, the primary ID must refer
to one supplied movement, and visible IDs may only refer to supplied movements.
When movements are present, a primary ID is required. The legacy `highlight`
field remains required and is used by legacy inputs that do not yet provide
movements. The renderer consumes these verified movement facts without running
movement detection or ranking in TypeScript.

### Initial movement detection

`detect_movements(series, configuration)` is the first deterministic producer
of `Movement` candidates. Its explicit configuration has absolute
`noise_tolerance`, `minimum_movement_size`, and `max_results` fields. It first
normalizes timestamps and then makes one linear pass: it tracks a directional
local extreme, ignores counter-movements no larger than the noise tolerance,
and closes a rise or fall when a larger reversal occurs. The final open segment
is included. Candidates are passed to deterministic ranking and use `trend` as
their movement type; their direction distinguishes rises and falls. Relative
change is `change / abs(start_value)` when the start is not zero, otherwise it
is omitted.

Movement ranking is deterministic and deliberately inspectable. Each candidate
stores normalized `score_components`: absolute magnitude relative to the
series range; relative magnitude where a nonzero start value makes it defined;
speed; abruptness; rarity relative to median nonzero adjacent movement in the
series; and visual clarity, defined as net change divided by the absolute path
through the candidate interval. Probability candidates additionally include a
percentage-point magnitude component and a smooth, bounded baseline weight.
The baseline factor slightly reduces low-base relative-change bias without
excluding genuinely exceptional low-probability moves. A named weighted mean
of the applicable components, multiplied by that bounded factor, produces the
final score.

Before ranking, a candidate must exceed a deterministic meaningfulness gate:
the largest of the configured minimum, a small unit-aware absolute floor,
twice measured local noise outside the candidate interval, and 15% of the
series' robust 10th-to-90th-percentile range. This rejects weak multi-day
drifts in broad markets without imposing one universal percentage-point cutoff.
Local project, API, and CLI workflows request up to 12 deduplicated candidates
by default; callers may request fewer or more (within their exposed limit), and
the detector returns fewer when the meaningfulness gate leaves fewer stories.

Before applying `max_results`, ranking suppresses a lower-ranked candidate
when it has the same direction and temporally overlaps a selected candidate by
at least `overlap_threshold` (default `0.8`) of the shorter candidate's
duration. Opposite directions are retained because a rise and a fall can be
separate stories even when they touch. Ties use absolute magnitude, then start
time, end time, and ID, in that order.

This is an observed-point detector, not smoothing or interpolation. Its
absolute thresholds must be chosen for the series unit and scale, so it is not
directly comparable across currencies, counts, and probabilities. Sparse or
irregular sampling can hide extrema between observations, and the detector
does not infer causes or distinguish a short-lived spike from a meaningful
event beyond the configured thresholds. It also does not yet produce every
planned movement type or cross-series candidate.

---

## Current renderer boundary

`VideoInput` contains:

- `schema`: `datareel.video-input`,
- `schema_version`: `1.0`,
- title,
- label,
- numeric points and a unit,
- unit metadata and formatting metadata,
- one highlight,
- width,
- height,
- FPS,
- duration.

For ProjectSpec-driven exports it may additionally contain `highlight_timeline`,
`highlight_overlays`, and `data_timeline_seconds`. `highlight_timeline` is the
persisted renderer-neutral schedule for non-overlapping visible story moments;
`HighlightOverlay.annotation` carries the selected story moment's
`active_copy.text`.
`data_timeline_seconds` keeps line, bar, pie, and donut reveal timing aligned
with that schedule. `DesignProfile.highlight_visuals` owns the shared fade,
hold, text-placement, focus-opacity, and optional technical-detail settings.

Legacy probability `video-input.json` files without the new fields remain valid
and receive the v1 defaults. The existing line renderer now formats and scales
this generic numeric series; no additional chart type is introduced.

---

## Story moments and research highlights

The selected story sequence has three independent sources:

- `HighlightSpec` is movement-specific. Existing records migrate with
  `source_type: "movement"`; detected selections also retain their stable
  `movement_id`. Its numerical values, direction, duration, and series binding
  remain deterministic.
- `ResearchHighlightSpec` is an independently discovered external event with
  `source_type: "research"`, a canonical timestamp/range, headline, summary,
  event/date evidence, date confidence, transparent relevance components,
  validated public citations, optional related series, and an optional
  non-causal movement relation. Discovery never selects an event automatically.
  Its headline is concise renderer copy while the detailed sourced explanation
  remains in `summary`.

Research discovery uses three internal stages:

- `AutonomousResearchRequest` is a compact full-range request containing the
  confirmed semantic context, clean series labels, and optional movement
  windows. It does not contain raw rows or ask the provider to calculate data.
- `AutonomousResearchResponse` contains untrusted structured event candidates,
  cited sources, event dates, publication dates, and provider scores.
- `ExternalEvent` exists only after deterministic date-range, evidence,
  specificity, topic, generic-page, and data-observation checks pass. Valid
  events are deduplicated and converted into `ResearchHighlightSpec`.

The provider-facing compact event can include `ResearchAgentAssessment`
(`event_category`, `topic_relevance`, `event_significance`, `news_prominence`,
`event_specificity`) and primary-owned `event_evidence`/`date_evidence` excerpts.
Assessed events must provide both excerpts. Sources carry a classified
`source_kind`; `news` means independent reporting, not a syndicated release.
Older compact results remain parseable without these additions. Their missing
significance receives a neutral ranking prior, not an invented high assessment.
`ExternalEventScore.news_prominence` is zero without a retained independent
news citation, and is saved through the existing `score_components` dictionary.
No new required ProjectSpec, renderer, or API fields are introduced.

The research result default is 12 (explicit range 1-20). Internal discovery
metrics distinguish validated candidates before ranking, result-limit omissions
and rejection-reason counts. These are logs/report data, not new user-editable
project facts. Source URLs returned in fetched `contents` are validated under
the same ownership rules as search `results`.

Internal v11 requests derive `max_candidates = min(40, 2 * max_events)` and may
carry bounded `available_sources` for recovery. Provider responses retain typed
retrieved references and an optional exhausted-budget flag; these are not stored
chart facts. Optional source-owned event/date excerpts permit fully validated
primary-source alternatives without borrowing another source's evidence. Tool
publication dates are retained on reused sources, never substituted for event
dates. Public ProjectSpec/renderer contracts and old saved highlights are unchanged.

v12 retains the same request, candidate and final-result limits. Its versioned
cache key invalidates prior discovery once; saved highlights, manual edits and
citations are not rewritten. Internal log fields add bounded candidate titles,
dates, local source IDs, hashed source references, score components and merge
targets. DEBUG-only rejected date excerpts help distinguish unsupported dates
from supported date syntax. Event dates, effective dates and article publication
dates must remain distinct; no publication-date fallback repairs a rejected claim.

`ProjectSpec.research_cache_key` and `research_cache_updated_at` make repeated
identical research requests reload-safe. The key includes confirmed
`ai_context`, allowed range, mode, clean series labels, movement windows,
provider/model, result limit, and prompt version. Empty or failed discovery is
not cached as a successful result. `research_event_categories` remains only as
a legacy compatibility field and is cleared by new discovery;
`research_rejections` retains structured internal rejection diagnostics.
Explicit refresh bypasses a successful cache entry.

New records use `validation_status: "validated"`. Older stored records load as
`"legacy"` for export compatibility but are not returned as selectable discovery
cards until rediscovery validates them through the strict pipeline.

Research events never require a movement. Nearby movement IDs express temporal
context only and do not establish causality. Movement AI copy remains grounded
exclusively in movement facts. Legacy movement-bound `ResearchResult` and
historical Fact/Story/Research records remain readable during migration, but
new research discovery writes `research_highlights` on `ProjectSpec`.

`CustomHighlightSpec` is user-owned title/time-range data, persisted separately
in `ProjectSpec.custom_highlights` with `source_type: "manual"`. It contains a
stable ID, aware start/end timestamps, optional series ID, manual `active_copy`,
visibility/order and shared renderer timing. It has no start/end values, change,
direction, score or detected movement ID. Dates may fall between observations;
they are validated against the selected series range (or whole dataset when
unbound), never snapped. Start may equal End. Custom highlights share scheduling
and render through `StoryAnnotation`, not `Movement`.

Custom-highlight projects use ProjectSpec 2.0. VideoInput 2.0 adds the `manual`
annotation source. Both current readers retain v1 support; v1 payloads explicitly
reject manual annotations rather than silently treating them as detected data.
The existing exact-point `HighlightSpec.source: "manual"` remains a separate,
backward-compatible manual **movement** with verified statistics.

All three story models accept optional `presentation_override` of type
`StoryMomentPresentation`. It contains aware UTC `start_timestamp`,
`end_timestamp` (start <= end) and unique stable `series_ids` (empty means whole
chart), validated within the selected dataset timeframe. This changes render
geometry/targeting and scheduling only. Original movement endpoints, values,
statistics, research `event_date`, source evidence and citations are retained.
The chosen title stays in `active_copy`; restore removes the override, not the
title. Adjusted projects emit ProjectSpec 2.0. VideoInput 2.0 carries original
facts plus effective `StoryAnnotation.display_*` timestamps and related IDs.
Candidate regeneration/research refresh never replace saved display overrides.

The shared `HighlightTimelineEntry` may reference either selected source. The
scheduler keeps one major annotation visible at a time and warns when selected
moments cannot fit without overlap. `VideoInput.story_annotations` carries the
common renderer facts. It preserves canonical
`start_timestamp`/`end_timestamp` and may add
`display_start_timestamp`/`display_end_timestamp`. Point research events use a
bounded deterministic display interval for visible line geometry; the interval
does not change `event_date`, evidence, chronology, or movement matching.

## Planned generalized data model

To support CSV, pasted tables, category charts, scatter plots, and absolute values, the project will need a new source-neutral dataset contract.

Conceptual structure:

```text
Dataset
├── source metadata
├── columns
├── rows
├── inferred schema
├── data-quality findings
└── applied transformations
```

### Planned column metadata

Each column may include:

- name,
- semantic role,
- primitive type,
- unit,
- display format,
- nullable state.

Possible semantic roles:

- time,
- category,
- measure,
- identifier,
- label.

Possible units:

- probability,
- percent,
- currency,
- count,
- duration,
- custom.

---

## Planned data-quality model

Findings should be explicit objects rather than hidden logs.

Examples:

```text
duplicate timestamps
missing values
mixed percent formats
invalid dates
outliers
inconsistent units
```

Each finding should contain:

- severity,
- affected rows/columns,
- explanation,
- proposed action,
- whether the user approved the action.

The current generalized Dataset quality analyzer returns findings separately and
never mutates or repairs rows. Its extreme-outlier rule is deterministic:
Tukey's `1.5 x IQR` fences over at least four finite plain numeric values. A
column with zero IQR produces no outlier finding because the rule has no stable
fence in that case.

The CSV workflow persists these computed findings as a versioned
`quality-report.json` referencing the exact Dataset ID and revision. It does
not copy findings back into, or otherwise mutate, the imported Dataset.

### Deterministic interpretation suggestions

`infer_dataset_columns(dataset)` returns a separate `DatasetInference` report.
Each column has ranked role suggestions (`time`, `category`, `measure`,
`identifier`, or `label`) and, for numeric columns, ranked unit suggestions
(`probability`, `percent`, `currency`, `count`, `duration`, or generic
`number`). Every candidate includes deterministic confidence and reasons.

Importer primitive types, column names, observed cardinality, raw currency
symbols, and existing quality findings are evidence. Ambiguous or mixed-format
findings reduce confidence; inference never silently selects a role, casts
values, or changes Dataset rows. `apply_inference_override()` returns a new
report recording a user choice at confidence `1.0`; it does not mutate the
Dataset or apply a transformation.

### Canonical table interpretation

`TableInterpretation` (`datareel.table-interpretation`, version `1.0`) is the
authoritative boundary between parsing and `ProjectSpec` creation. It contains
parser metadata, reusable column profiles, a proposed table shape, proposed
time/category/value fields, semantic metric roles, units, optional currency,
frequency, warnings, alternatives, and five normalized preview rows.

Confidence is `high` at `0.80+`, `needs_confirmation` at `0.55..0.79`, and
`ambiguous` below `0.55` or when material candidates are too close. Financial
semantics are structural: an OHLC-like table prefers adjusted close, then
close, then price, while retaining other metrics as optional. No source/site
name participates in inference. Preselected measures with incompatible units
also make the proposal ambiguous instead of silently sharing one chart.
`ProjectSelection` remains the user's final explicit choice; the proposal is
retained for audit and reload.

### Local import review

`ImportReview` is a local JSON package containing an unchanged Dataset,
deduplicated imported/computed findings, and proposed `TransformationRecord`
objects. The review planner covers duplicate rows, missing or invalid selected
cells, mixed probability decimals and percentages, uneven rows, obvious unit
markers, and outliers. Unsafe findings are acknowledgement-only proposals;
they never trigger a guessed conversion.

`apply_review_decisions()` takes named accepted and rejected transformation
IDs. Accepted operations can remove explicitly identified duplicate/invalid
rows or normalize confirmed percentage cells while retaining every original
`Cell.raw` value. It records applied and rejected decisions in transformation
history and increments the Dataset revision only when an operation is applied.

---

## Chart specification

`ChartSpec` is the versioned, renderer-neutral chart contract. Its schema is
`datareel.chart-spec` version `1.0` and it supports validated `line`,
`vertical_bar`, `horizontal_bar`, `pie`, and `donut` variants. The model has no
Matplotlib, Remotion, React, or Next.js dependency.

It contains a series reference (and optional Dataset ID/revision), required
`timestamp` x field and single `value` y field for the current `TimeSeries`,
title and axis/legend labels, unit metadata and formatting, axis visibility
and optional y bounds, selected UTC timeframe, movement IDs and annotations,
and a presentation profile (`social`, `report`, `embed`, or `custom`).

`ChartSpec.for_time_series()` is the explicit adapter from one or more verified
internal series and selected movements. Version 1 line charts require all
series to share unit metadata and formatting so they can use one y-axis. The
spec stores `data.series_ids`; `VideoInput.series` carries the corresponding
observations. The CLI passes this same verified pair to the diagnostic PNG
renderer and the Remotion MP4 renderer. Renderers only consume supplied facts;
they do not infer fields, units, axes, or movements.

Bar specs reference an exact Dataset revision, one explicit category field and
one numeric measure field. `bar_data` is the verified, already sorted and
already top-N-limited category/value list that both PNG and MP4 renderers use.
`ChartSpec.for_bar_chart()` chooses horizontal orientation in `auto` mode for
more than six categories or labels longer than twelve characters.

Pie and donut specs also reference one Dataset revision and explicit category
and numeric measure fields. `slice_data` preserves the verified values and is
limited to two through eight unique categories. Values must be non-negative and
their total must be positive, making the chart a meaningful part-to-whole
representation. The flags `show_slice_labels` and `show_slice_percentages`
control renderer presentation; no renderer changes or normalizes source values.

Category charts can alternatively reference verified source `TimeSeries` rather
than a Dataset. `category_timeline` records ordered category snapshots and uses
the explicit `union-carry-forward` strategy. Its final frame must exactly match
the static `bar_data` or `slice_data` used by PNG rendering. Every frame must
keep the same category order; for probabilities, every carried value remains in
the `0..1` range. This makes the MP4 timeline deterministic without smoothing
or interpolation.

The guided workflow offers temporal bars only for multiple selected value
series, with one category per series. Multiple timestamps do not make a single
value series categorical: that interpretation supports Line, not a single
latest-value bar. Dates are not converted into independent categories. Static
categorical bars remain supported; pie/donut retain the two-to-eight-part rule.
Previously stored single-bar ChartSpecs remain readable for compatibility, but
new project chart selections must pass the current compatibility rules.

Wide CSV columns, long CSV time/category/value rows, and separate CSV files all
adapt into the same ordered `list[TimeSeries]` collection. Every item has a
unique source ID, label, unit metadata, formatting, and normalized UTC points.
The source-specific shape is intentionally absent from `ChartSpec` and renderer
input: only the verified series collection and optional category timeline cross
the rendering boundary.

Future chart types must be introduced as explicit schema-versioned variants
with their own compatibility validation. A bar, pie, scatter, or other chart
must not be represented by partially populated line-chart fields.

---

## Planned story candidate

A story candidate should be a structured result of deterministic analysis.

Possible fields:

```text
id
type
scope/timeframe
series involved
start/end values
change
absolute change
relative change
rank/score
verified facts
compatible chart types
```

Examples:

- largest drop,
- strongest recovery,
- full-period trend,
- crossover,
- new high,
- strongest category gap.

Multiple candidates should be returned so the user can choose.

---

## Story-moment copy model

`StoryMomentCopy` is the canonical renderer-facing copy selection. It contains
`text`, `source` (`default`, `ai`, `manual`, or `research`), optional `based_on`,
and a timezone-aware `updated_at`. Every selected movement or research event
has at most one active copy. Default movement suggestions are deterministic and
need no provider. AI options are generated only on explicit request and do not
become active until selected. Manual edits preserve newlines and are never
overwritten by later generation.

`StoryMomentCopyOption` stores a selectable Default, AI, or research-backed
alternative with a stable ID and lightweight style label. Exporters read only
`active_copy.text`; they never select a mode or rerun generation.

## Legacy generated text records

`VerifiedStoryFacts` is the only numerical input to presentation-text
generation. It contains a series label, display-ready start/end values, signed
change, explicit `change_unit`, exact UTC timeframe, verified duration in days,
and optional start/end ranks. It validates both arithmetic and timeframe before
any provider receives it.

For Polymarket, the optional `polymarket_context` keeps the event topic,
description when supplied by Gamma, selected market question, selected outcome,
and related selected deadline markets separate from the readable series label.
This is semantic source context, not an analytical input: Story and Research
providers may paraphrase it naturally but cannot alter its verified values or
timeframe. Raw question-form market titles are identifiers, not required prose.

`GeneratedText` contains the historical selected `highlight_text`.
`GeneratedTextRecord` persists a versioned option set: three to five short
`GeneratedTextOption` values, a recommended option ID, selected option ID,
compact verified generation context, context hash, provider/model identifiers,
prompt version, exact `VerifiedStoryFacts`, used fact keys, pattern tags, cited
source IDs, status (`generated`, `fallback`, or `edited`), and fallback reason.
Legacy multi-field or single-field records load as one selected `legacy-option`.
On project load, the active legacy selection is migrated to `StoryMomentCopy`
without deleting the record. The old generation endpoints and `selected_text`
field remain compatibility paths only.

Each generation record is explicitly assigned to one enabled `HighlightSpec`
through `highlight_id`. `POST /v1/projects/{project_id}/text-generations`
accepts an optional `highlight_id` target when generating text; the primary
highlight is used only as a compatibility default when a legacy caller omits
it. New clients use the story-moment copy endpoints instead.

## Resolved final visual specification

`ResolvedChartVisualSpec` (`datareel.resolved-chart-visual`, version `1.0`) is
a derived, renderer-neutral final-frame contract. It is not persisted as the
source of truth: `ProjectSpec` remains authoritative. The project exporter
deterministically resolves it from the selected chart, design profile, export
dimensions, and verified final observations, then embeds it as the optional
`visual_spec` field of `VideoInput`.

It contains normalized layout rectangles, typography tokens, final series
styles/values, semantic x/y ticks and domains where applicable, resolved
endpoint-label positions, final timestamp/current-date text, category order,
source text, and pie/donut center/radius/start-angle information. Older
`VideoInput` documents omit it and remain valid; project exports always emit it.
PNG and Remotion consume this same contract for their final state.

Optional `title` and `line_labels` plans freeze text layout before animation.
The title plan stores measured lines, fitted font size, line spacing, and its
first canvas-pixel baseline. Title bounds reserve symmetric 6.7% side margins
and a 4% top margin; wrapping precedes any necessary size reduction. Line-label
plans are bound to stable series IDs and include fixed name wrapping, placement
of the current value, and the complete multiline box dimensions. PNG, HTML,
and Remotion use those same plans rather than rewrapping independently.
Font-specific glyph advances are recorded in `text_metrics` for verification.
Endpoint collisions use full box heights with a 12-pixel minimum edge gap and
stable ID ordering. Displaced labels retain endpoint leaders. Impossible
layouts report a readable error rather than silently overlapping or dropping
labels. Old inputs without the optional plans remain readable.

New/unset design defaults are 28 px for direct labels, 26 px for axis tick
labels, and 24 px for axis titles. Current-date text resolves to 1.3 times the
tick-label size. Explicitly saved numeric sizes are preserved, including values
equal to older defaults; they cannot safely be distinguished from user choices.

The optional resolved `bar` block freezes orientation, slot count, label-lane
widths, corner radius, axis visibility, and race settings before rendering.
These values prevent Matplotlib, HTML, and Remotion from independently choosing
geometry.

Vertical bars use centered slots, a shared 0.68 slot-width ratio, measured
category wrapping, and a 12 px value-label gap. Layout reserves value-label
height above the plot (and below it for negative values), plus the full
worst-case category lane. Matplotlib sets explicit half-slot X bounds rather
than relying on patches to autoscale. These plans remain fixed during animation.
New bar projects default to race mode; saved explicit OFF settings are retained,
including when changing design profiles. Both orientations support temporal
Top-N races with stable category IDs and bounded fractional slot positions.

All layout rectangles are normalized to the complete export canvas with a
top-left origin. They are never relative to a renderer-specific nested SVG.
`ResolvedVisualLabel.lines` may carry deterministic wrapped text when a full
endpoint label needs more than one line in its reserved lane; `text` remains
the complete compatibility/accessibility value. The optional `debug` flag is
for local layout diagnostics only.

Deterministic Default copy never calls an LLM. AI provider output and legacy
Story/Research records are parsed as strict JSON and deterministically rejected when it
uses unapproved placeholders, changes a numeric fact, uses a different
timeframe, loses `percentage points` wording, uses an unsupported story tag, or
includes unsupported causal language. Invalid provider output is retried once,
then supplemented or replaced with deterministic templates so every generation
offers at least three options. Providers receive no raw rows, connector payloads,
or analysis configuration. A raw source name may be included only in the
separate marked provenance field for disambiguation; it is not mandatory prose.

## Static and HTML line exports

The first static/embed export slice accepts only a validated line `ChartSpec`
and the exact `TimeSeries` instances referenced by `data.series_ids`. A single
verified export payload drives both `chart.png` and `chart.html`. The HTML file
embeds the serialized chart specification and series data, inline SVG/CSS, and
small native hover inspection code, with no external assets or data requests.

The exports use `title`, axis labels, unit metadata/formatting, and
`ChartAnnotation` labels directly from the spec. Source attribution is derived
from the verified series source identifiers when no explicit attribution is
provided. This slice deliberately supports line charts only; bar, pie, and
donut exports continue to use their existing PNG/Remotion paths.

---

## Planned project specification

A reproducible project should eventually store:

- input source,
- original data snapshot,
- approved transformations,
- normalized dataset,
- selected story candidate,
- selected timeframe,
- chart specification,
- generated text,
- presentation profile,
- template/version,
- export settings.

This project specification should drive PNG, embed, and video outputs.

---

## Contract versioning

Current versioned contracts are `VideoInput` (`datareel.video-input` `1.0`)
and `ChartSpec` (`datareel.chart-spec` `1.0`). New versions must retain a
stable schema identifier, use a new version value, and add an explicit
migration or compatibility reader before stored inputs are changed. New chart
families should either be a new discriminated `chart_type` variant in a later
version or a distinct contract when their data model no longer shares the same
fields.
