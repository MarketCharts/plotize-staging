# Plotize project context

## Hosted Storage (SaaS Phase 4)

Hosted startup now requires a migrated least-privileged PostgreSQL connection.
Verified principals scope project metadata and JSONB revisions through RLS and
transaction-local identity. Projects can be listed/reopened/deleted in the web
UI; all existing edit/import routes share this storage. Local SQLite is intact.
Hosted disk-backed previews/exports are explicitly unavailable pending private
storage/workers. See [postgresql.md](postgresql.md) and Phase 4 in the SaaS plan;
the Phase 3 storage description below is historical.

## Authentication (SaaS Phase 3)

Supabase SSR signup/verification/login/logout/refresh/recovery and FastAPI JWT
verification now extend the Phase 2 Principal/owner contracts. Local SQLite and
portable schemas remain compatible; no PostgreSQL/storage migration occurred.
Mock auth/JWKS and browser smoke tests do not prove live email delivery. The
owner must configure a dev Supabase project using [authentication.md](authentication.md).
The latest [SaaS launch plan](SAAS_LAUNCH_PLAN.md) supersedes historical baseline
counts below and records unresolved launch/security gates. Do not treat this
as production multi-user readiness or restore anonymous hosted access.

## Rebrand (2026-11-25)

The product/UI/docs are Plotize. Prefer the `plotize` CLI, `/api/plotize` browser
proxy, `PlotizeShort` composition and `PLOTIZE_*` settings. Legacy names remain
working aliases. Existing `datareel.*` saved contracts, Python imports,
database/volume paths and browser drafts are deliberately unchanged. No project
migration or production domain is introduced. The SVG mark/wordmarks are bundled
in web public assets and copied into the standalone Docker image.
See [rebranding.md](rebranding.md) for exact verification and known failures.
Final browser results: 59/59 visual QA and 31/31 regular workflow cases pass;
screenshots were opened at all four viewports. The broad Python run has 838
passes and six existing failures, not an all-green claim. Both TypeScript
checks, Ruff, 183 renderer tests, schema drift checks and Docker smoke tests pass.

This is the shortest reliable handoff for a new human or coding agent.

## Design customization (2026-11-24)

Style changes are controlled palette/spacing patches. Fonts, typography and
mark styles change only with explicit `apply_template_typography`; title/series
text, selections, AI context, timing and other controls are preserved. Existing
five profile IDs remain stable, with curated type/mark identities and thumbnails.
Eight vendored Google Fonts families (1.72 MB including licenses) plus two
legacy choices provide ten fonts. Assets and individual OFL notices live in
`src/datareel/assets/fonts`. Visual resolution registers fonts with Matplotlib,
embeds regular/bold files in resolved typography CSS and waits for browser font
loading before Remotion capture. Arial/Georgia/Liberation aliases map to portable
DejaVu equivalents while preserving saved logical names; unsupported legacy
names still resolve to a disclosed portable fallback in visual metadata.

Duration fields now accept finite 1-600 second decimals; Remotion rounds frames
once. Factories retain the 30-second new-project default and legacy stored
durations remain unchanged. `DesignProfile.axis_minimum` is optional/null for
automatic behavior, applies to line and both bar orientations, and feeds shared
resolved axes. Custom dynamic padding is determined once from the initial high
minus the chosen minimum; later running records expand by the exact increase.
Tick generation remains independent. PNG axis tick weight now uses saved text
weight. Animated highlight text uses the same resolved size as PNG instead of
hardcoded 22px, sits just above the plot and stacks upward; wrapping stays fixed.
Remotion no longer multiplies configured line widths by four.

Public model fields are optional additions/widened duration types; regenerate
OpenAPI/client together. Existing saved titles, data and manual settings are not
rewritten. Nearest bundled font weights are used where a family lacks a requested
weight; raster anti-aliasing can still differ between Matplotlib and Chromium.

