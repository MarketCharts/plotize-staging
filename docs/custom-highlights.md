# Custom Highlights

Under **Data movements**, use **+ Create custom highlight** for a missed moment.
Enter a title, UTC start/end and optionally an affected series. The form is
closed by default. Saving adds it directly to **Your story**, in date order.
Use **Edit highlight** to change any of those fields, or **Remove** to delete it.
No AI context, API key or external request is required.

## Fine-tune Any Selected Highlight

**Your story > Edit highlight** opens the same compact form for detected
movements, AI Research events and custom highlights. It preloads the current
title, display dates and affected series. Save applies the changes; Cancel
discards the form. Arbitrary UTC dates, including point events, must stay within
the dataset timeframe. Existing quick **Edit title** controls remain available.

`presentation_override` stores display dates/targets separately from original
evidence. Movement values/statistics are not recalculated; research event dates
and citations are not changed. Your story marks adjusted timing and shows the
original date. **Restore original timing**, then Save, resets dates/targets but
keeps the chosen title. Research refresh and movement regeneration retain edits.

The common revision-gated API is
`PUT /v1/projects/{id}/story-moments/{story_id}/presentation` with
`expected_revision`, `title`, `start_timestamp`, `end_timestamp`, `series_ids`.
An empty series list means the whole chart. DELETE the same route with
`expected_revision` to restore timing/targets while retaining the title. The old
custom replace route remains compatible; the UI uses the shared presentation
route for edits. Adjusted projects/renderer inputs use schema 2.0.

Scheduling, fades, overlap handling and title rendering remain shared. Line
zones use adjusted geometry in PNG/HTML and MP4; category MP4 emphasis uses
adjusted stable target IDs. Category PNG previews stay clean by design. No
external request or AI generation is needed for these edits.

## Semantics

- User-owned `CustomHighlightSpec` lives in `ProjectSpec.custom_highlights`.
- Stable UUID-based IDs survive editing, reloads and chart regeneration.
- Exact aware timestamps are validated within the actual selected data range.
  They do not need to match observed points. Start may equal End.
- Optional series uses its stable internal ID, independent of display names.
- The manual `StoryMomentCopy` is the rendered title. No values, changes,
  directions, scores, citations or detected-movement classifications are invented.
- The existing exact-point manual **movement** feature is retained separately.

Selected custom moments participate in the existing readable duration, fades,
conflict-free schedule and schedule warnings. Canonical timestamps are not moved.
A point event may receive a renderer-only display interval for visibility.
Dates/titles may be edited or removed without changing source data or candidates.

The shared line preview/PNG/HTML paths render custom zones and titles. Bar/pie/
donut PNG previews keep their existing clean, unhighlighted static behavior;
their MP4 exports retain timed emphasis and the annotation area. An unbound
custom highlight shows text without pretending to target one category. HTML
category exports use the existing single-static-annotation choice. Multiple
story moments remain available to the full video schedule.

## API and Compatibility

- `POST /v1/projects/{id}/custom-highlights`: create.
- `PUT /v1/projects/{id}/custom-highlights/{highlight_id}`: replace title/range/series.
- Existing `DELETE /v1/projects/{id}/highlights/{highlight_id}`: remove.
- Existing story-moment text override: edit the same persisted manual copy.

Create/replace accept `expected_revision`, `title`, `start_timestamp`,
`end_timestamp`, and nullable `series_id`. All writes use the existing atomic
repository/revision guard. Invalid ranges/series/blank text are rejected;
stale revisions conflict without overwriting saved state.

New custom projects emit ProjectSpec 2.0; VideoInput containing manual story
annotations emits 2.0. Current readers accept 1.0 and 2.0; older readers must
reject the new version rather than discard unsupported annotations. Existing
v1 files still load, and ordinary project/renderer output remains v1. Deploy
the matching Python API and Remotion reader together. The generated web client
is derived from the updated OpenAPI snapshot.

## Verification

Domain/API regressions cover creation without statistics, invalid/naive/out-of-
range dates, optional series, point events, stable editing/deletion, shared title
overrides, revision conflicts, ProjectSpec reload, chart changes, all four chart
families' PNG/HTML and MP4 input, and coexistence with detected/research stories.
Renderer tests cover the manual source/version and the shared schedule/fades.

