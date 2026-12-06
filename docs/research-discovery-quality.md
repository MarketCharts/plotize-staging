# Research Discovery Quality

Updated 2026-11-22. No new paid provider requests were made.

## Sparse Extraction and Titles (v13)

The inspected Bitcoin trace has 57 retrieved sources, five primary candidates
(including one parsing rejection), two rejection diagnostics, three final events,
zero deduplication/ranking losses and zero recovery calls. Its dates span 85.7%
of the requested interval, so temporal clustering does not explain this miss.
The remaining source/category diversity also masks sparse extraction under v12's
coverage guards. The data supplied to the agent is not capped to three events.
The observed loss is primarily sparse extraction plus two rejected claims, not
a frontend display cap. Broad discovery does not prove that every retrieved
source contains a distinct valid event.

v13 allows the existing single recovery for three or fewer surviving events in
a 90+-day range requesting at least eight results, only when at least twenty
retrieved pages contain material across four publisher hosts. Recovery reuses
available material, existing titles and exact rejection feedback before further
searches. Budget exhaustion and authentication/transport failures still prevent
recovery; no third call or per-article extraction is introduced. A sparse short
or poorly sourced range does not force a quota-filling call. Default candidate
and final limits remain 24 and 12; low preset/token allowances are unchanged.

The frontend renders the persisted headline directly. Its progressive Show more
control does not discard candidates. `concise_research_title` was splitting at
every period plus whitespace, turning `U.S.` into a sentence and then stripping
the final period. It now shortens by words without treating abbreviations as
sentences. Country initials, honorifics, company names and attribution survive;
the full verified summary/evidence remain available. This is not semantic LLM
rewriting; very long fallback titles still have a word cap and remain editable.
Previously saved manual titles are not overwritten.

Scoring remains a transparent normalized sum: significance .32, relevance .14,
specificity .11, source quality .09, independently supported prominence .09,
date confidence .08, novelty .07, category diversity .05, source diversity .03,
temporal usefulness .03, minus up to .20 generic-page penalty. Total positive
weight is 1. Movement proximity is retained for diagnostics/context but no longer
affects rank. This modest change reduces the official-source quality advantage
and repeated routine-category crowding without rejecting legitimate narrow-topic
events or enforcing category quotas. Existing verified-event deduplication and
source/date/attribution checks are unchanged. A higher source count does not
automatically increase prominence. Significance remains a provider editorial
assessment; misassessment cannot be fixed by ranking weights alone.

New mocked tests reproduce sparse broad-source recovery over October 2025 to
November 2026, budget suppression, abbreviation titles, and major developments
outranking repeated routine announcements. Existing NVIDIA source-backed date,
crowded candidate-pool, deduplication, persistence and citation regressions remain.
These measure retention/selection with supplied candidates, not live discovery
recall. No new paid Bitcoin or NVIDIA request was made. v13 invalidates prior
research cache keys on discovery; saved events and user edits remain compatible.

Earlier sections below describe the behavior at their respective version.

Verification: focused research/text/provider/API/persistence regressions pass;
the complete non-MP4 Python run has 782 passed, 9 skipped, 4 deselected and the
same four unrelated import-label/bar-orientation failures. Ruff and web typecheck
pass. The broader log is `tools/ui-qa/ui-qa-results/research-v13-all.log`.
No new MP4 smoke test or paid-provider test was run. The reported eight-event
NVIDIA result was not replayed live; the significance changes are tested with
explicit mocked assessments, not claimed to prove improved live extraction.

## Date Evidence and Completeness (v12)

### Observed Bottleneck, Not a Prompt Hypothesis

Read-only inspection of `datareel-api-1` logs and project
`1ee61a74-6bb7-495c-8f26-df36bc2a7450` found:

| Stage | Observed result |
| --- | --- |
| Primary discovery | 9 queries, 44 sources, 41 source-material entries |
| Primary model extraction | 5 candidates, no schema/citation rejects |
| Primary domain validation | All 5 rejected for unsupported date evidence |
| Recovery | 1 call, 6 queries, 29 sources, 7 emitted candidates |
| Final selection | 4 valid events, 6 distinct rejection diagnostics, no result-limit omissions |
| Temporal coverage | 1/28 of the requested range, November 16-17 |
| Reported cost | $0.00784 primary + $0.01064 recovery = $0.01848 |