Verification: 813 Python tests pass, with 9 skipped, 4 MP4 goldens deselected
and the same four unrelated import-label/bar-orientation failures. The renderer
has 181 passing tests; both TypeScript checks and the production web build pass.
Saved OpenAPI equals the running schema and its TypeScript client is regenerated.
The complete visual suite passes 59/59, added font/minimum/fractional-duration
persistence checks pass at all four viewports, and the final desktop/mobile
layout rerun passes 2/2. No assertions were skipped or weakened. An initial QA
attempt had dev-server action errors during a simultaneous build; a sequential
clean run passed. No paid services or deployment were used.

Opened and inspected design controls at desktop/laptop/tablet/mobile sizes,
the full desktop template selector, Matplotlib preview, Remotion stills at
frames 0/180/367 and an active-highlight frame, plus frames extracted from the
actual MP4. A 12.25s, 1080x1920/30fps export produces 368 frames (12.266667s),
confirming nearest-frame quantization. Representative diagnostics/artifacts are
under `tools/ui-qa/ui-qa-results/design-*`; full-suite screenshots/report are
archived under `archive/2026-11-24T18-29-18-029Z` in that directory.
Static PNG previews intentionally show the final data state; animated following
domains and in-flight highlights can differ by frame. Pixel-identical raster
anti-aliasing is not claimed. Only supplied font variants are used; missing
weights resolve to the nearest available real face, not a size-based workaround.

## Research sparse extraction and titles (v13, 2026-11-22)

Bitcoin logs show 57 sources, five candidates and three final events, with no
ranking losses and no recovery. Broad-source sparse results in long ranges can
now trigger the existing single budget-guarded recovery. Country/company/Dr.
abbreviations no longer get split into incomplete headlines. Significance,
independent prominence and category diversity receive modestly higher weights;
movement proximity no longer affects event ranking. No new providers, calls
beyond the existing ceiling, public contracts or frontend logic. See
`research-discovery-quality.md` for exact gates, weights and limitations.

## Research date validation and completeness (v12, 2026-11-19)

The inspected Docker run extracted the missing NVIDIA transition, but rejected
it for unsupported date evidence; all five primary candidates failed that check.
Recovery ran once; four later events survived, with no ranking-limit omissions.
Raw rejected excerpts were not retained, so their precise syntax is unknown.
v12 recognizes explicit dotted-month/ordinal dates, rejects wrong explicit years,
and passes specific validation failures into recovery. Reporting financial/trial/
study/election results is an external action, not a generic value observation.
The generic-event-type/two-shared-words deduplication shortcut is removed.
An evidence-gated temporal-cluster check reuses existing material within the
same two-call/token limits. Default extraction remains 24 candidates and final
selection 12. Candidate-stage logs and source-backed regression anchors now
separate discovery, validation, deduplication and ranking; live recall is not
claimed. Saved research/public contracts remain compatible. See
`research-discovery-quality.md` for source dates, benchmark scope and verification.

## Research extraction and source ownership (v11)

The model may emit up to twice the final result count (24 candidates for the
default 12, global cap 40). Final validation/deduplication/ranking remain Python.
One targeted recovery can reuse bounded retrieved-source excerpts and original
publication dates before further search. Sparse, strongly concentrated primary
sources trigger recovery even if one event has independent support; a full strong
varied set or exhausted provider allowance does not force it. Safe URL aliases
match only observed documents. Independent primary alternatives need their own
validated event/date excerpts; evidence ownership is never reassigned by label.
Token/call caps, low preset, saved highlights and public contracts are unchanged.
See `research-discovery-quality.md`; live recall remains unverified.

## Research choices (2026-11-18)

