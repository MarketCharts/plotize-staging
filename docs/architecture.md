# Architecture

## Hosted Storage (Phase 4)

Normal hosted requests now receive a Principal-bound PostgreSQL adapter, never
a SQLite fallback. Metadata and immutable JSONB revisions commit together under
RLS, with transaction-local identity and compare-and-swap revisions. A separate
operator migration command owns DDL; the app role has no elevated memberships.
Portable contracts remain unchanged. Filesystem jobs/artifacts are local-only
until Phases 5-6; hosted export requests fail explicitly rather than expose disk.
See [postgresql.md](postgresql.md). Phase 3 notes below predate this adapter.

## Authentication Boundary (Phase 3)

Next.js uses request-scoped Supabase SSR clients and verified identity before
forwarding session tokens through either API alias. Workspace guards, same-origin
mutation checks and bounded streaming live in shared web helpers. FastAPI
independently verifies asymmetric JWTs, then resolves the existing Principal and
owner-scoped repository; private uploads are authenticated before body parsing.
Local mode remains explicitly single-user. No ownership or credentials enter
portable ProjectSpec files. PostgreSQL/RLS and private object storage are still
later phases. See [authentication.md](authentication.md) and the latest
[SaaS plan](SAAS_LAUNCH_PLAN.md) for setup, tests and deployment blockers.

## Plotize Identity Boundary

Visible branding is independent of the persisted contract namespace. Plotize
uses `plotize`/`PLOTIZE_*`/`/api/plotize` externally while retaining legacy aliases.
The existing Python package owns a small environment-resolution helper: explicit
new settings win, with old names used only as fallbacks. API, AI providers and
worker settings reuse it; the web server and Compose implement the same rule.
The browser proxy and both Remotion composition IDs share one implementation.
Storage names and data schemas remain unchanged; see [rebranding.md](rebranding.md).

## Portable design rendering (2026-11-24)

`set_project_design` applies named, bounded template patches to the existing
profile rather than constructing a replacement project/design. Typography and
mark-style replacement require explicit opt-in. Source data, titles, names,
highlights, AI context and export timing remain project-owned.

Font assets and OFL notices are bundled under `src/datareel/assets/fonts`.
`visual_spec.py` registers and measures them, and embeds the selected regular/
bold faces in resolved typography. HTML and Remotion consume those same files;
Remotion waits for font loading before frame capture. Missing bundled fonts fail
resolution instead of silently changing families. Legacy font aliases map to
portable DejaVu faces. No runtime Google Fonts/CDN requests are required.

Custom axis minima are presentation metadata, not source transformations.
Resolved axes carry the fixed minimum and initial-state padding to the browser.
Line clipping and bar baselines respect that domain across PNG/HTML/MP4;
off-domain endpoint labels are omitted rather than assigned invalid normalized
coordinates. Highlight labels use measured text bounds and a stable wrapping
lane, aligned above the actual region with collision rows stacking upward.

Tabular transport normalization stays in `tabular.py`, before semantic column
interpretation. A single extra CSV quoting layer is decoded only when every
nonempty physical row is consistently wrapped, the escaped header is recognized,
and exactly one candidate delimiter yields uniform multi-column rows. A quality
finding records decoding. Original source text still supplies the snapshot hash;
decoded cell text is preserved before numeric/date inference. Ordinary quoted
single-column data is not recursively split. UTF-8 and BOM-identified Unicode
share one decoder in file parsing and API upload validation; unknown legacy
encodings are rejected rather than guessed. Existing upload limits remain intact.

## Multi-series AI request boundary (2026-10-15)

Both title and research requests reuse AI-only semantic series names from
`text_events.project_semantic_series_names`. Repeated common framing is removed
only from clean, unedited names when the remaining names are distinct. Explicit
display names, raw labels, IDs, values, dates, and project data are unchanged.
Movement titles receive the selected series' verified facts and chart context;
research receives `ai_context` as its primary topic with series names as optional
context. Research never requires a financial asset or a single outcome.

