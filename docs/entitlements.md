# Hosted Entitlements (Phase 7)

These limits apply only to hosted PostgreSQL accounts. Local SQLite, offline
exports, and portable project files do not require a plan and are not metered.
For optional hosted subscriptions, see [Phase 8 billing](billing.md). There
is no public plan-changing route. Manual assignments apply only with database
billing authority `off`.

## Provisional Policy

`plotize.plan_policy` is the authoritative versioned configuration. Only a
database operator can change it. The API and worker enforce it; the browser
reports it. Change the limits as one reviewed transaction and increment
`version` on the updated plan. Do not edit applied migrations.

| Allowance | Free | Pro |
| --- | ---: | ---: |
| Saved projects | 5 | 100 |
| MP4 exports per period | 3 | 50 |
| MP4 maximum short / long edge | 720 / 1280 px | 1080 / 1920 px |
| MP4 maximum duration / FPS | 30 s / 30 | 120 s / 60 |
| MP4 watermark | Required | None |
| AI research / title requests per period | 0 / 10 | 30 / 200 |
| Live Polymarket import | Not included | Included |
| Private storage (decimal) | 100 MB | 2 GB |
| PNG renders / HTML exports per period | 500 / 50 | 3000 / 500 |
| Active render jobs | 3 | 5 |
| New render submissions per rolling 24 h | 100 | 400 |
| Retained revisions per account | 2000 | 10000 |
| Retained snapshot bytes | 250 MB | 2 GB |
| Total retained bytes per upload session | 20 MiB | 20 MiB |

MP4 quality limits are orientation independent: 720x1280 and 1280x720 qualify
for Free, as do 720x720 and 720x900. Export's resolution selector changes the
saved canvas dimensions, not the chart's data. PNG previews and final PNGs
share the same allowance, including reuse of the same completed artifact.
Hosted PNG width is additionally bounded to 4096 px; inherited HTTP file count,
per-file and total sizes, render backlog/concurrency, and worker safety caps
remain in force. Core chart types, manual highlights, and editing do not need Pro.

## Apply in the Development Project

1. Back up the development database and private bucket. Stop both hosted
   workers and the hosted API before applying the migrations. Any previously
   queued/running jobs without approved options are cancelled; downloaded
   artifacts and project data are not removed.
2. In the operator PowerShell terminal, set the existing
   `PLOTIZE_MIGRATION_DATABASE_URL` to the approved TLS session-pooler connection
   (or use a separate explicit operator env file). Use the same trusted migration
   role as Phase 6, not `plotize_app` or `plotize_worker`.

   ```powershell
   .\.venv\Scripts\python.exe -m datareel.api.migrate --check
   .\.venv\Scripts\python.exe -m datareel.api.migrate
   ```

   `008_entitlements.sql` adds plan/account/period records, reservations,
   events, and quota-aware queue functions. `009_usage_admission.sql` adds
   revision-keyed AI deduplication, RPC-only ledger access, and import admission.
3. In the existing hosted API and worker configuration set
   `PLOTIZE_RENDERER_VERSION=plotize-render-v2` on **all** processes. Start only
   updated workers; old binaries must not claim new jobs. Keep
   `PLOTIZE_HOSTED_RENDER_ENABLED=true` only if the Phase 6 setup is complete.
   Restart API, web and both worker lanes using [hosted-rendering.md](hosted-rendering.md).
   `PLOTIZE_AI_PROVIDER_TIMEOUT_SECONDS` is optional (1–180, default 180,
   and never increases a shorter adapter timeout). Existing keys stay server-only.
   Leave enough proxy time for both primary and recovery calls, or set a shorter
   provider timeout for your workload.
   Do not change `PLOTIZE_WORKER_DATABASE_URL` to the app or admin role.
4. Sign in at http://localhost:3000. Account shows Free and UTC reset information.
   In Export choose 720p and a short MP4; confirm the watermark in the file.
   Reexport the same revision and verify usage does not increase. Use a second
   account to verify usage and artifacts remain private. No paid AI call is
   necessary to smoke-test the plan or video.

## Operator Controls

Use the SQL editor or a trusted migration-owner psql session, never the
runtime DSN. Identify the test account by its verified Supabase Auth user UUID.

```sql
INSERT INTO plotize.account_entitlements(owner_id, plan)
VALUES ('<auth-user-uuid>', 'pro')
ON CONFLICT (owner_id) DO UPDATE SET plan = excluded.plan;

-- To downgrade, update plan to 'free'. Suspension is separate.
UPDATE plotize.account_entitlements SET suspended = true
WHERE owner_id = '<auth-user-uuid>';

-- Example emergency switches (restore with true when ready).
UPDATE plotize.usage_policy SET ai_enabled = false, render_enabled = false;

-- Budget units are integer USD micros: $1 = 1,000,000.
UPDATE plotize.usage_policy SET ai_day = 10000000, ai_month = 100000000;
```

