# Plotize

Optional hosted Stripe billing now connects Checkout and the Customer Portal to
the existing entitlement ledger. See [Sandbox setup](docs/billing.md).

Hosted accounts now use provisional Free/Pro quotas before Stripe integration.
See [Phase 7 entitlement setup](docs/entitlements.md) for migrations and
development plan assignment. Offline use is unchanged.

Private hosted CSV/table originals and durable review sessions now have a
Phase 5 implementation. See [hosted storage setup](docs/hosted-storage.md) for
the required owner-run private bucket/policy configuration and acceptance gates.
Phase 6 now provides opt-in PostgreSQL jobs, dedicated rendering workers and
private PNG/HTML/MP4 artifacts. See [hosted rendering setup](docs/hosted-rendering.md)
before enabling it; local SQLite/filesystem behavior is unchanged.

SaaS Phase 4: hosted project metadata and immutable revisions now use owner-scoped
PostgreSQL/RLS. Local SQLite remains unchanged. See [PostgreSQL setup](docs/postgresql.md)
for development Supabase migration commands. Hosted rendering remains disabled
by default until its private storage and workers are configured.

Plotize is the new name of DataReel. Existing projects and storage continue to
work without migration. The preferred command is `plotize`; `datareel` remains
an alias. Use `PLOTIZE_*` environment variables for new setups; existing
`DATAREEL_*` values are deprecated fallbacks. See [rebrand compatibility](docs/rebranding.md).

Line videos reveal through the selected duration minus at most one second
(59 seconds of data progression in a 60-second export). Highlight presentation
does not reserve a longer frozen ending. Line thickness is specified in canvas
pixels across PNG, HTML and MP4; PNG converts pixels to Matplotlib points.

Design profiles now apply a bounded appearance patch: titles, series names,
story selections, AI context and timing are preserved. Enable **Include template
fonts, text sizes and mark styling** to replace those custom appearance values;
leave it off to preserve them. Ten font choices include eight bundled OFL
families. PNG measures those same fonts; HTML and Remotion embed the selected
font files rather than relying on the viewer's installed fonts.

Video exports accept custom durations from 1 to 600 seconds, including decimals;
frame counts round to the nearest whole frame. New projects still default to
30 seconds. Line/bar charts offer an automatic or custom value-axis minimum,
including the X/value axis for horizontal bars. Dynamic maxima retain fixed
initial-state headroom and never shrink. Invalid bounds are rejected before save.

Tabular imports also recognize consistently double-encoded delimited rows
(an extra escaped CSV quoting layer). Uploads and pasted tables share this
conservative normalization and report it in data-quality findings. Original
numeric cell text and source hashes remain preserved. UTF-8 and BOM-marked
Unicode exports are supported; uncertain legacy encodings should be saved as
UTF-8. Ambiguous dates still require a date-format choice.

> Find the story in your data and turn it into a chart, explanation, embed, or social video.

Plotize is an AI-assisted data-to-story platform.

Its goal is to make the complete workflow from raw data to a useful visual output as simple as possible:

```text
Data
    ↓
Understanding and validation
    ↓
Relevant story/highlight
    ↓
Appropriate chart
    ↓
Title, hook, and annotations
    ↓
Image, embed, or video
```

Polymarket is the first supported source, but the long-term product is not limited to prediction markets.

The current implementation is a complete local, project-oriented CLI. It imports
Polymarket events, CSV files, multiple CSV files, and pasted tables into a
versioned `ProjectSpec`; recommends compatible charts; detects and edits
movements; generates guarded text; applies constrained design profiles; and
exports PNG, self-contained HTML, or vertical Remotion MP4 from the saved
snapshot.

## Canonical local workflow