Hyphenated human names are not internal IDs. Numeric, pattern, causal, source,
and selected-series checks still apply to provider titles. Malformed siblings
are rejected individually while valid options/events continue through the same
factual/source validators. Title failures are not cached; prompt versions are
`highlight-options-v9` and `autonomous-events-v8`.

Numeric title validation matches complete, bounded measurement strings, including
their supplied signs and units, rather than deleting arbitrary fact substrings.
Supported topic years and complete model/version/display-name identifiers are
semantic spans, not a blanket allowlist of numbers. A known `2028` election year
does not authorize `2028%` or `2028 votes`. Calendar dates must match supplied
dates; probability levels and percentage-point changes remain distinct. Rejected
numeric tokens are safe log metadata. Full rejected title text requires explicit
`PLOTIZE_AI_DEBUG_TITLES=true` (default false), with configured keys redacted.

Provider HTTP diagnostics classify error-body messages into bounded categories
without retaining raw bodies. In particular, a 401 mentioning credits/billing is
reported as billing/quota, not automatically blamed on the key. The provider
smoke script's `--provider research --auth-only` makes one tiny Agent request
without search or event-quality evaluation; a failure never launches recovery.

As of 2026-10-18 the Perplexity adapter uses the Agent `/v1/agent` contract,
the `low` preset, named structured JSON output, and web-search/fetch tools.
Typed search results and citation annotations corroborate returned source URLs;
tool publication dates remain separate from factual event dates. Research
requests include chart/event titles as supplementary context while `ai_context`
remains primary. The old Python provider class name is an import alias only.

Movement titles use project data as authoritative evidence. Their request
explicitly enumerates valid external source IDs (normally none) and requires an
empty `source_ids` array when absent. Unknown references still fail validation.
Identical rejected title calls are not repeated. Research permits at most one
quality/coverage recovery after a completed search, never after transport/auth
failure. Credential/configuration, HTTP status, timeout, schema, source-reference,
and factual errors yield safe actionable messages without changing saved work.

Provider failures raise a domain `AiGenerationError`, mapped to a structured
HTTP 502 `ai_generation_failed`, without updating the stored project revision.
A completed empty research search is a successful response, with explicit UI
feedback; saved events remain available. Safe structured logs include provider,
model, parse paths/error types, and validation rejection reasons, never raw
provider response bodies, credentials, or request headers.

The highlights UI clears loading in `finally`, prevents duplicate AI requests,
preserves suggestions on errors, and supplies bounded client timeouts (90 seconds
for titles, 410 seconds for the two-call research budget). Focused browser tests
cover malformed output, timeout, retry, valid empty results, and saved-title
preservation. Optional paid research integration requires
`PLOTIZE_RUN_LIVE_AI_TESTS=1` and configured provider environment variables.

## 1. Product architecture target

Plotize is evolving from a Polymarket analysis CLI into an AI-assisted data-to-story pipeline.

Target conceptual layers:

```text
Input connectors
    ↓
Data interpretation and quality checks
    ↓
Normalized source-neutral data model
    ↓
Deterministic analysis
    ↓
Chart recommendation
    ↓
Story/highlight candidates
    ↓
User selection
    ↓
Language generation from verified facts
    ↓
Chart/video/embed rendering
    ↓
Export
```

Each layer should have a clear contract and remain independently testable.

---

## 2. Current architecture

The current implementation is a local Python package exposed through Typer:

```text
User
  ↓
CLI
  ↓
Polymarket URL parser and connector
  ↓
Internal Pydantic models
  ↓
Deterministic normalization and movement analysis
  ↓
Diagnostic chart and JSON output
```

The canonical local architecture now continues through a source-neutral saved
project:

```text
Source connector/importer
  -> Dataset revision and quality findings
  -> selected source-independent TimeSeries
  -> deterministic movement candidates and chart recommendations
  -> user-owned ChartSpec, HighlightSpecs, text, and design
  -> versioned ProjectSpec snapshot
  -> PNG / self-contained HTML / Remotion MP4
```