The backend/API/web default is now 12 events, retaining explicit 1-20 overrides.
Prompt v10 requests 8-12 strong choices when justified, not filler. Perplexity's
response allowance scales from 8,000 to at most 16,000 tokens (12,000 by default)
without adding calls or changing the configured low preset. Fetched sources in
`contents` now participate in the same strict URL/evidence validation as `results`.
New safe diagnostics separate parsing, validation, dedupe and result-limit losses;
query fingerprints/status/limit metadata help expose provider bottlenecks.
The web progressively reveals results and omits duplicate title descriptions.
Saved research, titles and presentation overrides remain intact. All testing
uses fixtures; live recall is not claimed. See `research-discovery-quality.md`.

## Highlight presentation edits (2026-11-18)

Your story offers a compact Edit highlight form for movements, research and
custom moments. Optional `presentation_override` stores aware display dates and
stable affected-series IDs separately from original facts/citations. The shared
scheduler and PNG/HTML/MP4 adapters resolve those overrides; no movement
statistics or research event dates are recalculated. Cancel never writes;
restore keeps the chosen title. Research refresh and candidate regeneration
retain saved overrides. Adjusted projects and renderer inputs use schema 2.0;
unadjusted v1 projects still load. See `custom-highlights.md`.

## Custom highlights (2026-11-16)

Data movements now offers a compact optional custom-highlight form: title,
UTC start/end, and optional series. `ProjectSpec.custom_highlights` stores
`CustomHighlightSpec` with manual active copy and no numerical movement facts.
It is separate from detected candidates and research events, reuses the shared
schedule/title/render paths, and remains editable/removable in Your story.
The older exact-observation manual-movement feature is unchanged.

Adding the first custom highlight upgrades that project to schema 2.0; renderer
inputs containing `source_type: manual` also use 2.0. Current readers accept
both 1.0 and 2.0. Normal projects/renderer inputs retain 1.0, and the frozen v1
catalog/fixtures remain intact. Deploy the paired Python/TypeScript readers.
See `custom-highlights.md` for routes, tests and preview limitations.

## Research discovery coverage (2026-11-16)

Prompt `autonomous-events-v9` separates independent-news discovery from
primary-source verification. New provider responses include separate relevance,
significance, specificity and news-prominence assessments plus explicit
primary-source event/date evidence. Older compact responses still load; missing
significance is neutral (0.5), not an assumed high score. Stored highlights and
public ProjectSpec/API contracts are unchanged.

One primary call remains the normal path. At most one targeted recovery can
address demonstrated source concentration without independent reporting, weak
narrow categories, empty/mostly invalid results, or broad multi-year
undercoverage. No source/category quota discards valid events. Cached identical
requests cost no further calls; the prompt-version bump invalidates older search
keys once. Safe logs include lightweight coverage and returned search/fetch
batch counters as well as existing usage/cost. These are diagnostics, not proof
of comprehensive research. See `research-discovery-quality.md` for tests and
limits. This change was evaluated with mocks; no paid requests were made.

## Lower-cost research default (2026-10-22)

The existing Agent API adapter now defaults to `low`, also in Compose and the
environment example. The prompt, schema/source/date validation, cache and optional
recovery policy are unchanged. Safe `research_provider_usage` logs expose only
returned token counts and numeric cost components (including total when supplied),
not credentials, prompts or raw usage metadata. Missing costs remain unknown.
Existing saved highlights require no migration. See `deployment.md` for restart
and optional authenticated test commands.

## Provider migration (2026-10-18)

Research uses Perplexity Agent `/v1/agent`, `PLOTIZE_PERPLEXITY_PRESET=low`,
typed output/citations, and the unchanged autonomous event-quality/date checks.
The old Sonar model/reasoning variables are removed from Compose and examples.
Movement titles explicitly receive the allowed external source IDs (normally
empty), with verified project facts as authoritative evidence. Source-reference
validation remains strict; identical rejected calls and auth-recovery calls
are not repeated. Credential, quota, timeout, schema and verification errors
preserve saved work and produce actionable messages.

