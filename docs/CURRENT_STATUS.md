# Current Project Status

Rebrand note (2026-11-25): the product is now **Plotize**. See
[rebrand verification and compatibility](rebranding.md) for current identity,
configuration aliases and test results. The assessment below retains its
original date and is not a new full feature audit.

**Assessment date:** 2026-08-11
**Repository state:** dirty; the web/API/project/deployment work is present in
the workspace but much of it is currently untracked by Git. This report is
based on the files, commands, and tests present in that workspace.

## Executive Summary

Plotize is a working local, project-oriented data-to-chart system with a
Python CLI, FastAPI boundary, SQLite/filesystem persistence, Next.js workflow,
PNG/HTML/MP4 exports, and a single-host Docker Compose deployment definition.
It supports Polymarket, CSV, multiple CSV, and pasted-table imports; line,
vertical/horizontal bar, pie, and donut charts; deterministic movement/highlight
editing; and one canonical active copy per selected story moment.

It is ready for local use and fixture-backed local web testing. It is not ready
for a production deployment: authentication, durable upload storage/scanning,
hosted database/object storage, distributed rate limiting, job recovery, and a
validated container build/run are still absent.

## Implemented and Verified

### Local core

- Versioned Pydantic contracts for `Dataset`, `TimeSeries`, `ChartSpec`,
  `Movement`, `ProjectSpec`, `DesignProfile`, and `VideoInput`; the public core
  contract catalog is version `1.0`.
- A shared tolerant UTF-8 CSV/TSV/text and pasted-table parser with delimiter,
  header/preamble, real-world numeric/date normalization, primitive inference,
  and versioned `TableInterpretation` shape/role/unit proposals,
  quality findings, proposed transformations, and explicit transformation
  acceptance/rejection.
- Explicit adapters from selected Dataset columns to source-independent numeric
  time series. Supported units include probability, percent, currency, count,
  number, and custom.
- Polymarket event resolution and price-history fetching through the connector
  boundary, deterministic normalization, and multi-series chart preparation.
- Deterministic movement detection, ranking/deduplication, category-aware
  movement facts, editable highlights, and an overlap-resolved highlight
  timeline.
- Deterministic compatible-chart recommendations and `ChartSpec` generation
  for line, vertical/horizontal bar, pie, and donut charts.
- Project-driven static PNG and self-contained HTML exports plus Remotion MP4
  orchestration. The renderer validates its input; it does not recalculate
  source values or movements.
- Immediate deterministic title suggestions for selected movements,
  explicit grounded AI alternatives through the optional Gemini-compatible
  `PLOTIZE_TEXT_*` provider, and multiline manual overrides. Independent AI
  Research / Premium discovery uses optional Perplexity Agent research (medium preset)
  configuration. One full-range search-enabled request, with at most one
  recovery request, returns structured candidates. Hard date/evidence checks,
  explicit measured-data-observation and generic-page rejection,
  deduplication, transparent ranking, and temporal diversification run before a
  cited event can reach the UI; proximity never implies causality. AI title requests prioritize
  confirmed context and explicit display names over marked raw filename metadata.

### FastAPI and persistence

- FastAPI application factory with health/version routes, request IDs,
  `application/problem+json` errors, OpenAPI metadata, JSON application logs,
  configurable upload/rate limits, and dependency injection.
- SQLite metadata plus filesystem-backed immutable ProjectSpec revisions and
  registered artifact files through replaceable repository protocols.
- Atomic project updates with optimistic revisions; stale writes return a
  conflict. Persistent export jobs have queued/running/succeeded/failed/
  cancelled states, duplicate suppression, cancellation before claim, bounded
  diagnostics, and artifact registration.
- FastAPI import review/create routes for Polymarket, one CSV, multiple CSVs,
  and pasted tables. CSV inputs are bounded, UTF-8 checked, staged in server
  temp directories, and use safe filenames.
- Project editing routes for chart/series selection, recommendations, visual
  movement presentation, complete movement/research story-moment lifecycle,
  active-copy options/edits, legacy generation compatibility, and design selection.
- Artifact and export-job inspection/download routes. The OpenAPI document
  currently exposes the implemented routes listed in `apps/web/openapi.json`.

### Next.js and generated client

- Next.js App Router project shell with import/review, chart, combined
  Highlights & Titles, and design/export workflow pages; loading, error, and
  not-found states exist. The legacy text route redirects to highlights.
- Browser requests go through a same-origin proxy to FastAPI. The proxy forwards
  only allowlisted headers and does not expose provider credentials.
- Checked-in OpenAPI snapshot, generated TypeScript schema, and `openapi-fetch`
  client helpers. `npm run api:check` regenerates the client and rejects schema
  drift.
- Playwright tests cover review/create flows for all four sources, chart
  selection, highlights/manual edits, text fallback, design/export, reload and
  re-export, and fixture failure states.

### Deployment setup

- `Dockerfile.api`, `apps/web/Dockerfile`, and `apps/renderer/Dockerfile`.
- `compose.yaml` defines `api`, `web`, and a single SQLite-polling Remotion
  worker sharing the `datareel-storage` named volume.
