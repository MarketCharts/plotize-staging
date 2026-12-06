# Roadmap

## SaaS Phase 4: Hosted Project Persistence

- [x] Additive PostgreSQL migrations, least-privileged app role and forced RLS.
- [x] Owner-bound snapshots/revisions, atomic updates and 409 conflicts.
- [x] Project list/save/history/delete APIs and functional Projects UI.
- [x] Real PostgreSQL RLS/pooling/rollback tests and signed-JWT browser flow.
- [x] Read-only, explicit-owner legacy migration preflight; no automatic adoption.
- [ ] Owner-run development Supabase migration and acceptance checks.
- [ ] Phase 5 private uploads/artifacts and Phase 6 hosted render workers.
- Setup: [postgresql.md](postgresql.md); current verification: SaaS launch plan.

## SaaS Phase 3: Authentication Boundary

- [x] Supabase SSR email/password, verification, login/logout and recovery flows.
- [x] Request-scoped sessions, private-route guards and safe callback destinations.
- [x] Shared origin-checked streaming proxy for both API aliases.
- [x] Independently verified asymmetric JWTs feeding existing owner contracts.
- [x] Mock JWKS/auth security tests and local browser authentication smoke tests.
- [ ] Owner-run live Supabase email/SMTP and account acceptance checks.
- [ ] Framework security dependency update before any public exposure.
- [ ] Phase 4 PostgreSQL/RLS and Phase 5 private object storage.
- Setup and detailed verification: [authentication.md](authentication.md),
  [SAAS_LAUNCH_PLAN.md](SAAS_LAUNCH_PLAN.md).

## Plotize Rebrand (2026-11-25)

- [x] Plotize UI/metadata/documentation and bundled chart-inspired brand assets.
- [x] Preferred CLI, browser proxy, npm names and environment namespace.
- [x] Deprecated aliases retain existing commands, configurations and projects.
- [x] Stable saved schemas/storage, no destructive migration or domain changes.
- [x] Brand regressions, project exports and isolated Docker image smoke tests.
- Full verification and existing limitations: [rebranding.md](rebranding.md).

## Design customization (2026-11-24)

- [x] Bounded template patches preserve content, selections and unrelated settings.
- [x] Five curated template identities with thumbnails and explicit typography opt-in.
- [x] Eight bundled OFL font families plus two legacy choices; embedded font parity.
- [x] Fractional custom durations, validated bounds and deterministic frame rounding.
- [x] PNG axis text weights match saved weights; line widths use the shared setting.
- [x] Highlight labels sit near their regions with measured width and stable wrapping.
- [x] Manual value-axis minima for line/both bar orientations and dynamic scaling.
- [x] Browser persistence checks, rendered PNG/MP4 frames and existing visual QA.

## Research sparse extraction and titles (v13)

- [x] Trace Bitcoin three-event result to sparse extraction/validation, not UI cap.
- [x] Evidence-material-gated long-range recovery within the two-call ceiling.
- [x] Preserve abbreviations and punctuation in concise research titles.
- [x] Modest significance/prominence/diversity weighting without category quotas.
- [x] Regression coverage for sparse broad results, budgets and title punctuation.
- [ ] Budgeted live discovery-recall evaluation after these changes.

## Research completeness and date evidence (v12, 2026-11-19)

- [x] Trace actual Docker losses: five primary date failures, one recovery,
  four surviving events and zero result-limit omissions.
- [x] Equivalent explicit source dates without wrong-year/publication fallback.
- [x] Specific validation feedback and bounded candidate/source-stage diagnostics.
- [x] Remove generic-type/two-word false duplicate shortcut.
- [x] Evidence-gated temporal-cluster recovery with unchanged call/token budgets.
- [x] NVIDIA source-backed announcement/effective-date anchors and generic-topic
  deterministic pipeline benchmarks; default 24 candidates / 12 final choices.
- [ ] Budgeted new live-provider recall run; mocks do not establish live recall.