Live Gemini checks passed for single/multi-series projects, including the saved
2028 presidential-election project after the context-aware numeric validator
fix. Known topic years and complete version/name identifiers are not measures;
unsupported percentages and mismatched units/dates remain rejected.
The configured Perplexity credential matches the root `.env`, but its minimal
Agent request returns HTTP 401 with a billing/credit/quota error category.
Research is **not live-verified** until the account's API balance/billing/quota
is corrected. See `deployment.md#ai-provider-checks` for the
safe opt-in diagnostic script and root `.env` configuration.

## Multi-series AI reliability (2026-10-15)

AI-only semantic names now remove repeated question framing without changing
source labels or values. Movement wording stays bound to the selected outcome;
research uses the project AI context as its overall topic. Ordinary hyphenated
names are accepted, invalid siblings do not discard valid generated items, and
failed title responses are not cached. Provider failure returns HTTP 502 with
safe retry guidance rather than a successful empty research result. Existing
titles/events survive errors; the UI shows explicit completion/error states and
bounded timeouts. See `architecture.md` for the request/validation boundary.

## Current local milestone (2026-08-10)

The preferred workflow is now a saved, versioned `ProjectSpec` operated through
`plotize project ...` and `plotize export`. It supports Polymarket events,
single CSV, multiple CSV files, and pasted tables; deterministic quality review,
chart recommendations, movement candidates, editable highlights and a
conflict-resolved story timeline; per-story-moment active copy with deterministic
defaults, optional guarded AI alternatives, and manual edits; independent cited
research highlights; five design profiles; and PNG,
self-contained HTML, and Remotion MP4 export.

Supported chart families are line, vertical/horizontal bar, pie, and donut.
Line and temporal bar/race charts share an upward-only dynamic value axis with
fixed data-unit padding. Design and export exposes a persisted **Dynamic value
axis** toggle, ON by default. OFF restores the full range from the first frame.
Probability ChartSpecs retain their `0..1` unit bounds; those standard defaults
no longer block dynamic presentation. PNG/HTML share the final resolved domain.
Temporal multi-series bar/pie animation uses the union of observed timestamps
with last-known-value carry-forward. No smoothing or analytical calculation is
performed by renderers.

The local FastAPI foundation now provides project/import/editing routes and
durable SQLite/filesystem export jobs for PNG, HTML, and MP4. A deployable
single-host Compose setup runs its local worker separately from the API; it is
still deliberately replaceable by a later shared external worker. `apps/web` is a minimal
Next.js import/review flow generated from the FastAPI OpenAPI contract. It
previews backend-parsed columns, inference, quality findings, ambiguity, and
transformations before an explicit project-create request; chart editing views
are still pending. The chart-selection view renders backend-ranked compatibility,
explicit series/chart choices, and a PNG artifact preview from the saved
ProjectSpec; free-form editing remains pending. There is no hosted database,
account system, external queue, or cloud renderer. Existing source-specific
commands remain compatibility paths; new workflows should use [cli.md](cli.md).

The Next.js highlight workspace presents visual movement cards and an
independent AI Research / Premium tab. It creates, edits, selects, and removes
movement or cited research story moments and renders their backend-resolved
timeline. Browser code never calculates highlight values, shares, durations,
directions, or timelines.

AI Research now exposes only validated external events. A search-enabled model
receives one compact request covering the complete chart range, clean semantic
series labels, and optional movement windows. It returns structured event
candidates with event dates kept separate from publication dates. One recovery
request is allowed only when the first response is empty, invalid, or clearly
incomplete; one validated event across a broad multi-year range is treated as a
coverage shortfall. Deterministic validation rejects generic/history pages, unsupported
dates, out-of-range claims, data observations, and weak topic matches. Valid
events are deduplicated, ranked, temporally diversified, cached by the normalized
request, and remain unselected until the user adds one.