Python owns import, verification, analysis, project persistence, PNG/HTML
export, and MP4 orchestration. The
separate Remotion application accepts a derived `VideoInput`; it does not rerun
analysis. `ProjectSpec` is the reproducibility boundary, while `VideoInput` is
an output adapter contract.

The local FastAPI foundation now wraps this core without duplicating it. Its
source-specific project creation routes accept Polymarket requests, one CSV,
multiple CSVs, or pasted tables; persist the resulting ProjectSpec through the
SQLite/filesystem repository; and return deterministic reviews and inference.
They run synchronously for local development. The API also supports revision-
gated project inspection, recommendations, chart/series selection, deterministic
highlight lifecycle, cited research, validated text generation/overrides, and
design-profile selection. Persistent local export jobs support PNG, HTML, and
MP4: SQLite records immutable project revision, lifecycle state, bounded
process diagnostics, duration, and the registered artifact. A small in-process
runner claims queued jobs atomically and can later be replaced by a shared
worker implementation. The deployable local Compose setup runs that worker as a
separate single process against the same SQLite/filesystem volume. `apps/web`
provides a Next.js App Router foundation:
generated OpenAPI TypeScript types, one configured typed client, basic
navigation, project routes, and a source import/review view. The import view
uses non-persistent backend review endpoints, then submits the user's explicit
selection to the existing creation endpoints. It does not duplicate core rules;
the chart workspace uses backend recommendations and `ChartSpec` selection,
then displays a PNG generated through the existing export-job path. Free-form
chart editing views are not implemented yet.

### Final-frame visual resolution

`src/datareel/visual_spec.py` resolves the unanimated final chart state once
from a saved `ProjectSpec`. Its versioned `ResolvedChartVisualSpec` contains
normalized canvas/layout boxes, typography, final values, series colors,
semantic axis ticks/domains, collision-resolved line endpoint labels, category
order, responsive bar lanes/race slots, pie geometry, current-date text, and
source text. PNG rendering consumes
the spec directly; `project_video_input()` embeds the same serialized spec for
Remotion. Animation may reveal intermediate states, but the final MP4 frame and
PNG use the same resolved data and visual decisions. Matplotlib must not use
automatic subplot layout, date locators, legends, pie labels, or tick
formatters for project exports.

Layout boxes use a top-left-origin coordinate system normalized to the complete
export page, never to a nested renderer SVG. The resolver sizes line/bar plots
from those page boxes, chooses unique calendar-boundary ticks, reserves and
collision-resolves a line endpoint-label lane, and derives pie/donut radii from
the chart box. Bar-race membership follows canonical timestamp values; only rank
position receives a slower, visual-only eased transition. The canonical date and
sampled values never move with that presentation transition. Set
`PLOTIZE_LAYOUT_DEBUG=1` only for local diagnostics; it
draws resolved boxes, anchors, and pie geometry without changing normal output.

The combined Highlights & Titles workspace remains a transport/UI layer: it
submits selection or exact-endpoint edits to `project_highlights.py`, and copy
selection, AI requests, or manual overrides to `project_text.py`. Selecting a
movement creates deterministic Default options and one active copy immediately.
Selecting a research event creates cited initial copy. AI is called only after
an explicit per-moment request and returns alternatives without replacing the
active copy.

Semantic identity remains user-owned. Structural import never requires a topic
description. The first AI title or research request saves
`ProjectSpec.ai_context` through a revision-gated mutation and then resumes the
original action. `project_text.py` and `project_research.py` pass that same
confirmed value plus verified chart context to providers. Raw filenames never
replace it. `SemanticNamingContext` keeps confirmed meaning, explicit display
names, and raw provenance in separate fields. A generic quality heuristic marks
duplicate-download suffixes, file extensions, long machine tokens, UUIDs, and
source-artifact wording as untrusted; provider validation prevents those values
from leaking into titles unless the user explicitly saved that exact display
name.

