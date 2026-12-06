# Hosted Project Storage (Phase 4)

Hosted mode uses PostgreSQL; explicit local mode still uses the existing SQLite
and filesystem repository. No SQLite database is automatically migrated or
claimed. ProjectSpec IDs, schema versions, settings, datasets and highlights
are unchanged. Ownership is metadata, never a field in portable ProjectSpec.

## Development Setup

### Safe Connection Diagnosis

The migration CLI reads `PLOTIZE_MIGRATION_DATABASE_URL` from **the same terminal**
where it runs. PowerShell environment assignments in another terminal are not
inherited. The CLI does not automatically load the root `.env` and never falls
back to the application DSN. To use an operator-owned environment file explicitly:

```powershell
.\.venv\Scripts\python.exe -m datareel.api.migrate --check --env-file .env
```

Without a file, after setting the variable in the current terminal:

```powershell
.\.venv\Scripts\python.exe -m datareel.api.migrate --check
```

`--check` resolves DNS, reports IPv4/IPv6 availability, opens a server-enforced
read-only connection, checks SSL and basic role/schema privileges. It does not
execute migration SQL, create objects, grant roles, or reset anything. A successful
connection check does **not** prove that every migration statement is permitted.
Process variables take precedence over an explicitly selected file, including an
explicitly empty variable. File values are not shell-expanded/interpolated.
Do not keep admin credentials in a runtime env file mounted into an API container.

Failures identify the stage and a sanitized category: configuration, DNS, network,
connection refused, timeout, SSL, authentication, permissions, schema conflict,
checksum mismatch or SQL error. SQLSTATE is included when available, but never
the provider exception body, host, DSN, password, SQL text or data values. You can
share this diagnostic output without posting your connection string.