For reproducible visual web-workflow tests without paid external calls, run
`npm --prefix apps/web run ui:visual-test`. See
[UI QA instructions](tools/ui-qa/README.md) for setup, screenshots and reports.
The shared-interface redesign is documented in [Phase 1 UI notes](tools/ui-qa/PHASE1.md).
Import/review improvements and verification are in [Phase 2 UI notes](tools/ui-qa/PHASE2.md).
Chart selection and configuration are covered in [Phase 3 UI notes](tools/ui-qa/PHASE3.md).
Highlights, title editing, and the selected-story overview are covered in
[Phase 4 UI notes](tools/ui-qa/PHASE4.md).
The responsive Design Editor is covered in [Phase 5 UI notes](tools/ui-qa/PHASE5.md).
The focused Export workflow and corrected chart compatibility are covered in
[Phase 6 UI notes](tools/ui-qa/PHASE6.md). A single temporal value series uses
Line; bar charts require actual categories or multiple value series.
The final workflow audit and Design/Export separation are documented in
[Phase 7 UI notes](tools/ui-qa/PHASE7.md). Design owns appearance and animation
behavior; Export owns format, aspect ratio, duration, FPS, jobs, and downloads.

Use `plotize project ...` for new work. Existing source-specific commands
remain compatibility paths.

```powershell
plotize project create --source csv --file data/input.csv --format wide `
  --time-column timestamp --value-columns OpenAI,Anthropic,Google `
  --unit percent --output output/example/project.json
plotize project inspect output/example/project.json
plotize project recommend output/example/project.json
plotize project chart set output/example/project.json --chart-type line
plotize project highlights select output/example/project.json --rank 1
plotize project design set output/example/project.json --profile clean
plotize export output/example/project.json --format png --output output/example/chart.png
plotize export output/example/project.json --format html --output output/example/chart.html
plotize export output/example/project.json --format mp4 --output output/example/video.mp4
```

The MP4 command invokes the renderer itself; `npm run render` remains available
inside `apps/renderer` for development. See [docs/cli.md](docs/cli.md) for all
project sources and complete examples.

PNG is the canonical unanimated final MP4 frame. Both export paths consume the
same resolved final visual specification from the saved project: layout boxes,
title, colors, final values, date, source, axes/ticks, category order, and pie
geometry. Animation affects only intermediate MP4 frames.

## Web Foundation

The Next.js application lives in `apps/web`. It uses a generated TypeScript
client from the FastAPI OpenAPI snapshot, supports a guided Polymarket event
preload (selectable market IDs, outcomes, and verified shared time ranges),
plus backend-reviewed
CSV, multiple-CSV, and pasted-table imports, and keeps all data analysis and
validation in Python. It also supports backend-ranked chart selection, explicit
series selection, and PNG previews generated from saved `ProjectSpec` exports.
The highlights workspace materializes and edits verified movement facts through
the API and displays the resolved backend `HighlightTimeline`. Detected
movements are presented as ranked visual story cards with chart-specific mini
previews, readable strength/type labels, filtering, and persistent selection.
The separate **AI Research / Premium** tab discovers clustered, cited external
events without turning them into movements or implying causality. It unlocks in
the local deployment when a research provider is configured and
`PLOTIZE_PREMIUM_RESEARCH_ENABLED=true` (Compose defaults the capability on,
but still keeps it locked without a provider key).
Research requests up to 12 strong, ranked event choices by default, with Show more
for longer lists. Smaller verified sets are valid; repeated requests reuse saved
results. See [research quality notes](docs/research-discovery-quality.md).
Research considers a larger candidate pool before final ranking and can reuse
already retrieved material for one targeted recovery. Citations remain tied to
verified source references; no event is added just to fill the list.
The **Highlights & Titles** workspace gives every selected movement immediate
deterministic title suggestions, optional explicitly requested AI alternatives,
and an always-editable active title. The editor presents deterministic and AI
generation as alternative paths, and **Done** saves pending manual edits before
collapsing the card. Selected research events use a concise research-backed
headline as their initial title while keeping the detailed sourced summary on the
event card, and support the same AI/manual editor. The single active title
is what preview and export render. Older Fact, Story, and
Research generation records remain loadable as compatibility history; the old
`/text` page redirects to Highlights & Titles.

For a missed moment, **Data movements > + Create custom highlight** adds your
own title and UTC time range directly to **Your story**, with an optional
affected series. Edit or remove it there later. Custom highlights require no AI,
do not invent movement statistics, and survive reloads and chart changes.
They use the shared highlight styling, schedule and annotation renderer. See
[custom highlights](docs/custom-highlights.md) for compatibility and preview rules.