- API/web/worker health checks, a production-oriented environment template,
  JSON logs, persistent-volume documentation, optional text-provider key
  documentation, and backup/restore instructions are in `docs/deployment.md`.
- The Compose API runs in external-export mode; the worker atomically claims
  queued jobs from the same SQLite/filesystem repository.

## Working End to End

The following paths are verified by the current test suite:

1. CSV, multiple CSV, pasted table, and fixture Polymarket event -> Dataset ->
   selected series -> movement candidates -> ChartSpec -> persisted ProjectSpec.
2. Saved ProjectSpec -> deterministic PNG and self-contained HTML exports,
   including reload and re-export checks.
3. Four golden source/chart cases cover Polymarket line, CSV bar, CSV-files pie,
   and pasted-table donut. When local renderer/`ffprobe` dependencies are
   available, the marked suite renders real MP4 output and checks width, height,
   frame rate, and duration. One golden bar-orientation expectation is currently
   failing in the full Python suite, so this path is not presently fully green.
4. API import/review/create -> SQLite/filesystem persistence -> revision-gated
   mutation -> export job -> artifact metadata/content.
5. Next.js fixture workflow -> import/review -> chart/highlight-copy/design ->
   PNG/HTML/MP4 artifact UI -> reload/re-export. The browser suite uses a fake
   Polymarket connector and deterministic export runner; it does not validate a
   live Polymarket request or an actual Remotion render from the browser.

## Partial or Missing

- No authentication, authorization, tenancy, billing, collaboration, or audit
  identities.
- No durable original-upload resource: uploaded files are staged temporarily;
  ProjectSpec preserves interpreted data, not immutable original upload bytes.
- No generic `POST /v1/projects`, `/v1/uploads`, revision-history API, or
  asynchronous import/reanalysis job API. These appear as future architecture
  in `docs/web-architecture.md`, not implemented routes.
- No `/v1/contracts` endpoint, although the core contract catalog exists.
- Optional movement AI copy requires `PLOTIZE_TEXT_*` provider configuration. Premium
  research discovery requires optional `PLOTIZE_PERPLEXITY_*` configuration
  (or the legacy custom connector). Without it, the Premium tab is locked;
  movement selection, deterministic Default copy, manual editing, and export remain available.
- No scatter, slope/before-after, stacked bars, grouping, aggregation, Excel,
  Google Sheets, or additional data connectors.
- No free-form chart editor, custom templates, social publishing, SVG/GIF
  export, or configurable chart animation templates. The web design step does
  provide constrained title, color, label, formatting, chart-family, duration,
  FPS, and 9:16/16:9/1:1/4:5 preset controls, but its preview is PNG-only rather
  than a playable Remotion animation.
- No production reverse proxy/TLS configuration, metrics/tracing, alerting,
  database migrations beyond local SQLite, object storage, shared cache/rate
  limiter, worker autoscaling, or recovery of jobs left `running` after a crash.
- Docker/Compose files exist but could not be built or run in this workspace
  because the Docker executable is not installed. Their correctness is therefore
  unverified beyond code review and application-level checks.

## Architecture and Main Modules

```text
source connectors/importers
  -> Dataset + review/inference/quality
  -> selected TimeSeries + movements/recommendations
  -> ChartSpec + story moments with active copy + DesignProfile
  -> immutable ProjectSpec
  -> PNG / HTML / VideoInput -> Remotion MP4
```

| Area | Main modules |
| --- | --- |
| Source/data core | `polymarket_client.py`, `url_parser.py`, `tabular.py`, `table_interpretation.py`, `dataset.py`, `dataset_*` |
| Analysis/chart decisions | `analysis.py`, `models.py`, `charting.py`, `project_workflow.py` |
| Project/story | `project.py`, `project_highlights.py`, `project_research.py`, `project_text.py`, `text_generation.py` |
| Exports | `project_exports.py`, `apps/renderer/src/*` |
| CLI | `cli.py`, `project_cli.py` |
| API | `api/app.py`, `projects.py`, `project_editing.py`, `exports.py`, `persistence.py`, `export_jobs.py`, `worker.py` |
| Web | `apps/web/src/app/*`, `apps/web/src/lib/api/*` |
| Deployment | `compose.yaml`, Dockerfiles, `deploy/.env.example`, `docs/deployment.md` |

## Quality and Known Debt

- Latest focused story-moment verification: `82 passed` across API editing,
  project migration, research, copy, scheduling, and export tests; all `145`
  renderer tests pass. Ruff, web and renderer type checking, the production
  Next.js build, and deterministic OpenAPI client regeneration pass.
- The latest complete `pytest -q` run reported `387 passed, 5 failed, 4 skipped`.
  Five unrelated baseline mismatches remain:
  three display-label normalization expectations, one naive-datetime rejection
  expectation, and one automatic bar-orientation golden expectation. There is
  also one Starlette TestClient deprecation warning related to its `httpx`
  integration. A release cannot claim a fully green Python suite until these
  are reconciled.