The Next.js **Highlights & Titles** workspace owns the user-facing title choice.
A selected movement immediately receives three to five deterministic suggestions
and one active title without an LLM call. Deterministic suggestions, explicitly
requested AI alternatives, and manual editing are parallel ways to update the
same persisted `active_copy`; internal contract names remain unchanged. **Done**
saves a dirty manual title and collapses the card. A selected cited research
event starts with a short research-backed title and uses the same editor. Its
detailed summary and citations remain separate. Point events keep their exact
canonical date while a deterministic display interval gives line preview/PNG,
HTML, and MP4 a visible shaded story region.
Historical Fact, Story, and Research generation records remain readable as
compatibility history; the legacy `/text` route redirects to `/highlights`.

The workspace asks **What is this data about?** only when an AI title or AI
Research is first requested. The confirmed project-wide `ai_context` is reused
by both provider paths and survives navigation/reload. Deterministic titles,
import, charting, design, and export do not require it.
AI title requests keep that context, explicit user display names, and untouched
raw source names separate. Machine-like filename fragments are marked untrusted
and cannot leak into generated titles unless the user explicitly made that exact
text the display name.

Line-chart PNG previews show selected highlight zones and titles. Bar, pie, and
donut PNG previews show the normal chart state only; their persisted highlights
remain available to the Remotion MP4 schedule.

The Next.js design/export workspace persists one constrained profile, requests
a real PNG preview from the saved project revision, and creates durable PNG,
HTML, and MP4 jobs. It polls job status, exposes captured failure diagnostics,
and downloads registered artifacts through opaque IDs. The renderer supports
bounded 9:16 (default 1080x1920), 16:9, 1:1, and 4:5 export presets; it does
not expose arbitrary canvas dimensions or a free-form editor.

### Polymarket history ranges

Polymarket event imports expose and fetch at most ten markets. Gamma's current
Yes outcome probabilities rank the event before any CLOB history requests, so
the selectable set is the top ten markets by current probability. Equal or
missing probabilities retain Gamma's event order deterministically. Preview,
final project creation, and legacy CLI imports enforce the same limit.

Polymarket preview discovery uses Gamma market/event start metadata as a
plausible lower bound, then makes the same bounded absolute `startTs`/`endTs`
CLOB requests as final project import. Empty chunks are retained as gaps rather
than truncating discovery; the earliest and latest returned observations are
the availability bounds. This deliberately avoids both `interval=max` and
`interval=1m`. Longer ranges are fetched in contiguous 14-day requests because
CLOB rejects overly long absolute requests. Fidelity affects sampling density,
never the requested historical range. Creation refreshes the preview first, so
the selected range is verified against current history.

## Product definition

Plotize is an AI-assisted data-to-story platform.

It should let a user provide data with minimal friction, understand how the data is structured, discover several meaningful stories, choose an appropriate chart and timeframe, and export the result as a chart, interactive embed, or social-media video.

Core product promise:

```text
Find the story in your data and turn it into a useful visual output.
```

## Product priorities

1. ease of input,
2. data correctness,
3. useful story detection,
4. appropriate chart selection,
5. understandable output,
6. polished export,
7. few high-quality features rather than many weak ones.

## Intended long-term flow

```text
data import
→ interpretation and validation
→ chart recommendation
→ highlight/story candidates
→ user selects story and timeframe
→ immediate verified copy with optional AI alternatives
→ design
→ PNG / embed / MP4
```

## Planned input sources

Initial:

- Polymarket URL
- CSV
- pasted/manual table

Later:

- Excel
- Google Sheets
- finance APIs
- sports APIs
- other prediction markets

## Planned chart families

- line
- vertical bar
- horizontal/ranking bar
- pie/donut
- scatter
- slope/before-after

The application should recommend only compatible chart types.

## Planned story detection

- largest rise
- largest drop
- strongest movement in several timeframes
- full-period trend
- high/low
- turning point
- volatility spike
- crossover
- fastest growth
- strongest category difference

The user should choose among several candidates rather than receive one opaque automatic decision.

## Planned AI role

Allowed:

- chart recommendation explanation,
- title,
- hook,
- annotation,
- explanation,
- caption,
- narration,
- platform-specific wording.