Default global AI limits: 60 attempts/minute, 8 concurrent, $10/day and
$100/month. Per-account Free: 6/minute, 1 concurrent, $0.50/day, $2/month;
Pro: 12/minute, 2 concurrent, $2/day, $20/month. Attempts include validation
failures, released requests and optional recovery. Title and research reserves
are $0.025 and $0.10 per provider call. Change `title_estimate` and
`research_estimate` to fit your actual configured providers.
Polymarket fetch and tabular import/review/confirm requests share a distributed
admission gate: 100/minute and 10 concurrent globally, 15/minute and 2 concurrent
per account by default. These operational thresholds live in `usage_policy`.

```sql
SELECT operation_id, resource, units, state, period_start,
       estimated_usd_micros, actual_usd_micros, expires_at
FROM plotize.usage_reservations
WHERE owner_id = '<auth-user-uuid>'
ORDER BY created_at DESC LIMIT 25;

SELECT operation_id, state, created_at FROM plotize.usage_events
WHERE operation_id = '<operation-id>' ORDER BY created_at;
```

To test exhaustion without AI charges, submit three distinct compatible MP4 jobs
within a period (three revisions or projects) and then submit a fourth after a
worker frees an active slot. The fourth returns `mp4_quota`. For a no-render
budget test, temporarily set the development global `ai_day` below the title
estimate; valid new AI requests are rejected before contacting the provider.
Restore the setting after the test.

## Accounting, Downgrades and Recovery

- Free uses UTC calendar periods. Hosted Stripe Pro uses verified Stripe item
  periods; see the conservative carryover policy in [billing.md](billing.md).
  Daily and monthly spend limits always use UTC calendar windows.
- Enqueue reserves the allowance in the same transaction as the job. Settled
  exports remain charged even if the project is later deleted. Cancellation
  and terminal failure release the allowance; retries keep its original period.
  Identical owner/revision/format/approved-options/renderer-version cache hits
  consume nothing. The server-owned watermark is part of the cache key and is
  baked into a dedicated Remotion composition, not taken from client props.
- A downgrade leaves old artifacts and queued/running jobs intact. Already
  accepted jobs retain their approved settings and watermark policy. New jobs
  use the current plan. Suspension blocks new mutations that consume resources;
  queued jobs cancel on the next worker poll and active jobs lose renewal and
  publication access. Users can still read, download and delete their own data.
  The render kill switch pauses admission/claiming; active attempts may finish.
  The AI kill switch blocks new provider calls, not already sent requests.
- Only actual provider invocations reserve allowances; cached results and Fact
  templates do not. An optional research recovery consumes its own budget and
  rate slot but not a second monthly research unit. Provider exceptions release
  the monthly unit. An adapter response may still be charged if later semantic
  validation or saving fails: the provider already completed the call. An
  identical paid action on the same saved revision is not sent again; reload
  before retrying. No billing or irreversible money transfer happens here.
- Actual Perplexity USD receipts, when present, are recorded separately; unknown
  costs (including auth/network failures and title providers without USD costs)
  keep their estimate in budget accounting. This prevents refund loops from
  resetting the budget. These are conservative admission budgets, not guaranteed
  invoice caps: actual charges may exceed estimates. Configure provider-side
  spend controls and monitor invoices before public use. The HTTP timeout is
  an adapter bound, not a guarantee of provider-side cancellation.
- AI reservations abandoned for 15 minutes can be released by the bounded
  reconciler. It runs during AI admission and the existing worker `--cleanup`
  command (up to 25 there). Late receipts can still replace a missing estimate.
  Render abandonment follows its existing job lease/retry lifecycle.
- Uploaded and artifact bytes are reserved when staging metadata is inserted,
  before object writes, under a shared per-owner lock. Actual output size is
  only known after render; a job can fail at publication if storage fills
  meanwhile. Staged bytes still count until cleanup. Deleting render artifacts
  frees capacity after private object cleanup, not just metadata deletion.
  Old pre-Phase-7 tombstones had no byte sizes and cannot be backfilled from
  metadata alone. Revisions are tracked separately from private object bytes.

Before Phase 8, validate live Supabase role privileges and the dev flow, confirm
plan thresholds, and decide how an account's existing calendar-period usage
transfers to its first Stripe billing period. Operator-wide retention automation,
meter pruning and reconciliation monitoring, true provider invoice caps, deployment
isolation and live load testing are still production work.
