# Phase 9 commercial web handoff

## Site and workspace

| Route | Purpose and access |
| --- | --- |
| `/`, `/examples`, `/pricing` | Public marketing, illustrative and historical animations, and pricing. No customer data requests. |
| `/privacy`, `/terms`, `/legal` | Public drafts for owner review, excluded from indexing. |
| `/login`, `/signup`, recovery pages | Existing Supabase flows. The marketing signup CTA sends newly verified accounts to `/start`. Direct signup retains the previous Import default. |
| `/dashboard`, `/projects`, `/start`, `/import`, `/account` | Verified session required in hosted mode; existing local mode remains available. |
| `/projects/[projectId]/…` | Existing editor links, permissions, revisions, and exports are unchanged. |
| `GET /v1/public/plans` | Anonymous, allowlisted presentation data. Project and usage APIs remain private. |

Dashboard shows recent projects and actual plan allowances. The library
searches the existing owner-scoped summary list, sorts by name or last change,
and displays up to 12 results per page. The hosted plan currently bounds that
list (5 Free, 100 Pro); it does not download snapshots or enqueue previews.
There is no account-wide render activity feed yet. The wind power example
prefills the normal Import page and still requires review and project creation.

Pro uses the existing account Stripe actions. Users are never granted paid
access by a redirect, and the public pricing page links to Account instead of
loading private entitlements. In local mode the hosted allowances do not
apply and Checkout is unavailable.

## Replace the marketing assets

