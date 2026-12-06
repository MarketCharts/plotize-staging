# Architecture decisions

SaaS Phase 4: use psycopg with a bounded pool and additive checksum-locked SQL
migrations in a private `plotize` schema. Verified identity is transaction-local;
FORCE RLS and least-privileged grants complement explicit owner predicates.
Ownership stays outside portable snapshots. Hosted startup never falls back to
SQLite; admin URLs are operator-only. Defer hosted filesystem previews/exports
explicitly until private object storage/workers exist. Local SQLite and legacy
projects are not automatically migrated or claimed. See [postgresql.md](postgresql.md).

This file records durable decisions that should survive chat resets.

SaaS Phase 3: reuse Principal and owner-scoped contracts. Supabase SSR owns the
cookie/PKCE/refresh protocol; FastAPI independently verifies asymmetric JWTs.
Never trust request user IDs, unverified sessions or token plan claims. Hosted
auth/configuration failures cannot become local access. Both proxy aliases use
one origin-checked, bounded streaming path. No service-role key, JWT signing
secret or user credentials enter portable files. Local mode stays single-user;
PostgreSQL/RLS and private storage are separate phases. Live email acceptance
and the existing framework security update remain owner/deployment gates.

Rebrand decision (2026-11-25): Plotize is the product name, not a new data format.
Keep saved `datareel.*` schemas, storage roots/volume, Python distribution/imports
and browser draft keys stable. Prefer Plotize CLI/proxy/composition/environment
names with legacy aliases and explicit new-value precedence. A brand change
must not rewrite user content, invalidate projects, create an empty database,
rename the repository or assume a production domain. See [rebranding.md](rebranding.md).

Design update, 2026-11-24: applying a palette is a controlled patch, never a
replacement of project content. Replacing typography/mark styling is explicit.
Fonts are licensed local assets embedded in browser exports, with Python using
the same files; legacy logical names remain readable. Custom value-axis minima
and decimal durations are presentation settings, with frame rounding performed
once and no changes to source values or canonical event dates. Rasterization
differences are not compensated with arbitrary font sizes or fake font weights.

---

## ADR-001: Plotize is a data-to-story product

**Status:** accepted

The product is not merely a Polymarket video generator or CSV chart creator.

Core flow:

```text
data → understanding → story → chart → export
```

Polymarket is the first connector.

---

## ADR-002: Quality over feature count

**Status:** accepted

Plotize should offer a small number of polished and intuitive workflows.

New features require a clear user problem and should not be added merely to expand a feature list.

---

## ADR-003: Input should require minimal preparation

**Status:** accepted

Initial priority inputs:

1. Polymarket URL
2. CSV
3. pasted/manual table

The system should infer structure and present its interpretation for confirmation.

---

## ADR-004: Data changes must never be hidden

**Status:** accepted

Plotize may detect and propose fixes for missing values, duplicates, formats, or units.

It must not silently alter user data.

---

## ADR-005: Chart recommendation is constrained, not arbitrary

**Status:** accepted

Only chart types compatible with the dataset should be recommended.

Initial supported families should remain limited:

- line,
- bar,
- horizontal/ranking bar,
- pie/donut,
- scatter,
- slope/before-after.

Rules determine compatibility; AI may explain or rank compatible options.

---

## ADR-006: Users choose among multiple story candidates

**Status:** accepted

The system should not make one opaque final story choice.

It should produce several structured, ranked candidates and allow the user to choose the story and timeframe.

---

## ADR-007: AI uses verified facts only

**Status:** accepted

AI may create:

- hooks,
- titles,
- annotations,
- explanations,
- captions,
- narration.

It may not:

- calculate core metrics,
- alter data,
- invent causes,
- present hypotheses as facts.

---

## ADR-008: Research mode is separate from story mode

**Status:** superseded by ADR-024

This ADR originally proposed connecting movements to external events through a
wording mode. ADR-024 replaced that design with independent research moments.

It must provide sources, timestamps, confidence, and clear uncertainty.

Ordinary story generation must not claim causes.

---

## ADR-009: Export is multi-format but shares one project specification

**Status:** accepted

Initial export targets:

- PNG,
- interactive HTML/embed,
- 9:16 MP4.

All outputs should derive from the same verified data, story, and chart specification.

---

## ADR-010: Presentation profiles change presentation, not truth

**Status:** accepted

TikTok, LinkedIn, report, and embed modes may change:

- layout,
- density,
- tone,
- duration.

They must not change the underlying facts.

---

## ADR-011: Polymarket hierarchy remains explicit

**Status:** accepted

```text
Event → Market → Outcome → token
```

Market and outcome selection remain separate concepts.

---

## ADR-012: External responses are converted immediately

**Status:** accepted

Raw connector responses remain inside connector boundaries.

---

## ADR-013: Numerical work is deterministic

**Status:** accepted

Validation, normalization, analysis, and metrics are implemented as deterministic code.

---

## ADR-014: Internal time is UTC

**Status:** accepted

