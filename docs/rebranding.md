# Plotize Rebrand

November 25, 2026. Plotize replaces the DataReel product name without changing
data interpretation, analysis, presentation settings, project evidence or values.
No repository/directory rename, database migration, deployment or domain purchase
is part of this work.

## Identity

The navigation uses a compact chart-motion mark and the Plotize wordmark. The
mint/dark ink mark works on light and dark surfaces and at favicon size. Assets:

- `apps/web/public/brand/plotize-icon.svg`
- `apps/web/public/brand/plotize-wordmark.svg` for light surfaces
- `apps/web/public/brand/plotize-wordmark-dark.svg` for dark surfaces
- `apps/web/src/app/icon.svg` for the browser icon

There are no external font/image requests or new dependencies for the identity.
The web Docker image copies `public/` so the mark remains available in standalone
production builds. Existing chart styles, colors and user titles are unchanged.

## Preferred Interfaces

- CLI: `plotize`; reinstall the editable package with `pip install -e .` to
  register the new executable. The `datareel` executable remains available.
- Browser API proxy: `/api/plotize`; `/api/datareel` remains a working alias.
- Private npm packages: `@plotize/web`, `@plotize/renderer`, `plotize-ui-qa`.
- Remotion composition: `PlotizeShort`; `DataReelShort` remains a composition
  alias using exactly the same component and metadata, not another renderer.
- Environment: `PLOTIZE_*` takes precedence over equivalent `DATAREEL_*` values.
  An explicitly empty new value does not resurrect an old key, including in
  Compose. Both credential spellings are redacted from diagnostic text.

Use `.env.example`, `apps/web/.env.example` and `deploy/.env.example` as guides.
The actual ignored `.env` is not rewritten, inspected for values or committed.
Existing keys need not be renamed immediately. Restart/rebuild local services
when changing configuration; this task does not restart the user's running stack.

`PLOTIZE_API_URL` is server-only, defaults to `http://127.0.0.1:8000`, and is
`http://api:8000` inside Compose. `PLOTIZE_PUBLIC_URL` is optional metadata origin;
leave it unset locally. No domain is assumed. Local web remains port 3000.
Compose also passes this public, non-secret URL as a web build argument so
prerendered metadata receives the same setting. Rebuild web after changing it.

## Intentionally Retained Names

These are compatibility references, not visible product branding:

| Location/pattern | Reason retained |
| --- | --- |
| `src/datareel`, Python `datareel.*` imports and distribution | Avoid duplicate installed distributions or breaking Python consumers and Docker entrypoints |
| JSON `datareel.*` schemas and public contract catalog | Existing saved projects, datasets, research, video inputs and external readers must continue to validate |
| `datareel_version`, `datareel-cli` provenance, `datareel-api`, problem-type URIs | Stable audit/transport/monitoring/error identifiers remain unchanged |
| SQLite `datareel.sqlite3`, local `datareel-api-storage`, Docker `datareel-storage` | Preserve existing project/artifact discovery and backups; do not create an empty replacement volume |
| Docker `/opt/datareel` and unprivileged `datareel` account | Stable image paths, ownership and documented diagnostic scripts |
| Browser `datareel:text-drafts:*`, `datareel:export-format:*` | Preserve pending drafts and saved export choices across reloads |
| `DataReelShort.tsx`, exported component identifiers | Existing imports/tests and the legacy composition alias remain valid |
| LLM JSON response-schema names `datareel_events`, `datareel_titles` | Provider-facing schema identifiers, not generated presentation text |
| HTML embedded `datareel-project` and internal log/temp prefixes | Machine-readable markup/diagnostics, not chart credits or visible branding |
| `DATAREEL_*` in alias handling and tests | Explicit backwards-compatibility coverage |

Historical content intentionally remains in existing user-owned projects/titles,
uploaded data, legacy fixtures, saved artifacts/screenshots, logs, backups and Git
history. Rebranding must not rewrite these records or claim they were generated
under the new name. No existing artifacts or user project files were modified.
The root workspace and Git repository keep their original directory names.