Each selected `HighlightSpec` or `ResearchHighlightSpec` owns one
`StoryMomentCopy`. Its `text` is the renderer source of truth and its `source`
records whether it came from `default`, `ai`, `manual`, or `research`.
`GeneratedTextRecord` remains compatibility/audit history for older Fact,
Story, and Research generations. Legacy `selected_text` is maintained only as a
migration shadow; renderers do not choose among generation records or modes.
Provider output is still checked against verified facts, units, dates, and
causal-language rules. A provider failure leaves active copy untouched.

Static PNG/project previews intentionally draw movement zones and wording only
for line charts. Category-chart highlight state is retained in `ProjectSpec` and
`VideoInput`, so Remotion can emphasize the selected bar or slice during MP4
export without cluttering the static review image.

The design/export workspace submits a constrained profile name to the existing
project workflow, then creates revision-gated export jobs through the export
API. It polls the durable job record, renders a PNG preview through that same
job path, and lists/downloads registered artifact IDs. The export endpoint
rejects snapshots with no selected chart before queueing work. The design
workspace exposes bounded 9:16, 16:9, 1:1, and 4:5 presets plus constrained
title, color, formatting, and chart-family settings; it does not expose a
free-form aspect-ratio or visual editor. Its browser preview is a PNG, not an
interactive Remotion playback surface.

### Project modules

- `project.py`: versioned aggregate contracts and atomic JSON persistence.
- `project_workflow.py`: source orchestration, quality reports, movement
  detection, deterministic recommendations, and ChartSpec selection.
- `project_highlights.py`: verified highlight editing and timeline planning.
- `project_text.py`: active-copy selection/editing, verified AI alternatives,
  and legacy generation records.
- `project_exports.py`: ProjectSpec-driven PNG, HTML, and Remotion orchestration.
- `project_cli.py`: coherent project command hierarchy and user-facing errors.
- `contracts.py`: frozen catalog of API-facing serialized contracts.

Source-specific parsing remains in `polymarket_client.py`, `url_parser.py`, and
`tabular.py`. Numerical analysis remains in `analysis.py`; renderers consume its
stored results.

---

## 3. Current module responsibilities

### `src/datareel/__init__.py`

Package metadata and version.

### `src/datareel/url_parser.py`

Polymarket URL validation and slug extraction.

### `src/datareel/polymarket_client.py`

Polymarket connector boundary:

- Gamma API metadata,
- CLOB price history,
- source response parsing,
- conversion to internal models,
- connector-specific errors.

### `src/datareel/models.py`

Internal data, movement, `VideoInput`, and renderer-neutral `ChartSpec`
contracts. `ChartSpec` version `1.0` supports validated line, vertical-bar,
horizontal-bar, pie, and donut variants without a dependency on a particular
PNG, MP4, web, or UI library.

### `src/datareel/dataset.py` and `src/datareel/tabular.py`

Source-neutral Dataset contracts plus the shared tolerant UTF-8 delimited-table
parser used by CSV/TSV/text uploads and pasted tables. Parsing owns delimiter,
header, primitive normalization, raw-cell preservation, and parse findings; it
does not choose a chart shape.

### `src/datareel/table_interpretation.py`

Source-independent column profiling, shape/role/unit inference, confidence,
alternatives, frequency, and normalized preview. It produces the versioned
`TableInterpretation` consumed by the API and persisted in `ProjectSpec`.

### `src/datareel/dataset_inference.py`

Source-neutral deterministic suggestions for column roles and numeric units.
It consumes existing Dataset types and data-quality findings, returns a
non-mutating inference report, and never makes an unconfirmed selection.

### `src/datareel/dataset_review.py`

Local source-neutral review orchestration. It combines imported and computed
quality findings, proposes explicit `TransformationRecord` objects, records
accept/reject decisions, and creates a new Dataset revision only for accepted
operations. Importers and quality checks do not apply transformations.

