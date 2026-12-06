# Hosted Rendering (Phase 6)

Hosted rendering is opt-in. For current migrations, worker version and plan
limits, also follow [Phase 7 entitlements](entitlements.md). This guide describes
the underlying Phase 6 worker setup. It uses PostgreSQL jobs, dedicated workers, the
existing Python/Remotion engines and the Phase 5 private bucket. Local SQLite
and filesystem rendering are unchanged. Portable ProjectSpec has not changed.
No cloud infrastructure, secrets or production data were modified by this phase.

## Prerequisites and Migrations

Complete [authentication](authentication.md), [PostgreSQL](postgresql.md) and
[private Storage](hosted-storage.md) setup against an approved development project.
Back up metadata and objects first. Use the Dashboard's session-pooler connection
if direct database IPv6 is unavailable; include TLS and the correct custom-role
username. Do not send the admin DSN to API, web or worker runtimes.

In an operator-only terminal, with the migration DSN supplied securely:

```powershell
.\.venv\Scripts\python.exe -m datareel.api.migrate --check
.\.venv\Scripts\python.exe -m datareel.api.migrate
psql "$env:PLOTIZE_MIGRATION_DATABASE_URL"
```

Additive migrations are checksummed and transactional:

- `004_render_queue.sql`: jobs, staged artifacts, deletion tombstones, owner RLS,
  constrained worker role and SECURITY DEFINER queue functions.
- `005_render_cleanup.sql`: bounded orphan cleanup capability.
- `006_render_limits.sql`: administrator-managed global/per-owner/backlog limits
  and a reserved PNG slot.
- `007_render_options.sql`: correct JSONB operator precedence in approved-options
  extraction. Apply all versions in order; never edit an applied checksum.

The migration owner must have SUPERUSER or BYPASSRLS because these explicit,
fixed-search-path functions cross forced RLS to claim work. If your managed
database role lacks that capability, stop and review with its administrator.
Do not grant BYPASSRLS to app or worker or disable project RLS as a workaround.

In the interactive psql session, explicitly enable only the new worker login:

```sql
ALTER ROLE plotize_worker LOGIN;
\password plotize_worker
\q
```

The password prompt avoids shell history. The worker must have no elevated role
attributes or memberships. It has EXECUTE on specific queue/cleanup functions,
not SELECT/UPDATE on project tables, not user impersonation, and not app CRUD.
Keep the existing `plotize_app` login for the API. Verify custom-role session
pooler support against your development account; local PostgreSQL tests do not
prove Supabase-specific role provisioning or permissions.

## Environment

API private environment, in addition to Phase 3-5 settings:

```dotenv
PLOTIZE_RUNTIME_MODE=hosted
PLOTIZE_HOSTED_RENDER_ENABLED=true
PLOTIZE_RENDERER_VERSION=plotize-render-v2
PLOTIZE_DATABASE_URL=<TLS-plotize_app-DSN>
PLOTIZE_STORAGE_URL=https://<project-ref>.supabase.co
PLOTIZE_STORAGE_SERVICE_KEY=<server-only-service-role-JWT>
```

Worker private environment (no browser JWT or AI keys needed):

```dotenv
PLOTIZE_WORKER_DATABASE_URL=<TLS-plotize_worker-DSN>
PLOTIZE_RENDERER_VERSION=plotize-render-v2
PLOTIZE_STORAGE_URL=https://<project-ref>.supabase.co
PLOTIZE_STORAGE_SERVICE_KEY=<server-only-service-role-JWT>
PLOTIZE_RENDER_TIMEOUT_SECONDS=900
PLOTIZE_RENDER_MAX_OUTPUT_BYTES=20971520
PLOTIZE_RENDER_MAX_SCRATCH_BYTES=536870912
```

For the Supabase shared **Session pooler**, use the host copied from Dashboard
Connect and the project-qualified username:

```dotenv
PLOTIZE_WORKER_DATABASE_URL=postgresql://plotize_worker.<project-ref>:<encoded-worker-password>@<session-pooler-host>:5432/postgres?sslmode=require
```

Use the password set for `plotize_worker`. With a direct PostgreSQL connection,
use `plotize_worker` without the project suffix.

Both processes must use the same renderer release identifier. Bump it for changes
to renderer code, fonts or dependencies to invalidate completed-artifact reuse.
The identifier is limited to letters, digits, dots, underscores and hyphens.
Keep migration credentials out of runtime files. No setting belongs in NEXT_PUBLIC.

The default private-bucket file limit is 20 MB. For longer MP4s, explicitly raise
the bucket limit and worker output limit together (application maximum 256 MB).
Timeout supports 10-1800 seconds; scratch supports 64 MB-4 GB. Increasing limits
does not lower video quality. Oversized renders fail safely rather than returning
truncated output. The subprocess limits dimensions to 4096 per side, 8,294,400
pixels total and 60 FPS; existing portable/local settings remain unchanged.