Use **Your story > Edit highlight** to fine-tune any selected movement, research
event or custom highlight. Change its title, display dates or affected series,
then Save; Cancel leaves it unchanged. Original movement statistics and cited
event dates remain intact. **Restore original timing** resets dates/targets
without losing your title. Adjustments survive reloads and research refreshes.

The design/export workspace saves one of the five constrained profiles, renders
a PNG preview from the same project revision, and creates durable PNG, HTML, or
MP4 jobs with artifact downloads and diagnostics. Static previews render line
highlight zones and titles; bar, pie, and donut previews remain uncluttered while
their selected highlight schedules are preserved for MP4 animation.
See [apps/web/README.md](apps/web/README.md) to run it.

---

## Product vision

Most chart tools assume that the user already knows:

- how to prepare the data,
- which chart type to choose,
- which part of the data is interesting,
- how to title and annotate the chart,
- how to turn it into content.

Plotize should guide the user through all of those decisions.

The intended product flow is:

```text
1. Import data
2. Confirm how Plotize interpreted it
3. Review data-quality warnings
4. Choose from compatible chart recommendations
5. Choose from several detected stories/highlights and edit their copy
6. Customize the design
7. Export
```

The product should prioritize a few extremely useful and intuitive functions over a large number of weak features.

---

## Input methods

Initial high-value inputs:

- Polymarket link
- CSV, TSV, or plain-text delimited file
- pasted/manual table

Later:

- Excel
- Google Sheets
- finance APIs
- sports APIs
- other prediction markets

For uploaded and pasted tables, Plotize now automatically proposes:

- time columns,
- numeric columns,
- categories,
- likely units,
- missing values,
- duplicate rows,
- inconsistent percentage formats,
- suspicious outliers.

The shared parser supports comma, semicolon, tab, pipe, and unambiguous
repeated-whitespace separators; UTF-8 BOMs and quoted cells; preamble/header
detection; US/European grouped decimals; currency and percent markers;
`K/M/B/T` suffixes; missing tokens; and ascending or descending dates. It
profiles every column and distinguishes simple, wide, long, static, OHLC, and
multi-metric tables. High-confidence imports use a compact confirmation;
ambiguous date, shape, metric, or unit choices expose explicit overrides.

No data correction should happen silently. Proposed transformations must be visible and confirmable.

---

## Planned chart recommendation

The user may choose a chart manually, but Plotize should recommend only chart types that fit the dataset.

Initial chart families:

- line chart
- vertical bar chart
- horizontal/ranking bar chart
- pie or donut chart
- scatter plot
- before/after or slope chart

Examples:

```text
time series → line chart
category comparison → bar chart
ranking → horizontal bar chart
part-to-whole → pie/donut
two numeric variables → scatter plot
two states or dates → slope/before-after
```

Incompatible chart types should not be shown as equal choices.

---

## Planned story and highlight detection

Plotize should not only create a chart. It should identify useful stories inside the data.

Possible candidates include:

- largest rise,
- largest drop,
- strongest movement within 5, 15, 30, or 60 minutes,
- full-period trend,
- all-time high or low,
- turning point,
- volatility spike,
- crossover between two series,
- fastest growth,
- strongest category difference,
- longest stable period.

The user should see several ranked candidates and choose which story and timeframe to present.

Example:

```text
1. Largest drop
   68% → 41% in 18 minutes

2. Strongest recovery
   42% → 59% in 27 minutes

3. Full-period trend
   31% → 64% over seven days
```

---

## AI assistance

AI should work from verified, deterministic facts.

It may generate:

- titles,
- hooks,
- chart annotations,
- short explanations,
- captions,
- narration,
- platform-specific wording.

Movement highlights begin with deterministic Default copy derived only from
verified facts. AI wording is optional and generated only after the user clicks
**Create with AI** on a selected story moment. Manual editing is always
available, and one canonical active copy is persisted per story moment.

Semantic AI features use one optional project-wide description, shown as
**What is this data about?** Normal import never requires it. The first AI title
or AI Research action saves the answer as `ai_context` and then continues that
action. The same confirmed value is reused until edited or removed; raw upload
filenames are not treated as confirmed semantic context.