Not allowed:

- numerical calculation,
- hidden data modification,
- invented causes,
- unsupported claims.

## Current implementation

The final local project CLI milestone is complete. The canonical flow is:

```text
Polymarket / CSV / CSV files / table
-> Dataset revision and quality report
-> selected TimeSeries
-> chart recommendations and movement candidates
-> ChartSpec and editable HighlightSpecs
-> active story-moment copy, optional cited research, and DesignProfile
-> saved ProjectSpec
-> PNG / self-contained HTML / Remotion MP4
```

Design settings can optionally rebase each temporal series to a shared positive
display baseline. This creates an indexed presentation only; saved source data
and verified highlight facts remain unchanged.

The source-specific flows documented below remain implemented compatibility
paths. They are not the preferred reproducible workflow.

Current flow:

```text
Polymarket URL
→ event
→ markets
→ outcomes
→ historical probability data
→ normalization
→ largest movement
→ JSON + PNG
```

The web import flow preloads an event before project creation. It presents
stable market slugs rather than title matching, verifies usable Yes/No history,
and calculates the selected outcomes' shared observed range as the maximum
first timestamp through the minimum last timestamp. Project creation rechecks
this availability against the live connector.

Current package version: `0.1.0`.

CSV time-series flow:

```text
CSV -> Dataset -> selected datetime/probability columns -> PriceSeries
-> normalization -> largest movement -> VideoInput -> JSON + PNG
```

CSV multi-series flow:

```text
wide columns, long time/category/value rows, or separate CSV files
-> explicit Dataset-to-TimeSeries adapter -> ordered TimeSeries collection
-> line ChartSpec, or carry-forward category timeline -> bar/pie/donut ChartSpec
-> PNG + VideoInput -> Remotion MP4
```

The command requires `wide` or `long` explicitly for a single file; it does not
guess the structure. Category timelines use union timestamps only after every
series has a first observation, with last-known-value carry-forward and no
smoothing or interpolation.

Polymarket event-chart flow:

```text
Polymarket event -> selected markets -> each Yes outcome PriceSeries
-> line ChartSpec, or carry-forward category timeline -> bar/pie/donut ChartSpec
-> PNG + VideoInput -> Remotion MP4
```

Category timelines use the union of observed timestamps after every selected
market has its first observation. Each frame carries forward only the last
observed value; there is no interpolation or smoothing. Line charts keep the
first selected market's legacy movement annotation. Category charts omit it.

The shared `TimeSeries`/`VideoInput` contracts are versioned generic numeric
contracts. `PriceSeries` remains a compatibility name. They support
probability, percent, currency, count, number, and custom units with explicit
unit metadata and formatting; CLI probability workflows remain unchanged.

Current source files:

```text
src/datareel/
├── __init__.py
├── url_parser.py
├── polymarket_client.py
├── models.py
├── analysis.py
├── charting.py
└── cli.py
```

The source tree also includes `dataset.py` (generic Dataset contracts),
`tabular.py` (shared tolerant delimited-table parsing),
`table_interpretation.py` (column profiles plus shape/role/unit confidence), and
`dataset_to_price_series.py` (the explicit Dataset-to-TimeSeries adapter).

## Current CLI

New work should use `plotize project ...` followed by `plotize export`.
See `docs/cli.md` for the hierarchy and end-to-end examples. The commands below
remain available for backward compatibility.

```bash
plotize demo --output-dir output/demo
```

```bash
plotize analyze \
  --url "https://polymarket.com/event/<slug>" \
  --start "<timezone-aware ISO datetime>" \
  --end "<timezone-aware ISO datetime>" \
  --market all \
  --outcome yes \
  --window-minutes 15 \
  --output-dir output/latest
```

```bash
plotize analyze-csv \
  --file data/probabilities.csv \
  --time-column observed_at \
  --value-column probability \
  --label "Approval probability" \
  --window-minutes 60 \
  --output-dir output/csv
```

