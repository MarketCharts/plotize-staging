# Railway Staging Deployment

Phase 10 prepares a restricted, Sandbox-only environment. This guide is an
owner-run procedure, not a record of provisioned services. Do not copy your
local database, saved projects, uploads, credentials, or Stripe mappings to staging.

## 1. Before Connecting a Repository

- **Privacy blocker:** `git ls-files -- datareel-api-storage` returns 1,437
  tracked runtime files: `datareel-api-storage/datareel.sqlite3` (1),
  `datareel-api-storage/projects/**` (926), and
  `datareel-api-storage/artifacts/**` (510). Do not publish or grant a hosting
  integration access to this history until the owner has reviewed it.
  Published history can retain deleted files. A clean private release
  repository built from a reviewed snapshot avoids sharing old history.
- After making a private backup and approving the changes, the owner can run
  `git rm -r --cached -- datareel-api-storage` and
  `git rm --cached -- apps/web/tsconfig.tsbuildinfo`. These only untrack
  files; they do not erase Git history. Neither command was run in Phase 10.
  Use the root Docker context allowlist; it excludes those tracked files
  even before Git cleanup. It also excludes dotenv files, test output and caches.
- Review and include the existing public-only `apps/web/public/{showcase,demo}/`
  media and demo bundle in the release. They were untracked at audit time;
  the web build rejects a missing wind video or player. Do not use any
  real project's exports. Final owner videos can replace these later.
- Review all uncommitted changes across Phases 2–10. Create a private,
  owner-approved `staging` branch from the reviewed snapshot. Release from an
  exact Git SHA. Disable automatic deployments until the first acceptance run.
  Run full secret/history scanning before making any repository accessible;
  the local pattern scan does not certify that history is safe. If an actual
  secret was ever shared, revoke/rotate it before connecting services.