### AI Research / Premium

When Perplexity Agent research is configured, the Highlights workspace can
discover independent external events across the complete chart timeframe.
Optional movement windows are passed only as context, never as causal claims.
One autonomous search-enabled request searches and verifies hypotheses across
the complete range, continuing after its first strong event when useful. One
recovery request is allowed only when the first result is empty, mostly invalid,
or demonstrates a coverage weakness. Discovery combines independent reporting
with primary-source verification instead of treating several official
announcements as comprehensive research. Source concentration, weak narrow
categories, and broad multi-year undercoverage can trigger the single targeted
recovery; valid single-source events are retained, not rejected to meet a quota.
Candidates then pass through
deterministic validation,
deduplication, ranking, and user selection. Research results must provide:

- a concrete event and supported event date inside the chart timeframe,
- event and date evidence,
- one primary source and any supporting sources,
- sufficient topic relevance and event specificity.

Article publication dates remain separate from event dates. Generic price
history pages, charts, converters, data tables, and undated topic pages are
rejected rather than used to fill the result list. Research always covers the
full chart range instead of splitting it into many small searches. Historical
values and snapshots of the measured series are explicitly rejected as data
observations. Movement proximity is computed after validation as a small
relevance signal and never a causal claim. Successful identical requests are
cached on the project until **Refresh research** is used.

Ranking separates topical relevance, event significance, independent news
prominence, and source quality. Diagnostics record source/category coverage and
call counts alongside returned usage/cost, without adding per-event LLM calls.
Research keeps a default 24-candidate pool separate from the final 12
choices, recognizes explicit abbreviated/ordinal source dates, and sends failed
date-evidence checks into targeted recovery. A tight event-date cluster can also
trigger recovery when already retrieved material indicates an uncovered period.
Candidate-stage diagnostics distinguish validation losses from ranking losses;
no calls beyond the existing ceiling or source/date-validation bypasses are introduced.
v13 also revisits sparse long-range results when substantial retrieved material
is available, within the same two-call maximum. Research headlines preserve
abbreviations, and ranking emphasizes significance and independent prominence
rather than proximity to price movements.
See [research quality notes](docs/research-discovery-quality.md) for the exact
rules, verification results, and remaining limitations.

Research chart annotations target 3-7 words; detailed summaries, evidence, and
citations remain separate. A point event keeps its exact canonical date and gets
a deterministic renderer-only display interval. Line previews, PNG/HTML, and MP4
use that interval for the same shaded-region treatment as movement highlights.
Temporal bar, pie, and donut MP4 exports continue to emphasize the related stable
series ID; their static project previews intentionally remain unhighlighted.

AI must never:

- invent data,
- calculate key metrics,
- silently change data,
- claim an unverified cause.

The local Python package derives a compact, verified event context from one
selected movement and its related series. Selecting a movement creates three to
five local default title suggestions without an API call and activates one immediately.
**Create with AI** requests several grounded alternatives from the configured
Gemini-compatible provider; it never replaces active copy until the user selects
an option. `PLOTIZE_PERPLEXITY_API_KEY` enables independent Premium research
event discovery and optional grounded rewrites. Failed or invalid AI output
leaves the existing active copy untouched.

AI titles treat the confirmed **What is this data about?** answer as their
primary semantic context. Explicit user-edited display names come next. Raw
filenames and imported labels remain visible to the provider only as marked,
untrusted provenance; duplicate suffixes, file extensions, IDs, and other
machine-like fragments are rejected from generated wording unless the user
explicitly chose that exact display name.

For local web testing, copy `deploy/.env.example` to the ignored root `.env`,
then set the keys you intend to use. The shipped defaults use
`gemini-3.5-flash-lite` at Google's OpenAI-compatible endpoint for Story and
Perplexity Agent API (`PLOTIZE_PERPLEXITY_PRESET=low`) for Premium research
discovery. The endpoint is `https://api.perplexity.ai/v1/agent`; old Sonar model
and reasoning-effort variables are no longer used. Recreate the
API container after changing environment variables:

```powershell
docker compose up --build -d api web
```

