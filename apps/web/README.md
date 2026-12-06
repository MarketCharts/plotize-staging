# Plotize Web

The Next.js web shell consumes the Plotize FastAPI OpenAPI contract. It does
not validate or derive project data; the Python API remains the source of truth.

Brand assets are bundled under `public/brand`; the favicon is `src/app/icon.svg`.
The browser uses `/api/plotize`, with `/api/datareel` retained as an alias.
`PLOTIZE_API_URL` is server-only; its old `DATAREEL_API_URL` spelling remains a
fallback. `PLOTIZE_PUBLIC_URL` is an optional metadata origin, not a fixed domain.

## Start locally

1. Start the FastAPI application on `http://127.0.0.1:8000`.
2. Copy `.env.example` to `.env.local` and adjust `PLOTIZE_API_URL` if needed.
3. Run:

```powershell
npm install
npm run dev
```

Open `http://localhost:3000`. Use `/import` to review a Polymarket URL, one or
more CSV files, or a pasted table before creating a project. An existing project
can be viewed at `/projects/<project-id>` and its chart-selection workspace is
available at `/projects/<project-id>/chart`.
The verified highlight workspace is available at
`/projects/<project-id>/highlights`.
Highlight titles and cited research share the highlights workspace; the legacy
`/projects/<project-id>/text` address redirects there.
`/projects/<project-id>/design` owns appearance, typography, colors, labels and
animation behavior with a live PNG preview. Continue to export opens the
separate output step; Design has no export-format controls or downloads.
`/projects/<project-id>/design#export` opens the focused Export step with
format-specific settings and the retained preview. Existing aspect presets
are 9:16, 16:9, 1:1, and 4:5; the actual saved output dimensions are displayed.
PNG/HTML support transparency; the current H.264 MP4 does not.
Duration/FPS and aspect ratio are edited only in Export using the same saved
project configuration. Export creates PNG/HTML/MP4 jobs, polls their status,
and downloads registered artifacts. Back to design preserves saved choices.
Reopen a project using its saved URL; a browsable project list is not yet exposed.

## Browser workflow tests

The Playwright suite starts an isolated fixture FastAPI service and the Next.js
app. It never calls Polymarket or Remotion: the fixture connector and export
runner produce stable data, artifacts, and failure diagnostics.

```powershell
npm run test:e2e
```

Run `npx playwright install chromium` once after installing dependencies.

## Visual workflow QA

```powershell
npm run ui:visual-test
```

Starts the fixture API and Next.js automatically, uploads all six supplied CSVs,
and exercises the workflow at desktop, laptop, tablet, and mobile sizes. Paid AI
and Polymarket are mocked. Screenshots, geometry diagnostics, and HTML/JSON
reports are saved in `tools/ui-qa/ui-qa-results/`. See
[`tools/ui-qa/README.md`](../../tools/ui-qa/README.md) for coverage and limitations.
The [Phase 6 report](../../tools/ui-qa/PHASE6.md) documents Export verification
and the corrected Line-only policy for a single temporal value series.
The [Phase 7 report](../../tools/ui-qa/PHASE7.md) documents final consolidation,
complete-journey tests, keyboard fixes and remaining limitations.

## OpenAPI types

`openapi.json` is a checked-in snapshot produced by FastAPI. Regenerate both
the TypeScript schema and snapshot whenever API contracts change:

```powershell
# From the repository root, while the API is available through Python:
.\.venv\Scripts\python.exe apps\web\scripts\export-openapi.py

# From apps/web:
npm run api:generate
npm run api:check
```

The generated `src/lib/api/schema.ts` must not be edited manually.