## Research extraction and recovery (v11)

- [x] Separate candidate pool from final results, within existing token/call limits.
- [x] Reuse bounded retrieved material before targeted recovery searches.
- [x] Narrow observed-URL equivalence, with invented citations still rejected.
- [x] Recover sparse source concentration even with one independent event.
- [x] Budget/full-coverage guards, without filler or a third provider call.
- [x] Independent primary selection using source-owned validated evidence.
- [x] Reported 30-source/5-candidate and chronology/ownership regressions.
- [ ] Explicitly budgeted live recall evaluation; fixtures do not prove recall.

## Research event choices (2026-11-18)

- [x] Consistent 12-event default and concise 8-12 target for event-rich topics.
- [x] Bounded count-based response budget, with the same two-call maximum.
- [x] Fetched `contents` source parsing without relaxing source/date validation.
- [x] Extraction, rejection, dedupe, result-limit and provider-limit diagnostics.
- [x] Progressive lists, all-event selection and duplicate-summary suppression.
- [x] Synthetic 12-event, cache, source-format and desktop/mobile regressions.
- [ ] Explicitly budgeted live provider recall/completion evaluation.

## Highlight fine-tuning (2026-11-18)

- [x] Secondary Edit highlight action for movement/research/custom stories.
- [x] Shared Save/Cancel form, arbitrary in-range UTC dates and affected series.
- [x] Separate display override; original statistics, event dates and citations kept.
- [x] Restore original timing without replacing the chosen title.
- [x] Overrides persist through reload, research refresh and candidate regeneration.
- [x] Shared scheduler/rendering and revision-gated API with focused regressions.

## Custom story highlights (2026-11-16)

- [x] Compact optional creation/editing from Data movements into Your story.
- [x] User-owned title/range/optional series with no invented movement facts.
- [x] Stable persistence independent of detected candidates and research.
- [x] Shared scheduling, styling, line-zone and category annotation rendering.
- [x] Paired version-2 project/renderer extension with version-1 compatibility.
- [x] API/domain, renderer-contract, desktop/mobile workflow regressions.

## Research discovery quality (2026-11-16)

- [x] Independent reporting and primary-source verification in the same call.
- [x] Separate relevance/significance/prominence signals and explicit evidence.
- [x] Source/category/temporal coverage diagnostics without mandatory quotas.
- [x] Targeted short-range coverage recovery with the existing two-call ceiling.
- [x] Versioned cache reuse, source-ID-safe deduplication, and safe usage logs.
- [x] Mocked NVIDIA-style, Bitcoin, inflation, AI, polling and sports scenarios.
- [ ] Opt-in live recall/quality evaluation under the configured provider budget;
  no paid calls were performed for this change. Diagnostics cannot prove that a
  low-budget provider found every important event.

## Lower-cost research (2026-10-22)

- [x] Existing Perplexity Agent adapter defaults to `low` in Python, Compose and
  environment examples; explicit other supported presets remain configurable.
- [x] Allowlisted provider token/cost logging, without prompt/credential logging.
- [x] Existing event validation, cache reuse, stored highlights and no-auth-retry
  behavior retained and regression-tested. No added planning/extraction calls.

## AI provider migration (2026-10-18)

- [x] Perplexity Agent payload, typed sources/citations, and named event schema.
- [x] Explicit movement-title evidence policy; no identical rejection retries.
- [x] Actionable credential/configuration/timeout/schema errors; saved work kept.
- [x] Docker env migration and opt-in credential-safe provider smoke script.
- [x] Real Gemini title smoke checks: single and multi-series, including Docker.
- [x] Context-aware numeric validation: saved election project accepts 2028
  wording and verified probabilities, rejects invented claims; model/version/date
  and unit/boundary regressions covered.