Supabase direct endpoints ordinarily require IPv6 unless IPv4 support is enabled.
For an IPv4-only network use the **session pooler** connection copied from Dashboard
Connect (normally port 5432), including its supplied project-qualified username.
Do not just change the port/host of a direct URL or use the transaction pooler
as the migration default. Verify TLS and use the **database** password, not an
API/publishable/service-role key. See [Supabase connection guidance](https://supabase.com/docs/guides/database/connecting-to-postgres).

When `--check` succeeds and permissions/configuration have been reviewed, run the
normal migration command (optionally with the same explicit `--env-file`). It
retains the existing advisory lock, checksums and atomic commit/rollback. SQL files
are unchanged by the diagnostic update. Do not reset/drop objects or edit applied
migration checksums to bypass an error.

### Apply Migrations

First complete [Phase 3 authentication setup](authentication.md). Use an
approved **development** Supabase project and take a backup before migrations.
The code has been tested against disposable PostgreSQL 17, not your hosted
Supabase database. No cloud resource has been created or modified automatically.

Use Supabase Dashboard **Connect** to obtain a direct or session-pooler database
connection. Use the administrator connection only in an operator terminal.
Require TLS (`sslmode=require`) and use the Dashboard's actual hostname/port;
do not guess a pooler connection username. Custom-role pooler support depends
on the supplied connection configuration; use a direct connection when unsure.
Never use the browser publishable key or service-role API key as a DB password.

PowerShell, from the repository root (database passwords must be URL-encoded):

```powershell
.\.venv\Scripts\python.exe -m pip install -e '.[dev]'
$env:PLOTIZE_MIGRATION_DATABASE_URL = 'postgresql://postgres:<encoded-admin-password>@<dev-db-host>:5432/postgres?sslmode=require'
.\.venv\Scripts\python.exe -m datareel.api.migrate
psql "$env:PLOTIZE_MIGRATION_DATABASE_URL"
```

In that interactive `psql` session, provision the application's own login:

```sql
ALTER ROLE plotize_app LOGIN;
\password plotize_app
\q
```

`\password` prompts for the new password without putting it in command history.
The migration creates `plotize_app` with NOLOGIN initially and no elevated role
memberships. It does not alter Supabase's built-in roles, auth.users, public
tables, or storage buckets. Do not grant postgres/service_role/authenticated
membership to plotize_app. `profiles` records are created lazily from verified
JWT subjects, not from arbitrary browser user IDs or an auth.users trigger.

Remove administrator credentials from the normal runtime terminal:

```powershell
Remove-Item Env:PLOTIZE_MIGRATION_DATABASE_URL
```

Server-only root `.env` / API container configuration:

```dotenv
PLOTIZE_RUNTIME_MODE=hosted
PLOTIZE_AUTH_ISSUER=https://<project-ref>.supabase.co/auth/v1
PLOTIZE_AUTH_AUDIENCE=authenticated
PLOTIZE_AUTH_JWKS_URL=https://<project-ref>.supabase.co/auth/v1/.well-known/jwks.json
PLOTIZE_DATABASE_URL=postgresql://plotize_app:<encoded-app-password>@<dev-db-host>:5432/postgres?sslmode=require
PLOTIZE_DATABASE_POOL_SIZE=5
```

The example above uses a **direct** database host. For the shared **session
pooler**, the connection username must include your project reference:

```dotenv
PLOTIZE_DATABASE_URL=postgresql://plotize_app.<project-ref>:<encoded-app-password>@<exact-dashboard-pooler-host>:5432/postgres?sslmode=require
```

Use the password you set for `plotize_app`, not the postgres administrator
password. Retain the exact pooler host from Dashboard Connect. The suffix routes
the connection; PostgreSQL still sees `current_user = plotize_app`, as required
by the startup role check. A bare `plotize_app` username on the shared pooler
causes `ENOIDENTIFIER: no tenant identifier provided`, before role/RLS validation.
Likewise, the migration/admin pooler username is `postgres.<project-ref>`, not
bare `postgres`. Do not replace the application connection with the admin DSN.

Keep existing web auth settings in `apps/web/.env.local` (hosted mode, Supabase
public URL/publishable key, exact allowed origins and PLOTIZE_API_URL). Never
put database URLs/passwords in NEXT_PUBLIC variables or web build arguments.
The migration URL is not read by the API, passed by Compose, or sent to Next.js.
Normal API startup verifies that the database role is exactly plotize_app,
has no elevated flags/memberships, owns none of the project tables, and all
three tables have ENABLE + FORCE RLS. Missing/unsafe storage fails closed.

Start the API and web separately:

```powershell
.\.venv\Scripts\python.exe -m uvicorn datareel.api.app:create_app --factory --env-file .env --host 127.0.0.1 --port 8000
npm --prefix apps/web run dev -- --port 3000
```

For hosted Compose development, start **only** `api web` after supplying the
approved dev configuration: `docker compose up --build api web`. The existing
SQLite worker explicitly refuses hosted mode. Do not start it for hosted data.
Local Compose behavior remains unchanged. Do not expose this development stack
publicly; dependency/security, quotas, private artifacts and workers remain gates.

## Tables and Trust Boundary

- `plotize.profiles`: UUID user identity, no credentials/billing data.
- `plotize.projects`: stable project ID, immutable owner and creation date,
  current revision, title and timestamps.
- `plotize.project_revisions`: immutable JSONB snapshots, canonical SHA-256,
  composite project/owner foreign key. Current-revision FK is deferred so metadata
  and snapshot commit atomically. Parent deletion deliberately cascades revisions.
- `plotize.schema_migrations`: administrator-only version/checksum history.

Migration `001_projects.sql` is additive and transactionally applied under an
advisory lock. Changed applied migration checksums fail; there is no automated
destructive down migration. Failed migrations roll back. App startup never
executes DDL. Subsequent migrations must use new numbered files.

Every repository operation binds the verified Principal UUID with
`set_config('plotize.user_id', ..., true)` inside its SQL transaction. RLS and
explicit owner predicates independently scope reads/writes. The app role cannot
update owner columns, update/delete revision snapshots directly, change roles,
or disable RLS. Pooled connections use transaction-local identity, rollback,
and RESET ALL on return; prepared statements are disabled for pooler compatibility.
Changing custom context is a **trusted backend capability**: a compromised
database credential/server is not isolated by this RLS pattern. Never expose
raw SQL, credentials or arbitrary context-setting RPCs to clients. Administrators
remain trusted and can bypass RLS for operations/backup.

Updates lock the project row and compare expected_revision. A stale writer gets
409, a foreign/missing project gets 404, an unauthenticated request gets 401.
Snapshots are validated/checksummed on load. The SHA-256 covers PostgreSQL's
stored JSONB text using its built-in sha256 (no extension), not Python's numeric
spelling. JSONB preserves structured values, not original JSON whitespace or
numeric spellings such as negative zero/exponent notation. Original cell text
stays in Dataset raw cells. Future DB/model migrations need an explicit checksum
plan; legacy preflight's portable/file checksums are separate source baselines.

Routes now include GET `/v1/projects`, GET `/v1/projects/{id}`, PUT
`/v1/projects/{id}` (`expected_revision`, portable `project`), GET
`/v1/projects/{id}/revisions/{revision}`, DELETE `/v1/projects/{id}` with required
`expected_revision` query parameter. Existing import/editing routes use the same
repository. The Projects page lists, reopens and deletes current-user projects.
The current list is unpaginated; add limits/pagination before large public use.

## Artifacts and Jobs

Hosted project data is durable in JSONB, but original uploads are only staged
temporarily; durable originals/private objects are Phase 5. Hosted artifact lists
are empty. Guessed legacy job/artifact/download IDs return 404, never a local
filesystem lookup. Hosted PNG/HTML/MP4 job creation returns actionable 503 once
the project is exportable. Thus hosted chart/design previews are temporarily
unavailable, but editing/saving remains possible. No filesystem export runner
is constructed for the PostgreSQL path. Local/offline exports remain functional.
Do not treat this as finished hosted rendering; Phase 5-6 will replace these
explicit compatibility boundaries with private storage and durable workers.

## Legacy Preflight

Take a consistent backup of SQLite and its revision/artifact directories first.
Do not run adoption against an actively changing workspace. Create an explicit
operator-reviewed mapping (never assign projects to the first registered user):

```json
{"existing-project-id": "verified-owner-uuid"}
```

```powershell
.\.venv\Scripts\python.exe -m datareel.api.legacy_audit --root 'C:\path\to\backup' --owner-map owner-map.json
```

This is **dry-run only**. It opens SQLite with mode=ro, validates all numbered
revision files and ProjectSpec IDs, requires every owner assignment, rejects
conflicting existing owners, and reports raw-file and canonical SHA-256 hashes.
It checks the DB hash before/after and writes nothing. Existing SQLite contains
no historical snapshot checksums: this creates a baseline, not proof against
earlier tampering. There is intentionally no automated apply/adoption command;
review the manifest, backup and destination conflict/rollback policy first.

## Verification

Offline suites need no cloud credentials. Real DB tests require a disposable
loopback database, never a development/production user's database:

```powershell
docker run --detach --name plotize-phase4-test --publish 127.0.0.1:55432:5432 --tmpfs /var/lib/postgresql/data --env POSTGRES_DB=plotize_phase4_test --env POSTGRES_PASSWORD=phase4-disposable-test-only postgres:17
$env:PYTHONPATH='src'
$env:PLOTIZE_TEST_POSTGRES_ADMIN_URL='postgresql://postgres:phase4-disposable-test-only@127.0.0.1:55432/plotize_phase4_test'
$env:PLOTIZE_TEST_DATABASE_URL='postgresql://plotize_app:phase4-app-test-only@127.0.0.1:55432/plotize_phase4_test'
.\.venv\Scripts\python.exe tests/postgres_test_setup.py
.\.venv\Scripts\python.exe -m pytest -q -m 'not e2e'
.\.venv\Scripts\python.exe -m ruff check .
npm --prefix apps/web run api:check
npm --prefix apps/web run typecheck
npm --prefix apps/web run test:postgres:e2e
npm --prefix apps/web run test:auth:e2e
```

Test credentials above are intentionally disposable fixtures. CI provisions the
same PostgreSQL service and runs real RLS tests plus browser flows with mocked
Supabase protocol/JWKS; no paid external services. Integration tests skip when
the explicit test DB variable is absent. Browser tests preserve regular local
workflow tests in a separate command. Stop only the disposable container you
created afterward; retain production/local user data and backups.
If the disposable container already exists from this verification, use
`docker start plotize-phase4-test` instead of `docker run`, then rerun the test
bootstrap. Its tmpfs data is intentionally recreated when restarted.