### `src/datareel/dataset_to_price_series.py`

Explicit temporary adapter from user-selected Dataset columns to the current
normalized generic numeric `TimeSeries` (with `PriceSeries` retained as a
compatibility name). It accepts explicit unit and formatting metadata. A
parser-recognized missing numeric observation remains recorded in the Dataset
and quality report but is omitted from that selected series without imputation;
invalid datetimes, malformed numeric text, and ambiguous columns still raise
structured conversion errors with stable codes. Probability remains the only
`0..1`-bounded unit.

### `src/datareel/analysis.py`

Source-independent deterministic analysis:

- UTC normalization,
- sorting,
- duplicate handling,
- largest movement.

### `src/datareel/charting.py`

Diagnostic Matplotlib line, bar, pie, and donut output. It consumes validated
`ChartSpec` and its referenced series or prepared Dataset category data rather
than owning a parallel presentation configuration.

### `src/datareel/cli.py`

Command orchestration, selection, serialization, output paths, and user-facing errors.

---

## 4. Current flow

```text
URL
→ slug
→ event
→ selected markets
→ selected outcomes
→ price history
→ normalized probability series
→ largest movement
→ VideoInput
→ JSON + PNG
```

---

The CSV bridge remains separate from the Polymarket connector:

```text
CSV/TSV or pasted-table parser -> Dataset -> TableInterpretation
-> confirmed columns -> TimeSeries
-> existing analysis -> VideoInput -> dataset/quality/series/highlight JSON + PNG
-> Remotion MP4
```

`chart-polymarket` is a separate event-level orchestration path. It reuses the
connector's resolved `EventInfo` and fetched Yes `PriceSeries`, then builds one
combined multi-line or category ChartSpec. For category charts, the
source-independent analysis layer produces a union-timestamp timeline with
last-known-value carry-forward after all markets have an initial observation.
The CLI uses that verified timeline for both PNG final values and Remotion MP4
animation; renderers do not fetch, align, or interpolate prices.

`chart-csv-multi` and `chart-csv-files` reuse the same orchestration after an
explicit source-neutral Dataset conversion. The web import flow proposes that
selection from `TableInterpretation`; CLI flags remain explicit and compatible.
`dataset_to_price_series.py` owns
wide-column, long-row, and per-file conversion to the ordered `TimeSeries`
collection. CSV parsing remains in `tabular.py`; the adapter does not know CSV
syntax. Recognized missing numeric observations are omitted per series, while
invalid selected cells and duplicate selected observations are rejected before
the shared timeline is created.

`plotize chart` is the primary temporal chart command. It loads the selected
source, detects movements per source series, ranks the combined candidates, and
passes the selected verified movement to ChartSpec, PNG, and VideoInput.

The current CLI continues to select probability series only, but the shared
series and video contracts support numeric probability, percent, currency,
count, number, and custom units. This is not chart recommendation.

## 5. Planned input architecture

Each input source should convert into a source-neutral dataset contract.

```text
Polymarket connector
CSV importer
pasted-table importer
Google Sheets connector
finance connector
sports connector
        ↓
normalized dataset
```

Connector responsibilities:

- retrieve or parse data,
- preserve source metadata,
- expose detected columns and types,
- report source-specific errors,
- never decide the final chart or story.

---

## 6. Data interpretation layer

Responsibilities:

- detect time, category, and numeric columns,
- infer units,
- detect duplicates,
- identify missing values,
- detect inconsistent percentage formats,
- detect suspicious outliers,
- propose transformations,
- require confirmation before destructive changes.

The implemented core is deterministic and does not use an LLM. Transformations
remain explicit and testable. Future AI may explain an unusual table, but it
must not replace parsing, profiling, validation, or numeric inference.

---

## 7. Planned chart recommendation layer

Input:

- normalized dataset,
- dimensions and measures,
- unit metadata,
- intended output mode.

Output:

- ranked compatible chart specifications,
- explanation of suitability,
- rejected/incompatible chart types.

