# AGENTS.md

## Project

**Plotize** is an AI-assisted data-to-story platform.

Its long-term purpose is to make it extremely easy for a user to provide structured data, discover the most meaningful stories inside it, choose an appropriate chart, and export the result as a polished chart, interactive embed, or social-media video.

The first connector is Polymarket. The current implementation is a local Python CLI that resolves Polymarket events, fetches historical outcome prices, normalizes them, detects the largest movement inside a configurable time window, writes structured JSON, and creates a diagnostic PNG chart.

The next major milestone remains a separate Remotion/TypeScript renderer that consumes `video-input.json` and creates a 9:16 MP4.

---

## Product principles

Plotize should optimize for **quality, clarity, and ease of use**, not feature count.

The product should:

1. make data input as easy as possible,
2. understand and validate the data before visualizing it,
3. recommend only chart types that fit the data,
4. surface several useful story/highlight candidates,
5. let the user choose the timeframe and story,
6. generate language only from verified facts,
7. export the result in a format appropriate to the user's goal.

Do not add a feature only because it is technically possible. Prefer a small number of intuitive, high-value features.

---

## Read this first

Before changing code:

1. Read `README.md`.
2. Read `docs/PROJECT_CONTEXT.md`.
3. Read `docs/architecture.md`.
4. Read `docs/data-model.md`.
5. Read `docs/roadmap.md`.
6. Read `docs/decisions.md`.
7. Inspect the current code and tests before proposing changes.

Do not assume that a roadmap item is already implemented. Verify it in the repository.

---

## Current status

### Completed Python milestone

The current code supports:

- package version `0.1.0`
- Polymarket URL parsing for exactly:
  - `/event/<slug>`
  - `/market/<slug>`
- event resolution through the Gamma API
- parsing an event into internal `EventInfo`, `MarketInfo`, and `OutcomeInfo` models
- selection of:
  - all markets
  - one market by exact title, case-insensitive
  - multiple comma-separated market titles
- selection of outcomes:
  - `yes`
  - `no`
  - `both`
- historical price fetching through the CLOB price-history endpoint
- UTC-aware timestamps
- deterministic price-series normalization
- deterministic largest-movement detection
- JSON output:
  - `market.json`
  - `series.json`
  - `highlight.json`
  - `video-input.json`
- diagnostic PNG chart output
- deterministic offline demo command

### Important current limitations

- `analyze` currently calls `resolve_event()`. Direct `/market/<slug>` analysis is not yet integrated into the CLI even though `resolve_market()` exists.
- The URL parser accepts only a two-part `/event/<slug>` or `/market/<slug>` path.
- Market matching is by exact title after case folding.
- Outcome selection is currently limited to `yes`, `no`, or `both`.
- The current internal series model supports probabilities only.
- No interpolation or smoothing is performed.
- Only one highlight type is implemented: largest absolute movement inside one maximum time window.
- Chart recommendation, multiple highlight candidates, timeframe comparison, AI storytelling, interactive embeds, and production-quality video rendering are not implemented.
- The diagnostic Matplotlib chart is not the final product chart.
- Tests and `pyproject.toml` must be inspected in the repository; do not infer their exact state from documentation.

---

## Current Python structure

Do not add new Python modules unless the task explicitly requires an architecture change.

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

Current responsibilities:

- `__init__.py`
  - package version
- `url_parser.py`
  - Polymarket domain/path validation
  - slug extraction
- `polymarket_client.py`
  - all Polymarket-specific HTTP and response parsing
  - conversion from external responses to internal models
- `models.py`
  - Pydantic domain and renderer-input models
- `analysis.py`
  - source-independent normalization and movement analysis
- `charting.py`
  - source-independent diagnostic chart rendering
- `cli.py`
  - command orchestration, selection, serialization, output paths, user-facing errors

If a new Python module is proposed, first explain:

1. why an existing module is no longer an appropriate home,
2. what stable responsibility the new module owns,
3. why the change improves maintainability rather than merely spreading code.

---

## Architecture rules

### Boundaries

- Keep source-specific behavior behind connectors.
- Keep Polymarket-specific behavior inside `polymarket_client.py` and `url_parser.py`.
- Convert external responses into internal models at the connector boundary.
- Do not expose raw source dictionaries to analysis, chart recommendation, storytelling, charting, or rendering.
- Keep analysis source-independent.
- Treat renderer/chart input as an explicit, versioned contract.

### Data correctness

- Store and serialize timestamps in UTC.
- Reject naive datetimes.
- Keep calculations deterministic.
- Do not use an LLM to calculate, normalize, select, or validate numerical data.
- Preserve source values during normalization.
- Never silently modify user data.
- Any cleaning, interpolation, smoothing, or inferred typing must be visible and confirmable.
- Do not claim a cause for a movement unless a later research stage provides sourced evidence.

### AI behavior

AI may later:

- recommend a chart type,
- explain why the chart fits the data,
- rank verified highlight candidates,
- generate hooks, titles, annotations, captions, and narration,
- adapt wording to a target format such as TikTok, LinkedIn, report, or embed.