- [x] Safe provider error-body classification and authentication-only smoke check.
- [ ] Live Perplexity research verification: the credential is present/matches
  root `.env`, but HTTP 401 reports a billing/credit/quota issue. Correct the API
  account balance/billing/quota before testing research event quality.

## Multi-series AI reliability (2026-10-15)

- [x] Selected-outcome title context and conservative AI-only name aliases.
- [x] Hyphenated names, malformed sibling isolation, and safe rejection logs.
- [x] Provider failure versus valid empty research, with saved-work preservation.
- [x] Bounded loading, retry, duplicate prevention, and browser failure tests.
- [x] Mocked four-outcome election, wide CSV, long table, and Polymarket tests.
- [ ] Optional paid live-provider smoke test remains opt-in, not part of CI.

## Story-moment selection milestone (2026-08-10)

- [x] Visual movement cards with deterministic type and strength labels.
- [x] Chart-specific line, bar, pie, and donut mini previews.
- [x] Series filtering, sorting, result disclosure, and stable selected state.
- [x] Independent versioned research highlights with migration-safe movement
  source metadata.
- [x] Locally gated Premium research discovery with clustering, citations,
  nearby-movement links, and no inferred causality.
- [x] Strict candidate-to-event research validation with supported event dates,
  hard chart-range enforcement, generic/history-page rejection, transparent
  ranking, temporal diversity, and reload-safe refreshable caching.
- [x] Shared movement/research annotation scheduling and renderer input.
- [x] Highlights & Titles presents deterministic suggestions, explicit AI
  alternatives, and manual editing as parallel title paths, with a save-and-close
  card flow for movement and research story moments.
- [x] One canonical active copy drives preview/export; historical Fact, Story,
  and Research generations remain readable through migration.
- [x] Optional project-wide AI context is requested lazily and shared by title
  generation and research.
- [x] Semantic title naming prioritizes confirmed context and explicit display
  names while retaining raw filenames only as marked, untrusted provenance.
- [x] Research uses one full-range autonomous search request, one optional
  recovery call, explicit data-observation rejection, deterministic
  deduplication/ranking, and persisted rejection reasons.
- [x] Full-range research performs discover/search/verify/expand/finalize,
  retries one-event multi-year coverage once, and has a reusable multi-domain
  recall/precision benchmark fixture.
- [x] Research summaries stay detailed while chart titles are concise; point
  events receive immutable canonical dates plus deterministic display intervals
  for shared line highlight regions in preview, HTML, and MP4.
- [ ] Hosted account entitlements and billing-backed Premium access.
- [ ] Explicit user-directed copy combining one movement and one research event.

## Final local milestone verification (2026-07-21)

- [x] Versioned, atomically persisted ProjectSpec reproduces exports.
- [x] Unified project CLI supports Polymarket, CSV, multiple CSVs, and tables.
- [x] Project inspection exposes interpreted columns and quality findings.
- [x] Deterministic line/bar/pie/donut compatibility recommendations.
- [x] Per-series movement detection and editable detected/manual HighlightSpecs.
- [x] Conflict-resolved multiple-highlight timeline shared with Remotion.
- [x] Selected single-field export text backed by 3-5 short, persisted options.
- [x] Deterministic event/context analysis, Fact templates, per-highlight option
  histories, cached optional Gemini Story provider, and independent cited
  Perplexity Agent research discovery; tests require no keys.
- [x] Clean, dark, editorial, social, and minimal design profiles.
- [x] ProjectSpec-driven PNG and self-contained HTML for all chart families.
- [x] Python-orchestrated 9:16 Remotion MP4 with clear dependency failures.
- [x] Shared resolved final-frame visual specification for PNG and Remotion:
  normalized layout, final values, ticks, labels, colors, category order, and
  pie geometry.