- Review [Remotion licensing](https://www.remotion.dev/docs/license), public
  media rights and font notices before enabling commercial rendering. No
  software, cloud, account or domain subscriptions were purchased here.

## 2. Create Isolated Supabase Staging

1. In Supabase, create an independent European project. Prefer Frankfurt for
   proximity to Railway Amsterdam; confirm residency, retention and backup
   terms for your selected plan. In Auth, enable Email/password and email
   confirmation. Disable **Allow new users to sign up**, anonymous sign-ins,
   and all unused providers. Select an asymmetric ES256 or RS256 signing key
   and verify its public JWKS at `https://<ref>.supabase.co/auth/v1/.well-known/jwks.json`.
   See [Auth configuration](https://supabase.com/docs/guides/auth/general-configuration)
   and [signing keys](https://supabase.com/docs/guides/auth/signing-keys).
2. Set **Site URL** to your generated web HTTPS origin (example:
   `https://plotize-staging-example.up.railway.app`). Add the exact allowed
   paths `/auth/callback`, `/auth/callback?next=/import`,
   `/auth/callback?next=/dashboard`, `/auth/callback?next=/account`,
   `/auth/callback?next=/reset-password`, and `/auth/confirm` at that origin;
   never use wildcard origins. The existing
   [email confirmation and reset templates](authentication.md#1-supabase-dashboard)
   use `{{ .SiteURL }}` and `{{ .TokenHash }}`. For **Invite user**, use
   `{{ .SiteURL }}/auth/confirm?token_hash={{ .TokenHash }}&amp;type=invite&amp;next=/reset-password`
   for the link's HTML `href`. Dashboard invites create accounts; put each
   created user's UUID in `PLOTIZE_STAGING_USER_IDS` on **both** API and web
   before they use the link. Add/remove UUIDs in both services together.
   The allowlist is server-side; direct Supabase signup cannot grant access.
3. Use approved test email recipients only. Supabase's
   [production email guidance](https://supabase.com/docs/guides/security/production-checklist)
   and [custom SMTP guide](https://supabase.com/docs/guides/auth/auth-smtp)
   describe limits of the default sender. If needed, verify a sender domain in
   a provider such as Amazon SES, configure SPF/DKIM/DMARC and SMTP credentials
   in Supabase Auth, and test delivery/expiry before inviting users. Disable
   email link tracking so verification URLs are not rewritten. Never add
   SMTP credentials to Railway, Git, or web build arguments.
4. Choose the [direct database endpoint or port 5432 session pooler](https://supabase.com/docs/guides/database/connecting-to-postgres).
   Direct commonly needs IPv6; the session pooler is the IPv4-compatible
   fallback. Prefer `sslmode=verify-full` with the correct Supabase CA;
   `sslmode=require` encrypts but does not normally verify server identity.
   Use the trusted operator DSN only in a dedicated operator terminal:

   ```powershell
   .\.venv\Scripts\python.exe -m pip install -r requirements-ci.txt
   .\.venv\Scripts\python.exe -m pip install --no-build-isolation --no-deps -e .
   .\.venv\Scripts\python.exe -m datareel.api.migrate --check
   .\.venv\Scripts\python.exe -m datareel.api.migrate
   Remove-Item Env:PLOTIZE_MIGRATION_DATABASE_URL
   ```

   Set `PLOTIZE_MIGRATION_DATABASE_URL` using secure secret input first.
   In SQL, check `SELECT current_user, rolcreaterole, rolbypassrls, rolsuper
   FROM pg_roles WHERE rolname=current_user;`. Migrations 001–015 create
   tenant RLS, durable import/review state, leased queues and caps, usage,
   Stripe projections/inbox, design assets, catalog, and Pro research
   enforcement. They are checksum-tracked. Roles must be creatable; the
   SECURITY DEFINER migration owner must have BYPASSRLS or SUPERUSER
   (notably 004 and the billing chain). Managed Supabase support must be
   checked on the actual isolated project. If privileges are missing, stop;
   do not relax RLS or run app/worker processes as the operator.
5. In trusted `psql`, enable the narrow runtime roles and assign independent
   passwords interactively. Do not add role memberships.

   ```sql
   ALTER ROLE plotize_app LOGIN;
   ALTER ROLE plotize_worker LOGIN;
   ALTER ROLE plotize_billing LOGIN;
   \password plotize_app
   \password plotize_worker
   \password plotize_billing
   ```

   Store three independent TLS DSNs. Use `plotize_app`, `plotize_worker`,
   or `plotize_billing` for direct connections and append `.<project-ref>`
   to the username for the session pooler. Verify app ownership with two
   authenticated users; verify that workers cannot select or mutate project
   tables directly and can execute only their existing queue functions.
6. Create a **private** bucket named `plotize-private`, size limit at least
   the configured worker maximum (20 MiB in these templates); accept
   `application/octet-stream` for originals and artifact MIME types used
   by the backend, or leave the bucket's MIME allowlist empty. Run
   [the restrictive Storage policy](../deploy/private-storage-policies.sql)
   once in Dashboard SQL. Verify browser publishable/anon and signed-in JWTs
   cannot list, read, overwrite or delete bucket objects. API and render
   workers need the server-only Storage service-role credential described in
   [hosted storage](hosted-storage.md). This credential bypasses Storage RLS:
   use a dedicated staging project, never expose it to browsers/children,
   and do not use it as a tenant authorization mechanism.

## 3. Define Railway Services

Use the [Railway IaC workflow](https://docs.railway.com/infrastructure-as-code)
and [Dockerfile controls](https://docs.railway.com/builds/dockerfiles). The
repository's [staging graph](../.railway/railway.ts) uses `railway/iac`, not
Docker Compose or the deprecated per-service TOML/JSON mechanism.

1. Owner creates a Railway project and environment named exactly `staging`.
   From the approved checkout use `railway login`, `railway link`, and
   `railway environment staging`. With a CLI that supports IaC, run
   `railway config plan`, review the diff, and only then
   `railway config apply`. Do not apply a plan with unexpected deletions,
   resource adoptions, or public domains. Attaching source and domain is
   deliberate; the graph does not choose a GitHub organization or host name.
2. Attach the same private repository and audited `staging` branch to each
   service, root directory `/` (repository root), not the app subdirectory.
   Set `RAILWAY_DOCKERFILE_PATH` as below. Start commands run from the final
   image's working directory. Railway's [custom start command](https://docs.railway.com/deployments/start-command)
   replaces the image entrypoint, so both render lane commands explicitly
   include `tini` to forward signals and reap child processes.
   Keep one replica per service in
   [EU West Metal (Amsterdam)](https://docs.railway.com/deployments/regions).

   | Service | Dockerfile | Start command | Ingress/readiness | Provisional cap |
   | --- | --- | --- | --- | --- |
   | plotize-web | `apps/web/Dockerfile` | `node server.js` | Public HTTPS, `/api/ready` | 1 GiB / 1 vCPU |
   | plotize-api | `Dockerfile.api` | `python deploy/api-entrypoint.py` | Private `:8000`, `/v1/ready` | 2 GiB / 2 vCPU |
   | plotize-preview | `apps/renderer/Dockerfile` | `/usr/bin/tini -- python -m datareel.api.hosted_worker --lane preview` | None | 2 GiB / 2 vCPU |
   | plotize-export | `apps/renderer/Dockerfile` | `/usr/bin/tini -- python -m datareel.api.hosted_worker --lane export` | None | 4 GiB / 4 vCPU |
   | plotize-billing | `Dockerfile.api` | `python -m datareel.api.billing_worker run` | None | 512 MiB / 1 vCPU |

3. In **web only**, Settings > Networking > Public Networking > **Generate
   Domain**. Bind to the actual Railway `PORT` (web defaults to 3000;
   API explicitly uses port 8000). Clients use HTTPS at the public edge;
   the web server addresses FastAPI at
   `http://plotize-api.railway.internal:8000`. The API listens dual-stack
   with one IPv6 socket; the public web listens IPv4 on all interfaces.
   Test name resolution and web-to-API readiness within Railway; private DNS
   is runtime-only. On [legacy IPv6-only private networks](https://docs.railway.com/networking/private-networking/how-it-works)
   verify reachability over IPv6 as well as web ingress.
   Do not generate domains or TCP proxies for API or workers.
4. Use the per-service templates in [deploy/railway](../deploy/railway/).
   Set the same shared `PLOTIZE_RENDERER_VERSION` on API, preview and export
   (e.g. `plotize-stage-<git-sha>`); the app appends its renderer-layout
   version and workers claim only matching jobs. Keep all other values
   service-scoped. Only `NEXT_PUBLIC_SUPABASE_URL`,
   `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY` and `PLOTIZE_PUBLIC_URL` go into
   web build arguments. Do not copy whole local dotenv files.
   API holds checkout/signature/AI/Storage credentials; render lanes hold
   worker DB and Storage only; the reconciler holds billing DB and a
   separate Stripe read key. No service gets a migration DSN.
5. Use the exact web HTTPS origin for `PLOTIZE_PUBLIC_URL`,
   `PLOTIZE_APP_ORIGINS`, `PLOTIZE_AUTH_CALLBACK_ORIGINS` and
   `PLOTIZE_BILLING_RETURN_ORIGIN`. The server uses secure HttpOnly auth
   cookies and exact-origin checks for browser mutations. The edge must
   preserve the registered public `Host` header; forwarded host values
   never select a callback origin. Login, callback and
   JWT/ownership checks stay active behind the network. Staging robots and
   metadata block indexing but are not authenticators. Later, add a custom
   domain in Railway, use the DNS records Railway shows, wait for valid
   TLS, and update the origin allowlists, Site URL, Stripe URL, and
   canonical origin together. No domain is assumed or purchased.

## 4. Stripe Sandbox and Ship Order

1. Keep Sandbox Checkout, webhook ingress and rendering off initially.
   Render worker isolation must pass before starting lanes with secrets.
   Back up the target PostgreSQL and objects. Apply approved additive
   migrations manually. Deploy API first, then matching workers, then web.
   Use Dashboard **On Failure** restart for workers, limited to 3 retries;
   disable serverless sleep and autoscaling. Monitor logs rather than
   repeatedly restarting a service that is failing closed.
2. In one isolated Stripe Sandbox create the recurring EUR 19 monthly
   price, portal configuration, and keys described in
   [billing setup](billing.md#1-configure-your-stripe-sandbox). Register
   **Your account**, **Snapshot**, version `2026-09-30.endive`, and the
   [existing exact event list](billing.md#3-forward-webhooks-and-start-the-app-on-windows)
   at `https://<web-host>/v1/webhooks/stripe`. Only POST is accepted and
   forwarded, with exact bytes and signature, no session cookies, up to 256
   KiB. FastAPI verifies authenticity/mode and durably commits the inbox
   before acknowledgment. A failed transfer returns a non-success status;
   Stripe may retry. The Sandbox Dashboard destination secret, not the
   Stripe CLI secret, goes into the API.
   See [Stripe webhook documentation](https://docs.stripe.com/webhooks).
3. After the Sandbox settings are correct, set
   `UPDATE plotize.billing_authority SET mode='test' WHERE singleton;`
   as operator. Enable API and billing-worker `PLOTIZE_BILLING_ENABLED` and
   web `PLOTIZE_STRIPE_WEBHOOK_INGRESS`. Verify signed delivery (and
   duplicate delivery), reconciliation, Pro and Portal before inviting
   testers. Production remains live-only when billing is enabled and is
   not configured by this graph. Local Stripe CLI stays a separate workflow.
4. Railway's [public request limits](https://docs.railway.com/networking/public-networking/specs-and-limits)
   are a platform ceiling, not product limits. Keep proxy uploads limited to
   22 MiB envelope, API max 5 MiB/file and 20 MiB total, and the 300s proxy
   deadline. Exports are asynchronous. Verify multipart streaming,
   download streaming and MP4 `Range` / `206` / `416` over the real edge
   before acceptance. Do not expose private HTML as same-origin executable
   content; this app serves it as an attachment.

## 5. Worker Boundary, Cost and Operations

Run `python -m datareel.api.hosted_worker --check-sandbox` in the exact
candidate host/image without secrets. Hosted staging and production refuse
to claim jobs without a Linux Bubblewrap child with separate process/network
namespaces, only loopback, read-only code/system files, and private writable
scratch. The parent still needs network for Postgres/Storage; children have
minimal environment, no DB/Stripe/AI/Storage credentials, no remote assets.
Isolated MP4 jobs use Remotion's standard screenshot transport and disable
writes to the bundle cache. The newer shared-memory transport intermittently
lost its FFmpeg acknowledgment pipe under the container limits.
Use non-root UIDs, one process per lane, file-size ceiling and aggregate
scratch monitoring, job deadlines, lease fences, and process-tree cleanup.
The host must also enforce the stated CPU/RAM ceilings and a bounded writable
disk/tmpfs for aggregate scratch. Application polling plus per-file limits
is **not** a hard OS-level aggregate disk quota.

**Railway boundary:** Railway documents deployment resources and
[`/dev/shm` configuration](https://docs.railway.com/variables/reference), but
do not assume it lets non-root containers create these nested namespaces, or
supports a hard per-job tmpfs/disk quota, custom seccomp or network policy.
Keep hosted rendering disabled until those requirements are verified. If
the probe fails or hard scratch bounds cannot be enforced, run the two
worker lanes on a controlled Linux container host with the required scoped
namespace permissions, bounded scratch and disabled child egress. Keep the
same queue, worker DSN, private Storage and release identifier. Never
use a privileged worker, turn off sandboxing, or broaden DB permissions to
make it run. Verify resource controls separately on that host.

Set resource ceilings in each service's **Settings > Deploy**, Railway
workspace [usage alerts and hard limit](https://docs.railway.com/pricing/cost-control),
and one replica max; verify the selected plan permits all limits. Start with
an owner-approved spend threshold. Polling workers do not automatically sleep.
At [listed usage rates](https://docs.railway.com/pricing), an illustrative idle
total of 1.6 GB RAM and 0.1 vCPU averages about $18/month in metered resources
before applying plan inclusions; this is **not measured** for Plotize.
A 15-minute render averaging 2 vCPU and 2 GB adds about $0.02 in Railway
compute before idle costs, egress, storage, Supabase, licensing, and AI.
Track idle and active memory/CPU separately; measure p95 before accepting
the ceilings. Pause staging services when unused. The existing [usage
policies](entitlements.md) govern reservations and budgets. For emergency
suspension, set `ai_enabled=false, render_enabled=false` in
`plotize.usage_policy` as operator, disable the API's hosted-render switch,
and stop workers if necessary. Keep Stripe recovery/acceptance costs separate.

- Use web `/api/health` and API `/v1/health` for liveness, `/api/ready`
  and `/v1/ready` for deployment readiness. Readiness is status-only and
  checks the DB contract, not paid services. [Railway health checks](https://docs.railway.com/deployments/healthchecks)
  are deployment gates; set up ongoing external checks separately.
- In Railway logs look for `worker_heartbeat`, render attempt stage
  and elapsed duration, `billing_worker_heartbeat`, `billing_reconciled`,
  Storage failures and API request IDs. Correlate with browser export job
  references. Never attach credentials, raw requests, private charts,
  Stripe payloads, or database dumps to a support request.
- As operator, watch aggregate queue age and failures by release:

  ```sql
  SELECT renderer_version, status, count(*),
         max(now()-created_at) FILTER (WHERE status='queued') AS oldest_queued,
         round(avg(duration_seconds)::numeric, 2) AS mean_seconds
    FROM plotize.render_jobs GROUP BY renderer_version, status;
  SELECT count(*) AS pending, max(now()-received_at) AS oldest_pending
    FROM plotize.billing_inbox WHERE processed_at IS NULL;
  ```

## 6. Backups and Rollback

Pause new writes and consumers and let active jobs complete or leases expire
before a coordinated snapshot. Export owner-approved encrypted PostgreSQL
backups (metadata/revisions and relevant managed auth state), separately copy
private objects using trusted Storage tooling, and record a manifest of every
object key, byte size and SHA-256. [Supabase backups](https://supabase.com/docs/guides/platform/backups)
do not include Storage object bytes. Keep manifests/backups private and
separate from Railway builds and Git. Restore to a new isolated Supabase
project, match keys/hashes, reprovision runtime roles and credentials, check
RLS/tenant ownership and re-export without reusing live Stripe credentials.
No actual cloud restore was verified in Phase 10.

Keep the previous image digests/dependency manifests alongside the reviewed
release SHA. Pin the base images, npm lockfiles and Python constraints;
Debian security packages still resolve from the apt repository at build
time, so retain tested release images rather than rebuilding an old tag and
assuming it is byte-identical. To replace workers, stop admitting new jobs
for the old release; let that release's workers drain its queue while the
new workers claim only new-version jobs. If aborting, let the lease expire
or use the normal cancellation workflow, then confirm backlog and orphan
cleanup before retrying. Do not relabel old jobs as a new release. For
rollback, deploy matching known-good API, web and worker images/version
only after checking the newer additive database schema is compatible.
Never delete tables/objects or downgrade migrations as a rollback. Plan
credential rotation per service, including Stripe webhook overlap and
Supabase JWKS overlap; remove old credentials only after verification.

## 7. Local Verification

Use the repository root as the build context:

```powershell
docker compose config --quiet
docker build -f Dockerfile.api -t plotize-stage-api .
docker build -f apps/web/Dockerfile -t plotize-stage-web .
docker build -f apps/renderer/Dockerfile -t plotize-stage-renderer .
Get-Content -Raw deploy/linux-render-smoke.py | docker run --rm -i --network none --read-only --tmpfs /tmp:size=768m --shm-size 256m --cap-drop ALL --security-opt no-new-privileges:true --cpus 2 --memory 2g --pids-limit 256 -e HOME=/tmp -e MPLCONFIGDIR=/tmp/mpl plotize-stage-renderer python -
docker run --rm plotize-stage-renderer python -m datareel.api.hosted_worker --check-sandbox
```

The render smoke command verifies media, **not** the Railway worker isolation
boundary. Its outer container is offline and resource-limited; a separate
sandbox probe is mandatory on the target host. Default Docker Desktop
denied the nested-namespace probe, and the worker exited before using
storage or claiming work. Do not copy the default Docker Desktop result as
a claim about Railway. No online provider operation was performed.

All three production images built locally. The offline Linux renderer
produced all 12 artifacts: PNG, HTML and H.264 MP4 for line, bar race, pie
and donut. Each video was checked for 96 frames at 24 FPS and 480x854.
Local production containers passed the homepage, HTTP Range 206, private
API readiness on IPv4 and IPv6, HTTPS auth redirects behind a simulated
edge, staging signup denial, and noindex checks. That does not verify
real Railway ingress or email delivery.

The fresh local PostgreSQL 18 database accepted migrations 001–015.
With the patched Python pins, 1,077 Python tests passed (9 opt-in skips,
6 end-to-end tests excluded). The hosted PostgreSQL browser suite passed
all three scenarios. Ruff, renderer typecheck and 191 tests, web
typecheck, OpenAPI/TypeScript drift check, and local Railway graph
validation passed. The auth browser run passed 21/22; the one export
allowance UI failure passed on a focused rerun, as did the three staging
and webhook policy cases. The wider Chromium run passed 47/52; inspect
the remaining Design/Export checks before inviting testers: queued
cancellation progress, text debounce and draft flushing, hex input,
color-picker preview refresh, and an outdated background-image
expectation. The market demo and mobile marketing layouts passed.

Both npm lockfile audits and `pip-audit` for the pinned Python dependencies
returned no known vulnerabilities after the upgrades. Remotion packages
share one exact version; the narrow renderer-only `ws` override should be
removed when Remotion pins a patched release itself. Tracked worktree
files and reachable local history had no matches for the credential
patterns checked; it was not an exhaustive secret scan. Review base-image/OS
advisories and generate a release SBOM before cloud acceptance.

## 8. Online Acceptance and Phase 11

These are owner-run cloud checks, not local test results:

- Load HTTPS homepage, pricing and the anonymous demo on desktop and a
  representative 390px mobile viewport. Verify TLS, noindex and asset loads.
- Check direct signup rejection, approved invite/login/reset, unapproved
  account denial at API and web, and isolation between two approved users'
  revisions, jobs, previews, uploads and artifact/range downloads.
- Create/reopen projects across restarts. Exercise line, bar, pie and
  donut previews; PNG/HTML/MP4 output, Free watermark and Pro behavior.
  Simulate worker expiry/crash with test data; verify retry/lease fencing
  and separate preview responsiveness during export.
- Complete Stripe Sandbox Checkout; verify a signed durable event,
  duplicate doesn't double-apply, worker grants Pro, portal/cancellation
  reconciles, and bad signatures never enter the inbox.
- Verify public exposure only for web, credentials absent from bundles
  and logs, private DNS/IPv6, upload/range streaming, budgets/caps,
  worker sandbox and alerts. Restore one encrypted backup in a separate
  environment before relying on recovery.

Phase 11 measures workload, p95 render/queue latency, capacity and unit
economics, storage/egress, end-user acceptance and incident drills.
Public launch additionally needs the Phase 9 legal/privacy review,
approved media, commercial terms and licenses, live-billing approval
and separate production configuration.