AI must not:

- invent data,
- calculate key values,
- invent causes,
- hide uncertainty,
- silently change the dataset.

### Scope

Do not add these unless explicitly requested by the current roadmap task:

- FastAPI
- Next.js
- PostgreSQL
- Docker
- authentication
- Stripe
- cloud queues
- social publishing
- autonomous research agents
- many chart types without a validated use case

### Security and reliability

- Never hardcode or commit secrets.
- Never commit `.env`.
- Use timeouts for external HTTP calls.
- Do not silently swallow API or validation errors.
- Do not make live HTTP requests in unit tests.
- Avoid broad `except Exception` handlers.
- Sanitize generated path components.
- Do not execute user-supplied code.

---

## Coding style

- Target Python 3.13.
- Use type hints.
- Use Pydantic for structured data contracts.
- Prefer small functions with one clear responsibility.
- Prefer explicit names over clever abstractions.
- Use custom exceptions for connector/domain failures where helpful.
- Keep public functions documented.
- Write deterministic tests for important logic.
- Keep changes small and reviewable.
- Avoid unrelated refactors during feature work.
- Preserve backward compatibility unless the task explicitly changes a contract.

---

## Required workflow for coding tasks

When asked to implement something:

1. Read the relevant documentation and current files.
2. Restate the smallest implementation plan.
3. Identify the exact files that need to change.
4. Do not create files outside the allowed scope without explaining why.
5. Implement the smallest useful change.
6. Add or update tests.
7. Run, when available:
   - `pytest`
   - `ruff check .`
   - relevant TypeScript/renderer checks
8. Report:
   - files changed
   - behavior added or changed
   - tests run and results
   - known limitations
   - next recommended step

If requirements conflict with the current architecture, stop and explain the conflict before changing code.

---

## Current CLI contract

### Version

```bash
plotize --version
```

### Offline demo

```bash
plotize demo --output-dir output/demo
```

### Live analysis

```bash
plotize analyze \
  --url "https://polymarket.com/event/<event-slug>" \
  --start "2026-07-01T00:00:00Z" \
  --end "2026-07-02T00:00:00Z" \
  --market all \
  --outcome yes \
  --window-minutes 15 \
  --output-dir output/latest
```

Meaning:

- `--url`: Polymarket event URL used to derive the slug
- `--start`, `--end`: fetched historical time range
- `--market`: `all`, one exact market title, or comma-separated market titles
- `--outcome`: `yes`, `no`, or `both`
- `--window-minutes`: maximum elapsed time between the two observed points considered for largest-movement detection
- `--output-dir`: output root

---

## Planned product flow

The intended long-term user experience is:

```text
Import data
    ↓
Understand and validate data
    ↓
Suggest compatible chart types
    ↓
Find several story/highlight candidates
    ↓
User selects story and timeframe
    ↓
Generate factual title/hook/annotations
    ↓
Customize presentation
    ↓
Export as image, embed, or video
```

### Planned initial input methods

1. Polymarket link
2. CSV upload
3. pasted/manual table

Later:

- Excel
- Google Sheets
- finance APIs
- sports APIs
- additional prediction markets

### Planned initial chart families

Prefer a small, high-quality set:

1. line chart
2. vertical bar chart
3. horizontal/ranking bar chart
4. pie/donut chart
5. scatter plot
6. before/after or slope chart

Do not show incompatible chart types for a dataset.

### Planned highlight/story candidates

Depending on the data:

- largest rise
- largest drop
- strongest movement in several timeframes
- full-period trend
- all-time high/low
- turning point
- volatility spike
- crossover/overtake
- fastest growth
- strongest category difference

The user should be able to choose between several meaningful candidates.

### Planned exports

Initial product-quality targets:

1. PNG
2. interactive HTML/embed
3. 9:16 MP4

Later:

- SVG
- 16:9 MP4
- GIF
- JSON/API output

---

## Planned implementation order

### Next milestone: Remotion renderer

1. Create `apps/renderer/`.
2. Define TypeScript types matching the current `VideoInput`.
3. Render a minimal 1080×1920, 30 FPS, 15-second composition.
4. Read and validate generated `video-input.json`.
5. Animate the probability line.
6. Highlight the selected movement.
7. Render MP4 locally.
8. Add an integration check against Python-generated JSON.

### After renderer MVP

1. Introduce a generalized data-series and chart-spec contract.
2. Add CSV and pasted-table import.
3. Add data-type inference and visible data-quality checks.
4. Add compatible chart recommendation.
5. Add multiple highlight candidates and timeframe comparison.
6. Add a guided story-selection workflow.
7. Add factual title, hook, annotation, and explanation generation.
8. Add production-quality chart templates.
9. Add PNG and interactive embed export.
10. Add FastAPI and Next.js only after the local end-to-end workflow is validated.
11. Add persistence, cloud rendering, authentication, and billing later.