- [x] Existing source-specific commands preserved for compatibility.
- [x] FastAPI foundation is available for the local project workflow.
- [x] Next.js foundation with generated OpenAPI client and project routes.
- [x] Backend-reviewed Next.js imports for Polymarket, one/multiple CSVs, and pasted tables.
- [x] Next.js chart selection with backend recommendations and PNG artifact preview.
- [x] Next.js highlight selection, verified editing, and HighlightTimeline review.
- [x] Next.js combined Highlights & Titles workspace with immediate deterministic
  movement titles, optional grounded AI alternatives, manual edits, and separate
  cited research story-moment selection.
- [x] Next.js constrained design profiles, same-revision PNG preview, durable export
  jobs, diagnostics, and artifact download.
- [x] Playwright browser workflow coverage for imports, review/correction, chart,
  highlights/copy, AI failure preservation, design, exports, reload/re-export,
  and fixture failures.
- [x] Bounded 9:16, 16:9, 1:1, and 4:5 export presets plus constrained design
  settings.
- [ ] A free-form visual editor and playable in-browser MP4 preview remain
  planned.

## Web-foundation freeze (2026-07-21)

- [x] Public contract catalog version `1.0` and committed contract snapshot.
- [x] Semantic golden cases cover Polymarket, CSV, CSV files, and pasted tables.
- [x] Golden cases cover line, bar, pie, donut, PNG, HTML, and real MP4 output.
- [x] Project reload and deterministic HTML re-export verification.
- [x] Remaining local-core limitations documented in `docs/contracts.md`.

## Local API foundation (2026-07-21)

- [x] FastAPI health/version, request IDs, structured errors, and OpenAPI metadata.
- [x] Replaceable SQLite/filesystem project and artifact repository with migrations.
- [x] Synchronous local project creation for Polymarket, CSV, CSV files, and pasted tables.
- [x] Import responses expose Dataset/series, reviews, inference, ambiguity, and proposals.
- [x] Revision-gated project inspection, editing, highlights, text, and design routes.
- [x] Persistent SQLite/filesystem PNG, HTML, and MP4 export jobs with polling,
  cancellation before claim, duplicate suppression, diagnostics, and artifacts.
- [x] Single-host Docker Compose deployment with FastAPI, Next.js, and one
  SQLite-backed Remotion worker.
- [ ] Durable uploads, PostgreSQL, shared/distributed workers, and hosted
  deployment remain planned.

## Status legend

- ✅ implemented
- 🟡 partially implemented / verify
- ⬜ planned

---

# Phase 1: Polymarket Python CLI

- ✅ URL parsing
- ✅ event/market/outcome models
- ✅ event resolution
- ✅ market/outcome selection
- ✅ historical price fetch
- ✅ UTC normalization
- ✅ duplicate removal
- ✅ largest movement in one time window
- ✅ JSON output
- ✅ diagnostic chart
- ✅ offline demo
- 🟡 direct market URL support
- 🟡 tests and packaging must be verified in repository

---

# Phase 2: First Remotion video renderer

## Foundation

- ⬜ create `apps/renderer/`
- ⬜ TypeScript/Remotion setup
- ⬜ validate current `video-input.json`
- ⬜ 1080×1920
- ⬜ 30 FPS
- ⬜ 15 seconds

## Composition

- ⬜ event title
- ⬜ series label
- ⬜ animated line chart
- ⬜ start/end values
- ⬜ highlighted movement
- ⬜ signed change
- ⬜ readable empty/error state

## Rendering

- ⬜ input JSON path
- ⬜ output MP4 path
- ⬜ local render command
- ⬜ smoke render from offline demo
- ⬜ Python/TypeScript contract check

### Acceptance

```text
plotize demo
→ video-input.json
→ renderer command
→ vertical MP4
```

---

# Phase 2 MVP verification (2026-07-13)

- [x] Remotion/TypeScript setup and validated `video-input.json` input.
- [x] Input-driven 9:16 MP4 rendering at the supplied width, height, FPS, and duration.
- [x] Animated probability line, supplied start/end markers, values, and signed change.
- [x] Local renderer command accepting an input JSON path and output MP4 path.
- [x] Offline Python demo rendered successfully to a vertical MP4.
- [x] Python-generated points and highlight manually verified against the TypeScript input and rendered output.
- [ ] Automated cross-language contract check remains pending.
- [ ] Readable composition-level empty/error state remains pending; invalid inputs currently fail before rendering.

