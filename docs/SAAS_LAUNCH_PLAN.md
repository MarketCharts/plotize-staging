# Plotize SaaS Launch Plan

## Phase 10: Restricted Staging Preparation

[The owner-run Railway guide](deployment-railway.md) describes the five
services, pinned Linux builds, invite-only authorization, signed Stripe
Sandbox ingress, isolated render lanes, operations and rollback. Staging
is not deployed. Local Linux builds and all 12 render smoke outputs
passed. Do not connect the current private-data Git history. Leave
hosted rendering disabled until the intended worker host passes
isolation and hard scratch-limit checks; the default Docker Desktop
probe failed closed. Close the remaining browser workflow failures
before inviting testers. Cloud credentials, managed database
compatibility, private networking, backups and online staging acceptance
still require owner-run verification.

## Phase 9.5: Homepage Refinement

The homepage leads with larger creator reels and the interactive wind demo.
Visual dataset and style choices, a scrubbable preview, and an explicit
continue-editing action carry supported changes into the existing onboarding.
The workflow and market walkthroughs keep their finished output visible.
Pricing explains creator benefits and shows the same frame with and without
the Free watermark. No plan, price, Stripe, or signup policy changed.

The [Phase 9.5 handoff](commercial-web.md#phase-95-homepage-refinement) covers
asset replacement, mobile and performance checks, and experiments. Remaining
launch tasks include owner-approved reels and matched watermark comparison
exports, real-device and in-app browser tests, legal review, and privacy approval
before collecting funnel events. No telemetry or experiments are active.

## Phase 9.4: Conversion, Pricing and Measurement Foundations

The public funnel now goes from the hero straight to the interactive demo.
New visitors can go from the demo to signup and the starter screen; returning
users can open the workspace directly. Pricing uses Phase 7 policy and the
Phase 8 billing configuration. Export and Research offer upgrades only where
the published Pro limits help. Enforcement, stored designs, and Stripe
settlement logic remain unchanged.

Development pricing remains blocked until the operator applies migration 014
to the configured database. The localhost API returned `plan_catalog_unavailable`,
and a read-only probe confirmed `plotize_app` is configured but
`plotize.public_plan_catalog()` does not exist. No remote migration or live
payment was run. See the [commercial web handoff](commercial-web.md#phase-94-conversion-and-measurement)
for the migration steps, benchmarks, visual QA, funnel vocabulary, and owner
approvals. No analytics collection or experiments are enabled.

## Phase 9.3: Interactive Demo and Onboarding

The homepage demo uses the production chart composition in the browser with
two bundled examples. It has no anonymous upload, AI, live market, or export
API. Seven gallery examples can be saved through `/start`, where explicit
confirmation creates an owner-scoped project and opens the Design & Export
page. Existing quota, watermark and authentication policies still apply.
See the [commercial web handoff](commercial-web.md#phase-93-interactive-demo)
for assets, rebuild commands, auth return behavior and test results.

## Phase 9.2: Visual Product Demonstrations

The public homepage now shows a five-stage spreadsheet-to-MP4 sequence,
an archived Polymarket walkthrough, a cited before/after research example,
and several real chart designs built from the same wind-power sample.
The creator gallery uses a shared [marketing asset manifest](../apps/web/src/lib/marketing-assets.ts).
Demonstrations play only local media and never submit imports, run research,
or create projects. The sample CTA still hands off to the existing gated editor.

Phase 9.3 replaces the gallery fallbacks with matching template onboarding.
See [commercial web](commercial-web.md#phase-92-product-demonstrations)
for sources, asset generation, verification, and optional assets from the owner.

## Phase 9.1: Creator Homepage (December 5, 2026)

The homepage now leads with finished vertical videos, with three synthetic
Plotize reels for price trends, prediction-market odds, and a ranking race.
The desktop showcase starts only the featured reel when visible and motion
is allowed. On mobile, visitors choose a reel and play it on demand. The
page follows the hero with a real sample-data before/after, a demo entry,
features, examples, pricing, and FAQ.

The demo button opens the existing wind-power sample in Import. It uses the
normal project review and hosted sign-in requirements. Phase 9.2 can replace
that link with a guided, in-page demo with explicit interaction, state reset,
and a handoff to the editor. It should not expose projects or call paid providers.
No new auth, pricing, export, or billing rules were introduced. See the
[commercial web handoff](commercial-web.md) for asset replacement and QA.

## Phase 9: Commercial Web Experience (November 30, 2026)

Plotize has a public product site, synthetic animation gallery, live plan
comparison, and an authenticated dashboard and project library. The editor,
auth/session boundary, project ownership, private objects, render queue, and
Stripe settlement remain unchanged. See [Phase 9 handoff](commercial-web.md)
for routes, screenshots, media replacements, verification and launch gates.

The public catalog requires migration `014_public_plan_catalog.sql`. It
reads customer-facing limits only and does not authorize any actions. Default
no-index settings and draft legal pages are intentional. Do not enable public
indexing or live checkout before legal and production acceptance.

## Pre-Phase 9 Line Series Icons (November 29, 2026)

Line series can now use a private uploaded icon. The Design editor supports
circle, rounded-square, and original proportions, with size, spacing, border,
crop, and visibility settings. Shared endpoint label plans reserve both icon
and text space. The icon and text follow the same collision-resolved endpoint
position in MP4, and the same settings are used in PNG preview and HTML.

Migration `013_series_icons.sql` extends private image access to icons. It
does not add a bucket or change quota or cleanup rules. The worker can retrieve
only assets referenced by the immutable project revision it currently holds.
Apply migrations 012 and 013 as needed, finish or cancel older queued renders,
and restart the API and workers together for renderer identity `.layout5`.
No migration is required in offline web mode.

Verification: 115 focused Python tests passed, including the leased worker
path in disposable PostgreSQL. The line-icon Playwright flow passed and its
desktop and mobile screenshots were reviewed. In a decoded 720p MP4, the
icon center moved from x=133 to x=294 to x=454 at 0, 1, and 2 seconds while
staying beside the same label. The narrow-canvas label wrap is regression
tested. Live Supabase was not used.

Line icons are attached to the existing direct-label box. Bar, pie, and donut
label layouts do not show icons yet; changing the chart type does not erase
saved icon settings. Mixed-style titles, the full hosted audit, and broader
entitlement and SaaS UI improvements are still open.

## Pre-Phase 9 Private Backgrounds (November 29, 2026)

Background images now render in preview, PNG, HTML, and MP4, with cover,
contain, stretch, position, scale, opacity, blur, and a light or dark overlay.
PNG/HTML transparency disables the image layer. Deploy the additive
`012_design_images.sql` migration before using this release in hosted mode.
The existing private bucket, storage quota, and cleanup rules also cover
images; see [hosted storage](hosted-storage.md). API and workers need the same
`.layout4` renderer release. Finish or cancel queued older renders before
upgrading. Offline web mode uses the local project directory; a portable
ProjectSpec alone does not embed the original image.

Verification used disposable PostgreSQL and mocked private storage: same-project
rendering succeeded, foreign project references and invalid worker leases
were denied, and uploaded bytes counted toward quota. The focused backend suite
passed 128 tests. The Playwright background workflow saved, reopened, previewed,
and removed the image. Sampled PNG and actual MP4 background pixels differed by
at most two RGB levels; screenshots and a decoded frame were inspected.
Live Supabase acceptance was not run.

Per-series icons, mixed-style titles, the full hosted performance and
entitlement-feedback audits, and broader SaaS UI work remain open.

## Pre-Phase 9 Product Pass (November 29, 2026)

Design now supports solid, linear, and radial backgrounds. The editor saves
2-8 validated stops, angle or radial center/spread, and stop opacity in the
portable design profile. Stops with opacity are composited against the solid
color. Transparent PNG/HTML overrides the background; H.264 does not support
alpha. The same resolved canvas coordinates and colors feed the PNG preview,
standalone HTML SVG, and Remotion. Existing projects default to solid.

Line-video highlights start after their full edited display interval has been
revealed. Single-date highlights retain their instant. The scheduler queues
windows without changing the reveal clock; when several late stories cannot
all fit, their visual windows shorten, never move earlier than their reveal
frame. A narrow-zone outline now fades in as the projected width drops below
24px instead of switching on at full opacity. Static and category highlight
policies have not changed.

New hosted imports fit plan resolution, duration, and FPS. Saved projects,
including projects downgraded to Free, are not rewritten. Export offers the
explicit **Fit video to my plan** action when the limits map to a supported
resolution. Account usage shows consumed and reserved allowances; the Free
MP4 watermark remains selected by the worker, not the project payload.

No SQL migration, new environment variables, or Supabase/Stripe changes are
needed. Finish or cancel queued hosted jobs before upgrading API and workers
together: new jobs add `.layout3` to the renderer cache identity. Existing
artifact downloads stay available, but stale hosted PNGs are no longer used
as editor previews. A new render is governed by the same plan policy.

### Measurements and evidence

On this Windows development machine, median of four synthetic project passes
(before -> after, ms): PNG line 88 -> 93, bar 63 -> 65, pie 58 -> 59,
donut 58 -> 61. HTML remained about 2-3 ms. One matched 8s/20 FPS 360x640
MP4 run per version was 15.79s -> 10.21s; this is a smoke measurement,
not proof of faster rendering. No FPS, resolution, encoding, or concurrency
defaults were changed for this pass.

In disposable localhost PostgreSQL, 50 warm alternating requests showed that
reading metadata for one project by loading the whole list vs selecting the
one owner-scoped row took 4.98 vs 4.82 ms with 5 projects and 5.10 vs
4.51 ms with 100 projects. The single-row read is now used for project
inspection and revision checks. These are database adapter measurements,
not production end-to-end timings. Initial browser loads, remote Auth/Storage,
network transfers, AI latency, and worker queue times still need a
representative hosted performance audit.

The synthetic fixture and Remotion frame regression compare adjacent frames
around the 24px threshold. On frames 86 and 87, the selected magenta signal
jumped 26 -> 44 with the old renderer and held 26 -> 26 with the revised
renderer. The late-highlight comparison and threshold crops are under ignored
`output/pre-phase9-qa/`. The sampled PNG/MP4 background colors differed by
at most two RGB levels after H.264 decoding across line, bar, pie, and donut
fixtures in 9:16, 16:9, 1:1, and 4:5. Desktop, laptop, tablet, and mobile
Design screenshots were inspected after correcting slider overflow.
The laptop bar-race Design/Export and mocked Account billing screenshots were
also inspected.

Verification: 1,012 Python tests passed and 9 skipped, including real local
PostgreSQL tests, PNG workers, and the consecutive-frame Remotion regression.
Renderer typecheck and all 185 tests passed. Web typecheck, OpenAPI drift
check, production build, Ruff, and four targeted Playwright scenarios passed
(gradient persistence, CSV workflow, checkout confirmation, laptop bar race).
No hosted services or real payments were exercised.

Still open after this pass: series icons; structured mixed-style
titles with shared text shaping; comprehensive hosted performance and
entitlement-feedback audits; broader auth and project-management UI polish.
Do not interpret this product pass as completion of Phase 9.

## Phase 8 Progress (November 28, 2026)

Optional Stripe Checkout and Customer Portal now connect to Phase 7's
authoritative plan and usage ledger. See [billing.md](billing.md) for Windows
Sandbox setup, environment variables, migrations, and worker recovery.

- Migrations 010–011 add mode-separated customer mappings, durable Checkout
  keys, a minimal signed-event inbox and a fenced subscription projection.
  Billing uses a dedicated, restricted PostgreSQL worker. No Stripe or
  database credentials reach the browser or render subprocesses.
- Only verified current Stripe subscription state grants Pro. Checkout return
  flags, individual invoice events and manual plan assignments cannot override
  Stripe authority. Suspension remains separate. Production mode rejects
  Sandbox authority. A stale projection loses Pro by its period end or after
  24 hours without verification.
- Free retains UTC calendar months. Paid periods use verified Stripe item
  dates, carrying overlapping settled and reserved usage without moving or
  duplicating charges. A downgrade preserves projects, artifacts and already
  accepted jobs. Global spend budgets remain on UTC calendar windows.
- Account reports billing status and pending confirmation; Export and
  Highlights link to Account. There is one provisional EUR 19 monthly price,
  with Sandbox and live credentials kept separate. Billing is off by default.

Verification: 996 Python tests passed with disposable PostgreSQL (9 skipped,
5 e2e deselected); 183 renderer tests passed. Auth/billing Playwright passed
10 tests and hosted PostgreSQL Playwright passed 3. The Checkout pending
screenshot was opened and inspected. Ruff, both TypeScript checks, OpenAPI
drift, web production build, pip check and Compose validation passed.

An early billing-disabled smoke test opened the local SQLite repository and
applied pending ownership-schema metadata. A read-only comparison with the
pre-test baseline found no changes to existing rows outside schema metadata.
The disabled billing route no longer opens SQLite; the final full test rerun
left its checksum unchanged. The local database was not restored or deleted.

Next steps: operator-run Sandbox Checkout, Portal, cancellation and recovery
acceptance, followed by Phase 9's public pricing and account UX. Live mode
still requires merchant/tax decisions, operational alerts and retention,
restricted credentials and ingress, and previous deployment gates. No live
payments, cloud changes or real customer transactions were performed.

## Phase 7 Progress (November 28, 2026)

Hosted plans and atomic usage metering are implemented. See
[entitlements.md](entitlements.md) for exact development rollout, defaults,
operator assignment, budgets, reconciliation and downgrade behavior.

- Migrations 008–009 establish trusted plan policy, account status, UTC periods,
  reservations/events, render and storage enforcement, and bounded distributed
  admission for imports and AI. No subscription claims from the browser or
  JWT are trusted. The app and worker use limited RPCs, not raw ledger grants.
- Reservations bind render work to immutable revisions and approved options.
  Cancellation and terminal failure release allowance; retries and cached
  artifacts do not double charge. Free video is branded by a dedicated Remotion
  composition selected with trusted worker settings.
- AI title, story and research calls are metered at the actual provider boundary.
  Duplicate paid work against the same revision is blocked, recovery has a
  separate budget reservation, and reported spend survives an allowance release.
- Account, Export and Highlights surface live usage. Export offers a Free-
  compatible resolution setting and uses backend policy for eligibility.
  Local/offline operation and portable ProjectSpec remain compatible.

Verification: the full non-e2e Python run passed 980 tests (9 skipped,
5 deselected), followed by 8 focused entitlement checks and a successful real
Remotion/FFmpeg MP4 test. The decoded frame was checked for the Plotize
watermark and opened for inspection. Renderer: 183 tests passed. Web and
renderer typechecks, web build, OpenAPI drift, Ruff and Compose validation
passed. Hosted PostgreSQL browser: 3 passed, including actual PNG preview,
Free Account usage and the 720p selection. Auth browser: 9 passed on a serial
rerun after a timeout during concurrent checks. The original SQLite checksum
is unchanged. The local browser suite passed 30 tests; its existing
title-debounce test failed under concurrent checks and passed on an unchanged,
isolated rerun. No paid requests were made.

No Stripe, production deployment or live provider verification is included.
Before Phase 8, confirm live development Supabase migration and worker behavior,
approve the provisional thresholds, and define rollover from UTC calendar usage
to reconciled Stripe billing periods. Production still needs provider-side spend
controls, telemetry, periodic reconciliation, and the Phase 6 isolation gates.

## Phase 6 Progress (November 28, 2026)

Implemented opt-in PostgreSQL-backed hosted preview/export workers. Setup,
Windows/Compose launch commands, migrations, limits, recovery and acceptance:
[hosted-rendering.md](hosted-rendering.md). Prior phase sections below are
historical; their intentional hosted-render 503 is now the default-off safety
gate, not an enabled rendering implementation.

- Additive migrations 004-007 create owner-RLS jobs, staging/ready private artifact
  metadata, deletion tombstones, narrowly privileged worker RPCs, configurable
  queue limits and a reserved PNG capacity slot. No ProjectSpec schema, existing
  project IDs/revisions or local SQLite tables were changed by Phase 6.
- API submission/poll/cancel/artifact routes reuse their public contracts.
  Verified Principal/RLS owns every lookup. Jobs bind exact immutable revision,
  approved options/input digest and deployment renderer version. Identical
  queued/running/succeeded work is reused only within those boundaries.
- Dedicated worker claims atomically with SKIP LOCKED, 30-second lease,
  five-second heartbeats, absolute deadline and a fresh fence per attempt.
  Recovery is on subsequent claims, bounded to three attempts. Cancellation
  revokes publication immediately and stops execution after lease detection.
  No database transaction remains open while rendering/uploading.
- Fixed subprocess entry points and trusted renderer paths reuse existing
  PNG/HTML/MP4 engines. Isolated scratch, time/output/log/disk monitoring and
  process-tree termination are enforced; database/Storage/AI/billing secrets
  do not enter Node/Chromium. Container-installed renderer paths are handled.
- Non-overwriting private upload is staged, signature/size/hash verified and
  read back before fenced atomic success. Failed upload never publishes a
  ready artifact. Owner-only downloads are private/no-store; HTML is an attachment;
  MP4 supports authenticated single-range streaming through the existing proxy.
- Optional hosted-preview/export Compose profiles provide CPU/memory/PID/tmpfs
  bounds without mounting shared project storage. Local worker/mode is unchanged.
  No worker infrastructure, Supabase roles/policies or cloud resources were
  provisioned. The migration operator must explicitly enable the worker login.

Verification on November 28, 2026:

| Check | Result |
| --- | --- |
| Full Python, disposable PostgreSQL enabled, `-m 'not e2e'` | **971 passed, 9 skipped, 5 deselected** |
| Real saved-revision MP4 worker + owner-only range download | **1 passed**, 2-second 360x640 smoke |
| Four saved-revision chart families through real PNG subprocesses | Passed, included in Python suite |
| Renderer tests / renderer TypeScript | **183 passed** / passed |
| Web TypeScript / production build / OpenAPI drift | Passed |
| Complete regular browser suite | **31 passed** |
| Hosted auth browser suite / PostgreSQL browser suite | **9 passed / 3 passed** |
| Ruff / pip dependency consistency / Compose profile validation | Passed |
| Original SQLite SHA-256 | Unchanged |

The PostgreSQL browser test displays a real PNG from the dedicated worker through
the authenticated proxy; its actual `hosted-chart-preview.png` screenshot was
opened and inspected. It also checks image decode, not just an img element.
An initial test incorrectly expected the initial empty artifact list to update
without using Refresh preview; the test now exercises the real UI action.
The existing debounce test failed once under concurrent verification, passed
in isolation unchanged, and passed in the subsequent full 31-test run. It was
not weakened. A real MP4 run exposed a scratch-monitor race with Remotion deleting
intermediate files; ignoring only FileNotFoundError fixed the monitor, not the
renderer output. A JSONB precedence error in migration 006 was corrected by
additive migration 007, leaving applied checksums intact.

Nine Python skips are optional checks; four legacy full MP4 goldens and the new
explicit MP4 smoke are outside the default non-e2e run. The new smoke was run
separately, not skipped as evidence. Existing Starlette/httpx deprecation and
framework dependency advisories remain. Docker configuration was validated;
images were not built/deployed. CI was not remotely run or pushed.

Automated acceptance uses disposable loopback PostgreSQL, real rendering,
local JWT/JWKS and fake Storage; it is not live Supabase policy/role certification.
No paid provider requests were made. Production
egress isolation and per-job sandboxing remain Phase 10 deployment gates; the
native worker cannot pretend to enforce those. Storage service_role remains a
broad trusted credential. Phase 7 must add actual Free/Pro entitlements and
durable usage accounting; these operational limits are not billing rules.

## Phase 5 Progress (November 27, 2026)

Implemented private durable CSV/multiple-file/pasted-table import foundations.
Setup and owner-run acceptance instructions: [hosted-storage.md](hosted-storage.md).
No Supabase bucket/policy/role was created or modified by the agent; real Storage
credentials/configuration and live policy verification remain owner-run gates.

- Supabase Storage REST adapter, fixed private bucket, server-only credential,
  UUID-only object keys, streamed transport, no overwrite/public/signed URLs.
  Bucket privacy is checked before operations. API performs owner-RLS lookup
  independently of object key names; browser access is denied by a restrictive
  operator-installed Storage policy, not by trusting owner prefixes alone.
- Additive migrations 002/003: upload lifecycle/checksum metadata, durable
  review evidence/selections, owner/composite FKs and forced RLS. Existing
  migrations and portable ProjectSpec ownership separation remain intact.
- Existing reviews retain original bytes, expose opaque review IDs and resume
  across API instances. Confirmation reuses existing parser/factory handlers and
  stable project IDs for retry safety. Original import routes retain files too.
  Browser reload can restore the review and valid saved draft choices.
- Private metadata/download/reject/cleanup endpoints. Downloads force attachment,
  sandbox, nosniff and private/no-store; no HTML execution on app origin. Global
  body cap applies before/during multipart/JSON reads even without Content-Length.
- Staging metadata precedes object writes; explicit owner-scoped bounded cleanup
  uses SKIP LOCKED and idempotent deletion. Completed originals remain linked;
  project deletion retains cleanup metadata rather than losing object keys.
- Hosted renderer jobs remain explicit 503. Storage service keys and database
  credentials are stripped from renderer subprocess environments, including local
  runs with unrelated hosted secrets configured. Compose passes Storage keys to
  API only. Local imports/rendering remain on the existing filesystem path.

Verification performed: Python/RLS/transport/lifecycle tests against disposable
local PostgreSQL and mocked object storage; complete regular browser suite
31 passed; PostgreSQL/auth browser suite 2 passed including saved review reload
and confirmation without reupload; web typecheck/build/OpenAPI drift and Ruff
passed. Python: **946 passed, 9 skipped, 4 full MP4 checks deselected**;
renderer tests: **183 passed**; Compose validation passed. Original SQLite
SHA-256 is unchanged. Paid providers and cloud Storage were not contacted.

This is not a complete hosted launch certification. Remaining acceptance/work:
live Storage REST policy isolation with two accounts, broader cancellation and
failure injection, direct Storage denial integration, full draft-restore coverage,
operator-wide retention tooling, and quotas. Polymarket preview availability
cache remains process-local (the durable path covers CSV/table reviews). No
artifact persistence or PostgreSQL worker claiming is enabled; those are Phase 6.
Storage policy SQL is an explicit operator step, not silently applied by app
startup or the ordinary metadata migration command. Existing tracked runtime-data
untracking approval, framework advisories and real auth acceptance gates remain.

**Phase 1 architecture audit, November 25, 2026 (Europe/Berlin).**

This is a migration proposal, not an implemented SaaS. The audited checkout is
`C:\Users\julio\plotize`; the previous workspace path no longer exists.
The working tree was clean before the Phase 1 audit. That audit added only this
document. Phase 2 implementation and verification are recorded in section 11;
the Phase 1 inventory below is deliberately retained as historical evidence.
No accounts, cloud resources, real authentication, payments, deployments,
real secrets, user data, commits or pushes are changed by Phase 2.

**Latest status:** Phase 4 adds PostgreSQL project/revision storage with RLS,
verified owner context, atomic revisions and a functional Projects list.
Local SQLite remains intact. Live Supabase setup still requires owner action;
tests use local PostgreSQL and a mock auth protocol. Hosted previews/exports
are explicitly unavailable pending Phases 5-6. Sections 11-13 supersede the
historical Phase 1 implementation inventory where noted.

## 1. Executive Decision

Reuse the local analytical/editor/rendering core. Replace its single-workspace
web transport and storage assumptions before accepting real users.

Recommended initial production stack:

- Next.js: public marketing pages, authenticated workspace, same-origin backend
  proxy and Supabase session handling.
- FastAPI: sole application/business API, verified user identity, authorization,
  entitlements, usage reservations, import orchestration and job submission.
- Supabase Auth, managed PostgreSQL and private Supabase Storage in a compatible
  region. A different private object-store adapter can be introduced later.
- Dedicated Linux container workers using the existing Python/Remotion images.
  PostgreSQL is the initial durable job queue; no Redis/Celery is required.
- Stripe Checkout, Customer Portal and verified webhooks for subscriptions.
- Initially host web, API and workers on one container-hosting provider, with
  separate services and resource limits. Provider selection remains open.

**Do not publish the existing Compose application as a multi-user service.**
It has useful local safeguards, but no authentication or ownership enforcement.
Marketing may be public earlier; the workspace must remain closed until the
security, persistence, quota and recovery gates below pass.

## 2. What Actually Exists

Documentation includes older proposals and historical status reports. The facts
below come from current source, package manifests, tracked files and tests.

| Area | Current implementation | SaaS treatment |
| --- | --- | --- |
| Core | `src/datareel/`: tabular imports/review/inference, Polymarket connector, normalized series, recommendations, movements, custom/research story moments, guarded text, design settings | Reuse; do not move calculations into React or billing code |
| Contracts | `project.py:689`, `models.py`, `contracts.py`: versioned ProjectSpec, ChartSpec, VideoInput and related contracts | Preserve `datareel.*` identities and existing versions |
| Frontend | Next.js App Router; Import, Chart, Highlights & Titles, Design, Export; generated OpenAPI client | Reuse editor views and typed client |
| Home/projects | `apps/web/src/app/page.tsx` is a workflow introduction; `projects/page.tsx` asks users to use bookmarks/project links | Neither a full marketing site nor a private project dashboard exists |
| API | `api/app.py`, `projects.py`, `project_editing.py`, `exports.py`: health/version, import/review, project editing, jobs and artifacts | Reuse services/errors/revision guards; authorize every route |
| Persistence | `api/persistence.py:170`: three SQLite migrations; projects, artifacts, export_jobs; revision JSON on disk | Add a PostgreSQL implementation, not a destructive SQLite rename |
| Projects | Atomic immutable JSON revisions, expected-revision conflict checks, internal repository listing/deletion | Reuse semantics; add owner-scoped HTTP listing/deletion/dashboard |
| Uploads | `api/projects.py:554`: safe generated staging names, supported types, Unicode validation, byte/count limits, temporary cleanup | Reuse validation; originals are not durable upload resources |
| Exports | PNG/HTML in Python; MP4 through `project_exports.py:1475` and `apps/renderer/src/render.ts` | Reuse rendering and verified inputs in isolated workers |
| Jobs | Persistent queued/running/succeeded/failed/cancelled states, active-job deduplication, polling, queued cancellation, stale-job recovery | Already asynchronous exports, but tied to shared local disk/SQLite |
| Execution | Default in-process single-thread runner; Compose selects an external polling worker | Reuse submission boundary; implement cloud-safe claiming/leases |
| AI | Configured server-side text/research providers, deterministic fallback, cached wording, cited research and cost diagnostics | Reuse; introduce per-user authorization/budgets before calls |
| Premium | `project_editing.py:803`: deployment flag plus provider availability | Not a subscription, user entitlement or billing system |
| Operations | Three Dockerfiles, Compose, health checks, JSON logs, documented volume backup/restore | Local foundation only; no managed production environment is configured in code |
| Tests | Python domain/API/security/storage/jobs/goldens; renderer tests; Playwright workflow and responsive visual QA | Reuse and extend with two-user, billing, storage and worker-failure tests |
| Accounts/billing | No Supabase/Stripe SDK, JWT verifier, account tables, owner columns, checkout/webhook routes or subscription records found | Entirely missing |
| CI | No checked-in GitHub/GitLab/Azure/Jenkins pipeline found | Add reproducible CI; external CI configuration was not inspected |

The Python package/distribution remains `datareel` intentionally. `plotize`,
`PLOTIZE_*`, `/api/plotize` and `PlotizeShort` are preferred aliases. Keep the
legacy aliases working. Rebranding does not require another contract migration.

### Current request and storage path

```text
Browser -> Next /api/plotize (legacy /api/datareel)
        -> FastAPI -> deterministic core -> SQLite metadata + revision JSON
        -> export_jobs -> local/external runner -> temporary files
        -> copied artifact on shared disk -> FileResponse by artifact ID
```

The browser preview is a PNG export job, not a separate cloud rendering system.
`chart/page.tsx` submits/polls jobs. Design also regenerates previews after edits.
CSV/pasted data is embedded in ProjectSpec snapshots. Upload staging is removed,
and source references become `upload://...` rather than durable raw-file objects
(`projects.py:758-830`). Polymarket previews live in app-process memory with a
10-minute TTL (`projects.py:66,480`); final import revalidates availability.

## 3. Production Blockers

P0 means required before the relevant public/paid launch, not a claim that a
specific cloud account or public deployment has already leaked data.

| Priority | Concrete issue and evidence | Required resolution |
| --- | --- | --- |
| P0 public | No principal/ownership checks: `api/dependencies.py:49`, `project_editing.py:835`, `exports.py:64-142`; SQLite tables have no owner field (`persistence.py:176-246`) | Verified identity and owner-scoped access to projects, revisions, movements, AI, jobs, artifacts, downloads, uploads and caches. Opaque UUIDs are not authorization |
| P0 public | Git tracks **1,437 runtime storage files**: 926 project files, 510 artifacts and `datareel-api-storage/datareel.sqlite3`. `.gitignore` does not exclude that root | Owner-led repository/history/access review; keep backups, prevent future tracking and explicitly approve untracking. Do not assume a public leak or delete anything during this audit |
| P0 public | Shared SQLite/filesystem adapter and Path-bearing repository records (`persistence.py:36-85,258`); API/worker share `/data` in Compose | PostgreSQL metadata plus private immutable object storage; no shared persistent application volume required |
| P0 public | Artifact content is returned without authorization and HTML is inline (`exports.py:112-142`) | Owner check before any stream/signed URL, private cache headers, safe HTML download/isolated viewing; signed URLs are short-lived bearer credentials |
| P0 public | Next proxy forwards only accept/content-type/request-ID, buffers whole bodies and has no explicit timeout (`apps/web/src/app/api/datareel/[...path]/route.ts:7`) | Both proxy aliases use one protected path, validated session-to-Bearer forwarding, CSRF/origin protection for cookie-authenticated mutations, bounded streaming, aborts and deadlines |
| P0 public | API is published on host port 8000 without a loopback binding (`compose.yaml:25`); hiding Swagger is the only production docs switch | Private API ingress or explicitly secured public API; authenticate even when bypassing Next. TLS, trusted proxy/host configuration and fail-closed hosted startup |
| P0 public/paid | Rate limiter is process-local, keyed by client IP (`rate_limit.py`, `app.py:99,178`). Proxy users share that IP; multiple API replicas have different counters. `copy:generate-ai` (`project_editing.py:537`) is absent from `_request_limit` | Cover every costly route; persistent account quotas, global spend/concurrency limits and edge/IP anti-abuse, with only explicitly trusted forwarded IPs |
| P0 public/paid | No aggregate storage/job/render/AI quotas. API permits up to 600s and 120 FPS (`schemas.py:334`), potentially 72,000 frames versus the 900-frame default | Enforce measured resource bounds, per-user reservations and bounded Free/Pro limits before work; never sell unlimited rendering/research |
| P0 paid | Premium availability is a deployment-wide flag (`project_editing.py:803`), not proof of payment; no Stripe persistence/webhooks | Server-owned entitlements, verified billing events, idempotent reconciliation and atomic usage accounting |
| P0 public | Worker heartbeat is touched only before synchronous `run_next()` (`worker.py:26`), but Compose declares it stale after 15 seconds. Job stale recovery uses start time, not a renewable lease (`persistence.py:734`) | Independent worker/job heartbeats, leases, attempt fencing and recovery; do not mark a healthy long render dead |
| P0 public | Imports/Polymarket and AI run within HTTP operations (`projects.py:230,354`, `project_editing.py:235,541,609`). Revision conflict is checked after the mutation operation (`project_editing.py:854`) | Authorize/check revision/reserve usage before costly operations; bounded offload or async operation jobs for long imports/research; avoid paying for a stale mutation |
| P0 public | Renderer inherits most process environment; filtering only certain secret suffixes will not protect a future DATABASE_URL or all Supabase secret-key names (`project_exports.py:1505`) | Explicit minimal child-environment allowlist, no database/cloud/billing keys in Chromium, unprivileged bounded scratch workspace and process-tree timeouts |
| P0 public | HTML embeds the complete source ProjectSpec (`project_exports.py:1361-1386`), including underlying datasets; jobs return raw stdout/stderr/error text (`exports.py:207`) | Treat HTML as a private data export and disclose contents; sanitize user logs, restrict detailed diagnostics, keep HTML off the authenticated application origin |
| P0 public | No tenant/auth/RLS/billing/storage-policy tests or CI launch gates; current Python suite has six failures | Restore a trustworthy baseline, add adversarial multi-user tests and make CI block launch rather than weakening assertions |
| P0 commercial | Remotion commercial eligibility, provider terms/data rights, privacy/retention/support and merchant configuration are unconfirmed | Owner/vendor review before commercial launch; do not assume installed packages imply commercial clearance |

Existing safeguards are valuable: 5 MiB per file, 20 MiB per batch, 10 files,
one million table characters, filename/path checks, Unicode validation,
Polymarket URL restrictions/chunking, revision conflicts, bounded logs and a
900-second MP4 subprocess timeout. These are not substitutes for tenancy or
quotas. Body limits must also apply before multipart parsing at ingress.

Reproducibility/hygiene also need work: npm lockfiles exist, but no Python
dependency lock/constraints file is checked in; `pyproject.toml` uses open lower
bounds. Pin tested Python resolution and production image/producer versions.
Review Docker build contexts as well as Git ignores: the worker copies
`apps/renderer/`, whose historical output folder is not explicitly excluded by
the current `.dockerignore`. Do not ship development renders or private data
in images. Adding ignore patterns alone will not untrack the existing database.

**Later improvements:** teams/collaboration, a free-form editor, Redis/Celery,
Kubernetes, multi-region deployment, public sharing/embeds, Lambda rendering,
SSO and advanced autoscaling. None is necessary for the first paid release.

## 4. Proposed Production Boundaries

```text
Public browser
  -> TLS -> Next marketing + protected workspace/BFF
              -> Supabase Auth: signup, verification, login, refresh, reset
              -> FastAPI: verified user Bearer token on private operations
                    -> PostgreSQL: ownership, revisions, billing, quotas, jobs
                    -> private Storage: originals and generated bytes
                    -> dedicated workers: claim jobs, core analysis/rendering

Stripe Checkout/Portal -> Stripe
Stripe signed webhook -> FastAPI -> durable inbox -> subscription reconciliation
```

Use one production Supabase project and a separate staging environment, with
matching locality for API/workers/storage. Choose a supported database version;
do not automatically adopt the newest PostgreSQL major. Frontend container and
FastAPI can use the same hosting provider initially. Rendering must run on a
host suitable for Chromium/FFmpeg, not in a short-lived Next/edge request.

### Identity and authorization

Recommended MVP is email-based signup/login with verification/reset; social
providers are a later explicit choice. Use Supabase's supported SSR/PKCE session
flow, preferably server-managed BFF auth endpoints. Browser calls the same-origin
API, not a service-role database client. Use secure cookie settings appropriate
to that SDK flow; a server-only token flow can use HttpOnly cookies, whereas a
browser SDK cannot simply be given unreadable session cookies. Do not create a
second custom localStorage token system. Validate server identity rather than
trusting a cached session/user object. Never cache authenticated pages or
Set-Cookie responses across users. [SSR guidance](https://supabase.com/docs/guides/auth/server-side/creating-a-client?queryGroups=framework&framework=nextjs),
[SSR security/caching](https://supabase.com/docs/guides/auth/server-side/advanced-guide).

FastAPI independently verifies signature/allowed algorithm, issuer, audience,
expiry and subject using a configured Supabase issuer/JWKS endpoint with bounded
key caching/rotation handling. Derive Principal.user_id from verified `sub`,
not request JSON, arbitrary headers or email. Check suspended/deleted profiles.
Client-visible JWT claims are not mutable plan authority. Frontend route guards
are UX only. Return 401 for missing/invalid identity; use a consistent 404 for
someone else's resource to avoid existence leaks. Health may stay public.
[JWT verification](https://supabase.com/docs/guides/auth/jwts).

Use asymmetric signing for the new hosted Auth project; do not assume a legacy
symmetric JWT secret is a public JWKS key. Pin and test the chosen verifier/SDK
behavior before accepting tokens, including key rotation and account suspension.

An owner-scoped repository facade must cover indirect lookups too: artifact ->
project, job -> project, revision -> project, upload/preview -> owner. Check
ownership and revision before provider requests. Apply the same rules to both
proxy aliases and direct API access. Trusted workers are separate service actors,
not browser identities that can choose an arbitrary owner.

Keep local CLI/SQLite behavior through an explicit local mode. Future hosted
mode must refuse startup with disabled auth, filesystem-only storage or missing
required configuration; never silently become an anonymous local workspace.

### Database model (proposed, not applied)

Keep existing logical `projects`, `artifacts`, `export_jobs` names. Local SQLite
migrations stay local. Add versioned PostgreSQL migrations and a repository
implementation; SQLAlchemy plus a PostgreSQL driver/Alembic is a reasonable
future choice, not an installed dependency today.

| Table | Minimum purpose/fields |
| --- | --- |
| profiles | `user_id uuid` linked to Supabase auth identity, timestamps, account lifecycle/blocked state; no password copy |
| projects | Existing opaque TEXT project ID, **owner_id**, title, current revision, lifecycle/deletion timestamps |
| project_revisions | Composite project/revision key, owner-scoped relation, immutable ProjectSpec JSONB, schema version, SHA-256, timestamps/size |
| uploads | Owner, optional project/import association, private object key, original display name, hash, actual size/type, staging/verified/deleted status |
| artifacts | Existing identity/project/revision/kind/format/hash fields plus private storage key and lifecycle/retention metadata; no server Path in public DTOs |
| export_jobs | Existing states and keys plus owner relation, purpose/priority, validated options/input digest, attempt, lease owner/expiry/heartbeat, usage reservation, producer versions |
| billing_customers | Unique user-to-Stripe customer mapping, test/live environment distinction |
| subscriptions | Stripe subscription ID, customer/user, allowlisted price/plan mapping, actual status, entitlement-relevant dates and cancellation state |
| billing_events | Unique Stripe event ID, durable receipt/processing state, bounded/restricted payload retention, errors/retry state |
| usage_reservations / usage_events | Atomic per-user/per-period reservations, charged/released status, unique operation keys; measured render/storage/AI usage |

Use one owner per project initially, not organizations/memberships. Owner is
transport/persistence metadata outside ProjectSpec, so portable local files do
not gain fake account ownership. Preserve opaque legacy project IDs; do not
force all existing IDs into a new UUID-only format. Composite foreign keys or
equivalent constraints must prevent child records referencing a different
owner's project. Revisions update transactionally with compare-and-swap; an
existing expected_revision conflict remains 409.

Store canonical project revisions in JSONB initially to avoid a DB/object-store
dual-write for each editor save; raw uploads/artifacts go to storage. Immutable
snapshot backups may also be stored privately. Add document-size bounds and
measure revision growth before moving large embedded datasets into references.
The database and object store cannot share a transaction: stage objects first,
publish metadata only after verification, and collect unreferenced objects.

Enable RLS for user-data tables/storage as defense in depth. Browser business
mutations still go through FastAPI. Use a non-owner/non-BYPASSRLS application
database role and transaction-local identity derived from the verified token;
test identity reset on pooled connections. Admin/service credentials can bypass
policies and must not be mistaken for automatic tenant isolation. Constrain
worker access separately. [Database RLS](https://supabase.com/docs/guides/database/postgres/row-level-security),
[Storage policy access](https://supabase.com/docs/guides/storage/security/access-control).

### Uploads, artifacts and private HTML

Start with server-mediated, bounded uploads using the existing parser. Preserve
original bytes privately alongside interpreted Dataset, explicit transformations
and hashes. Never let a client select filesystem paths or arbitrary object keys.
Use generated keys such as `users/{uid}/projects/{id}/uploads/{upload_id}` and
`.../artifacts/{artifact_id}`; original filenames remain display metadata only.
Persist import-review sessions/selection state owner-scoped if surviving another
API instance is required. Public Polymarket history may be shared-cacheable;
user selections, uploaded data and AI context must not become public caches.

Use private buckets. Authorize downloads before issuing a short-lived signed URL
or authenticated stream; enforce file/hash/type/size verification and cleanup
after failed/stale uploads. Later direct signed uploads must also have bounded
tokens and an authoritative finalize step. Signed download URLs remain valid
until expiry, so keep TTL short and account for deletion/revocation behavior.
[Private bucket semantics](https://supabase.com/docs/guides/storage/buckets/fundamentals).

PNG/MP4 preview/download endpoints must preserve authorization, caching and
video range-request behavior. Do not buffer a whole MP4 in the Next proxy.
Never publish bucket contents by making them public for convenience. HTML is a
download attachment by default; any online viewer needs an isolated origin or
sandbox with no app cookies. Disclose its embedded source dataset; do not claim
HTML is merely a chart image. Keep logs and signed URLs out of public responses.

### Jobs and expensive operations

Retain ExportJob states and submit/status/cancel API semantics. Queue work by
immutable project revision, not whatever revision is current when rendering.
PostgreSQL workers atomically claim eligible jobs using short transactions and
row locking/`SKIP LOCKED`; render outside the transaction. Start with polling,
not a new queue vendor. [PostgreSQL locking reference](https://www.postgresql.org/docs/17/sql-select.html).

Use renewable per-attempt leases, independent heartbeats, bounded retries and
fencing tokens on completion so an expired worker cannot publish over a newer
attempt. At-least-once execution must not duplicate quota charges or published
artifacts. Upload and hash output before success; reconcile orphaned objects
and incomplete metadata if a process dies. Queued-only cancellation can remain
the initial contract; killing a running render is not implied by that API.

Reserve dedicated interactive preview capacity so a long MP4 does not freeze
everyone's editor. Use bounded separate worker processes for previews/rendering,
not unsafe concurrent Matplotlib execution. Apply account fairness, per-user
concurrency, global backlog limits and priority without starving Free users.
Scope completed-output reuse to owner, revision/input/options hash, purpose and
producer versions; current deduplication covers only queued/running duplicates,
not reusable completed renders (`persistence.py:578`).

Keep `export_jobs` stable. For long Polymarket imports/research, add typed
operation-job submission routes and, if needed, an `operation_jobs` table using
the same claim/lease machinery. Do not silently change existing local synchronous
responses to a different envelope. Small review work can remain bounded/offloaded;
slow network work must not block API/event-loop capacity indefinitely.

Workers consume validated core contracts from an owner-authorized revision.
Ignore uploaded legacy renderer_path settings in hosted execution; use the
installed trusted renderer. Use per-job scratch directories, process-tree
timeouts, CPU/RAM/disk/PID limits, local bundled fonts and restricted outbound
network/metadata access while allowing Remotion's required local loopback.
Pass only a minimal environment to Node/Chromium. Store sanitized user errors
separately from access-controlled bounded diagnostics.

## 5. Free/Pro and Billing

The following is proposed policy shape, not current entitlements or final prices.

| Capability | Free proposal | Pro proposal | Enforcement |
| --- | --- | --- | --- |
| Private projects/storage | Small bounded allowance | Larger bounded allowance | Creation and upload reservation |
| Core analysis/editing | Available within dataset limits | Available within larger tested limits | API validation, not React-only controls |
| PNG/HTML | Available subject to storage/egress caps | Higher caps | Authorized export/download |
| MP4 | Limited allowance; exact access TBD | Higher finite allowance | Atomic queue reservation and worker validation |
| AI titles/research | None or tightly bounded trial; decision required | Explicit metered allowance, never unlimited | Before any provider call, including recovery/refresh |
| Previews | Separate rate/budget, not charged as paid final videos | Separate rate/budget | Debounce, owner-scoped cache, worker admission |

Define exact counts, durations, dimensions, FPS, retention, AI budget and price
before Phase 7. Estimate work using measured data-size and frame costs, not just
number of exports. Reserve capacity atomically before enqueue/call; settle once
on completion; release/refund according to an explicit failure/cancellation
policy. Log actual provider spend even if user-facing quota is refunded.
Concurrent requests cannot all observe the same unused allowance and overspend.
Specify calendar versus subscription-period resets and test renewal/time-boundary
behavior; use server UTC period keys and versioned policies, not client clocks.

FastAPI owns a single entitlement service used for imports, exports, downloads
where applicable and every AI entry point. The frontend receives capabilities
and remaining usage for explanation, not authority. Worker admission verifies
the saved approved request/reservation and the chosen account-state policy.
Define downgrade/cancellation behavior for already accepted jobs and stored files;
do not silently delete projects on a failed payment.

### Stripe synchronization

Keep Stripe as payment/subscription authority and persist a local reconciled
projection for fast access decisions. Create Checkout/Portal sessions server-side
for the authenticated customer using allowlisted prices and configured return
URLs. Never trust a checkout redirect, client plan flag or arbitrary customer ID.
Preserve existing `/v1` APIs; add `/v1/me`, billing-session endpoints and a
dedicated Stripe webhook endpoint.

Verify the webhook signature over raw bytes, durably record each event ID, then
process idempotently. Duplicate and out-of-order delivery must be expected;
reconcile current customer/subscription state instead of using receipt order or
event timestamps alone. Do not put the webhook through the current browser proxy
that omits its signature header. [Webhook handling](https://docs.stripe.com/webhooks).

Map allowlisted subscription states to explicit policy: active qualifies only
with an allowlisted Pro price; trialing
only if trials are deliberately offered; incomplete/unpaid/canceled must not
grant new Pro work. Define past_due grace and cancellation-at-period-end behavior.
Use subscription and invoice events plus periodic repair reconciliation; never
infer entitlement solely from a paid invoice or cached JWT claim. Separate test
and live identifiers. [Subscription events](https://docs.stripe.com/billing/subscriptions/webhooks).

## 6. Frontend, Configuration and Compatibility

Add public `/`, `/pricing`, `/login`, `/signup`, callback/reset routes and policy
pages. Keep existing `/import` and `/projects/{id}/...` workspace URLs where
practical; Next route groups can separate marketing/workspace layouts without
renaming URLs. Add owner-paginated `GET /v1/projects` and authorized deletion,
then replace the bookmark-only Projects page with a real private dashboard.
Add account/billing/usage screens and explicit plan/error states. Existing editor
calculations and render previews continue to use backend contracts.

Future configuration groups, **not implemented variables in this phase**:

- Runtime mode/auth issuer, audience, JWKS/Supabase URL and publishable client key.
- Private PostgreSQL connection/pool settings and least-privileged server roles.
- Private storage buckets, server credentials, URL TTL and cleanup/retention.
- Stripe secret/webhook keys, fixed API version, allowlisted prices and test/live mode.
- Versioned plan limits, queue/concurrency caps, provider budgets and alert limits.
- Public origin/callback allowlist, API origin, trusted proxies, cookie/CORS policy.

Keep secrets server-only, distinct per environment and out of client bundles,
logs, ProjectSpec and render props. A publishable auth key is not a service key.
Retain `PLOTIZE_*` with deprecated aliases where applicable. Do not write actual
keys or invent a production origin in checked-in templates. A future domain is
not purchased/configured here. Existing `PLOTIZE_PUBLIC_URL` must reach static
metadata at build time as well as runtime (`apps/web/Dockerfile`, `compose.yaml`).

Local projects remain readable/exportable offline with the same schemas. Cloud
ownership is assigned only by a trusted, explicit import/migration action; never
let the first visitor claim every unowned local project. Keep legacy data
quarantined until an operator chooses an owner. Uploading one's ProjectSpec may
create a new cloud ID on collision while recording provenance. Validate every
reference and ignore local paths/credentials as execution instructions. Migration
must support a dry run, backups, checksums, revision counts, verification exports
and rollback; PostgreSQL conversion does not overwrite the original SQLite data.

## 7. Phases 2-12

Every phase is a separately reviewable increment. None authorizes creating paid
resources or publishing a partially secured workspace. Hosting work first targets
restricted staging; public access is gated on Phase 12.

| Phase | Concrete implementation tasks | Depends on | Acceptance/tests |
| --- | --- | --- | --- |
| **2: Tenant contracts and trustworthy baseline** | Add an API Principal/user-scope contract and owner-aware repository/service contract test harness; keep owner outside ProjectSpec. Record explicit legacy adoption policy. Establish CI for Python/Ruff/TS/renderer/OpenAPI; resolve the six failures rather than changing assertions to pass. Review tracked runtime data and propose approved untracking/ignore/image-context rules | Decisions in section 9 | Fake users A/B cannot satisfy another owner's contract; existing local core/goldens remain compatible; repeatable CI baseline; no runtime DB/artifacts/secrets enter new commits/images |
| **3: Authentication boundary** | Supabase server session adapters, login/signup/verification/reset/logout; Next workspace guards; shared proxy forwarding/CSRF protection; FastAPI JWT verifier and required Principal; hosted fail-closed config | 2 | Expired/wrong issuer/audience/algorithm/rotated-key tokens; logout/blocked accounts; CSRF and open redirects; direct API and both proxy aliases cannot bypass identity. Mock/local services only in CI |
| **4: Owner-scoped PostgreSQL projects** | Add PG migrations/adapter, owner columns/RLS, immutable revision JSONB, compare-and-swap writes; owner-scoped project list/delete API; legacy migration dry-run tool | 2, 3 | User A cannot list/read/update/delete B's project/revisions or forge ownership; real PG RLS and pooled-identity tests; concurrent update 409; process restart/reload, dry-run/rollback preserve original SQLite |
| **5: Private durable files/import reviews** | Storage adapter/buckets and policy migrations, verified upload records, immutable originals, cleanup and private download endpoints; owner-scoped review/session cache; stream proxy bodies with ingress limits | 4 | A cannot finalize/download B's upload/artifact; guessed keys and path traversal fail; invalid bytes/oversize/count tests; signed expiry, cleanup, two API replicas and HTML attachment/origin isolation |
| **6: Production worker/job lifecycle** | PG export-job adapter/claiming, leases/heartbeats/fencing, trusted renderer config, scratch cleanup, preview priority/fairness, bounded workers, sanitized logs; additive async routes for slow import/AI work | 4, 5 | Worker killed/restarted mid-render; late attempt fenced; duplicate submission and repeat delivery settle once; long healthy job stays healthy; queued cancellation; no credential/metadata-network access from renderer; all four chart types reexport from saved revisions |
| **7: Entitlements and metering** | Implement shared Free/Pro capability service, transactional usage reservations/events, hard safety limits and per-user/global rate/budget controls; cover every AI route and preview jobs | 4-6; plan policy approved | Parallel requests cannot overspend; stale revision denied before cost; Free cannot request Pro directly; retry/cancel/failure/downgrade accounting; provider-spend cap and preview fairness |
| **8: Stripe subscriptions** | Checkout/Portal session API, durable signature-verified webhook inbox, subscription projection and periodic reconciliation; billing/usage API | 3, 4, 7 | Stripe test-mode fixtures: success, failed renewal, cancellation-at-period-end, duplicate/out-of-order webhooks, invalid signature, no double grant/charge, no client-controlled price/customer or success-URL upgrade |
| **9: Commercial web experience** | Public marketing/pricing/policy pages, authenticated dashboard/account/billing, capacity/upgrade/error UX and private-project reload flow; regenerate typed client | 3-8 | Two independent browser users; Free and Pro journeys; preserve old workspace URLs, drafts, highlights and designs; accessible responsive pages; billing failure never loses work; no false public-sharing promise |
| **10: Restricted staging infrastructure** | Choose container host/region, provision only with approval, deploy web/API/preview/render roles privately, TLS/private ingress/health, secret injection, migrations and backup lifecycle; configurable URLs/SMTP | 2-9 | Cold start, blocked unauthenticated access, health separate from long renders, no local-disk dependence, image/context/secret scan, backup restore and old-revision reexport; no production DNS assumption |
| **11: Adversarial and cost validation** | Cross-user/RLS/storage/auth tests, Stripe replay tests, load/queue fairness, render memory/time/egress measurement, SSRF/HTML/log review, retention/deletion and incident drills | 10 | Multiple replicas/workers; no cross-user cache/data/URL exposure; quota race tests; budgets/alerts; complete DB+object restore; failover cannot publish duplicate artifacts or charges; all prior suites green |
| **12: Controlled launch** | Invite-only beta, verify merchant/Remotion/data-provider rights and policy/support readiness, finalize prices/limits/domain, review telemetry/costs; incremental public/paid enablement with rollback | 2-11, all P0s closed | Signed launch checklist, restore drill, kill switches for exports/AI/signups, billing reconciliation, authz audit, tested upgrade/downgrade/delete/export, bounded capacity and no unresolved critical security failures |

Do not postpone ownership until after Stripe or disguise a deployment feature
flag as an entitlement. Phases 4/5/6 also require one shared identity model;
they must not invent separate account IDs or caches per subsystem.

### Exact first Phase 2 task

Create a small **API identity/ownership contract PR**: propose
`src/datareel/api/auth.py` for `Principal(user_id)` and a dependency boundary,
extend repository/service contracts with explicit owner scope, and add two-user
contract tests in `tests/test_api_ownership.py`. Use injected fake identities,
not unverified request headers. Ensure child job/artifact lookups require their
parent ownership. Leave ProjectSpec and the offline CLI untouched. A hosted
adapter must not fall back to a local anonymous principal. Real Supabase session
and JWT verification follow in Phase 3; this PR is not itself authentication.

## 8. Cost, Operational and Commercial Risks

Measure rather than promise a monthly bill. Track this model by plan:

```text
base web/API/worker + database/auth/backups
+ worker CPU/RAM time per successful and failed attempt
+ originals + revision JSON + generated storage over retention
+ downloads/egress + previews + object operations
+ AI tokens/search/recovery spend + auth email delivery
+ payment/Billing/tax fees + applicable Remotion licensing + observability
```

Benchmark representative 30s videos, long input series and 10-market events at
the same resolution/FPS before setting paid allowances. More frames, high
resolution, repeated previews and retries all cost resources. Full ProjectSpec
JSON revisions and HTML copies also multiply storage. Define spend alerts,
hard admission caps and kill switches; price must cover failed work and abuse,
not only successful MP4s. A Free product plan does not imply free hosting.

Current vendor pricing/terms must be reviewed at purchase time:
[Supabase pricing](https://supabase.com/pricing),
[Stripe pricing](https://stripe.com/de/pricing),
[Remotion licensing/pricing](https://www.remotion.dev/pricing).
No fixed vendor quote is assumed. Installed Remotion 4.0.496's LICENSE.md
describes entity-dependent free/company eligibility; assess the actual company,
automation usage and current terms before commercial release. Fonts include
OFL notices; retain them. Separately review Polymarket/data-source and AI-provider
commercial rights, private-data handling and user disclosures. Obtain appropriate
privacy/merchant advice; this plan does not determine legal compliance.

Also resolve shared database outage behavior, signing-key rotation/revocation,
SMTP deliverability, log retention and deletion versus financial-record retention.
Stripe events are eventually consistent; a repair job and support runbook are
necessary even when normal Checkout works. Auth/storage/worker regions and
egress routes affect privacy, latency and cost. Do not assume a free service tier
provides the required availability/backups. No such services were configured or
queried using credentials during this audit.

## 9. Owner Decisions

**Before Phase 2:** approve one-user/one-owner projects (no teams), the preferred
Supabase Auth/PG/private-storage direction, preservation of portable contracts,
and explicit legacy-project adoption rather than automatic claiming. Decide
who can review the tracked runtime database/history and approve any untracking.
Confirm whether public workspace access must remain closed until all P0s pass
(recommended: yes). No domain or paid account is needed for the first contract PR.

**Before the dependent phases:** choose email/password versus magic-link login
and any social providers; hosting/region/data-retention and backup targets;
monthly operating budget; Free/Pro limits, AI inclusion, price/currency/trials,
renewal grace and downgrade policy; preview versus final-export accounting;
commercial licensing/merchant owner; migration owner; and eventual domain.
Keep these as explicit decisions, not invented production defaults.

## 10. Phase 1 Verification

Commands run from the current Plotize root; no real provider requests:

| Check | Result |
| --- | --- |
| `.\.venv\Scripts\python.exe -m pytest -q -m 'not e2e'` | **838 passed, 6 failed, 9 skipped, 4 deselected**, 49.36s |
| `.\.venv\Scripts\python.exe -m ruff check .` | Passed |
| `npm --prefix apps/renderer test` | **183 passed** |
| `npm --prefix apps/web run typecheck` | Passed |
| `npm --prefix apps/renderer run typecheck` | Passed |
| `npm --prefix apps/web run api:check` | Passed; generated client unchanged |
| Runtime FastAPI OpenAPI compared with `apps/web/openapi.json` | Equal (Python source path selected explicitly after workspace move) |
| `docker compose config --quiet` | Passed; validation only, no build/start/deploy |

The six current failures reproduce the documented baseline:

1. `test_api_import_reviews.py::test_polymarket_review_returns_backend_detected_series` - label punctuation.
2. `test_api_projects.py::test_multiple_csv_uploads_create_one_multi_series_project` - label casing.
3. `test_api_projects.py::test_polymarket_project_import_reuses_injected_connector` - label punctuation.
4. `test_golden_suite.py::test_golden_project_reloads_and_reexports_semantically[csv-bar]` - orientation expectation.
5. `test_project_exports.py::test_png_event_labels_use_measured_boxes_and_their_own_rectangles[Project export-positions1]` - late-event schedule does not fit.
6. The same export test for the long policy-title variant, `positions1` - same scheduling failure.

These must be triaged in Phase 2, not silently removed from CI. Security tests
today cover local upload/path/URL limits, rate limiting and concurrency, not
tenant isolation. No auth, payment, PostgreSQL/RLS, object-storage integration or
cloud load test could pass as implemented because those integrations do not yet
exist. Playwright and real MP4 suites were not rerun for this documentation-only
phase; prior rebrand results in the repository are historical, not new evidence.
Ignored check logs are in `tools/ui-qa/ui-qa-results/saas-audit-*`.

**Launch status: local product foundation, not production multi-user SaaS.**

## 11. Phase 2: Tenant Contracts and Trustworthy Baseline

Implemented November 25, 2026. This is a tested authorization contract foundation,
**not** Supabase authentication, PostgreSQL/RLS isolation, private cloud storage,
or permission to expose the workspace publicly. No credentials are needed.

### Identity and ownership decisions

- `api/auth.py`: immutable validated `Principal(user_id)`. Trusted server
  dependency injection is the only source of hosted identity at this stage.
  `get_principal` returns the fixed local principal only in explicit local mode;
  hosted requests are rejected with 401 until Phase 3 supplies a verifier.
  Bearer strings, X-User-ID, JSON and query hints are never identity authority.
- `PLOTIZE_RUNTIME_MODE=local|hosted` is independent of the existing environment
  label. `production` logging/Compose settings do not imply tenant security.
  Local remains the compatibility default. Both Compose API and worker forward
  the mode; templates label the local stack explicitly. Invalid modes fail.
- `api/ownership.py`: request-side `OwnerScopedRepository` over an ownership-aware
  store. Loads, lists, edits, deletion, revisions and artifact/job operations
  resolve ownership through the parent project. Missing, unowned and foreign
  resources are inaccessible. Indirect artifact/job IDs cannot bypass checks.
  Hosted mode refuses a store without ownership capabilities (503).
- All private import/review/preview/edit/export routers require a trusted
  principal. Health/version stay public. Polymarket preview selections are
  partitioned by principal in hosted contract mode; local cache behavior stays
  compatible. Preview caching remains in-process, not a durable hosted session.
- SQLite migration 4 adds `project_owners`, its owner index and cascading parent
  relation. Owner and initial project metadata commit atomically. Ownership is
  immutable through current request contracts. Existing IDs, snapshots, revision
  comparisons and ProjectSpec schemas are unchanged. Legacy rows remain unowned;
  there is deliberately no automatic adoption or client-controlled transfer.
- Workers retain a separate trusted raw-store capability for revision reads,
  claiming and publishing jobs across projects. Browser request facades expose
  neither worker claiming nor arbitrary store passthrough methods. This is a
  capability distinction, not worker process isolation or cloud authorization.

The facade is an application boundary over SQLite, not RLS. It assumes immutable
ownership and trusted raw-store callers; future PostgreSQL owner predicates,
transactional authorization and pooled-connection/RLS tests remain Phase 4.
Private object-storage and distributed session/cache policies remain Phase 5.
No existing local database was opened for migration during verification.

### Six original failures

| Failure | Diagnosis and resolution |
| --- | --- |
| Two Polymarket label assertions | Obsolete expectations: `_presentation_series_label` intentionally turns connector `Alpha - Yes` into readable `Alpha Yes`. Updated assertions; connector identities and source evidence unchanged |
| Multiple CSV label casing | Obsolete expectation: filename-derived lowercase labels are humanized to title case. Source upload locators remain asserted unchanged; no production naming change |
| CSV bar golden orientation | Obsolete golden: guided temporal bars intentionally default to horizontal; explicit vertical remains covered by existing orientation tests. Updated expected chart type, not rendering |
| Two late research-event PNG tests | Real scheduler bug: the category/event planner rejected late line events before the combined line window fitter ran. Defer only line overflow handling to that existing fitter; retain category overflow warnings and impossible-budget rejection |

The scheduler regression verifies three late events, full minimum durations,
chronological non-overlap, deterministic fitting, unchanged canonical facts and
rejection when the total duration cannot fit. No timing or geometry code in the
Remotion renderer changed.

Running the optional real-MP4 goldens also exposed four stale duration assertions:
their manifests specify 15s, but the fixture builder inherited the newer 30s
product default. The builder now explicitly applies its manifest duration. All
four retain the original 1080x1920/30 FPS/15s assertions; application defaults,
encoding quality and animation behavior are unchanged.

### CI

`.github/workflows/checks.yml` uses read-only permissions, commit-pinned official
actions, Python 3.13, Node 22 and npm lockfiles. `requirements-ci.txt` pins the
Python test/runtime/build dependency set separately from optional provider SDKs.
It installs editable source without resolving a different build environment.
Checks: offline Python suite excluding explicit video e2e, Ruff, web/renderer
typechecks (including fresh Next route type generation), renderer tests,
regenerated OpenAPI snapshot and TypeScript client.
Paid services, Playwright browsers and expensive MP4 rendering are not required
by default CI. The GitHub workflow has not run remotely: no commit/push occurred.

### Runtime-data protection and approval required

New Git/Docker exclusions cover both storage-root names, SQLite/database and
journal files, backups, renderer output, QA screenshots, browser reports and
build caches. Tests assert representative paths stay ignored. Docker contexts
exclude private runtime inputs even while they remain tracked in Git.

**Still tracked, intentionally not removed:**

| Exact path/pattern | Tracked count | Required owner action |
| --- | ---: | --- |
| `datareel-api-storage/projects/**` | 926 | Approve untracking all revision snapshots after backup/access review |
| `datareel-api-storage/artifacts/**` | 510 | Approve untracking generated media after backup/access review |
| `datareel-api-storage/datareel.sqlite3` | 1 | Approve untracking local metadata database after backup/access review |
| `apps/renderer/output/**` | 18 | Approve untracking historical renders and source snapshots |
| `apps/web/tsconfig.tsbuildinfo` | 1 | Approve untracking generated TypeScript build cache |

Use `git ls-files -- datareel-api-storage apps/renderer/output apps/web/tsconfig.tsbuildinfo` to enumerate
every exact tracked path. Ignore rules **do not stop updates to already tracked
files from being staged or committed**. Do not use broad `git add -A` without
review. Approval is required before any index removal; none was performed.
Untracking alone also does not remove historical copies or revoke access to
existing clones. Review repository visibility, collaborators and historical
data; inspect/rotate credentials if any are found. No secret scan or history
rewrite is claimed here. No project, database, render or backup was deleted.

### Verification

The original SQLite file was inspected using a read-only URI: integrity check passed, all
92 current project snapshots validated, migrations remain 1/2/3. Its SHA-256
remained `c5ffd4fc0e4396c92f2414f52028e9af0710d0a7d33a217773cf7ffd2939b51b`.
Migration 3-to-4 and unchanged snapshot/revision behavior are tested on disposable
storage, not the user's database. OpenAPI and generated client remain unchanged.

| Check | Phase 2 result |
| --- | --- |
| Clean environment: `python -m pip install -r requirements-ci.txt`, then `python -m pip install --no-build-isolation --no-deps -e .` and `python -m pip check` | Passed; no broken requirements |
| `python -m pytest -q -m 'not e2e' -rs` in that clean pinned environment | **875 passed, 9 skipped, 4 deselected**, 53.34s; all original six failures resolved |
| `tests/test_api_ownership.py` | **20 passing cases**, included in the full run; real SQLite/facade/HTTP boundaries, worker completion and atomic owner-write rollback |
| `python -m pytest -q -m e2e` with `PYTHONUTF8=1` | **4 passed**, 88.71s; real line/bar/pie/donut MP4s probed at 1080x1920, 30 FPS, configured 15s |
| `python -m ruff check .` | Passed |
| `npm --prefix apps/renderer test` | **183 passed** |
| `npm --prefix apps/renderer run typecheck` | Passed |
| `npm --prefix apps/web exec -- next typegen apps/web` and `npm --prefix apps/web run typecheck` | Passed |
| `python apps/web/scripts/export-openapi.py`, snapshot diff, `npm --prefix apps/web run api:check` | Passed; no public contract/client drift |
| `npm --prefix apps/web run test:e2e` | **31 passed**, 4.7m; fixture-only services, disposable storage, external HTTP blocked |
| `plotize demo --output-dir tools/ui-qa/ui-qa-results/phase2-offline-demo` in clean environment | Passed; no external calls |
| `docker compose config --quiet` | Passed; no image build, service deployment or cloud resource creation |
| `git diff --check`, index review, database hash | Passed; nothing staged, runtime files unchanged |

The nine skips are unchanged opt-ins: four paid authenticated provider smokes,
one paid research integration, four explicit MP4 visual-regression comparisons.
No paid requests were made. A Starlette/httpx TestClient deprecation warning
remains; no dependency upgrade is disguised as part of this task.

The first browser attempt encountered a pre-existing moved-workspace Turbopack
cache failure (`Next.js package not found`). It was interrupted; the generated
`.next-e2e` cache was **moved, not deleted**, to ignored
`tools/ui-qa/ui-qa-results/phase2-preserved-next-e2e-cache`, and the complete
31-test retry passed without frontend edits or weaker assertions. The moved
checkout's old editable virtualenv paths were avoided using `PYTHONPATH=src`
or the clean current-path install. After moving a checkout, refresh its editable
installation before using old CLI launchers. The four-viewport visual QA suite
and Docker image builds were not rerun; no UI/renderer implementation changed.

Remaining gates: remote Linux GitHub Actions execution is not yet observed;
the workflow is checked in locally but cannot run on GitHub before an approved
commit/push. Runtime untracking/access review still needs owner approval.
Hosted login, PostgreSQL/RLS and object-storage isolation remain unimplemented,
and `hosted` without a trusted verifier correctly rejects protected requests.

Files changed are confined to identity/dependency/configuration and persistence
(`api/auth.py`, `ownership.py`, `app.py`, `dependencies.py`, `config.py`,
`persistence.py`, `projects.py`), the scheduler fix (`project_highlights.py`),
ownership/hygiene/scheduler and existing baseline/golden tests, the golden
manifest, CI/requirements, Git/Docker ignores, Compose/environment templates,
README and this plan. No React UI, ProjectSpec/ChartSpec/VideoInput schema, or
Remotion implementation file changed.

### Exact Phase 3 prerequisites and first task

Before Phase 3, choose the login method (email/password or magic link), approved
Supabase development project/region and asymmetric signing setup, allowed local
origins/callback URLs, and account suspension/logout policy. Decide who owns
runtime-data review and approves untracking. No Stripe, production domain or
cloud rendering account is required. Keep the public workspace closed.

First task: implement a configured FastAPI Supabase JWT verifier **behind the
existing `get_principal` boundary**, with mocked issuer/JWKS tests for signature,
algorithm, issuer, audience, expiry, subject, key rotation and invalid/missing
tokens. Derive Principal solely from verified `sub`; never fall back to local.
Then add the matching Next server session/proxy/CSRF flow for both proxy aliases.
Do not enable hosted access until those tests pass; PostgreSQL and private
storage are subsequent phases, not prerequisites to writing verifier tests.

## 12. Phase 3: Authentication Boundary

**Implementation status:** Supabase SSR/JWT integration is implemented and
verified with local protocol/JWKS fixtures. A live Supabase tenant was not
configured or contacted with credentials, and no real verification/recovery
email was sent. That owner-run acceptance check remains necessary; do not
equate mocked flows with verified SMTP/live-account operation.

### Implemented boundaries

- `api/auth.py` extends the existing Principal boundary with PyJWT/cryptography,
  allowing ES256/RS256 only. Signature, issuer, audience, expiry, issued-at,
  optional not-before, UUID subject and authenticated role are validated. No
  client plan/user-ID claim chooses identity. A request-local verified Principal
  is reused by dependencies; there is no hosted-to-local fallback.
- Hosted startup validates the trusted issuer/JWKS configuration. JWKS fetches
  have deadlines, a 64 KiB/16-key bound, no redirects/proxy environment trust,
  bounded cache expiry and an unknown-key refresh cooldown. Tests cover normal
  caching, rotation, removed keys, malformed documents and token attacks.
- `api/app.py` authenticates private routes before upload/body parsing. Worker
  and local/offline capabilities remain separate. Existing ownership contracts
  protect all parent/child resources. No PostgreSQL or ProjectSpec migration
  was performed and no existing local projects were silently claimed.
- Next uses pinned `@supabase/ssr` and `@supabase/supabase-js` clients, not a new
  token system. Every server client is request-scoped. `getUser()` verifies
  identity before `getSession()` supplies a token; raw cookie user data is not
  authority. Standard SDK cookies/PKCE/refresh behavior is retained.
- New `/signup`, `/login`, `/forgot-password`, `/reset-password` and `/account`
  pages provide compact forms, loading/error feedback, duplicate-action guards,
  account email and logout. Signup verification, PKCE and token-hash email
  callbacks, recovery and password updates are implemented.
- `src/proxy.ts` guards Import, Projects and Account before rendering. The
  server-rendered project stepper also uses the authenticated API path rather
  than its former anonymous server-side fetch. Intended login destinations are
  restricted to validated internal paths.
- Both API aliases delegate to `lib/api/proxy.ts`: verified-token forwarding,
  exact Origin checks on hosted cookie mutations, byte-limited streamed uploads,
  streamed downloads, range headers, bounded deadlines and client aborts.
  Browser Authorization/identity headers never override the trusted token.
  Auth-only SDK modules load only when hosted mode needs them.
- Hosted private API responses and web auth responses are private/no-store.
  Callback query logging is disabled. Hosted HTML artifacts are attachments
  with sandbox/nosniff headers, not executable pages on the app origin. Detailed
  raw job logs and general production storage policy still need Phase 5/6 work.

### Routes and configuration

The new web transport provides POST `/auth/login`, `/auth/signup`,
`/auth/forgot-password`, `/auth/reset-password`, `/auth/logout`, and GET
`/auth/session`, `/auth/callback`, `/auth/confirm`. Passwords/tokens do not enter
ProjectSpec. Session JSON exposes only user ID/email; credentials stay in the
SDK session/cookie mechanism. Logout is not a GET mutation.

See [Authentication setup](authentication.md) for the exact Dashboard email
templates, asymmetric signing/redirect settings and separate configuration:

- Root `.env`: API runtime mode, issuer, audience, JWKS and isolated test storage.
- `apps/web/.env.local`: web mode, Supabase URL/publishable key and exact origins.
- Compose root `.env`: both sets; build arguments include only public auth
  configuration. No service-role key or JWT signing secret is required.

Both apps must use the same explicit mode. Hosted mode is still for restricted
development/testing, not public SaaS. Legacy local files remain accessible in
local mode; hosted projects created during testing use trusted owner metadata.
`DATAREEL_*` compatibility and existing portable schemas remain unchanged.

### Verification and remaining acceptance

Final verification results:

| Check | Phase 3 result |
| --- | --- |
| Pinned clean Python environment installation and `pip check` | Passed, including PyJWT/cryptography and dotenv |
| `python -m pytest -q -m 'not e2e' -rs` | **907 passed, 9 skipped, 4 deselected**, 41.34s |
| JWT + ownership modules | **52 passing cases**, included above; direct API authorization, rotation, negative claims and pre-body upload rejection |
| `python -m ruff check .` | Passed |
| `npm --prefix apps/web ci` | Passed; audit warnings remain as noted below |
| `npm --prefix apps/web run build` | Passed, using isolated `NEXT_DIST_DIR=.next-auth-build` |
| Web and renderer typechecks | Passed |
| Renderer tests | **183 passed**, no renderer implementation changes |
| Runtime OpenAPI snapshot and generated TypeScript client | Unchanged; drift checks passed |
| `npm --prefix apps/web run test:auth:e2e` | **9 passed**, 26.1s; five browser scenarios plus four policy/stream/abort regressions, including return anchors such as `#export` and no unhandled page errors |
| `npm --prefix apps/web run test:e2e` | **31 passed**, 2.8m after event-driven synchronization corrections |
| `docker compose config --quiet` | Passed; no deployment/image startup performed |
| Existing runtime database SHA-256 | Unchanged from Phase 2; no user project database opened for migration |

The nine Python skips remain optional paid/MP4 visual checks; four full MP4
goldens were deliberately excluded in this authentication-only phase. Their
real rendering was verified in Phase 2. No paid calls were made. The existing
Starlette/httpx TestClient deprecation warning remains.

Two regular workflow runs exposed pre-existing asynchronous test races: one
captured movement facts before the Add request saved, and one asserted preview
text before PNG download completion. Trace inspection confirmed successful
operations, not auth denial. Tests now wait for the selected row and successful
PNG response before the original assertions. No assertion, scenario or timeout
was removed/weakened; targeted retries and the complete 31-test rerun passed.

Auth tests use ephemeral users, email outbox and real signed fixture JWTs on
ports 8020/3120, with actual Next/Supabase SDK/FastAPI request paths. They do
not merely stub an authorization result. Regular workflow tests remain separate.

Screenshots opened for inspection: desktop signup/account and mobile
login/account, including the final rerun. They are preserved under ignored
`tools/ui-qa/ui-qa-results/auth-test-artifacts/`. Mobile form padding was
corrected without changing workflow UI. The full four-viewport visual QA suite
was not rerun; these are the auth screenshots actually inspected.
No deployment, commit, push, cloud resource creation or real-secret edit occurred.
GitHub Actions includes the offline auth smoke command but has not executed
remotely without an approved commit/push. Nested environment files and new auth
build/test caches are excluded from Docker contexts. Historical tracked runtime
files still need the same explicit untracking approval as in Phase 2.

**Dependency blocker discovered during installation:** the unchanged Next.js
16.2.11 toolchain currently reports 8 npm audit findings (7 high, 1 critical),
including critical Next.js advisories and transitive image/tooling dependencies.
The new Supabase packages are not the reported vulnerable packages. No forced
audit fix, dependency override or unrelated Next/React migration was applied.
Keep development loopback-only and complete a separately verified compatible
Next.js/security dependency update before any public exposure. Authentication
does not compensate for framework vulnerabilities.

Stateless FastAPI JWT verification does not instantly revoke an already-issued
access token after logout. Refresh sessions/cookies are revoked/cleared, and
Next rechecks Supabase identity, but direct tokens can live until expiry.
Account suspension/global revocation policy needs an authoritative account
check and must be resolved before public launch. No production isolation or
global revocation claim is made.

### Phase 4 prerequisites and exact first task

Complete owner-run signup/verification/recovery on the approved Supabase dev
project, confirm issuer/audience/key rotation and email delivery, and keep both
applications in matching modes. Choose the approved PostgreSQL version/region,
migration tooling and non-bypass application/worker roles. Confirm one-owner
projects, legacy adoption mapping and backups; runtime untracking still requires
approval. No Stripe plan or purchased domain is needed for Phase 4 code/tests.

First task: add versioned PostgreSQL migrations and an owner-aware repository
adapter behind the existing contracts, with transaction-local verified identity,
RLS and pooled-connection tests. Prove User A cannot list/read/update/delete B's
projects or revisions, and preserve compare-and-swap 409 semantics. Keep
portable schema IDs and SQLite files intact. Add an explicit dry-run legacy
adoption/migration path; never auto-claim existing unowned projects. Private
object storage remains Phase 5, not an excuse to make local artifact paths public.

## 13. Phase 4: Owner-Scoped PostgreSQL Project Storage

Implemented November 26, 2026. Setup, exact Supabase SQL/commands, environment
variables, trust model and local test commands: [postgresql.md](postgresql.md).
No live Supabase migration, paid call, deployment, commit or push was performed.

### Implementation

- `api/postgres.py`: psycopg 3.3.9 / pool 3.3.3, bounded server pool, transaction-local
  verified UUID identity, explicit owner predicates plus FORCE RLS. Startup rejects
  administrator/BYPASS/table-owning roles and role memberships. Connections reset
  after commit/rollback. JSONB snapshots are validated and canonically checksummed.
- `api/migrations/001_projects.sql`, `api/migrate.py`: private schema `plotize`,
  profiles, immutable project ownership, immutable revision snapshots, composite
  owner FKs, deferred current-snapshot FK, app column privileges and RLS policies.
  Operator-only, checksum-locked, transactional migrations under an advisory lock;
  no startup DDL or destructive down migration. Application role starts NOLOGIN.
- Normal hosted DI uses only PostgreSQL; missing config fails closed. Trusted
  explicit test injection retains the Phase 2 fixture boundary, not an anonymous
  or SQLite production fallback. Local mode continues using existing SQLite files.
- Project create/import and all existing editing/highlight/AI mutations now share
  this repository. Added GET list, PUT portable save, GET immutable revision and
  revision-checked DELETE. Foreign IDs return 404; stale writes/deletes return409.
  Current reads load the snapshot matching returned revision metadata even if
  another request saves concurrently. Ownership never enters ProjectSpec.
- `ProjectsList.tsx` and the existing Projects route now list/reopen/delete saved
  projects with loading/error handling. Typed OpenAPI client regenerated. The drift
  check compares runtime schema and generated client without rewriting files or
  depending on an already-created Git commit. Save input introduces OpenAPI's
  explicit Input/Output component variants; portable schema IDs/shapes are intact.
- `api/legacy_audit.py`: read-only dry-run, every revision validated, explicit
  reviewed owner map required, owner conflicts rejected, raw/canonical SHA-256
  manifest and no writes. There is deliberately no automatic adoption/apply path.
- Hosted filesystem exports cannot use legacy job/artifact IDs or local workers.
  Artifact lists are empty; unknown children/downloads return404; exportable
  project job creation returns explicit503. Local rendering remains available.
  The SQLite worker refuses hosted mode before opening storage. Original uploads
  remain temporary; private durable originals/artifacts are Phase 5.
- Compose supplies only the app DSN to API, never to web/worker or public build
  args. Migration DSN is operator-only. Template config/docs updated; real secrets
  were not read/edited. A packaged wheel was inspected to confirm SQL migration
  inclusion. CI provisions a disposable pinned PostgreSQL17 service, bootstraps
  the test-only app login, runs RLS and separate PostgreSQL browser tests.

### Verification

Real DB tests run against a new loopback-only tmpfs PostgreSQL17 container, with
independent app/admin roles. They exercise RLS without owner filters, foreign
reference rejection, denied owner/snapshot writes, missing identity denial,
connection reuse after rollback, concurrent revisions, migration/snapshot rollback,
restart reload, multi-series highlights/settings, and hosted artifact boundaries.
The browser uses actual Next proxy + signed JWT + PostgreSQL, not a mocked
authorization result. Auth provider/JWKS is local; no paid research/Polymarket.

Verification on the implemented code:

| Check | Result |
| --- | --- |
| Python, with real PostgreSQL enabled (`-m 'not e2e'`) | **922 passed, 9 skipped, 4 deselected** |
| Real PostgreSQL + read-only legacy modules | **15 cases**, included above |
| Ruff, pip dependency consistency | Passed |
| Web/renderer TypeScript | Passed |
| Web production build (`NEXT_DIST_DIR=.next-phase4-build`) | Passed |
| Runtime OpenAPI and generated TypeScript drift | Passed |
| Auth browser smoke | **9 passed** |
| PostgreSQL browser workflow | **1 passed**, actual signed JWT/RLS plus direct API denial |
| Complete regular browser workflow | **31 passed** after unchanged debounce regression rerun |
| Renderer tests | **183 passed**, no renderer implementation changes |
| Compose configuration, packaged SQL migration inclusion | Passed |
| Original SQLite database SHA-256 | Unchanged |

Nine Python skips remain optional provider/visual checks; four expensive full
MP4 goldens were excluded. Local PNG/HTML/export workflow is covered by existing
core/browser tests; this phase did not rerender the full MP4 golden set or call
real AI/Polymarket/Supabase services. Auth screenshots emitted a development-only
caret/hydration warning during one concurrent build; all auth page-error
assertions passed. Existing Starlette/httpx deprecation and the Phase 3 npm audit
blockers remain. CI configuration is updated but not remotely executed without
an approved commit/push.

A real JSONB round-trip regression covers PostgreSQL's normalization of negative
zero/exponent numeric spelling. Hosted snapshot hashes use the stored JSONB
representation and are checked before Pydantic validation; this avoids false
corruption reports without changing raw Dataset cell text or movement facts.

During local workflow verification, `.env.local` hosted settings leaked into the
offline test server. Test configuration now explicitly selects local mode and
keeps the PostgreSQL scenario in its own fixture configuration. An unchanged
debounce regression also exposed repeated title commits during navigation:
flushing iterated a live editor Set while router refresh replaced registrations.
It now snapshots the original editor set. The original save-count assertion is
retained; targeted rerun passed. No parser/chart/renderer logic changed.

Desktop/mobile Projects screenshots were opened and checked for clipping and
overflow under ignored `tools/ui-qa/ui-qa-results/postgres-test-artifacts/`.
This is not a full responsive redesign or a new visual-QA certification.

### Owner Setup and Remaining Gates

1. Confirm the approved **development** Supabase database/region and take backup.
2. Run the explicit migration using `PLOTIZE_MIGRATION_DATABASE_URL` in an
   operator terminal. Set the new plotize_app login password with interactive
   `psql` `\password`; do not grant elevated memberships.
3. Configure server-only `PLOTIZE_DATABASE_URL` (plotize_app with TLS) and
   `PLOTIZE_DATABASE_POOL_SIZE=5`, plus the existing hosted issuer/audience/JWKS.
   Web retains Phase 3 public auth config and matching hosted mode.
4. Complete real email/JWT/dev-database acceptance. Local integration tests do
   not prove Supabase networking, custom-role pooling or email deliverability.

Phase 5 must add private uploaded-file/artifact storage and lifecycle/authorization
contracts. Phase 6 adds PostgreSQL durable jobs, claiming/leases, worker identity
and private artifact registration. Do not bridge those gaps with public disk.
Large-project quotas/pagination, account revocation/deletion, backups/retention,
dependency vulnerabilities and live auth acceptance remain launch gates.
The current Projects list is intentionally simple and unpaginated.

Legacy projects are not auto-assigned or modified. Previously tracked runtime
storage still requires explicit untracking approval; ignore rules do not erase
Git history. Original SQLite SHA-256 remains
`c5ffd4fc0e4396c92f2414f52028e9af0710d0a7d33a217773cf7ffd2939b51b`.
Do not restore the historical Phase 3 hosted SQLite setup as a fallback.