`analyze-csv` requires timezone-aware ISO-8601 timestamps and values in the
inclusive probability range `0..1`. It deliberately does not convert
percentages, currencies, or counts for the current renderer.

Successful CSV analysis writes `dataset.json`, `quality-report.json`,
`series.json`, `highlight.json`, `video-input.json`, and `chart.png` to the
chosen output directory.

```bash
plotize analyze-table \
  --file data/probabilities.txt \
  --time-column observed_at \
  --value-column probability \
  --label "Approval probability" \
  --window-minutes 60 \
  --output-dir output/table
```

`analyze-table` also accepts `--text` instead of `--file`; it detects tab,
comma, and semicolon delimiters and produces the same six outputs.

## Local video workflow

The canonical saved-project workflow invokes Remotion from Python:

```bash
plotize export output/example/project.json \
  --format mp4 \
  --output output/example/video.mp4
```

Python validates Node, npm, and the renderer path, derives `VideoInput` from the
saved project, captures subprocess output, and fails clearly. Direct
`npm run render` remains available for renderer development.

## Important current limitations

- project chart support is limited to line, bar, pie, and donut,
- Optional movement AI copy needs `PLOTIZE_TEXT_*` configuration. Independent AI
  Research discovery needs `PLOTIZE_PERPLEXITY_*` (or the custom source-search
  connector) plus the local Premium capability flag. It stays visibly locked
  without a provider and never blocks deterministic movement highlights,
- HTML interaction is intentionally lightweight SVG hover inspection,
- no smoothing, chart-recommendation AI, or causal research,
- direct `/market/<slug>` remains a legacy connector limitation,
- local FastAPI, SQLite/filesystem export jobs, and guided Next.js import,
  chart, Highlights & Titles, design, and export workspaces exist; hosted database,
  external queue, accounts, or cloud rendering do not.

## Current video renderer

The local Remotion renderer is available under `apps/renderer/`:

```text
video-input.json
→ validated TypeScript input
→ animated line, bar, pie, or donut chart
→ vertical MP4
```

## Remaining future work

1. validate the local project workflow with real user projects,
2. add richer accessible HTML interactions without changing ChartSpec truth,
3. improve production chart templates and responsive clutter handling,
4. consider additional deterministic highlight families,
5. add guided Next.js import, editing, and export views,
6. replace local persistence/runner with hosted storage and cloud rendering,
   then add accounts and billing.
# Line Timing And Stroke Parity (2026-11-24)

Line reveal uses duration minus min(1 second, 10% of duration), regardless of
highlight count. The renderer maps the reveal endpoint to the exact corresponding
frame and samples the same canonical timestamp for values, dynamic axes and dates.
Legacy shortened line `data_timeline_seconds` no longer truncates this clock.
Category-chart timing is unchanged. Late line annotations are packed into readable,
non-overlapping presentation windows before the video ends; their evidence dates
remain unchanged. Line stroke metadata is canvas pixels, converted to points at
the PNG DPI rather than interpreted directly as Matplotlib points.

Verification: 183 renderer tests, renderer typecheck, Ruff, 136 focused Python
tests and 8 targeted UI visual cases passed. The wider offline Python run had
834 passes, 9 skips and the same four existing failures (Polymarket punctuation,
multiple-file label casing and the csv-bar golden orientation). A real 1080x1920,
30 FPS, 60-second MP4 has 1800 frames, with reveal completion at frame 1770.
PNG and extracted MP4 stroke coverage were compared at native resolution;
remaining edge differences are approximately one pixel from rasterization and
H.264 compression, rather than a DPI-dependent thickness multiplier.
Artifacts and diagnostics: `tools/ui-qa/ui-qa-results/line-timing/`.
Reproduce with `python tools/ui-qa/verify_line_timing.py`, then the renderer's
`npm run render` using that directory's `props.json`.