Initial chart families:

- line,
- bar,
- horizontal/ranking bar,
- pie/donut,
- scatter,
- slope/before-after.

Recommendation may use rules first and AI for explanation or ranking. Compatibility must not depend solely on an LLM.

---

## 8. Planned story/highlight layer

This layer should create multiple structured candidates.

Example candidate fields:

```text
type
title
start/end scope
series involved
verified metrics
score
reason
supported chart types
```

Candidate types may include:

- largest rise,
- largest drop,
- movement in predefined timeframes,
- full-period trend,
- high/low,
- turning point,
- volatility,
- crossover,
- category difference.

The user chooses the final candidate.

---

## 8.1 Story-moment discovery boundaries

`project_highlights.py` owns deterministic movement selection, human-readable
movement presentation metadata, and shared conflict-free annotation scheduling.
It never searches external sources.

The same module creates/edits user-defined `CustomHighlightSpec` annotations.
They carry manual title/time ranges and optional series association, never
fabricated movement statistics. They are persisted separately from candidates,
but use the same StoryMoment copy, fade/non-overlap planning, line zones,
category annotation area and preview/export adapters. Create/replace routes are
revision-gated; deletion and text overrides reuse existing highlight/story routes.
See `custom-highlights.md` for the v2 contract boundary.

`edit_story_moment_presentation()` is the common service for editing selected
movements, research events and custom moments. It validates an optional
`StoryMomentPresentation` against the dataset bounds and selected series,
delegates title edits to the existing active-copy service, and replans the same
timeline. Routes only apply revision guards and persist the result. Original
facts remain immutable; render adapters resolve effective display timing/IDs.
Research merges preserve overrides, and series selection rejects removal of an
explicitly targeted series until its highlight is edited/removed. The existing
exact-observation movement-edit API remains separate and retains its semantics.

`project_research.py` owns project-scoped discovery, recovery policy, cache keys,
persistence, and selection. `research_events.py` owns the source-neutral
autonomous request/response contracts plus explicit validation, deduplication,
transparent score components, and temporal-diversity ranking. The separate
module is justified because event validity is reusable domain logic, while
project orchestration remains concerned with revisions and story-moment
persistence. Perplexity/custom adapters remain behind the provider protocol.
Discovery sends one compact, full-range request containing confirmed
`ai_context`, clean series labels, and optional movement windows. At most one
recovery request is made when the first response is empty, invalid, or clearly
incomplete. The autonomous prompt performs hypothesis discovery, natural web
search, verification, coverage expansion, and final selection inside that one
call. A broad multi-year response containing only one validated event triggers
the single recovery with the exact deterministic coverage shortfall.

The v11 prompt deliberately uses independent reporting for broad discovery and
primary/official sources for verification. Provider-facing assessments keep
topic relevance, significance and news prominence separate instead of assigning
every compact result the same significance. Explicit primary-source excerpts
retain event/date evidence ownership. The compact legacy response remains
readable; new persisted score components add `news_prominence` inside the
existing extensible dictionary, not a public schema migration.

Python, API and web default to 12 choices; explicit 1-20 requests remain valid.
The provider output allowance scales with that request (12,000 tokens by default,
8,000 floor / 16,000 cap), not with additional LLM calls. Search/fetch URL metadata
accepts both returned `results` and `contents`. Strict source ownership and event
validation are unchanged. Cards progressively reveal the list and suppress exact
normalized title/summary duplication, while preserving genuinely distinct text.

Coverage is evaluated after event deduplication. Three or more events with at
least 75% citing one normalized source host and no independent reporting can
trigger one targeted recovery even for a month-long chart. Three or more events
with at least 75% in one category and mean significance below 0.65 are another
signal. These checks never reject valid events or force source/category quotas.
No auth, rate-limit or transport failure triggers coverage recovery. A failed
recovery preserves validated primary events; no third call exists.