---

# Phase 3: Generalized data foundation

## Source-neutral model

- ⬜ generalized dataset
- ⬜ typed columns
- ⬜ semantic roles
- ⬜ units and formats
- ⬜ schema versioning

## Input methods

- ⬜ CSV upload/import
- ⬜ pasted/manual table
- ⬜ preserve original data snapshot
- ⬜ source metadata

## Data understanding

- ⬜ detect time columns
- ⬜ detect categories
- ⬜ detect numeric measures
- ⬜ infer units
- ⬜ user confirmation step

## Data quality

- ⬜ duplicate detection
- ⬜ missing-value detection
- ⬜ mixed percentage-format detection
- ⬜ invalid date detection
- ⬜ outlier warnings
- ⬜ proposed transformations
- ⬜ explicit user approval
- ⬜ transformation log

---

# Phase 3 CSV import milestone (2026-07-13)

- [x] Versioned source-neutral `Dataset` models with raw and interpreted cells.
- [x] UTF-8 local CSV importer with conservative primitive-type inference.
- [x] Structured findings for missing, mixed, and ambiguous values.
- [x] Fixture coverage for valid, malformed, duplicate-header, empty, and missing files.
- [x] Pasted-table parsing with tab, comma, and semicolon detection plus row-width findings.
- [ ] CLI import command, chart specifications, and chart recommendation remain pending.

---

# Phase 3 CSV time-series bridge (2026-07-14)

- [x] Explicit `Dataset` to probability `PriceSeries` adapter with no silent coercion.
- [x] `plotize analyze-csv` creates Dataset, quality, series, highlight, renderer-input JSON, and `chart.png`.
- [x] Selected CSV columns are validated for timezone-aware timestamps and the current `0..1` probability renderer.
- [x] Fixture-based adapter and CLI output coverage.
- [ ] General CSV units, chart specifications, chart recommendation, and pasted-table CLI analysis remain pending.

---

# Phase 3 Dataset quality analysis (2026-07-15)

- [x] Deterministic read-only findings for duplicates, timestamps, missing values, types, units, and outliers.
- [x] Structured row/column evidence, severity, and optional proposed actions.
- [x] Tukey `1.5 x IQR` outlier rule documented and covered by deterministic tests.
- [ ] User review and approved transformation workflow remain pending.

---

# Phase 3 pasted-table time-series bridge (2026-07-15)

- [x] `plotize analyze-table` accepts a UTF-8 file or inline table text.
- [x] Existing tab, comma, and semicolon parsing feeds the shared Dataset analysis pipeline.
- [x] File and inline-text CLI coverage verifies the same six output artifacts.
- [ ] General pasted-table units, chart specifications, and additional chart types remain pending.

---

# Phase 3 source-independent Dataset adapter (2026-07-15)

- [x] One explicit Dataset-to-normalized-`PriceSeries` adapter shared by CSV and pasted-table analysis.
- [x] Explicit unit argument with current probability-only validation and structured conversion errors.
- [x] Focused normalization and selected-cell compatibility coverage.

---

# Phase 3 generic numeric time-series migration (2026-07-15)

- [x] Versioned generic numeric `TimeSeries` and `VideoInput` contracts with legacy probability defaults.
- [x] Conditional probability validation and explicit metadata for percent, currency, count, number, and custom units.
- [x] Python and TypeScript validation plus the existing animated line renderer accept the shared contract.
- [ ] CLI unit selection and broader non-probability import workflows remain pending.

---

# Phase 3 automatic movement candidates (2026-07-15)