For current hero slots, posters and comparison assets, follow the
[Phase 9.5 asset checklist](#phase-95-homepage-refinement).
The older generation commands below are historical and are not needed to
replace a reel.

All bundled chart media in `apps/web/public/showcase/` was rendered in Plotize
from synthetic samples or the attributed historical market snapshot. No project
storage or customer files are published.

- `creator-price`, `creator-odds`, and `creator-race`: the homepage reels.
  Supply a matching `.mp4` and `.png` per reel, ideally at 480×854. Keep title
  and chart content clear of the lower-right play control. Only the center
  market-odds reel may autoplay muted, on desktop, when visible and when
  reduced motion and Save Data are not requested. Mobile uses on-demand
  playback and a reel picker.
- `hero.png` is the wide 960×540 Open Graph image. The older landscape
  `hero.mp4` is no longer loaded by the home page.
- `line`, `bar`, `pie`, `donut`: matching `.mp4` and `.png` pairs. The supplied
  assets are 480×854 portrait. Playback starts on demand.
- Use H.264 MP4 with fast-start metadata and matching PNG posters. Short clips
  around 4–8 seconds, under about 1 MB when practical, keep the gallery light.
  Encode clips in limited-range BT.709 and extract posters from that encode
  so browser playback matches the poster.
- Edit descriptions and sample table in `apps/web/src/lib/marketing.ts`, home
  copy in `apps/web/src/app/page.tsx`, styling in `commercial.css`, and marks
  in `apps/web/public/brand/`.

To re-render the three creator reels from the bundled synthetic data, run
`.\.venv\Scripts\python.exe tools/ui-qa/scripts/render-creator-showcase.py`
from the repository root with renderer dependencies and FFmpeg installed.
The script does not read existing projects or call external providers.

**Try interactive demo** opens the browser preview at `/#demo` without sign-in.
**Watch examples** links to the on-page gallery, and its individual illustrations
open the full videos. The legacy `/import?example=wind` link still works.
The **Open workspace** link enters through `/dashboard`: hosted guests are sent to
login, and authenticated visitors enter the workspace directly.

## Phase 9.2 product demonstrations

The [asset manifest](../apps/web/src/lib/marketing-assets.ts) holds the stable
ID, poster/video paths, category, dataset reference, attribution, and feature
tags. Adding a gallery entry means adding its asset entry, placing its files
under `apps/web/public/showcase/`, and adding its ID to `gallery`. The stage
images are portrait 480×854, except `demo-wind-editorial.png` (640×360).
Published video files are muted H.264 MP4, limited-range BT.709, with fast-start
metadata. Replace both poster and video together and preserve the matching ratio.

| Demo | Assets and data |
| --- | --- |
| Spreadsheet to MP4 | `demo-wind-chart.png`, `demo-wind-studio.png`, and `demo-wind-story.png/.mp4`; the same illustrative wind table as the existing sample importer. The lead-change label is a manual highlight. |
| Polymarket | `demo-market.png/.mp4`; archived Yes prices for the [August 7 GPT-5 contract](https://polymarket.com/event/what-day-will-gpt-5-be-released-on/will-gpt-5-be-released-on-august-7). Prices are the returned CLOB history samples at a requested 180-minute fidelity, August 5–7, 2025 UTC; timestamps and fractions are retained in `marketing-samples.json`. |
| Research comparison | `demo-market-story.png/.mp4`; same series plus two date bands anchored to the [gpt-oss announcement](https://openai.com/index/introducing-gpt-oss/) and [GPT-5 release](https://openai.com/index/introducing-gpt-5/). The display intersects each published date with the chart's recorded range. The events were manually source-checked for this demo; no live provider call was used and no cause is asserted. |
| Design styles | The clean and studio wind stills, `demo-wind-photo.png` using [Courtney Celley / USFWS public-domain photography](https://commons.wikimedia.org/wiki/File:Wind_turbines_(54091269945).jpg) and original series icons, and `demo-wind-editorial.png` with a landscape bar layout. |

Render the new demo assets from the repository root with
`.\.venv\Scripts\python.exe tools/ui-qa/scripts/render-product-demos.py`.
This offline authoring command uses the checked-in sample JSON and resized
public-domain photo fixture; it does not fetch Polymarket, call AI, or load
existing projects. The website lazy-loads posters, pauses automatic sequences
offscreen, honors reduced motion, and requests MP4s on playback. The featured
desktop reel and the visible finished workflow are the only autoplay candidates.

No additional media is required for the demo. Optional owner-provided upgrades:
an approved creator finance video with distributable data, or a cleared
recording/export of a real AI Research result and its source list. Do not
replace a curated demo with an unapproved customer project or present synthetic
figures as financial history. Gallery calls to action now open the matching
templates described below.

## Phase 9.3 interactive demo

`/#demo` offers two vertical samples: `wind` (illustrative with a manual
highlight) and `gpt5-market` (archived Yes prices with two manually verified,
cited release milestones). The browser can change title (56 characters),
choose one of three styles, recolor the lead series from three swatches,
toggle the prepared highlights, and play, pause, or replay. It starts at the
finished frame without autoplay and pauses when scrolled offscreen or the tab
is hidden. Turning highlights back on while paused jumps to a representative
event frame. No upload, AI, project, or export request originates from the demo.

- `apps/web/public/demo/index.html`, `player.css`, and `player.js` host
  the isolated preview. It uses [Remotion Player](https://www.remotion.dev/docs/player/player)
  and the same `DataReelShort` composition as MP4. The parent sends only the
  current control values to the same-origin frame; the frame can only fetch
  bundled inputs and fonts. The preview loads near the viewport. The first
  script, font, and sample input total about 360 KB with gzip. Browser title
  fitting is responsive; final export resolves typography in the normal editor.
  The player loads `apps/web/public/demo/<template>-<style>-<0-or-1>.json`
  and the corresponding `font-<hash>.css` on demand.
- `src/datareel/public-template-projects.json` contains the owner-independent
  ProjectSpec seeds. In addition to wind and GPT-5 odds, the gallery uses
  `chip-rally` (line), `ev-race` and `reading-race` (bar races), `budget`
  (pie), and `city` (donut). The last five are illustrative. Poster and video
  paths remain in `apps/web/src/lib/marketing-assets.ts`.
- Rebuild the static inputs and packaged projects with
  `.\.venv\Scripts\python.exe tools/ui-qa/scripts/prepare-public-templates.py`.
  Add `--gallery-media` to regenerate the reviewed `bar`, `pie`, and `donut`
  gallery clips and posters. Rebuild the player after renderer changes with
  `npm --prefix apps/renderer run build:public-demo`. The bundled assets make
  the existing web Docker context independent of Python/renderer build tools.

**Continue editing** keeps the bounded draft in this browser for 24 hours,
then goes to `/start?template=...&intent=...` through login or signup. Gallery
links use the same flow with the sample's original settings. The confirmation
URL contains only the sample ID and random retry key, never the entered title
or credentials. If an email opens on another device or storage is unavailable,
the editor handoff retains the sample and offers its original settings or a
return to the demo. This does not change Supabase's existing cross-device
email-confirmation policy.

The recommended action on `/start` is **Create sample project**; file and
Polymarket imports remain separate options. No redirect or GET writes a
project. The explicit `POST /v1/projects/from-template` uses the scoped
repository and the existing project/revision quotas; no uploaded object is
needed. Subsequent exports use normal storage/usage limits and watermark rules.
Retries with the same key and verified owner return the existing project.

## Public demo palettes and hosted Pro access

The demo opens paused on its first prepared highlight. Play starts from the
beginning; a later pause resumes normally. Changing the palette recolors every
series, and saving the example preserves the chosen palette.

The homepage reel and interactive demo default to illustrative wind data.
The archived, attributed GPT-5 market remains available in the sample picker,
the feature walkthrough, and the gallery without making live provider calls.

New AI Research and direct Polymarket fetches require a verified Pro plan in
hosted mode. Existing research, market projects, and saved examples remain
usable on Free. The local editor and CLI retain their previous behavior.
Apply migration `015_pro_research.sql` to publish the zero Free research allowance
and enforce it on database reservations in addition to the API's plan check.

## Phase 9.5 Homepage Refinement

### Creative Flow

- The three desktop reels sit beside the headline and action instead of
  under them. At 1440 px the center reel increased from 214 px to 314 px.
  At 390 px the selected reel increased from 192 px to 232 px; mobile still
  plays on demand. The existing wind clip remains featured.
- The interactive demo shows actual dataset crops and style swatches based on
  the curated presets. It keeps the opening highlight, recolors all series,
  and adds a keyboard-accessible scrubber. Used inputs are cached in the
  iframe for quick revisits. After customization, **Continue editing your
  video** preserves supported edits through login or signup; the separate
  own-data CTA uses the existing starter route.
- The spreadsheet walkthrough takes about 8 seconds to get from data to video
  and then stops. Users can replay it. Both it and the three-step Polymarket
  walkthrough keep a playable finished clip visible. The research comparison
  opens on the annotated version, with the original chart one tap away.
  Its dates and sources are the original, manually prepared evidence, not
  an anonymous AI call or a causal claim. Design choices use actual poster
  crops and include 9:16 photo/icons and 16:9 editorial variants.
- The pricing comparison uses the same published catalog and checkout path.
  The example shows just the real watermark treatment, not a simulated
  degradation in image quality. The existing editor's upgrade action appears
  only when the published Pro plan offers a relevant benefit. Free alternatives
  do not overwrite design settings without confirmation.

### Owner Asset Checklist

All paths below are under `apps/web/public/showcase/`. In
[`marketing-assets.ts`](../apps/web/src/lib/marketing-assets.ts), edit an
asset's title, category, source/attribution, video basename (`stream`), poster
URL (`poster`), and dimensions (`dimensions`). Update the hero order with
`creatorReels` and `featuredReel`, homepage cards with `homeExamples`, gallery
order with `gallery`, and the feature choices with `featureMedia`.

| Placement | Current video and poster basenames |
| --- | --- |
| Hero left / featured / right | `creator-price`, `demo-wind-story`, `creator-race` |
| Gallery | `demo-market-story`, `creator-price`, `creator-race`, `demo-wind-story`, `pie`, `donut`, `bar` |
| Spreadsheet result | `demo-wind-story` (shared with the hero; use a new manifest entry to replace only one placement) |
| Polymarket result | `demo-market` |
| Research before / after | `demo-market.webp` / `demo-market-story.webp` and `demo-market-story.mp4` |
| Design posters | `demo-wind-chart.webp`, `demo-wind-studio.webp`, `demo-wind-photo.webp`, `demo-wind-editorial.webp` |
| Optional actual Free/Pro stills | `compare-free.webp` and `compare-pro.webp`; set both URLs in `exportStills` |

Supply matching WebP posters and muted, fast-start H.264 MP4 clips
(`yuv420p`, BT.709), ideally 4–8 seconds and under about 1 MB per clip.
Recommended portrait master size is 1080 × 1920; 540 × 960 or 720 × 1280
delivery variants keep playback light. Use 30 or 60 fps to match the master.
Extract the poster from the delivery encode at a frame that shows the result;
use the same aspect ratio and leave room for the play button bottom-right.
For the watermark comparison supply the same frame from both real exports
and downscale both stills to matched presentation dimensions. Until then,
the site overlays a faithful watermark on a shared existing poster.

Use only approved, public assets and maintain dataset/source attribution.
For an example without a matching editable dataset and style, set its gallery
template to `null`: the CTA goes to the normal starter, not a lookalike template.
For an actual AI Research example, supply an approved matched chart and
annotated export from the same project and provide the dated source links.
No new showcase videos or illustrations were generated for this phase.

### Measurements and QA

Median of three cold Chromium contexts for each production build against
the same loopback catalog fixture. Desktop: 1440 × 900, 20 Mbps / 30 ms.
Mobile: emulated Pixel 7 at 390 × 844, 1.6 Mbps / 150 ms, 4× CPU slowdown.
The initial resource window was 3 seconds after the load event. Reproduce
with `node apps/web/scripts/benchmark-marketing.mjs <origin> 3`; raw runs are
in `output/phase95/before.json` and `output/phase95/after.json`.

| Median | Desktop before → after | Mobile before → after |
| --- | ---: | ---: |
| Load event | 294 → 271 ms | 2,275 → 1,851 ms |
| LCP | 568 → 524 ms | 1,976 → 1,620 ms |
| CLS | 0 → 0 | 0 → 0 |
| Initial transfer | 650 → 663 kB | 224 → 237 kB |
| Initial JS transferred / decoded | 159 / 542 → 160 / 544 kB | 159 / 542 → 160 / 544 kB |
| Initial MP4 requests / bytes | 1 / 328 kB in both | None in both |
| Demo CTA to playable chart | 626 → 531 ms | 4,173 → 3,516 ms |
| Palette click to updated chart | 67 → 72 ms | 154 → 154 ms |
| Largest sampled Event Timing duration | 32 → 24 ms | 104 → 72 ms |

These are synthetic timings, not field INP or evidence of conversion uplift.
Initial bytes increased by about 13 kB; no new MP4 is needed for the redesign.
The largest media and the editor remain deferred for anonymous mobile visitors.
Pixel 7 and iPhone 13 profiles passed touch play, preset changes, and overflow
checks in Chromium emulation. Physical phones, Safari and in-app browsers
remain launch checks.

Playwright before/after captures are under `output/phase95/before-browser/`
and `output/phase95/final-browser/`, at 1440 × 900, 1280 × 800, 768 × 1024,
and 390 × 844. They include homepage, gallery, pricing, demo, workflow,
Polymarket, research, styles, and the new watermark comparison. The first
mobile pass left the reel picker below the fold; shorter copy and a more
compact reel now keep it reachable on the first screen. The final visual pass
also checked the mobile scrubber and the actual source attribution.

The final public suite passed 14 Playwright checks and the hosted suite
passed 19, including anonymous-to-signup handoff, plan comparison, mocked
Checkout and Portal, and protection of another account's objects. A prior
hosted run saw a transient Next dev 404 in the plan-limit workflow; both
its isolated rerun and the final full run passed. The focused Python suite
passed 158 tests against local fixtures and disposable PostgreSQL; it
regressed the order of ownership and plan checks, which now returns 404
for foreign research projects before enforcing the paid feature.
Two editor smoke tests also passed: CSV import through fixture-backed exports,
reload and re-export; and a failed render with visible diagnostics.
All 190 renderer tests, TypeScript, OpenAPI consistency, Ruff, and the
production build passed. No live payments, paid AI calls or publishing were
used to verify the changes.

### Next Experiments

Start with one controlled test at a time: larger reel vs. stacked layout,
or demo-first vs. own-data-first. Later compare hero topics (markets vs. broad
creator examples) and the timing of the continue CTA. Compare verified first
exports and subscriptions, not only clicks. The Phase 9.4 vocabulary stays
in place; CTA and dataset/style hooks are passive DOM attributes. Completion
still belongs to verified signup, project, export, Checkout, and subscription
records. There is no collection, tracker, cookie, or active experiment.
Reserve a future section in the structure for genuine creator case studies;
no placeholder testimonials are published.

## Phase 9.4 conversion and measurement

**Funnel audit.** The previous signup CTA landed new users on a dashboard
with no obvious first project; identical creation prompts appeared in multiple
sections; the demo sat behind another demo; and the editor often said only
"View plan" when a format was unavailable. The new order is hero reels and
the interactive demo, then the spreadsheet walkthrough, Polymarket/research/
design examples, gallery, pricing, FAQ, and footer. Start creating free opens
onboarding after signup. Returning users go to their workspace; gallery links
and Continue editing still carry their template and optional demo choices.

**Pricing incident.** The running localhost API returned HTTP 503 with
`plan_catalog_unavailable`. A read-only probe against the configured development
database confirmed the application role is `plotize_app` and the function
`plotize.public_plan_catalog()` is absent. Migration
[`014_public_plan_catalog.sql`](../src/datareel/api/migrations/014_public_plan_catalog.sql)
adds it; neither the web UI nor Stripe can supply the missing policy catalog.
No remote migration was applied. After confirming the intended development
migration DSN and taking a backup, run:

```powershell
.\.venv\Scripts\python.exe -m datareel.api.migrate --env-file .env --check
.\.venv\Scripts\python.exe -m datareel.api.migrate --env-file .env
Invoke-RestMethod http://127.0.0.1:8000/v1/public/plans
```

The API should return `free` and `pro` limits and the configured cent amount
when billing is enabled. The provisional Sandbox price remains EUR 19/month;
`PLOTIZE_STRIPE_PRO_MONTHLY_CENTS` and the Stripe recurring Price must match.
Restart the API after changing environment settings. The public catalog
logs a sanitized `migration_required` reason for a missing SQL function and
has a 60-second hard cache for successful reads. Account, usage, projects,
and private artifacts are not share-cached. A cold or expired catalog failure
shows no guessed price or upgrade link. Checkout still validates the configured
Price and relies on the existing Stripe projection to grant Pro. The portal
shows whether cancellation takes effect immediately or at period end;
confirm the [Stripe portal configuration](https://docs.stripe.com/customer-management/configure-portal)
before launch.

**Contextual limits.** Export keeps saved settings and offers an explicitly
chosen Free-compatible fit where possible. New export allowance and existing
downloads are distinct. Research keeps saved events and manual highlights an
alternative. Published Pro benefits appear only if they address the active
limit and checkout is enabled. No policy thresholds changed.

### Performance and media

Lab medians from 3 fresh Chromium contexts per profile, cache disabled,
the same loopback mock catalog, production standalone Next.js, and a 3-second
post-load capture window. Desktop: 1440 x 900, 20 Mbps / 30 ms, no CPU slowdown.
Mobile: 390 x 844, 1.6 Mbps / 150 ms, 4x CPU slowdown. Script:
`node apps/web/scripts/benchmark-marketing.mjs http://localhost:3144`.
Raw runs are in `output/phase94/before.json` and `after.json`. The after run
uses the media-optimized build, before the final hero spacing and catalog TTL
adjustments.

| Median | Desktop before / after | Mobile before / after |
| --- | ---: | ---: |
| Load event | 321 / 279 ms | 2,425 / 1,959 ms |
| Largest Contentful Paint | 576 / 524 ms | 2,284 / 1,952 ms |
| CLS | 0 / 0 | 0 / 0 |
| Initial transfer | 1,049 / 674 kB | 401 / 309 kB |
| Initial JS (transfer / decoded) | 159 / 541 -> 160 / 541 kB | 159 / 541 -> 160 / 541 kB |
| Initial video requests and transfer | 1 / 465 kB -> 1 / 267 kB | 0 / 0 kB in both |
| Demo CTA to playable chart | 1,048 / 531 ms | 4,389 / 3,484 ms |
| Demo swatch to updated chart | 60 / 75 ms | 171 / 115 ms |
| Longest sampled main-page interaction | 32 / 24 ms | 96 / 64 ms |

The last row is synthetic Event Timing, not [field INP](https://web.dev/articles/inp).
These are repeatable lab measurements, not real-user conversion or performance
claims. The desktop swatch result varied and was slightly slower in these runs.
The player and its fonts still load only on approach or explicit demo entry.
Public navigation does not prefetch editor routes. Below-the-fold media remain
lazy, and reduced-motion and mobile playback rules still apply.

Regenerate public lossless WebP posters and the 60 FPS, 480 x 854 featured
clip with `tools/ui-qa/scripts/encode-marketing-media.ps1` after replacing PNGs
or `creator-odds.mp4`. The smaller `creator-odds-stream.mp4` is separate from
export settings. FFmpeg found SSIM 0.9968 against the original. The PNG social
card remains compatible with existing share metadata.

### Measurement and experiment readiness

`apps/web/src/lib/funnel.ts` defines the typed event names and approved campaign
attribution. Client signals are `landing_view`, `hero_cta_clicked`,
`demo_started`, `demo_interacted`, `example_template_selected`, `signup_started`,
and `upgrade_clicked`. Authoritative milestones are `signup_completed`,
`first_project_created`, `first_export_succeeded`, `checkout_started`, and
`subscription_activated`. Record the latter only at verified auth, committed
project/artifact, durable Checkout, and reconciled subscription boundaries;
do not use preview renders, clicks, or payment redirect parameters as proof.

The parser recognizes only approved values for `utm_source`, `utm_medium`, and
`utm_campaign`. It rejects duplicates and ignores raw content, referrers,
other query parameters, project names, data, private URLs, secrets, and IDs.
There is no collector, cookie, storage, tracker, or external telemetry. Before
activation, approve a first-party receiver, privacy notice and consent basis,
retention, deletion, access, sampling, and deduplication (including first export
and first verified upgrade per account). Prefer aggregate activation and upgrade
rates; avoid device fingerprints and cross-site identity stitching.

Hero copy and primary actions are in `apps/web/src/lib/marketing.ts`; reel and
gallery ordering are in `marketing-assets.ts`. After approval and a measured
baseline, test direct signup vs. interactive demo, alternate reel combinations,
results-first headlines vs. faster-workflow headlines, and a Polymarket-specific
page vs. the general creator page. Compare verified first export as well as
signup starts. No randomized variants are enabled.

**Owner handoff.** No new media is required. Optional: a cleared customer or
creator reel and a source-cleared real research result for the gallery. Before
indexing or live billing, finalize the business/support contact, privacy and
terms, cancellation and tax treatment, and provider disclosures. Verify the
development catalog and the full Stripe Sandbox lifecycle before release.

## Run locally

For local/offline mode start the API and Next.js in separate PowerShell
terminals from the repository root:

```powershell
$env:PLOTIZE_RUNTIME_MODE = "local"
.\.venv\Scripts\python.exe -m uvicorn datareel.api.app:create_app --factory --host 127.0.0.1 --port 8000
```

```powershell
$env:PLOTIZE_RUNTIME_MODE = "local"
npm --prefix apps/web run dev -- --port 3000
```

To use existing hosted development credentials instead, follow [Authentication](authentication.md),
[PostgreSQL](postgresql.md), [Hosted rendering](hosted-rendering.md), and
[Billing](billing.md). Apply the additive migration to the intended development
database with the existing migration CLI before testing hosted pricing:

```powershell
.\.venv\Scripts\python.exe -m datareel.api.migrate --env-file .env
```

The SQL function reads the current policy rows and grants only execute access
to `plotize_app`. No new credentials. The Pro monthly price comes from the same
billing configuration used to verify Checkout. For a hosted-mode development
API run the same Uvicorn command with `--env-file .env` and without the local
mode override. Start Next.js with its existing hosted development configuration
and visit `http://localhost:3000`.

A running API returning `404` for `/v1/public/plans` needs to be restarted from
the current source, or the web app may point to a different API via
`PLOTIZE_API_URL`. A `503` from the current route means the catalog could not be
read; check the hosted database and migration 014. No price is guessed when
the catalog is unavailable.

Add the Dashboard and Account signup return URLs in Supabase as documented
in [Authentication](authentication.md#1-supabase-dashboard). Custom
confirmation emails with a fixed `next` retain that destination.

For a reviewed production launch, set `PLOTIZE_PUBLIC_URL` to the actual
public HTTPS origin. Set `PLOTIZE_INDEX_PUBLIC=true` only on the intended
public site. Keep it false in development and staging. Restrict access to
staging separately; robots directives are not access control.

## Owner decisions before launch

These pages are drafts, not legal advice. Supply the contracting entity, service
address, contacts, representative, and applicable registration and tax IDs for
review under [DDG § 5](https://www.gesetze-im-internet.de/ddg/__5.html).
Review data flows, legal bases, retention and backups, cookies, processors,
international transfers and rights handling under
[GDPR Article 13](https://eur-lex.europa.eu/eli/reg/2016/679/oj/eng).
Have qualified counsel review the checkout disclosures, withdrawal rights and
cancellation flow, including whether the present Portal flow satisfies
[BGB § 312j](https://www.gesetze-im-internet.de/bgb/__312j.html) and
[§ 312k](https://www.gesetze-im-internet.de/bgb/__312k.html). Confirm pricing
presentation, invoice/VAT setup, and whether
[EU One Stop Shop](https://vat-one-stop-shop.ec.europa.eu/one-stop-shop_en)
applies with a tax adviser. No compliance or tax configuration is implied.

Before Phase 10 acceptance: finalize policies and support contact, approve the
public copy/media, verify the plan migration and role grants in staging, test
two real development accounts and Stripe Sandbox renewal, cancellation and
payment recovery, and verify production origin/callbacks, traffic controls,
alerting, backups and retention. Do not enable live payments or indexing as
part of this local change.

## Verification and screenshots

Phase 9.4: 18 mocked hosted browser tests, 16 commercial and editor browser
tests, and 101 focused Python tests (including disposable PostgreSQL) passed.
After the final layout adjustments, all 14 commercial tests and 3 focused
hosted checks passed again. Coverage includes anonymous demo and signup,
keyboard operation of pricing details, catalog outage and recovery, Free
export fit without losing saved settings, and verified Pro access. Web
typecheck, OpenAPI drift checks, targeted Ruff lint, and the final production
build passed. These checks did not call paid providers or real Stripe Checkout.

Desktop and mobile homepage, gallery, and pricing screenshots were opened,
along with desktop onboarding, pending billing confirmation, and the Free
export notice. The visual pass shortened the space before the demo. Captures
are in `output/phase94/browser-final/`, `output/phase94/auth-final/`, and
`output/phase94/auth/`; hosted pricing captures show a synthetic price.

Phase 9.3: 16 commercial/editor browser tests and 15 mock-hosted auth tests
passed. The two desktop/mobile player tests were rerun after the fragment
loading fix and both passed. The browser suite verifies the complete signup
and email link, resuming the selected template, no creation before explicit
save, and the fresh-browser fallback. Browser tests do not send real emails or
call paid providers. The Python core/API run passed 175 tests; a separate run
against disposable PostgreSQL passed 47 template, repository, and entitlement
checks, including rejecting a new save at quota while allowing a retry.
Renderer typecheck, all 190 renderer tests, web typecheck, OpenAPI drift
checks, and the web production build passed. A real, local H.264
MP4 of the customized market template was verified at 480 x 854, 30 fps,
and 9 seconds. Screenshots of the original and customized playable demo and
the onboarding handoff were opened at desktop and mobile widths; find them
under `output/phase93/demo-final/` and `output/phase93/auth-final/`.

Phase 9.2: 12 commercial browser tests and 13 mocked hosted browser tests
passed. Web typecheck, OpenAPI drift check, the production build, and lint
for the offline demo generator passed. The commercial suite checks the public pages at desktop,
laptop, tablet, and mobile widths, and verifies that the demos do not call
external services or submit mutations. It also checks the normal sample import
handoff and that reduced motion stops the automatic stage changes.

Screenshots are under `output/marketing-showcase-refresh/phase92-browser/`.
The workflow highlight, Polymarket URL and history, cited research, and photo
style were opened on desktop and mobile, along with the gallery. The visual
pass corrected cramped mobile stage buttons and play controls covering dates.
The three new MP4s total about 0.95 MB and are loaded independently of one
another. The research comparison is curated, not a live or previously saved AI
run; an approved real research export remains an optional asset.

Phase 9.1: all nine commercial browser tests and two existing branding and
CSV workflow checks passed. The 13 hosted browser tests passed with mocked
auth and billing, including the signup CTA, return to the workspace, pricing,
Checkout, and Portal. Web typecheck, OpenAPI drift check, production build,
and lint for the synthetic media generator passed. No live billing, paid AI,
or Polymarket fetches were used for this phase.

Phase 9.1 screenshots and browser logs are under the ignored
`output/marketing-showcase-refresh/phase91-browser/` and `phase91-auth/`
directories. Desktop (1440×900), laptop (1280×800), tablet (768×1024), and
mobile (390×844) were opened and reviewed. The tests cover the compact menu,
sample-data fallback, autoplay limits, reduced motion, public/private routing,
and sample project creation. The visual pass corrected header contrast,
menu dismissal after fragment navigation, and playback-control clearance.

### Phase 9 baseline

Public route screenshots are captured by `apps/web/e2e/commercial.spec.ts`
under ignored `apps/web/test-results/`. Auth and account screenshots are in
`tools/ui-qa/ui-qa-results/auth-test-artifacts/`. The editor visual suite
uses `tools/ui-qa/ui-qa-results/` and archives previous runs.

All six commercial browser cases passed. The public checks exercised the home, examples and pricing routes at
1440x900, 768x1024 and 390x844, including keyboard navigation, reduced motion,
media playback and opening the sample as a new project. The editor suite
covered Import through Export at those sizes and 1280x800. Representative
screenshots inspected included the desktop and mobile home, tablet gallery,
local and hosted pricing, new and returning dashboard layouts, payment pending,
and the desktop, laptop, tablet and mobile editor. Visual review led to clearer
space between hero CTAs and the chart, aligned pricing actions, mobile table
wrapping, and keyboard skip-link clearance below the sticky navigation.

Editor visual QA: 54 passed in the full run; four checks still expected the old
Projects browser title and one cold-start CSV review exceeded the five-second
assertion window. All five passed in the focused rerun with the exact new title
and the same review assertion. The separate branding and legacy API alias smoke
test passed.

Python: 1,012 passed, 52 skipped. Ruff, renderer typecheck and all 189 renderer
tests, web typecheck, OpenAPI drift check, and the Next.js production build
passed. The 13 hosted-auth browser cases passed with a local provider fixture,
including cross-account isolation, onboarding, catalog-driven pricing, the
Checkout return, and the Checkout and Portal actions. Docker was unavailable,
so the public catalog's migration and PostgreSQL role grants still need the
disposable hosted database check. A real Stripe Sandbox run was not performed
by these tests.