## Verification

Regression checks cover new/old environment names and precedence, both secret
spellings, persisted project contracts, retained user text, HTML re-export and
CLI aliases. Every visual QA capture checks the Plotize browser title,
navigation link and loaded SVG mark. A browser regression checks metadata,
both API routes and all brand assets. Paid providers remain mocked.

Verification logs and screenshots are saved under
`tools/ui-qa/ui-qa-results/plotize-*` and `screenshots/`. The final test results
and remaining pre-existing failures are recorded below after verification.

## Existing Failures Observed

The broad offline Python suite is not fully green. Six failures are outside the
rebrand changes:

- Polymarket review label punctuation (`Alpha Yes` versus `Alpha - Yes`).
- Multiple-file CSV label casing (`alpha` versus `Alpha`).
- Polymarket project label punctuation (same naming inconsistency).
- The csv-bar golden expects vertical orientation; current selection is horizontal.
- Two static research-label boundary cases fail the existing minimum-readable-time
  scheduler at the end of the line data range, before PNG rendering begins.

The first four were already recorded in previous status reports; the two research
boundary failures were additionally observed in this task. The scheduler,
import naming and recommendation logic are not changed as part of rebranding.
The old CLI's bare `--version` also reports Missing command in this environment
under both executable names; help, project creation and project exports work.
The legacy demo emits an empty design profile that the current renderer rejects;
the project-oriented CLI produces valid renderer input and was used for the
successful PNG/HTML/MP4 checks. Neither unrelated behavior is concealed or fixed
by altering fixtures in this task.

## Verified Local Outputs

- `plotize --help` and the new executable's offline demo work.
- The project-oriented CLI created a multi-series CSV project, selected Line,
  reloaded its saved snapshot, and exported PNG, self-contained HTML and MP4.
- `output/plotize-verification/chart.mp4` is 1080x1920, 30 FPS, 900 frames,
  exactly 30 seconds. No export quality settings were reduced.
- The new `PlotizeShort` and retained `DataReelShort` composition produced
  byte-identical PNGs at frame 300 for the same saved project renderer input.
- API, web and worker Docker images built. Isolated `--network none` smoke
  containers verified API health/OpenAPI, worker imports/renderer availability,
  and production web health, Plotize metadata and every SVG brand asset.
  No running application stack or existing volume was replaced.
- Runtime OpenAPI equals the regenerated snapshot/client. Both TypeScript
  checks pass; 183 renderer tests and Ruff pass.
- The final broad Python run has 838 passes, 9 skips, 4 E2E deselections and
  the six pre-existing failures listed above. Six dedicated branding regressions
  pass; paid provider integration tests remain optional/skipped.
- The first 59-case visual run had 54 passes and five 5-second preview-readiness
  timeouts while simultaneous builds/renders consumed local resources. Failure
  contexts showed pending previews, not missing Plotize assets or changed layout.
  The subsequent complete run was performed without competing builds/renders;
  no assertion, viewport or timeout is relaxed.

The clean full visual rerun passed **59/59 in 13.2 minutes**, including all five
previously timed-out scenarios. Opened the actual final desktop, laptop, tablet
and mobile chart screenshots, plus Design screenshots and real PNG/Remotion
frames. The Plotize wordmark and mark fit at every tested viewport; no rebrand
clipping, missing assets or browser errors were observed.

The final regular Playwright suite passed **31/31 in 3.2 minutes**. Its first
run had 30 passes and one export-status timing failure (preview status replaced
the expected completion message). That scenario passed unchanged in isolation,
then the entire suite passed unchanged. No export-state refactor was introduced.
Final Ruff, web/renderer typechecks, runtime OpenAPI equality and byte-stable
TypeScript client regeneration passed. Production web compilation was verified
inside the Docker build. No deployments, commits or pushes were performed.