Candidate extraction is separate from final top-N: the agent may return twice
`max_events`, capped at forty, under the existing token ceiling. Recovery receives
a bounded, typed subset of already retrieved sources, including publication dates;
these remain untrusted evidence until normal validation. Citation aliases resolve
only to observed document URLs, preserving path/query identity. Strong primary
source concentration with a minority of independently supported events can trigger
recovery for an underfilled pool; one independent citation no longer suppresses it.
Full strong varied results and exhausted output allowances do not force recovery.
Optional source-owned excerpts allow a safe alternative primary after complete
validation. Primary/event/date evidence IDs remain bound to their real source.

v12 keeps those budgets but distinguishes date-evidence failures in targeted
recovery feedback. Explicit English month abbreviations with periods, ordinal
days and unambiguous year-first dates are accepted; wrong explicit years and
relative/ambiguous dates are not converted from article publication metadata.
Event-type equality no longer turns two shared entity words into duplicate
developments. Temporal-cluster recovery requires at least three validated events
in at most 20% of a range of at least fourteen days, plus unused dated material
from two publishers more than seven days outside the cluster. Those publication
dates indicate a discovery gap only; normal event verification remains mandatory.
There is no per-period selection quota or new provider call beyond the existing
one-recovery ceiling. Stage diagnostics correlate candidate titles/dates and
source hashes without logging URLs/query parameters; rejected date excerpts and
discovered-source metadata are bounded DEBUG-only diagnostics.

Structured internal logs record primary/recovery call counts, returned events,
deterministic rejects, duplicate removals, cache hits, and final event counts.
These diagnostics are not part of the normal user-facing response.
They also include deduplicated validated-event count, source-organization proxy
count, dominant-source share, independently reported events, category count,
temporal span fraction and unresolved coverage warnings. Agent logs report
returned search/fetch batches and source count, without queries or credentials.
The source-organization proxy collapses common editorial/IR subdomains but is
not a corporate-ownership registry. See `research-discovery-quality.md`.

Additional counters separate extraction/schema parsing, deterministic rejection
reasons, deduplicated candidates before ranking, and result-limit omissions.
Final decisions identify stable event IDs/dates/hosts. Query fingerprints and
allowlisted completion/limit metadata never expose raw searches or credentials.

Provider output is untrusted. A candidate cannot reach `ResearchHighlightSpec`
unless it describes a specific external action, has supported event-date
evidence, falls inside the chart's hard date range, and clears relevance and
specificity thresholds. Publication dates are never substituted for event
dates. The structured response explicitly separates measured values from
external events; deterministic phrase, number, context, and history-page checks
provide an independent second gate. Movement windows guide discovery only; a
validated event is related to a movement afterward and only
when temporal and series relevance both apply. Rejection reasons are retained
as project diagnostics and are not rendered as cards.

The API exposes a local Premium capability instead of inventing account
entitlements. Both sources converge at `HighlightTimelineEntry` and
renderer-neutral `StoryAnnotation`. Canonical research timestamps remain factual
evidence. A separate deterministic display interval gives point events readable
line-region geometry without inventing movement values or an inferred causal
claim. The same story annotation drives Python preview/PNG/HTML and Remotion MP4
rendering.

## 9. Planned language layer

The language generator receives only verified facts and selected presentation context.

Allowed outputs:

- hook,
- title,
- annotation,
- explanation,
- caption,
- narration.

It must not:

- recompute facts,
- change the selected timeframe,
- invent causes,
- imply unsupported certainty.

External research remains a separate sourced story-moment subsystem rather
than a movement wording mode. Copy editing belongs to story-moment selection,
not a separate workflow stage.

---

## 10. Planned rendering architecture

### Chart renderer

Must support:

- static PNG,
- later SVG,
- interactive HTML/embed,
- reusable chart specifications,
- consistent formatting and annotations.

### Video renderer

Separate Remotion application:

```text
verified chart/story specification
→ TypeScript validation
→ Remotion composition
→ MP4
```

The renderer owns presentation, not data analysis.