All internal timestamps are timezone-aware and normalized to UTC.

---

## ADR-015: No interpolation or smoothing without explicit policy

**Status:** accepted

Any future interpolation/smoothing must be visible, configurable, and recorded in the project specification.

---

## ADR-016: Current `video-input.json` is temporary but valid for the first renderer

**Status:** accepted

The current probability-specific contract should be used to complete the first MP4 milestone.

A generalized chart/story/render contract comes afterward.

---

## ADR-017: Delay full web infrastructure

**Status:** accepted

The local workflow is now validated enough for a minimal FastAPI foundation,
SQLite/filesystem persistence, and replaceable local export jobs. Next.js,
hosted storage, external queues, authentication, and billing remain later work.

---

## ADR-018: ProjectSpec is the local reproducibility boundary

**Status:** accepted

All user choices and verified artifacts required for export are saved in one
versioned `ProjectSpec`. Exporters must not repeat import, recommendation, or
movement analysis. `VideoInput` is an adapter into Remotion, not the project of
record.

---

## ADR-019: Project workflows are explicit and source-neutral

**Status:** accepted

Project creation requires explicit source shape, columns, series labels, and
units where interpretation is ambiguous. Every source crosses the Dataset and
TimeSeries boundaries before shared analysis. Existing commands remain
compatibility paths while `plotize project` is canonical.

The backend first produces a versioned `TableInterpretation` from deterministic
parsing and column statistics. High-confidence choices may be compactly
confirmed; ambiguous shape, date order, metric, or unit remains an explicit
user decision. Site names such as Yahoo, FRED, or Investing are never used as
parser branches.

---

## ADR-020: Only one visual highlight is active at once

**Status:** accepted

The timeline planner prioritizes the primary highlight, then display order and
stable ID. Conflicting lower-priority windows are trimmed or omitted. This
prevents annotation collisions without pausing or changing chart animation.

---

## ADR-021: Research is cited context, never automatic causation

**Status:** accepted

Research events are optional, source-linked story moments independent from
verified movements. The default optional provider is Perplexity Agent; a legacy
custom source-search connector may also retrieve candidates. The system
persists only validated cited candidates and describes temporal proximity
cautiously. Missing research cannot block deterministic movement copy, manual
editing, or export.

---

## ADR-024: Movement and research story moments are independent

**Status:** accepted

Movement highlights answer what changed in verified data and retain deterministic
facts. Research highlights answer which cited external event occurred in the
chart timeframe and do not require a movement. They may retain explicit nearby
movement IDs for cautious UI context, but temporal proximity never becomes a
causal claim. New movement selection exposes deterministic Default copy and
optional AI alternatives; legacy Fact, Story, and Research generations remain
readable while external discovery stays in the Premium research-highlight
workflow.

Without account infrastructure, Premium is a deployment capability requiring an
enabled flag and configured provider. It is not represented as a fabricated
user subscription.

---

## ADR-023: Short text is an option set with one export-active selection

**Status:** superseded by ADR-025

The text system derives verified events before generation and persists three to
five short candidate options for one explicit enabled movement. Fact mode uses
deterministic templates only; Story may call one provider request after
compact-context validation. Every option is grounded independently, and
deterministic templates guarantee at least three choices after provider failure.
The user's selected option is copied only to that highlight's existing single
`highlight_text` renderer field, preserving exporter compatibility and project
reproducibility.

---

## ADR-025: Copy belongs to each selected story moment

**Status:** accepted

Movement selection immediately creates deterministic Default alternatives and
one canonical `StoryMomentCopy`. Research selection creates cited initial copy.
AI alternatives are requested explicitly and never replace the active copy
until selected; manual edits are always allowed. Preview and export consume
only `active_copy.text`, independent of its `default`, `ai`, `manual`, or
`research` origin. Historical generation records and `selected_text` remain
readable migration data, but the normal workflow has no separate text step.

---

## ADR-022: Freeze local public contracts before web work

**Status:** accepted

The local core exposes one catalog of versioned public serialized contracts.
`ProjectSpec` remains the reproducibility boundary and `VideoInput` remains a
derived cross-language renderer adapter. Contract changes require an explicit
compatibility decision and golden-fixture coverage before API consumers are
introduced.

---

## ADR-026: Semantic AI context is one lazy user-confirmed project field

**Status:** accepted

Structural import remains deterministic and does not require semantic identity.
When an AI title or research action first needs subject knowledge, the UI asks
one short question and persists the answer as optional `ProjectSpec.ai_context`.
Both provider paths reuse that confirmed value with verified chart facts.
Filenames and inferred source-specific identities never override it, and no
finance-specific identity schema is introduced.

---

## ADR-027: Research cards represent validated events, not search results

**Status:** accepted

