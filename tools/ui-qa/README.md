# Plotize Visual UI QA

Redesign verification: [Phase 1 shared foundation](PHASE1.md),
[Phase 2 import workflow](PHASE2.md),
[Phase 3 chart selection and configuration](PHASE3.md),
[Phase 4 highlights and titles](PHASE4.md),
[Phase 5 design editor](PHASE5.md),
[Phase 6 export workflow and compatibility correction](PHASE6.md), and
[Phase 7 workflow consolidation and final audit](PHASE7.md).

## Run

From the repository root (PowerShell):

```powershell
npm --prefix apps/web run ui:visual-test
```

Or run `npm run ui:visual-test` inside `apps/web` or `tools/ui-qa`.
No manually started servers, Docker, credentials, or paid services are needed.
Ports 3100 and 8010 must be free. The existing Windows Python environment and web
dependencies must be installed. First-time browser setup:

```powershell
npm --prefix apps/web ci
cd apps/web
npx playwright install chromium
```

## What Runs

The application Playwright config starts Next.js and `tests.web_e2e_server`.
`apps/web/e2e/ui-visual.spec.ts` consumes `config/scenarios.json` and all six
supplied CSV fixtures. It uploads real files through Import, confirms the
interpretation, creates disposable projects through the real API, selects
line/bar/pie/donut, selects a movement where available, edits design settings,
exports real PNGs, and checks saved titles after reload.

The full fixture matrix runs at desktop 1440x900, laptop 1280x800, tablet
768x1024, and mobile 390x844. Additional states cover the project list, empty
import, held/loading Polymarket request, loaded event, and invalid upload.
Desktop source tests also cover multiple CSVs, pasted tables, and mocked
Polymarket project creation, plus mocked title/research generation.

The 31 original scenarios remain. Four additional viewport cases cover chart
settings, both bar orientations, Top-N, line animation, dynamic value axes,
donut settings, series selection, and navigation/reload persistence. Import
checks verify visible interpretation, closed previews, and retained selections.

Eight Phase 4 viewport regressions also exercise rapid chart switching while a
preview response is held, title suggestions and manual edits, mocked AI loading
and research failure, hidden-card editing, combined chronological stories,
removal, and reload/navigation persistence. Intentional mocked HTTP failures
are recorded separately; unexpected browser errors still fail the suite.

Eight Phase 5 viewport regressions cover actual single-series imports, fonts,
weights, title styling, native and hex colors, series labels, highlight colors,
retained previews, and saved settings after reload. Phase 6 corrects the four
single-series cases to require Line only; genuine multi-series chart switching
remains covered. Stored legacy single-bar ChartSpecs remain readable.

Four Phase 6 viewport cases exercise format-specific Export controls, aspect
ratio, actual output dimensions, PNG transparency, the final-preview jump,
indeterminate progress, duplicate prevention, real PNG/HTML downloads, simulated
MP4 failure, retry, and reload.

Four Phase 7 cases add complete journeys across line/bar/pie/donut and all aspect
presets: highlight-title editing, mocked AI context, Design/Export separation,
output settings, real PNG download, mocked MP4, back/forward, reload and reopening
an existing project URL. They assert preserved data, highlights, text, context
and settings, not just screenshots. Prior configuration tests now use Design for
appearance and Export for output, with no duplicate controls on Chart.
The visual suite contains 59 tests. The separate 31-test regular suite also
covers polling recovery without duplicate jobs, rejected cancellation without
losing progress, tooltip focus, text flushing, and the missing-chart empty state.
Every visual capture checks the Plotize page title, navigation wordmark and
loaded SVG mark. The regular suite also checks metadata, favicon/brand assets
and equivalence of the preferred `/api/plotize` and legacy `/api/datareel` proxy.

The fixture server injects fake Polymarket/title/research providers. Outbound
HTTP via HTTPX is blocked, and browser requests to non-loopback hosts are
blocked. No root `.env` credentials are required. MP4 execution remains fake in
this UI harness; it does not certify video encoding or animated chart pixels.

Projects/artifacts live in a temporary OS directory, never production storage.
A test-only deletion route removes individual projects; temporary-directory
cleanup also handles failed/interrupted cases on normal server shutdown.
The deletion route is not part of the production application or OpenAPI client.

## Evidence

- `ui-qa-results/screenshots/`: full-page screenshots by viewport, fixture, stage
- `ui-qa-results/diagnostics/`: geometry and browser-error JSON for each capture
- `ui-qa-results/html/index.html`: Playwright report, screenshots and traces
- `ui-qa-results/report.json`: structured results
- `ui-qa-results/test-artifacts/`: failure screenshots, contexts and traces

Previous evidence is moved into `ui-qa-results/archive/<timestamp>/` before each
run, so current screenshots and diagnostics cannot accidentally include stale
captures from a previous attempt.

Open the report with `npm run ui:report` inside this directory.
Targeted examples: `npm run ui:visual-test -- --grep mobile` or `--grep line_crossing`.
There are no automatic retries; a failing run stays visible in the report.

Checks cover document overflow, controls outside the viewport, loaded previews,
clipped semantic text, overlapping text boxes, uncaught JS and console errors.
Closed disclosures, deliberate ellipses, nested content and horizontal scrolling
lanes are excluded from inappropriate collision checks. PNG chart contents are
raster images: DOM checks cannot prove absence of collisions inside a chart.
Inspect screenshots and run the Python/renderer layout regression tests too.

The original standalone starter configuration/tests were replaced by integration
with `apps/web/playwright.config.ts`; there is one runner and browser dependency.
Normal `npm run test:e2e` excludes the visual matrix, while keeping the existing
functional workflow tests unchanged.