- [x] Deterministic local-extrema movement detection and transparent ranking.
- [x] CLI automatic candidate output for CSV, pasted tables, and Polymarket analysis.
- [x] Probability-aware candidate gate and multi-series ranking with a default pool of 12.
- [x] `movements.json`, primary candidate selection by ID or rank, and concise summaries.
- [x] Explicit `legacy-window` mode preserves the window-based highlight flow.
- [ ] CLI configuration of automatic noise and minimum-size thresholds remains pending.

---

# Phase 4: Chart recommendation and chart specification

## Polymarket event charting (2026-07-18)

- [x] Direct event URL workflow for combined Yes-outcome line, bar, pie, and donut charts.
- [x] Shared union-timestamp, last-known-value carry-forward timeline for animated category charts.
- [x] PNG and Remotion inputs share verified final category values and timeline frames.
- [ ] Chart recommendation and embed rendering remain out of scope.

## Multi-series CSV charting (2026-07-20)

- [x] Explicit wide, long, and one-series-per-file adapters to shared TimeSeries collections.
- [x] Carry-forward animated bar, pie, and donut timelines reuse existing ChartSpec and Remotion output.
- [x] Missing selected values, duplicate observations, and ambiguous format choices fail clearly.
- [x] Deterministic table profiling and automatic simple/wide/long/static/OHLC/multi-metric shape proposals.
- [x] Shared tolerant delimiter/header/value normalization for uploads and pasted tables.
- [x] Versioned `TableInterpretation` with confidence, alternatives, frequency, and normalized preview.
- [ ] User-approved cleaning still uses the explicit transformation workflow; malformed selected cells are never silently dropped.

## Unified temporal chart workflow (2026-07-21)

- [x] `plotize chart` creates movement-aware line, bar, pie, and donut bundles.
- [x] Temporal chart outputs include `movement-candidates.json` and a selected movement.

## Chart specification

- ⬜ renderer-neutral chart spec
- ⬜ field mappings
- ⬜ aggregation
- ⬜ sorting
- ⬜ timeframe
- ⬜ annotations
- ⬜ presentation profile

## Initial chart families

- ⬜ line
- ⬜ vertical bar
- ⬜ horizontal/ranking bar
- ⬜ pie/donut
- ⬜ scatter
- ⬜ slope/before-after

## Recommendation

- ⬜ compatibility rules
- ⬜ ranked recommendations
- ⬜ explanation
- ⬜ hide/reject incompatible chart types
- ⬜ manual override among compatible types

---

# Phase 5: Multiple story and timeframe candidates

## Time-series candidates

- ⬜ largest rise
- ⬜ largest drop
- ⬜ 5-minute movement
- ⬜ 15-minute movement
- ⬜ 30-minute movement
- ⬜ 60-minute movement
- ⬜ full-period trend
- ⬜ all-time high/low
- ⬜ turning point
- ⬜ volatility spike

## Multi-series/category candidates

- ⬜ crossover/overtake
- ⬜ largest category difference
- ⬜ fastest growth
- ⬜ longest leader
- ⬜ most stable series

## Selection experience

- ⬜ return multiple structured candidates
- ⬜ rank candidates
- ⬜ show verified metrics
- ⬜ user chooses story
- ⬜ user chooses timeframe
- ⬜ allow custom timeframe

---

# Phase 6: Factual AI storytelling

## Deterministic fact package

- ⬜ selected candidate facts
- ⬜ percent-point change
- ⬜ relative change
- ⬜ duration
- ⬜ labels
- ⬜ source and timeframe
- ⬜ uncertainty metadata

## AI outputs

- ⬜ title
- ⬜ hook
- ⬜ annotations
- ⬜ short explanation
- ⬜ caption
- ⬜ narration

## Modes

- ⬜ fact mode
- ⬜ story mode
- ⬜ platform profile

## Guardrails

- ⬜ validated structured output
- ⬜ no calculations by LLM
- ⬜ no invented causes
- ⬜ retain prompt/model version
- ⬜ map generated text to verified facts

