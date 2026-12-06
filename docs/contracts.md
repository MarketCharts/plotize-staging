# Public Contract Freeze

## Status

The local Plotize core is frozen at public contract catalog version `1.0`.
Future API and web work must consume these contracts rather than recreate their
own request or rendering shapes.

The runtime catalog lives in `datareel.contracts`; its committed golden snapshot
is `tests/fixtures/contracts/public-contracts-v1.json`.

| Schema | Version | Boundary |
| --- | --- | --- |
| `datareel.dataset` | `1.0` | Immutable imported Dataset revision |
| `datareel.import-review` | `1.0` | Findings and explicit transformations |
| `datareel.table-interpretation` | `1.0` | Parsed table profiles and proposed semantics |
| `datareel.time-series` | `1.0` | Verified generic numeric series |
| `datareel.chart-spec` | `1.0` | Renderer-neutral selected chart |
| `datareel.highlight-spec` | `1.0` | Editable verified highlight |
| `datareel.research-highlight-spec` | `1.0` | Independent cited external story event |
| `datareel.design-profile` | `1.0` | Constrained presentation settings |
| `datareel.project` | `1.0` | Reproducible project aggregate |
| `datareel.video-input` | `1.0` | Python-to-Remotion adapter |

`Movement`, `StoryMomentCopy`, generated-text history, research results, quality findings, and timeline
entries are frozen constituent models of the listed top-level boundaries. They
must not change incompatibly without changing the owning top-level schema.
Each selected movement/research story moment owns one canonical
`StoryMomentCopy`; preview and export consume only its `text`. Generated-text
records remain assigned through `highlight_id` for backward-compatible history.
Legacy generation endpoints and `selected_text` are compatibility surfaces, not
renderer selection logic.

Current story-moment copy mutation routes are:

- `POST /v1/projects/{id}/story-moments/{story_moment_id}/copy:generate-ai`
- `PUT /v1/projects/{id}/story-moments/{story_moment_id}/copy:select`
- `PUT /v1/projects/{id}/story-moments/{story_moment_id}/copy`

All require the expected project revision. Generating alternatives does not
change active copy; selection or manual override does.

Current additive `ProjectSpec` research fields preserve compatibility with
existing `1.0` files: validated events may include `event_type`, while
`research_event_categories` and `research_rejections` default to empty lists.
Movement AI generation persists a separate internal semantic naming context;
raw source names remain unchanged provenance rather than canonical wording.
`VideoInput.story_annotations` may include optional
`display_start_timestamp`/`display_end_timestamp` values. Older renderer inputs
without them remain valid and fall back to canonical story timestamps.

## Compatibility Rules

Custom-highlight extension (2026-11-16): ProjectSpec readers accept 1.0/2.0;
creating a custom highlight emits 2.0 so older readers cannot discard it on
save. VideoInput emits 2.0 when manual annotations are present, and current
Python/TypeScript readers accept both versions. The `manual` source is rejected
inside a v1 renderer input. Normal producers retain 1.0. The frozen catalog
fixture remains the v1 baseline; OpenAPI describes the paired reader's union.
No imported Dataset, numeric series, ChartSpec or movement contract changes.

Presentation-edit extension (2026-11-18): `HighlightSpec`, `ResearchHighlightSpec`
and `CustomHighlightSpec` have optional `presentation_override` with display
dates/series IDs. Setting it promotes the project to 2.0; adjusted enabled
stories emit VideoInput 2.0. Renderers consume the existing annotation display
fields, never overwrite original Movement facts, and retain v1 fallback
behavior. The revision-gated story-moment presentation PUT/DELETE routes appear
in OpenAPI and the generated web client.

- Producers emit `schema` and `schema_version` for every catalog contract.
- Consumers reject an unknown major version with a clear validation error.
- A new required field, removed field, changed meaning, or incompatible enum
  change requires a new major schema version and a deterministic adapter.
- Optional additive fields may use a minor-compatible release only when existing
  Python and TypeScript consumers can ignore them safely.
- Original Dataset rows are immutable. Migrations create new revisions or new
  project files; they never overwrite source data.
- `ProjectSpec` is the persistence and reproducibility boundary. `VideoInput`
  is a derived renderer adapter and must not become an analysis source.

## Golden Verification

`tests/fixtures/golden/project-cases.json` freezes four semantic cases:

- mocked Polymarket event to line chart,
- one CSV to bar chart,
- multiple CSV files to pie chart,
- pasted table to donut chart.

Every case saves and reloads `ProjectSpec`, re-exports deterministic HTML,
validates PNG signatures, and validates the generated `VideoInput`. The marked
end-to-end suite renders an MP4 and checks its container, dimensions, FPS, and
duration through `ffprobe`.

PNG and MP4 bytes are intentionally not compared byte-for-byte: Matplotlib and
video encoders may legitimately vary metadata across operating systems or
library builds. Verified chart data, HTML, and stable media properties are the
golden contract instead.

## Known Limitations

- Supported chart families are line, vertical/horizontal bar, pie, and donut.
- HTML export is self-contained SVG with native hover inspection, not a full
  interactive chart application.
- Optional AI copy uses an explicitly configured Gemini-compatible OpenAI Chat
  Completions provider. Research discovery uses Perplexity Agent by default, or
  a legacy custom source-search connector. Without AI, deterministic movement
  copy and cited research initial copy remain available.
- The Polymarket CLI's direct `/market/<slug>` path remains a connector gap.
- FastAPI, Next.js, local SQLite/filesystem persistence, and a single-host worker
  exist. Accounts, hosted storage, distributed queues, and cloud rendering do not.