The saved rejection list includes both NVIDIA's CEO-transition announcement and
Reuters' resignation report. The development was discovered and extracted, then
rejected by `_date_evidence_supports`, not removed by ranking, deduplication or
the final cap. Some other sources may still have been omitted at extraction:
44 sources are not 44 distinct events. The old run did not retain raw rejected
date excerpts, so its exact failing syntax cannot honestly be reconstructed.

The old matcher rejects valid `Nov. 12, 2026` and ordinal-day forms, while its
optional-year regex can mistakenly accept `November 12, 2025` for a 2026 event.
Relative evidence such as "Thursday" must still fail. Recovery previously
received generic counts, not the exact candidate/date rejection, allowing the
same unsupported evidence to be repeated.

Two additional reproducible loss paths were found: the compact adapter gives
every event the type `real-world development`, which made two common title
words sufficient for false duplicate merging; and "reports ... fiscal 2027
financial results" was misclassified as a measured-value observation because
the fiscal year is numeric and that reporting action was unrecognized.

### Source-Backed Dates

The [NVIDIA announcement](https://nvidianews.nvidia.com/news/nvidia-announces-ceo-transition)
is dated November 12, 2026. The
[SEC filing](https://www.sec.gov/Archives/edgar/data/1045810/000104581026000082/nvda-20261111.htm)
states that the board accepted the resignation effective November 11. The test
fixture keeps the public announcement and effective action distinct. It also
anchors the November 17 financial report, oversight committee and supply
commitments to their individual official pages. This is a small reviewed
regression set, not a complete historical event inventory.

### Focused Changes

- Preserve default 24 extracted candidates (global ceiling 40), final 12 by
  default and legacy explicit result-limit overrides. Prompt v12 explains a
  flexible 15-25-candidate inventory when evidence/budgets support it. It is not
  a quota, and the token allowance is unchanged (default 12,000).
- Parse explicit English full/abbreviated months, dotted abbreviations,
  ordinal/zero-padded days and unambiguous year-first dates. Validate any explicit
  year; do not infer dates from weekdays, ambiguous numeric dates or publication
  timestamps. Date failures name the expected date and reach targeted recovery.
- Recognize concrete reporting of financial/trial/study/election results while
  continuing to reject reports of stock prices or other measured-value snapshots.
- Retain the existing title-similarity duplicate rule, removing the generic-type
  two-word shortcut. Paraphrased reports still merge when sufficiently similar;
  exact semantic duplicate recognition is not guaranteed by lexical matching.
- Temporal recovery requires 3+ events occupying at most 20% of a 14+-day range,
  and unused material from 2+ other publishers with publication dates more than
  7 days outside that cluster. It requests inspection of uncovered material,
  not events for every period. Publication dates are hints, never event evidence.
  Exhausted provider allowance still prevents recovery. No third call is added.
- Candidate logs include bounded titles/dates, source IDs and hashed source
  references at extraction, validation, merge and final selection, with score
  components at selection. DEBUG adds source metadata and rejected date excerpts
  capped at 300 characters. No prompts, API keys, authorization headers, raw
  article bodies or URL query parameters are logged. Use the normal API log-level
  configuration for DEBUG diagnostics only when needed.

### Evaluation Scope

`tests/test_research_completeness.py` exercises the actual adapter/validation/
recovery/ranking pipeline using source-backed NVIDIA anchors, synthetic crowded
selection/coverage cases and simulated benchmark extractions for Bitcoin,
inflation, political polling and sports. JUnit properties record anchor recall,
reject counts, top-ranked anchor, source diversity, temporal span and call counts.
Mock usage/cost is explicitly marked; generic deterministic providers have no
measured cost. Existing provider logs continue recording real returned usage.

These tests measure retention/selection given candidates, not autonomous web
discovery recall. No new paid NVIDIA run was made. New candidate-stage diagnostics
are needed to evaluate a future live run's extraction recall. No score-weight
change was justified by this trace: the missing transition never reached scoring.
Saved highlights, edits, citations and public contracts remain compatible; v12
invalidates old research cache keys once on the next discovery request.

Docker images do not hot-reload these source edits. Rebuild the API with
`docker compose up -d --build api`, then use **Refresh research** in the project.
No containers were rebuilt or deployed during this task.

### Verification of v12

- Focused research/provider/text/API/presentation suite: **257 passed, 5 skipped**.
  The new completeness file has **28 passing regressions**, including wrong-year
  rejection, explicit date forms, reporting-action vs value-observation, four
  source-backed NVIDIA anchors, crowded final selection and generic topic tests.
- Given the simulated candidates, the four NVIDIA anchors and each generic
  benchmark's representative events have 100% retention, zero validation rejects
  and no result-cap omissions. The major earlier anchor ranks first over fifteen
  synthetic routine candidates; final selection returns twelve, omitting four.
  These are conditional pipeline metrics, not a claim of 100% web-search recall.
- Full `pytest -q`, including four real MP4 goldens: **761 passed, 9 skipped,
  8 failed**. Three failures concern existing import-label punctuation/casing,
  one expects vertical rather than the current horizontal bar default, and all
  four MP4 golden failures expect 15 seconds while the exports correctly produce
  the existing 30-second default. No research test fails. These unrelated
  expectations were not changed to make the suite pass.
- `ruff check .` and web typecheck pass. The backend OpenAPI equals the saved
  OpenAPI JSON. `npm --prefix apps/web run api:check` still fails its git-diff
  comparison because the working tree already contains generated custom-highlight
  and presentation endpoints absent from the index; generation succeeds.
- Results: `tools/ui-qa/ui-qa-results/research-completeness-focused.xml`,
  `research-completeness-benchmark.xml`, and `research-completeness-all.log`.
  JUnit properties distinguish simulated metrics/costs from live measurements.

## Extraction and Evidence-Owned Source Selection (v11)

### Where the Recent Events Disappeared

The reported trace has 30 retrieved sources but only 5 model-emitted candidates.
One candidate then fails citation matching, leaving 4. Ranking cannot recover
events the model never emitted. Thirty sources do not necessarily describe
thirty distinct events: sources can be irrelevant, syndicated, insufficiently
detailed, or cover the same development. The aggregates do not identify which
independent stories were omitted, nor prove that content/token limits caused it.

The recovery failure is reproducible: 4 varied, significant events with one
independent supporting citation, source share 1.0 and independent count 1 caused
zero recovery calls. The old check required independent count **equal to zero**.
The prompt also told the agent to return only the final `max_events`, even though
the response schema already allowed forty candidates. There was no five-event
schema cap, but extraction and final selection were conflated.

Primary selection accepted the model's first choice. Local source quality gives
official sources 1.0 versus 0.88 for classified independent news, so duplicate
merging could favor an official version. Supporting citations carried no owned
excerpts suitable for safely promoting them to primary.

### Focused Changes

- `max_events` remains the final limit (12 by default). `max_candidates` is twice
  that limit, capped at 40. Prompt v11 inventories distinct verified developments
  from already retrieved material before further search; final validation,
  deduplication and ranking stay in Python. The existing output-token ceiling,
  low preset and one-primary/one-recovery architecture are unchanged.
- Recovery can carry at most 20 previously retrieved source references, with
  excerpts capped at 320 characters and a 12,000-character serialized-material
  budget. Known publication dates remain attached and still participate in
  chronology validation. Sources from underused hosts are considered first;
  this is not a quota on accepted events. No additional article-fetch pipeline
  or per-article LLM call is introduced.
- An underfilled set with at least 75% of primary citations from one organization
  and fewer than half its events independently reported can trigger the one
  targeted recovery. Existing zero-independent/weak-category checks remain.
  The recovery prompt lists existing dates/titles and asks to extract from supplied
  material first, adding searches only for a concrete remaining gap.
- A sufficiently full, varied, high-significance set does not force recovery.
  Low candidate yield alone is diagnostic, not a reason to manufacture filler.
  Completed responses using at least 98% of their output allowance, or trusted
  providers explicitly marking their budget exhausted, suppress coverage recovery
  while retaining valid primary results. Incomplete/auth/transport failures retain
  their existing no-blind-retry behavior. Query counts are not assumed to equal
  agent steps; no undocumented total-cost or search-step budget is inferred.
- Sources may optionally carry their own event/date excerpts. An independently
  reported alternative is promoted only with meaningful independent prominence,
  reliable-source classification and full claim/date validation of its own
  evidence. Primary/evidence IDs move together; original evidence is never
  relabeled as another publisher's quotation. Invalid/predating or unsupported
  alternatives do not replace the primary. Firsthand government sources retain
  their normal duplicate-selection preference.
- Duplicate independently reported versions can retain their own primary
  evidence instead of losing solely to the official-source quality prior.
  Significance ranking and existing event/date/source validity checks remain.

### URL Matching Policy

Citation URLs are matched against the observed tool ledger, including bounded
source references supplied from the first call to recovery. No same-host or
similar-title fallback authorizes a fabricated page. Matching permits host/scheme
case, default HTTPS port 443, document fragments, unreserved path percent-encoding
and known tracking keys (`utm_*`, `gclid`, `fbclid`, `mc_cid`, `mc_eid`). A matched
citation is rebound to the actual tool-observed URL, not a guessed cleaned URL.

Different article paths, content-bearing query parameters, query order/encoding,
encoded slashes, non-default ports and www/non-www hosts remain distinct unless
actually observed. Non-root trailing slashes are not assumed to be redirects.
HTTP downgrades, credentials and private-address references do not become aliases.
Unknown citations still fail validation. Tracking-key removal is deliberately
limited; arbitrary query strings are never discarded.

### Diagnostics and Limits

Logs distinguish raw candidate count, typed/parsed events, source-reference
normalizations, unknown-source rejections, unique retrieved sources, available
source material, deduplication, ranking losses, primary-source concentration and
the recovery decision/skip reason. A low-yield warning does not establish that
all retrieved documents contain additional events. No raw queries, credentials or
page excerpts are added to logs. Existing cached results, selected titles and
manual timing overrides remain compatible; v11 invalidates old request keys once.

The model still determines which real developments to extract. Metadata/source
presence is not independent proof that every excerpt was read or every important
story was found. These changes were evaluated with deterministic fixtures, not
a new paid NVIDIA run, and do not establish live recall or a fixed dollar cost.

Implementation stays in `research_events.py`, `text_generation.py`,
`project_research.py` and API logging. No renderer/frontend code, provider,
key configuration, public ProjectSpec or API contract was changed.

### Verification of v11

- `tests/test_research_extraction.py`: 26 deterministic cases. The reported-shape
  fixture uses 30 mixed source references, 5 primary candidates, 1 unknown citation,
  4 initial verified events and exactly one recovery. Reused material supplies
  4 additional verified events; deduplication leaves 8, without a third call.
- Focused research/provider/text/API/presentation suites: 229 passed, 5 existing
  opt-in tests skipped. Old exact-prompt assertions were updated to check the
  candidate limit AND retain the separate final cap, not removed or weakened.
- Full Python excluding real-MP4 goldens: 734 passed, 9 skipped, 4 deselected and
  the same 4 pre-existing import-label/bar-orientation failures listed below.
- Ruff and web typecheck pass. Public OpenAPI regeneration is byte-identical.
  UI/renderer code was not changed; the browser viewport matrix, web build and
  real MP4 goldens were not rerun for this backend-only change.
- Additional cases cover conservative URL aliases, fabricated/unsafe citations,
  valid independent primary evidence, missing/predating evidence, publication
  dates retained despite null/invalid refresh metadata, meaningful candidate
  oversampling, duplicate removal, adequate-coverage and exhausted-budget guards.
- Logs: `tools/ui-qa/ui-qa-results/research-extraction-{focused,all}.log`.
  No actual provider charges or live NVIDIA recall improvements are claimed.

Restart the API to load v11 (rebuild the API image if using Docker); keep the web
on the existing `http://localhost:3000`. No environment/key changes are required,
and no services are stopped/redeployed automatically by this backend change.

## Twelve Choices and End-to-End Diagnostics (2026-11-18)

The existing v9 implementation already separated independent discovery from
official verification, scored significance/prominence, and allowed one targeted
coverage recovery. Those rules remain; this update does not rebuild research.

### Diagnosis

- There was no hard three-event cap. A synthetic NVIDIA newsroom reproduction
  returned three distinct events after two calls: six candidates, zero validation
  rejections, three duplicates removed, all citing one organization. Recovery
  correctly identified the gap, but its repeated candidates could not create
  new news coverage. This is a discovery limitation, not a ranking cutoff.
- Defaults disagreed: Python/API requested 8 events while the web client requested
  15. The provider always had an 8,000-token output cap, irrespective of count.
  Its response schema allowed 40 candidates; that was not the bottleneck.
- Fetched-page sources returned in `fetch_url_results.contents` were ignored by
  the reader, which only recognized `results`. A valid event citing a fetched-only
  page could consequently fail the strict known-source-URL check. Both fields
  are now read; unknown URLs still fail validation.
- The compact adapter intentionally uses the event title as its fallback summary.
  The UI unconditionally repeated that fallback under the heading.

No NVIDIA project snapshot/search trace was found in host storage. The above
is a deterministic fixture reproduction, not a claim to reconstruct the user's
earlier paid request or prove that a particular news item was rejected.

### Changes

`autonomous-events-v10` requests 8-12 distinct strong choices when justified,
with default maximum 12 in Python, API and web. Smaller well-supported sets are
valid. Explicit 1-20 limits remain supported. Event-rich instructions continue
past three announcements and keep evidence/supporting sources concise; no new
domain filter or topic-specific search list was added.

The per-call output ceiling is `max(8000, min(16000, max_events * 1000))`: 12,000
tokens for the default 12. This is an allowance, not a guaranteed output size
or cost. More returned text can cost more; no per-event LLM calls or automatic
quota-filling retries were introduced. Existing returned usage/cost logging is
preserved. One primary call and at most one targeted recovery remain the budget.
Authentication failures never trigger recovery.

Source parsing now accepts search `results` and fetched `contents`, as shown in
the [official Agent response examples](https://docs.perplexity.ai/docs/agent-api/quickstart).
The [Agent reference](https://docs.perplexity.ai/api-reference/agent-post) documents
the output-token and research-step controls. This update does not change the
configured `low` preset or silently increase the provider's search-step budget.

Internal logs distinguish returned/extracted/parsed events, schema/source parse
failures, deterministic rejection reasons, deduplication, validated candidates
before ranking and omissions due solely to the result limit. Stable event IDs,
dates and source hosts identify final selection decisions. Exposed query lists
are counted/fingerprinted, not logged as raw text. Response status, recognized
limit reasons and returned step limits help diagnose truncated searches. Missing
metadata remains unknown; batch counts are not inferred tool-execution counts.
Queries, page text, prompts, URL query strings and credentials are not added to
these diagnostics. Malformed optional metadata cannot discard a valid response.

Cards initially show eight ranked results, with Show more for the remainder.
All returned events can be selected, including twelve at once. Existing readable
video-duration warnings still apply; selection is not silently discarded.
Repeated title/summary text is hidden case-/punctuation-insensitively; distinct
summaries, sources and evidence remain. Existing saved titles, selection and
display-time overrides are retained on refresh. Prompt/result-limit cache keys
invalidate older searches once, then identical successful requests reuse results.

### Files

- `research_events.py`, `project_research.py`: defaults, prompt and diagnostics.
- `text_generation.py`: response allowance, source parsing and safe provider logs.
- API `schemas.py`/`logging.py` and generated OpenAPI/TypeScript client.
- Web `projects.ts` and Highlights page: matching default and compact summaries.
- Shared synthetic event fixture, adapter/domain tests and desktop/mobile tests.

### Limits

Mocked tests establish validation, ranking, caching and call counts, not live
news recall or actual provider completion within a token budget. The agent can
still return fewer strong events, exhaust search/reasoning steps, or miss news.
No provider response or factual/source validation is relaxed to fill twelve slots.
The current public docs describe `effort`; the existing `preset=low` adapter is
retained here rather than claiming an untested provider migration. Live account
compatibility and discovery quality require an explicitly budgeted provider test.

### Verification

- Focused research/API/presentation suites: 183 passed, 5 opt-in tests skipped.
  Includes nine additional coverage cases (28 coverage tests total).
- Full Python excluding real-MP4 goldens: 708 passed, 9 skipped, 4 deselected,
  and the same four pre-existing label/orientation expectation failures listed
  below. No new failures are hidden or marked skipped.
- All 30 regular Playwright tests pass, including twelve-event selection/reload
  at desktop 1440x900 and mobile 390x844. Both actual generated screenshots were
  opened: `research-choices-{desktop,mobile}.viewport.png` in
  `tools/ui-qa/ui-qa-results/screenshots/`. Cards remain readable and keep source
  links/evidence, without horizontal overflow. The full visual viewport matrix
  was not rerun; chart rendering itself was not changed.
- All 178 renderer tests pass. Web typecheck, production build and Ruff pass.
  Temporary build-specific TypeScript paths were restored afterward.
- OpenAPI/client regeneration produces an identical client hash. `api:check`
  reports intentional uncommitted contract differences against Git's index;
  no staging was used to hide the diff.
- Tests use mocked providers, the existing NVIDIA/Bitcoin/inflation/AI/polling/
  sports cases, and a shared twelve-event synthetic fixture. These are not
  claims that the model actually discovered those events or that fictional
  fixture sources corroborate real news. No paid external calls were made.

Useful commands:

```powershell
.\.venv\Scripts\pytest.exe -q tests/test_research_coverage.py tests/test_research_events.py tests/test_ai_provider_adapters.py tests/test_project_research.py tests/test_multi_series_ai.py tests/test_research_quality_benchmark.py tests/test_api_project_editing.py tests/test_highlight_presentation.py
.\.venv\Scripts\pytest.exe -q -m "not e2e"
.\.venv\Scripts\ruff.exe check .
npm --prefix apps/web run typecheck
npm --prefix apps/web run build
npm --prefix apps/web run test:e2e
```

Restart/rebuild the running API and web to use the updated provider/parser and
client defaults. The key/preset environment configuration has not changed.
No containers are rebuilt automatically by this change.

## Earlier Milestone (2026-11-16)

## Root Causes and Reproduction

The previous prompt ranked official sources before independent reporting without
clearly separating discovery from verification. The compact provider response
contained only dates/title/source URLs, and its adapter assigned every event
topic relevance 0.85, specificity 0.85 and significance 0.8. Although the ranking
already weighted significance and diversity, those identical inputs prevented
it distinguishing consequential news from routine announcements.

A scripted one-month NVIDIA-style example reproduced four valid newsroom events,
all with significance 0.8 and source kind `other`, using one call without recovery.
Source/category concentration recovery was gated on a timeframe of at least
730 days. There was no logged independent-reporting count or source concentration.
This demonstrates the code-level failure; it is not a reconstruction of the
user's actual provider search or evidence that any benchmark allegation happened.

## One-Call Discovery

`autonomous-events-v9` asks the agent to understand confirmed `ai_context`, infer
topic-appropriate event types, hypothesize, search independent coverage and
primary sources, inspect evidence, expand beyond early results and check for
missed developments. It does not constrain domains or require every series,
category or period to supply an event. Model knowledge is only a search hypothesis.
Allegations must remain neutral, attributed and qualified.

New compact results include source kinds, separate editorial assessments and
primary-source event/date excerpts. Evidence is not replaced by the title or a
fabricated date sentence when explicit excerpts are provided. Existing source
URL/tool-citation ownership, date-range/chronology, generic/history-page,
data-observation, relevance and specificity checks remain. If the primary page
title explicitly describes allegations, an unqualified event claim is rejected.
The adapter still reads older compact payloads for compatibility, using a neutral
0.5 significance prior and zero prominence when the assessment is absent.

## Ranking

Normalized factors are combined transparently:

| Component | Weight |
| --- | ---: |
| Event significance | 0.29 |
| Topic relevance | 0.14 |
| Specificity | 0.14 |
| Source quality | 0.11 |
| Date confidence | 0.08 |
| Novelty | 0.07 |
| Independent news prominence | 0.06 |
| Category diversity | 0.04 |
| Source diversity | 0.03 |
| Temporal usefulness | 0.03 |
| Optional movement proximity | 0.01 |

The existing generic-page penalty subtracts up to 0.20. Prominence reflects the
agent's assessment of substantive independent coverage, capped at zero unless a
retained citation is classified as independent news. It is never computed from
raw article counts. Syndicated/duplicate events are merged before coverage
evaluation and final selection; additional copies do not increase their score.
Evidence-owning primary IDs stay intact when local source IDs collide across
responses; supporting references receive deterministic URL-based IDs.

Only a small post-validation movement bonus remains. A movement is never required,
and no event-to-movement relation establishes causality.

## Coverage and Recovery

Metrics record distinct validated events, normalized source-host organization
proxies, the largest share of events citing any one organization, events with
independent news evidence, category count and event-date span / requested span.
The latter is a diagnostic, not a target or evidence of comprehensive coverage.

One recovery is justified by the existing empty/mostly-invalid/multi-year
undercoverage rules, or:

- At least three distinct events, at least 75% citing one organization, and no
  independent reporting, even for a short timeframe.
- At least three events, at least 75% in one category, and mean assessed
  significance below 0.65.

The existing broad multi-year concentration check remains. Recovery describes
the exact weakness, asks for independent coverage plus verification, infers
missing event types from `ai_context`, and lists already verified events to avoid
duplicates. No finance/company category list is hardcoded. One strong specialist
event does not cause a quota-filling retry. A concentrated set stays valid even
when recovery finds nothing better or fails.

There is no third call. Authentication, rate-limit and transport failures are
not coverage problems and do not trigger primary-call recovery. The configured
`low` preset, 8000-token output cap, timeouts and one-call architecture remain.
The richer response consumes some of that existing budget; it does not silently
increase it. Reload-safe cache keys include v9, invalidating older keys once.
Successful identical requests are subsequently reused without a provider call.

## Diagnostics and Limits

Existing usage/cost allowlisting remains. New safe logs include coverage counts,
unresolved coverage warnings, returned search/fetch result-batch counts and the
number of discovered source URLs. No credentials, raw queries or prompts are
logged. A result batch is not necessarily one search/tool execution.

Organization identity is a conservative normalized-host proxy (including common
`www`, newsroom and investor-relations prefixes), not a public-suffix/ownership
registry. Publisher classification and editorial importance remain untrusted
provider judgments. Citation presence proves it appeared in tool output, not
that a deterministic program independently read and fact-checked every page.
No source-quota mechanism can guarantee recall or provider search breadth.

The [official Agent quickstart](https://docs.perplexity.ai/docs/agent-api/quickstart)
documents search-enabled tools and returned source metadata. The current docs
show `effort` in quickstart examples; this task deliberately preserves Plotize's
existing `preset=low` request rather than making an unverified provider migration.
Live compatibility and search quality under the account's budget remain opt-in
checks. No real-provider success is claimed here.

## Verification

`tests/test_research_coverage.py` adds synthetic multi-topic regressions. They
verify the one-month newsroom failure/recovery, significance ranking, no source
quotas, healthy one-call results, fixed call budgets, source-ID ownership,
syndication, event-date evidence, qualified allegations, API payload/usage logs,
and cache reuse after ProjectSpec reload. No benchmark names occur in production
logic. Existing saved research records require no migration.

```powershell
.\.venv\Scripts\pytest.exe -q tests/test_research_coverage.py tests/test_research_events.py tests/test_ai_provider_adapters.py tests/test_project_research.py tests/test_multi_series_ai.py tests/test_research_quality_benchmark.py
.\.venv\Scripts\pytest.exe -q -m "not e2e"
.\.venv\Scripts\ruff.exe check .
npm --prefix apps/web run api:check
```

Final results: 141 focused tests passed, 5 opt-in tests skipped, including 19 new
coverage regressions. Broader Python:
662 passed, 4 existing expectation failures, 9 skipped, 4 real-MP4 tests deselected.
The failures are the same previously documented import-label punctuation/casing
assertions and CSV bar golden orientation expectation. Ruff and OpenAPI drift
checks pass. Real MP4 renders were excluded because no renderer was changed.

Unchanged failing tests:

- `test_polymarket_review_returns_backend_detected_series`
- `test_multiple_csv_uploads_create_one_multi_series_project`
- `test_polymarket_project_import_reuses_injected_connector`
- `test_golden_project_reloads_and_reexports_semantically[csv-bar]`

Optional **paid** smoke check, only after explicitly choosing to spend API credit
and configuring the root environment/container:

```powershell
docker compose exec -T api python deploy/check_ai_providers.py --provider research --shape single
```

That small authentication/event smoke test is not a recall benchmark. A genuine
NVIDIA or other topic evaluation must inspect returned evidence and safe coverage
logs; it should not assume that passing mocked tests proves comprehensive news
discovery.