- The repository worktree is dirty with important untracked application/API/
  deployment files. Commit/review hygiene is required before any release.
- Several documents retain historical/future descriptions that do not exactly
  match the implemented API; use OpenAPI and tests as the current HTTP source
  of truth.
- SQLite plus one shared Docker volume is appropriate for one host and one API/
  worker process, not a horizontally scaled service. Rate limiting is
  process-local.
- Real Polymarket tests are deliberately mocked; live provider availability and
  response drift are not continuously verified.

## Priority Next Steps

1. Install Docker, run `docker compose config`, build all three images, and run
   a real Compose smoke test including a PNG and MP4 job. Fix image/runtime
   issues before exposing the stack to beta users.
2. Commit the currently untracked web/API/project/deployment files and add CI
   for Python, renderer, web, OpenAPI drift, Docker builds, and Compose smoke
   tests.
3. Add crash recovery/reconciliation for export jobs left in `running`, plus
   worker readiness/metrics suitable for operational debugging.
4. Add durable original-upload storage with checksums and an explicit upload
   lifecycle; retain existing safe limits and add malware scanning before any
   public upload endpoint.
5. Add authentication/authorization, HTTPS/reverse-proxy deployment guidance,
   shared rate limiting, secrets management, backups automation, and security
   monitoring before a real beta with external users.
6. Replace single-host SQLite/filesystem persistence with PostgreSQL/object
   storage and a shared worker queue only when multi-user/scale requirements
   justify it.
7. Align/remove future-only documentation routes and add contract/API
   compatibility tests for the published OpenAPI snapshot.

## Readiness

| Target | Status | Basis |
| --- | --- | --- |
| Local CLI use | **Usable; verification incomplete** | Core imports, analysis, project workflow, and exports work, but five full-suite assertions still fail. |
| Local web testing | **Usable; verification incomplete** | FastAPI, Next.js, generated client, fixture browser workflow, persistence, and job paths work; the repository does not currently have a fully green Python suite. |
| Beta deployment | **Not ready** | Docker images/Compose have not run here; no auth, durable uploads, TLS, job recovery, or shared rate limit. |
| Production use | **Not ready** | Single-host SQLite design and missing security/operations controls are insufficient. |

## Commands

### Install and test

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\ruff.exe check .
.\.venv\Scripts\pytest.exe -q

Set-Location apps\renderer
npm ci
npm run typecheck
npm test

Set-Location ..\web
npm ci
npm run typecheck
npm run api:check
npm run build
npm run test:e2e
```

### Run locally without Docker

Terminal 1:

```powershell
.\.venv\Scripts\uvicorn.exe datareel.api.app:create_app --factory --host 127.0.0.1 --port 8000
```

Terminal 2:

```powershell
Set-Location apps\web
Copy-Item .env.example .env.local
npm run dev
```

Open `http://localhost:3000`. The API health check is
`http://127.0.0.1:8000/v1/health`.

### Local CLI and renderer

```powershell
.\.venv\Scripts\datareel.exe demo --output-dir output/demo
.\.venv\Scripts\datareel.exe project create --source csv --file data/input.csv --format wide `
  --time-column timestamp --value-columns OpenAI,Anthropic,Google `
  --unit percent --output output/example/project.json
.\.venv\Scripts\datareel.exe project chart set output/example/project.json --chart-type line
.\.venv\Scripts\datareel.exe export output/example/project.json --format png --output output/example/chart.png

Set-Location apps\renderer
npm run dev
npm run render -- examples/video-input.json out/datareel-short.mp4
```

### Docker Compose (requires Docker, not available in this workspace)

```powershell
Copy-Item deploy\.env.example .env
docker compose up --build -d
docker compose ps
docker compose logs -f api worker web
```
# AI validation follow-up (2026-10-18)

The saved 2028 election project's four-title numeric rejection was reproduced:
every rejected option contained the supported topic year `2028`, absent from
the old formatted-fact substring allowlist. Context-aware bounded numeric spans
now distinguish identifiers/dates from measurements while retaining unit and
fact checks. Real Gemini requests returned four accepted 2028 titles and the
accepted numeric title `Jon Ossoff 2028 Odds Hit 8.85%`; changing its value to
`99%` is rejected. User projects were not modified by these probes.

Perplexity Agent endpoint/preset/Bearer configuration matches official docs and
both container credentials match root `.env` without displaying them. A single
small authenticated request received HTTP 401 with a billing/credit/quota
indication, so research success is not verified. Correct the API account issue,
then use `deploy/check_ai_providers.py --provider research --auth-only` in Docker
before testing event quality. The app now distinguishes that diagnostic from
invalid credentials/permission/configuration errors, without automatic retry.

Full `pytest -q`: 624 passed, 9 skipped, 8 existing failures in import-label
expectations, the bar-orientation golden, and four MP4 duration goldens expecting
15 seconds rather than the current 30. Those unrelated fixtures remain unchanged.
Focused AI/API regressions, Ruff, web typecheck and the three browser failure-state
tests pass. See `deployment.md#ai-provider-checks` for safe diagnostics.