AI Research uses one autonomous search-enabled provider request across the full
chart range. The response contains untrusted structured event candidates and
cited sources. At most one recovery request is allowed when the first response
is empty, invalid, or clearly incomplete. The primary call is explicitly
responsible for hypothesis discovery, several natural searches, verification,
and full-range coverage expansion; it does not stop after its first valid event.
Deterministic rules enforce a
supported event date inside the chart range, concrete event specificity, topic
relevance, source evidence, and generic/history-page rejection before creating
an `ExternalEvent`. Only a validated, deduplicated event may be persisted as
`ResearchHighlightSpec`.

Publication dates never stand in for event dates. Movement proximity is applied
after event validation as a bounded ranking bonus and optional non-causal UI
relation. Identical project research requests are cached by a versioned semantic
key; explicit refresh remains available.

Research event summaries remain detailed and cited. Renderer titles are concise
presentation copy. A point event's factual date is immutable; a separate bounded
display interval may be derived for story visualization and never becomes
movement evidence.

---

## ADR-028: AI names are semantic; research results are external events

**Status:** accepted

Movement-title providers receive a `SemanticNamingContext` that separates the
confirmed project `ai_context`, explicit user-facing series names, and untouched
raw source names. Raw filenames remain weak, marked provenance and are never
required wording. Generic machine-name signals are rejected from generated
titles unless the user explicitly selected that exact display name.

Research providers receive confirmed semantic context, the complete chart date
range, clean display labels, and optional movement windows in one compact
request. Every candidate must distinguish a concrete external event from an
observation of the measured series and keep event date separate from publication
date. Deterministic validation remains authoritative. Weak results are omitted
rather than replaced with data/history pages, and provider-suggested movement
relations are recalculated locally after validation.

## ADR-029: Research discovery and verification use complementary sources

**Status:** accepted (2026-11-16)

Independent reporting broadens discovery; primary/official sources establish
events and dates. Neither is an exclusive domain filter. Research ranking
separates relevance from significance and independently supported prominence.
Repeated or syndicated articles do not increase prominence merely by count.

Source/category concentration is a lightweight coverage warning, not a quota or
a rejection reason. The existing one-primary/one-recovery ceiling remains; a
demonstrable coverage shortfall can trigger the one targeted recovery even for
a short chart range. Authentication, rate limits and transport failures never
trigger research recovery. All verified events survive unsuccessful recovery.

No new planning/extraction calls, search service, domain-specific event list or
movement requirement is introduced. Versioned caching prevents identical paid
searches after reload. Source-organization counts are conservative host-based
proxies, and provider assessments are editorial judgments, not verified numeric
facts about the dataset. See `research-discovery-quality.md` for exact rules.

2026-11-18 extension: default to twelve choices with a bounded count-based token
allowance rather than a call per event. Fetched-source `contents` uses the same
validation as search `results`. Stage diagnostics distinguish discovery limits
from validation/deduplication/result-limit losses. Existing significance scoring,
targeted recovery, cached results and saved user edits remain unchanged.

v11 extension: extraction has a separate bounded candidate limit, not the final
top-N. Recovery reuses typed retrieved sources and publication dates within the
same two-call ceiling. A minority of independent support no longer masks sparse
primary-source concentration. URL aliases must resolve to an observed document;
source changes require their own validated evidence, not another publisher's
excerpts. No new provider or per-article LLM pipeline is introduced.

v12 extension (2026-11-19): trace candidate losses before tuning prompts or scores.
The inspected NVIDIA run lost its leadership transition at date validation, not
ranking. Accept equivalent explicit date syntax without accepting mismatched
years or substituting publication dates. Recovery receives rejection specifics
and may inspect uncovered dated material behind a tight temporal cluster, within
the same budget ceiling. Generic event-type equality plus two shared title words
is insufficient to deduplicate distinct developments. Existing transparent
significance weights remain; regression scores are editorial test inputs, not
verified facts or proof of live search recall.

## ADR-030: Custom highlights are annotations, not invented movements

**Status:** accepted (2026-11-16)

User-authored highlights carry manual text, an arbitrary valid UTC range and
optional series association. They live separately from detected movements and
research, contain no invented numerical facts, and reuse StoryMoment copy,
scheduling, styling and render adapters. The exact-observation manual movement
path remains available for verified numerical edits.

Creating a custom highlight promotes that project to schema 2.0. Renderer
inputs with the new manual source also use 2.0; both current readers retain v1
support and normal v1 output. This prevents an older reader silently dropping
unsupported custom annotations. No separate scheduler or rendering pipeline is
introduced. See `custom-highlights.md`.

## ADR-031: Display edits do not rewrite highlight evidence

**Status:** accepted (2026-11-18)

Fine-tuning a selected story uses one optional presentation override on the
existing movement, research or custom model. UTC display dates and stable
target IDs are distinct from verified movement facts and source-backed event
dates. A single service validates/saves/restores it and reuses active-title
editing, revision guards and scheduling. Research refresh preserves the override;
candidate regeneration retains selected stories. Render adapters consume the
display interval while evidence cards keep their original facts. Existing
exact-observation movement editing is not repurposed. Adjusted payloads use the
existing paired version-2 readers so old readers cannot discard these edits.