The CLI builds one `ChartSpec` from verified series and selected movements,
passes it with those series to the PNG renderer, and embeds both in `VideoInput`
for the MP4 renderer. Renderers do not perform analysis or movement detection.

---

## 11. Planned export architecture

Initial high-value exports:

- PNG,
- interactive HTML/embed,
- 9:16 MP4.

The same underlying project should support different presentation profiles:

- social,
- LinkedIn,
- report,
- embed.

Presentation profiles may alter layout and wording but not source facts.

---

## 12. Future web architecture

The local FastAPI/SQLite runner is implemented. The following remains the
future hosted deployment architecture:

```text
Next.js
  ↓
FastAPI
  ↓
PostgreSQL
  ↓
render jobs
  ↓
Remotion/chart workers
  ↓
object storage
```

---

## 13. Important architecture constraints

- source connectors do not own analysis,
- AI does not own numerical truth,
- text providers receive only `VerifiedStoryFacts`, and their structured output
  is validated before it can be used,
- chart recommendation is constrained by data compatibility,
- transformations are visible,
- story candidates are structured and reproducible,
- users can choose timeframe/story,
- export modes share a common project specification,
- static line PNG and HTML embed exports share one validated `ChartSpec` and
  `TimeSeries` payload; HTML is self-contained and does not fetch data,
- project state must be reproducible and versionable.

### Scheduled highlight moments

The core creates and persists one conflict-free `highlight_timeline` for every
enabled story moment. Line charts retain readable end-anchored story windows.
For temporal bar, pie, and donut charts, each interval starts when the canonical
data clock reaches the verified movement start and ends at its verified end.
When category intervals overlap, the earlier interval ends at the next exact
start so only one large annotation is visible. Moments retain chronological
order and never overlap.

When the chosen duration cannot fit all enabled highlights, Plotize preserves
the selection, records the minimum duration in `highlight_schedule_warnings`,
and blocks MP4 export rather than compressing or dropping a story moment.
Line charts show a faded vertical range and the story moment's active copy above
the plot. Category charts do not replay a delta segment or arc: they emphasize
the complete verified bar or slice while its normal data animation continues,
and subtly dim other categories. Bar, pie, and donut layouts reserve one fixed
story-text band below the title using the worst-case enabled annotation.
Technical movement facts are opt-in presentation details.

### Text commits and temporal value axes

Chart titles, display labels, formatting text, color hex text, and highlight
titles use a shared three-second idle commit. Inputs remain local while typing.
Blur, Done, internal link navigation, and export drain pending saves before
continuing. Design/highlight mutations are serialized against the latest project
revision. Browser-local draft storage retains edits until the API confirms them;
hard reloads recover an interrupted save without replacing saved project facts.

Temporal line and bar charts share an upward-only value-axis evaluator. The
resolved visual spec carries optional `axes.upward_scale` with a fixed lower
bound and positive data-unit padding. Padding is ten percent of the initial
zero-inclusive value span/magnitude (0.1 for an all-zero initial state), never
the future high. All-negative initial states add enough fixed headroom to keep
zero visible. The upper bound is the running record high plus this padding;
zero remains available as the bar baseline. The fixed lower bound includes all
verified negative values. All eligible temporal categories contribute before
Top-N selection; a descending race's visible leader is also their maximum.
Timestamp-linear sampling makes expansion continuous and exact,
without an easing lag or a mutable previous-frame accumulator. Nice tick values
are generated inside the domain and never enlarge it. Explicit numeric axis
bounds remain authoritative except the standard probability `0..1` domain,
which describes the unit and may be scaled for presentation. The persisted
`design_profile.dynamic_axis_scaling` toggle defaults to true for line and bar
charts. When disabled, PNG/HTML and MP4 use the full fixed domain with no
upward-scale plan. When enabled, PNG/HTML use the final running-high domain;
animation uses
the same resolved plan at each canonical timestamp. Purely static charts retain
their full-dataset nice domain.