## Windows Launch

From the repository root, install Python dependencies and locked renderer packages:

```powershell
.\.venv\Scripts\python.exe -m pip install -e '.[dev]'
npm --prefix apps/renderer ci
npm --prefix apps/renderer exec -- remotion browser ensure
npm --prefix apps/web ci
```

Use the existing bundled Remotion/FFmpeg integration; no new paid renderer is
required. In three separate terminals start the API and both worker lanes:

After updating renderer code, restart the API and both worker lanes from the
same checkout. Restarting Next.js alone does not restart workers. A worker
started before the layout version changed cannot claim new jobs; each worker
prints its lane and version at startup.

```powershell
.\.venv\Scripts\python.exe -m uvicorn datareel.api.app:create_app --factory --env-file .env --host 127.0.0.1 --port 8000
```

```powershell
.\.venv\Scripts\python.exe -m datareel.api.hosted_worker --env-file .env --lane preview
```

```powershell
.\.venv\Scripts\python.exe -m datareel.api.hosted_worker --env-file .env --lane export
```

The API command uses Uvicorn's explicit environment loader. Worker --env-file is
explicit and does not overwrite process variables. Prefer a separate worker-only
file for deployment. The subprocess receives an allowlisted environment, not the
parent's database, Storage, AI, billing or authentication secrets.

In another terminal run the existing hosted-configured Next.js application:

```powershell
npm --prefix apps/web run dev -- --port 3000
```

Use http://localhost:3000. Keep the Phase 3 web `.env.local` public Supabase auth,
hosted mode and server-side API URL configuration. Never expose a Storage secret.
Do not start the old `datareel.api.worker` in hosted mode; it intentionally refuses.

Optional Compose development workers:

```powershell
docker compose --profile hosted-render up --build api web hosted-preview hosted-export
```

This explicitly selects the hosted workers, not the default local worker. They
have no shared project volume and carry only worker DB/Storage credentials.
Compose caps CPU, memory, PIDs and temporary filesystem size, drops capabilities
and disables privilege escalation. This configuration was validated, not deployed
or certified against live Supabase. Tune limits only after representative renders.

## Lifecycle and Safety

- Enqueue binds verified owner, immutable revision, approved options, input hash,
  format and renderer version. Identical queued/running/completed work is reused;
  cancelled/terminal-failed work can be submitted again.
- Claims use row locks/SKIP LOCKED plus a short advisory lock for capacity checks.
  No transaction stays open during rendering or object I/O. Each attempt has a
  new UUID fence, a 30-second lease and an absolute deadline. Heartbeats every
  5 seconds renew only a still-valid attempt, never beyond its deadline.
- Expired/deadline-exceeded jobs recover on the next worker claim. At most three
  attempts run. Cancelling running work revokes its fence immediately; the
  subprocess stops after heartbeat detection. Old workers cannot publish.
- Exact saved revision is rendered through fixed Python/renderer entry points;
  client renderer paths and uploaded background-image references are not used.
  Each attempt has its own temporary directory. Process trees are stopped on
  timeout, interruption or monitored limits; normal exit cleans scratch/logs.
- Stage metadata first, upload a unique non-overwriting object, verify signature,
  size and streamed read-back SHA-256, then publish artifact and success together
  under the current fence. Failed or cancelled attempts never expose staging data.
- Owner RLS precedes every artifact lookup. Download responses are private/no-store
  and nosniff. HTML is a sandboxed attachment. MP4 supports single byte ranges
  (including suffix/open-ended ranges); the proxy forwards range headers. No
  public/signed bucket URLs are returned. Unsupported ranges receive 416.

Default database limits: four concurrent jobs, five active jobs per owner and
100 globally queued/running. One concurrency slot is unavailable to HTML/MP4,
so run a dedicated preview lane. Claims prefer owners with fewer running jobs
and PNGs. Queue-full returns 429. Operators can change `plotize.render_limits`
within its checked bounds; there is no client/admin mutation API for this table.
These are safety bounds, not Free/Pro entitlements or monthly usage accounting.

## Inspect, Test and Recover

The editor uses unchanged POST `/v1/projects/{id}/exports`, GET `/v1/jobs/{id}`,
POST `/v1/jobs/{id}:cancel`, artifact list/metadata/content endpoints via the
authenticated Next proxy. Poll queued/running/terminal status; no invented
percentage is reported. Public errors are sanitized; raw renderer stdout/stderr
are not persisted or returned. Worker logs include the job ID, failure stage,
diagnostic code and, when applicable, the renderer subprocess exit status.
Match the job reference from the UI to the worker log. For example,
`load_design_images/saved_image_unavailable` points to the saved asset and
its storage metadata; `run_renderer/renderer_unavailable` points to the
worker's Node/npm or renderer installation; `publish_artifact/output_size_limit`
means the rendered file exceeded the configured output limit.
For MP4, `render_input_rejected`, `renderer_dependencies_missing`,
`browser_launch_failed`, `remotion_render_failed`, `frame_check_failed`, and
`blank_frames_detected` identify failures at different points in the renderer.
Use server/operator access to inspect attempt counts, leases and deadlines:

```sql
SELECT job_id, export_format, status, attempts, lease_until, deadline, error_code
FROM plotize.render_jobs ORDER BY created_at DESC LIMIT 25;
```

In your development account, import data, choose each chart and edit Design.
Check regenerated PNG previews, HTML download and a short MP4, then reload and
reuse the same revision. Use a second account to verify foreign job/content IDs
return 404 and direct bucket requests remain denied. These live acceptance steps
are required; automated tests use local JWT/JWKS and fake object storage.

For crash recovery, stop only your development worker during a render, wait more
than 30 seconds and start it again. The next claim must create a new fence/attempt;
the original attempt must never publish. Test cancellation separately. A normal
Ctrl+C cleans its subprocess; an OS kill/power failure cannot run Python finally
blocks, so use ephemeral container scratch and an operator stale-temp policy.

Explicit bounded object cleanup, using only known orphan/tombstone keys:

```powershell
.\.venv\Scripts\python.exe -m datareel.api.hosted_worker --env-file .env --cleanup
```

Each invocation handles at most 25 keys. Abandoned staging records have a one-hour
grace period and no valid active fence. Deleted projects retain object tombstones.
Failed storage deletion retries later; no bucket-wide scan/delete is performed.
Back up metadata and objects together. Restore into a separate development project
and verify checksums. To roll back application behavior, disable
PLOTIZE_HOSTED_RENDER_ENABLED and stop workers; leave additive tables in place.
Never reset/drop databases or auto-adopt old local projects.

## Remaining Production Gates

This is not a hardened per-job sandbox or public-launch certification. CPU,
memory, process and network isolation need deployment enforcement (Phase 10).
The renderer uses local assets/loopback Remotion only. Project background images
reach it as verified private files; arbitrary image URLs and legacy artifact
references are not accepted. There is no application-enforced egress firewall. Host workers in a
private network with explicit DB/Storage access and block arbitrary renderer
egress; Node/Chromium must still reach their loopback server. Do not expose worker
ports. A container with backend secrets is a trusted boundary, not isolation from
a compromised rendering binary; stronger per-job containers remain a deployment
task. Storage service_role is still a broad trusted server credential; keep it
separate from browser/app credentials and review provider least-privilege options.

Scratch/log limits are monitored, not filesystem quotas on native Windows. Compose
tmpfs is a hard temporary-filesystem bound, not a whole-container disk quota.
Storage I/O has bounded request timeouts, but a blocking upload can outlast a job
deadline; fencing still prevents late publication. A provider outage or deliberate
operator deletion after success can make a previously valid artifact unavailable.
Such download failures abort safely; database/object storage is not a distributed
transaction. No live Supabase policy/pooler/worker acceptance was performed here.
Full-size MP4 load testing, telemetry/alerts, account quotas, retention scheduling,
dependency-advisory remediation and billing belong to later approved phases.

## Automated Verification

Use only the disposable local PostgreSQL database described in postgresql.md,
with its explicit PLOTIZE_TEST_DATABASE_URL and PLOTIZE_TEST_POSTGRES_ADMIN_URL.
The test bootstrap refuses non-loopback/non-fixture databases. No test needs
production credentials or paid AI/Polymarket requests.

```powershell
$env:PYTHONPATH = 'src'
.\.venv\Scripts\python.exe tests/postgres_test_setup.py
.\.venv\Scripts\python.exe -m pytest -q -m 'not e2e'
.\.venv\Scripts\python.exe -m pytest -q tests/test_hosted_jobs.py -k real_mp4
.\.venv\Scripts\python.exe -m ruff check .
npm --prefix apps/renderer run typecheck
npm --prefix apps/renderer test
npm --prefix apps/web run typecheck
npm --prefix apps/web run api:check
npm --prefix apps/web run build
npm --prefix apps/web run test:e2e
npm --prefix apps/web run test:auth:e2e
npm --prefix apps/web run test:postgres:e2e
docker compose --profile hosted-render config --quiet
```

Run the database/browser suites sequentially because they intentionally share
one disposable queue. The MP4 smoke uses a short low-resolution fixture to verify
the real engine and private publication path, not as a change to user defaults
or production export quality. Final check results are in SAAS_LAUNCH_PLAN.md.