Opt-in authenticated checks use synthetic public facts, not saved user projects:

```powershell
docker compose exec -T api python deploy/check_ai_providers.py --provider all --shape both
```

This makes paid requests and reports only safe status/result counts. HTTP 401/403
requires checking the provider key/API permissions, not retrying the same request.
See [provider configuration and troubleshooting](docs/deployment.md#ai-provider-checks).

---

## Planned exports

High-priority outputs:

- PNG
- interactive HTML/embed
- vertical 9:16 MP4

Later:

- SVG
- 16:9 MP4
- GIF
- JSON/API output

The same project may use different presentation modes:

- TikTok/Shorts
- LinkedIn
- report
- interactive embed

The underlying data and facts should remain the same while presentation changes.

---

## Current capabilities

The current Python CLI can:

- parse supported Polymarket `/event/<slug>` and `/market/<slug>` URLs,
- resolve a Polymarket event,
- map events into internal event, market, and outcome models,
- select all markets, one market, or multiple comma-separated markets,
- select `yes`, `no`, or `both` outcomes,
- fetch historical outcome prices,
- normalize timestamps to UTC,
- remove duplicate timestamps deterministically,
- detect the largest observed movement in a configurable time window,
- create a diagnostic PNG chart,
- export structured JSON,
- run an offline deterministic demo,
- import a UTF-8 CSV file and analyze one selected probability time series.

The separate Remotion renderer can validate a generated `video-input.json` and
render it as a vertical MP4.

Current package version: `0.1.0`.

---

## Current Polymarket hierarchy

```text
Event
├── Market
│   ├── Outcome
│   └── Outcome
└── Market
    ├── Outcome
    └── Outcome
```

Example:

```text
Event: Presidential Election Winner 2028
├── Market: JD Vance
│   ├── Yes
│   └── No
├── Market: Marco Rubio
│   ├── Yes
│   └── No
└── Market: Gavin Newsom
    ├── Yes
    └── No
```

Historical prices are fetched for an outcome token.

---

## Current pipeline

```text
Polymarket event URL
    ↓
slug extraction
    ↓
event/market/outcome models
    ↓
historical price fetch
    ↓
normalization
    ↓
largest-movement detection
    ↓
VideoInput
    ↓
JSON outputs + diagnostic chart
```

The current code uses deterministic Python for all numerical work.

The current CSV bridge is:

```text
CSV file -> Dataset -> selected datetime and probability columns -> PriceSeries
-> normalization -> largest-movement detection -> VideoInput -> JSON + PNG
```

The shared series and `video-input.json` contracts are versioned generic numeric
line-series contracts. New projects support probability, percent, currency,
number, and custom units with explicit metadata and formatting. Legacy `count`
projects load as number values with zero decimal places. Existing CLI
commands remain probability-only for now, so they preserve the established
`0..1` validation behavior.

---

## Installation

The project targets Python 3.13.

```bash
python -m pip install -e ".[dev]"
```

```bash
plotize --version
pytest
ruff check .
```

---

## Offline demo

```bash
plotize demo --output-dir output/demo
```

Expected output:

```text
output/demo/
├── chart.png
├── series.json
├── highlight.json
└── video-input.json
```

---

## Local MP4 render

The Python CLI and Remotion renderer remain separate applications. Python owns
data fetching and deterministic analysis; the renderer owns validation and MP4
presentation.

From the repository root, generate a deterministic input:

```bash
plotize demo --output-dir output/demo
```

Then render that verified JSON from the renderer directory:

```bash
cd apps/renderer
npm install
npm run render -- ../../output/demo/video-input.json ../../output/demo/plotize-short.mp4
```

The renderer validates the input, creates the output directory when needed, and
uses `width`, `height`, `fps`, and `duration_seconds` from the JSON. Python does
not invoke Node or npm in this workflow.

## Polymarket event charts

`plotize chart` is the primary temporal chart workflow. It imports or fetches
the selected source, detects movement candidates per series, selects a primary
candidate, and writes PNG, `video-input.json`, and `movement-candidates.json`.

```bash
plotize chart --source csv --file data/input.csv --format wide \
  --time-column timestamp --value-columns OpenAI,Anthropic,Google \
  --chart-type pie --unit percent --max-candidates 5 \
  --primary-movement-rank 1 --output-dir output/csv-pie
```

`chart-polymarket`, `chart-csv-multi`, and `chart-csv-files` remain temporary
compatibility commands; new workflows should use `plotize chart`.

## Local Web API Safety Limits

The local FastAPI service enforces configured per-file and total CSV upload
limits, file-count limits, UTF-8 CSV parsing, safe `.csv` filenames, temporary
file cleanup, fixed-argument Remotion execution, and per-client limits for
imports, text generation, and exports. These process-local limits are intended
for development; a hosted multi-process deployment still needs an edge/shared
rate limiter, durable upload scanning, and authentication.

## Deployable Web MVP

The local web MVP can run as FastAPI, Next.js, and a Remotion worker through
Docker Compose. See [deployment.md](docs/deployment.md) for startup,
environment variables, persistent project/artifact storage, backup/restore,
health checks, and optional text-provider API-key handling.

`chart-polymarket` fetches each selected market's Yes outcome directly from an
event URL. It creates one combined line, bar, pie, or donut chart without CSV
or table input. Line charts retain a movement annotation for the first selected
market. Category charts animate every market probability over a shared timeline
and intentionally omit movement markers.

Markets with empty or invalid price history are reported and skipped. The chart
uses the remaining markets, but bar and pie/donut charts require at least two
usable markets.

```bash
plotize chart-polymarket \
  --url "https://polymarket.com/event/<event-slug>" \
  --markets all \
  --outcome yes \
  --chart-type bar \
  --start "2026-07-01T00:00:00Z" \
  --end "2026-07-02T00:00:00Z" \
  --output-dir output/polymarket-bar

cd apps/renderer
npm run render -- ../../output/polymarket-bar/video-input.json ../../output/polymarket-bar/chart.mp4
```

For bar, pie, and donut charts, the timeline is the union of observed UTC
timestamps after all selected markets have their first observation. At each
frame, a market uses its last observed value at or before that timestamp. This
is carry-forward alignment only: Plotize does not smooth or interpolate prices.

## Live Polymarket analysis

```bash
plotize analyze \
  --url "https://polymarket.com/event/world-cup-winner" \
  --start "2026-07-01T00:00:00Z" \
  --end "2026-07-02T00:00:00Z" \
  --market all \
  --outcome yes \
  --max-candidates 5 \
  --output-dir output/world-cup-winner
```

Automatic movement analysis is the default. It detects and ranks candidates
without a user-provided time window, writes `movements.json`, and uses the
highest-ranked candidate as the primary video movement. Select another with
`--primary-movement-id <id>` or `--primary-movement-rank <one-based-rank>`.

The previous largest-movement behavior remains available explicitly:

```bash
plotize analyze \
  --url "https://polymarket.com/event/world-cup-winner" \
  --start "2026-07-01T00:00:00Z" \
  --end "2026-07-02T00:00:00Z" \
  --movement-mode legacy-window \
  --window-minutes 15 \
  --output-dir output/world-cup-winner
```

## CSV time-series analysis

The CSV path supports one selected line series. The time column must contain
timezone-aware ISO-8601 datetimes. Select the unit explicitly with `--unit`:
`probability`, `percent`, `currency`, `count`, `number`, or `custom`.
Probability values remain constrained to `0..1`; currency requires
`--currency-code`, and custom requires `--custom-unit-label`.

```bash
plotize analyze-csv \
  --file data/probabilities.csv \
  --time-column observed_at \
  --value-column probability \
  --label "Approval probability" \
  --unit probability \
  --max-candidates 5 \
  --output-dir output/csv
```

Successful CSV analysis writes:

`dataset.json`, `quality-report.json`, `series.json`, `highlight.json`,
`movements.json`, `video-input.json`, and `chart.png`.

```text
output/csv/
├── dataset.json
├── quality-report.json
├── series.json
├── highlight.json
├── video-input.json
└── chart.png
```

The command prints ranked candidates with their direction, start/end,
duration, change, and score. Use
`--movement-mode legacy-window --window-minutes <n>` for the compatibility
highlight-only path.

For example, a count series is rendered with automatic numeric axes:

```bash
plotize analyze-csv --file data/registrations.csv --time-column observed_at \
  --value-column registrations --label "Registrations" --unit count \
  --output-dir output/registrations
```

Render the generated input with:

```bash
cd apps/renderer
npm run render -- ../../output/csv/video-input.json ../../output/csv/plotize-short.mp4
```

## Multi-series CSV charts

`chart-csv-multi` accepts one CSV in an explicitly declared shape and converts
it to the same multi-series contract used by Polymarket event charts. It never
guesses between wide and long input structures.

```bash
plotize chart-csv-multi \
  --file data/input.csv \
  --format wide \
  --time-column timestamp \
  --value-columns OpenAI,Anthropic,Google \
  --chart-type line \
  --unit percent \
  --output-dir output/csv-wide
```

For long format, supply `--format long --time-column <column>
--category-column <column> --value-column <column>`. For one series per file:

```bash
plotize chart-csv-files \
  --files data/openai.csv,data/anthropic.csv,data/google.csv \
  --time-column timestamp \
  --value-column value \
  --chart-type pie \
  --unit percent \
  --output-dir output/csv-files
```

File stems become labels by default; `--labels OpenAI,Anthropic,Google` replaces
them explicitly. For bar, pie, and donut charts, the shared timeline is the
observed timestamp union after every series has its first value, with only
last-known-value carry-forward. Selected missing values, duplicate observations,
and ambiguous format choices fail clearly; no values are interpolated or smoothed.

## CSV category bar chart

`chart-csv-bar` imports a UTF-8 CSV into the existing `Dataset`, then creates a
verified vertical or horizontal bar `ChartSpec`. Select the category and numeric
measure columns explicitly. `--sort` prepares an explicit order and `--top-n`
limits that prepared list before either renderer sees it. `--orientation auto`
uses horizontal bars for more than six categories or labels longer than twelve
characters.

```bash
plotize chart-csv-bar \
  --file data/category-values.csv \
  --category-column category \
  --value-column registrations \
  --title "Registrations by region" \
  --unit count \
  --sort descending \
  --top-n 10 \
  --orientation auto \
  --output-dir output/bar-chart

cd apps/renderer
npm run render -- ../../output/bar-chart/video-input.json ../../output/bar-chart/bar-chart.mp4
```

The command writes `dataset.json`, `quality-report.json`, `chart-spec.json`,
`video-input.json`, and `chart.png`. The MP4 renderer uses the prepared
`chart_spec.bar_data` directly and does not repeat sorting or top-N selection.

## CSV pie or donut chart

`chart-csv-pie` creates a verified part-to-whole chart from one explicit
category column and one non-negative numeric measure column. It accepts two to
eight unique categories, requires a positive total, and always carries category
labels and percentages in the generated ChartSpec. Use `--donut` for a donut.

```bash
plotize chart-csv-pie \
  --file data/segment-shares.csv \
  --category-column segment \
  --value-column share \
  --title "Revenue by segment" \
  --unit percent \
  --donut \
  --output-dir output/pie-chart

cd apps/renderer
npm run render -- ../../output/pie-chart/video-input.json ../../output/pie-chart/pie-chart.mp4
```

There is no local embed renderer yet. The supported outputs for this slice are
the diagnostic PNG and the Remotion MP4.

## Local Import Review

Review a CSV or pasted table before analysis. The review package contains the
unchanged imported Dataset, detected delimiter/encoding metadata, quality
findings, and explicit proposed transformations. Nothing is cleaned until
named transformations are accepted.

```bash
plotize review-csv --file data/input.csv --output-dir output/import-review
plotize review-apply --review output/import-review/review.json \
  --accept remove-duplicate-rows --reject acknowledge-outliers-column_3 \
  --output output/import-review/cleaned-dataset.json
```

For pasted data, use `review-table --file <path>` or `review-table --text
"..."`. Invalid UTF-8 is rejected clearly; valid CSV review metadata records
the detected UTF-8 encoding and comma delimiter. Accepted transformations are
recorded in the exported Dataset's transformation history.

## Pasted-table time-series analysis

`analyze-table` uses the same automatic movement workflow as CSV. It
accepts a UTF-8 text file or inline text through exactly one of `--file` and
`--text`. Tab, comma, semicolon, pipe, and unambiguous repeated-whitespace
delimiters are detected automatically.

```bash
plotize analyze-table \
  --file data/probabilities.txt \
  --time-column observed_at \
  --value-column probability \
  --label "Approval probability" \
  --max-candidates 5 \
  --output-dir output/table
```

The command produces the same seven files as `analyze-csv` and has the same
temporary requirements: timezone-aware ISO-8601 timestamps and probability
values from `0` through `1`.

---

## Current outputs

- `market.json`
- `series.json`
- `highlight.json`
- `movements.json` for automatic CLI analysis
- `video-input.json`
- `chart.png`

Saved project workflows export standalone HTML for line, bar, pie, and donut.
Each export embeds its verified project snapshot and uses inline SVG with native
hover inspection. PNG, HTML, and MP4 are derived from the same selected
`ProjectSpec`, ChartSpec, highlights, text, and design profile.

---

## Current limitations

- The supported chart families are line, vertical/horizontal bar, pie, and donut.
- HTML is a self-contained SVG export with light native hover inspection, not a
  full interactive application.
- Optional movement AI copy requires `PLOTIZE_TEXT_API_KEY`; Premium research discovery requires
  `PLOTIZE_PERPLEXITY_API_KEY` (or the legacy custom research connector).
  Story has a grounded fallback when its provider is unavailable; the Premium
  tab stays locked without research configuration. Research never infers a
  causal relationship.
- Direct Polymarket `/market/<slug>` CLI analysis remains incomplete.
- The local FastAPI foundation provides SQLite/filesystem-backed project and
  export-job APIs. The Next.js app supports guided import, chart, combined
  highlight/copy, design, and export review; hosted storage, external queues,
  authentication, billing, and cloud rendering remain future work.

See [docs/contracts.md](docs/contracts.md) for the frozen public-contract list,
golden verification approach, and complete limitation record.

---

## Next milestone

The separate Remotion application is complete and lives under:

```text
apps/renderer/
```

It now:

1. validate `video-input.json`,
2. render 1080×1920 at 30 FPS,
3. animates line, bar, pie, and donut charts,
4. displays selected highlights,
5. render a 15-second MP4,
6. remain independent of Polymarket API details.

The listed local-core milestones are complete. The next product milestone is a
web application built on the frozen contracts, after validating the local core.

1. generalized data-series contract,
2. CSV and pasted-table import,
3. data interpretation and quality checks,
4. compatible chart recommendation,
5. multiple highlights and timeframe selection,
6. factual AI story generation,
7. polished chart templates,
8. PNG and interactive embed export,
9. guided web interface.

---

## Documentation

### SaaS preparation / authentication

`PLOTIZE_RUNTIME_MODE=local` preserves offline/SQLite workflows. Hosted mode now
uses Supabase Auth in Next.js and independently verified asymmetric JWTs in
FastAPI; headers or request fields cannot choose a user. Signup, email
verification, login/logout, refresh and password recovery are implemented.
Configure both apps using [Authentication setup](docs/authentication.md).
This is not a production multi-user SaaS deployment switch: PostgreSQL/RLS,
private storage and other launch gates remain future phases. Legacy projects
remain unowned, and ownership stays outside portable ProjectSpec documents. See
[the SaaS launch plan](docs/SAAS_LAUNCH_PLAN.md) for Phase 2 verification,
runtime-data risks and Phase 4 prerequisites.

CI uses `requirements-ci.txt` and the npm lockfiles. It runs offline Python
tests, Ruff, both TypeScript checks, renderer tests and OpenAPI/client drift
checks and mocked authentication smoke tests, without paid requests or full
video rendering.

- `docs/PROJECT_CONTEXT.md`
- `docs/architecture.md`
- `docs/data-model.md`
- `docs/contracts.md`
- `docs/cli.md`
- `docs/source-neutral-data-contract.md`
- `docs/polymarket-api.md`
- `docs/decisions.md`
- `docs/roadmap.md`
- `docs/development.md`