---

### Phase 6 local text-generation foundation (2026-07-21)

- [x] Validated `VerifiedStoryFacts` input with arithmetic and timeframe checks.
- [x] Provider-neutral interface plus deterministic offline fake provider.
- [x] Structured title, hook, explanation, annotation, caption, and optional
  narration output with provider/model and prompt-version provenance.
- [x] Rejection and safe fallback for invalid schemas, altered numbers,
  percentage-point wording loss, and causal claims.
- [x] Optional Gemini-compatible Story and Perplexity Agent Research providers,
  with deterministic fallback and no-key tests.
- [x] Per-story-moment active title, deterministic suggestions, explicit
  AI alternatives, manual editing, and legacy generation migration.

---

## Line static and embed export milestone (2026-07-21)

- [x] Production-oriented line PNG from a validated `ChartSpec` and series.
- [x] Self-contained line SVG/HTML embed with native hover inspection.
- [x] Shared verified payload with title, axes, units, annotations, and source
  attribution where a series source identifier is available.
- [x] Equivalent static/self-contained HTML export for bar, pie, and donut.

---

# Phase 7: Product-quality charts and exports

## Chart quality

- ⬜ polished reusable templates
- ⬜ typography
- ⬜ responsive layout
- ⬜ source attribution
- ⬜ annotation system
- ⬜ accessibility description
- ⬜ clutter/readability checks

## Exports

- ⬜ PNG
- ⬜ interactive HTML/embed
- ⬜ 9:16 MP4
- ⬜ later SVG
- ⬜ later 16:9 MP4
- ⬜ later GIF
- ⬜ developer JSON/API

## Presentation profiles

- ⬜ TikTok/Shorts
- ⬜ LinkedIn
- ⬜ report
- ⬜ embed

---

# Phase 8: Guided local/web product

## API

- [x] FastAPI foundation
- [x] import and interpretation endpoints
- [x] project inspection, analysis/story candidates, and chart-selection endpoints
- [x] render/export job endpoints

## Frontend

- ⬜ Next.js
- ⬜ guided workflow:
  - data
  - story
  - design
  - export
- ⬜ data preview
- ⬜ quality-warning confirmation
- ⬜ chart recommendations
- ⬜ story/timeframe selection
- ⬜ text review
- ⬜ export controls

No full Canva/CapCut-style editor in the first version.

---

# Phase 9: Persistence and cloud rendering

- ⬜ PostgreSQL
- ⬜ original data snapshots
- ⬜ transformation records
- ⬜ normalized datasets
- ⬜ story candidates
- ⬜ chart specs
- ⬜ generated text
- [x] local SQLite-backed export jobs; external worker/queue remains planned
- ⬜ object storage
- ⬜ workers
- ⬜ retries/idempotency
- ⬜ monitoring
- ⬜ render and AI cost tracking

---

# Phase 10: Productization

- ⬜ authentication
- ⬜ private beta
- ⬜ feedback
- ⬜ usage limits
- ⬜ billing
- ⬜ ownership and permissions
- ⬜ retention/deletion policy
- ⬜ legal pages

---

# Phase 11: Additional connectors

- ⬜ Excel
- ⬜ Google Sheets
- ⬜ finance APIs
- ⬜ sports APIs
- ⬜ other prediction markets

Each connector must produce the same source-neutral dataset contract.

---

# Phase 12: Advanced research and automation

## Advanced research automation

- [x] local cited event discovery across timeframe and movement neighborhoods
- [x] event clustering, source citations, and cautious temporal alignment
- [ ] hosted Premium entitlement and provider observability
- [ ] explicit movement + research contextual-copy action

## Automation

- ⬜ recurring imports
- ⬜ viral-event detection
- ⬜ batch rendering
- ⬜ scheduled content
- ⬜ notifications
- ⬜ publishing integrations

These are long-term features, not initial product requirements.