Desktop and mobile Playwright regressions cover the real UI, validation,
chronological ordering, series changes, navigation, reload, actual PNG preview
and deletion, while asserting no AI requests. Four screenshots are generated in
`tools/ui-qa/ui-qa-results/screenshots/custom-highlight-{desktop|mobile}-{form|story}.viewport.png`.

Verification on 2026-11-16:

- 15 focused custom-highlight tests passed; all 176 renderer tests passed.
- All 25 regular web workflow tests passed; the two desktop/mobile custom cases
  passed again after adding the version-2 guard.
- Web/renderer typechecks and Ruff passed. The web production build passed.
- Python excluding real-MP4 goldens: 677 passed, 4 pre-existing failures,
  9 skipped, 4 deselected. Existing failures concern imported label
  punctuation/casing and the CSV bar golden's orientation expectation.
- Actual PNG/HTML/MP4 rendered to `output/custom-highlight-smoke/`. The local
  MP4 smoke uses 540x960, 6 FPS, 8 seconds (verification settings only, not new
  defaults). Its 2-second frame visibly contains the custom zone/title; FFprobe
  confirms dimensions, FPS and duration. Both that frame and PNG were opened.
- Opened the four generated desktop/mobile form/story screenshots. The form
  uses a compact textarea, paired date fields on desktop and stacked fields on
  mobile, with no observed page overflow. An explicit accessible title label
  fixes editing a prefilled textarea. Initial test failures were fixed, not
  skipped or hidden. Paid services remain mocked; custom creation calls none.

The OpenAPI snapshot and TypeScript client were regenerated together. The normal
`api:check` command compares against Git's index, so uncommitted intentional
contract changes will appear in that diff; regeneration itself is deterministic.

With Docker, rebuild the paired applications before testing the new contract:

```powershell
docker compose up --build -d api worker web
```

No containers were rebuilt/deployed automatically by this change.

### Presentation-edit Verification (2026-11-18)

- 22 focused presentation-edit tests pass, including all three sources,
  evidence preservation, restore, invalid input, revision conflicts, shared
  scheduling, version guards and safe candidate regeneration. A related
  domain/API/export run passed 138 tests.
- All 178 renderer tests pass; renderer/web typechecks, Ruff and the web
  production build pass. Build-generated TypeScript path changes were restored
  to the prior project configuration after checking the isolated build.
- All 28 regular Playwright tests pass in the final full run, with paid services
  mocked. Desktop/mobile cases verify editing, cancellation, restore, reload,
  preserved original facts and the quick-title-to-full-editor transition.
  Research edits survive a real API refresh using the offline provider.
- An initial full browser run timed out in an existing loading-state test
  while a real MP4 render was running concurrently. It passed in isolation
  and in the final full run without changing its assertions or timeout.
- Opening the editor used to lose the click when leaving a quick-title field
  started a save. The secondary action now flushes/awaits pending writes before
  reading the latest project, rather than becoming disabled mid-click.
- Opened the actual `highlight-edit-{desktop,mobile}.viewport.png` and
  `highlight-edit-research.viewport.png` screenshots, plus the generated PNG
  and extracted MP4 frame. These are under `tools/ui-qa/ui-qa-results/screenshots/`
  and `output/highlight-edit-smoke/`. No horizontal form overflow was observed.
  The separate full visual-QA viewport matrix was not rerun for this feature.
- Real PNG/HTML/MP4 smoke outputs use an edited Jan 7-10 interval while the
  original movement remains Jan 1-Feb 1. The 2.5-second video frame shows the
  adjusted zone/title before the original endpoint. FFprobe confirms 540x960,
  6 FPS and 8 seconds; those are smoke-only settings, not changed defaults.
- The broader Python run excluding real-MP4 golden tests had 695 passes,
  9 skips, 4 deselected and the same four existing failures: Polymarket label
  punctuation in import review/project creation, multi-CSV label casing, and
  the CSV-bar golden's orientation expectation. These are not hidden or changed.
- OpenAPI/client regeneration is repeatable (identical client hash). The normal
  `api:check` still reports the intentional uncommitted contract diff against
  Git's index; no staging was performed to hide that check.
