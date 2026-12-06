# Private Durable Imports (Phase 5)

The API reuses verified Principals and the Phase 4 PostgreSQL transactions.
Local SQLite/filesystem imports remain unchanged. This guide records Phase 5.
For opt-in hosted jobs, previews, workers and private video artifacts, also follow
[Phase 6 hosted rendering](hosted-rendering.md). Without that opt-in, rendering
still returns 503 rather than falling back to the local filesystem worker.

## Owner-Run Supabase Setup

No cloud resources or credentials were provisioned by this implementation.
Use an approved development project, not production, and take backups first.

1. In Supabase Dashboard Storage, create **plotize-private**. Keep Public OFF.
   Set a 20 MB bucket file limit. This bucket holds originals, never public assets.
   Uploads use application/octet-stream; do not configure CSV-only MIME restrictions
   that reject this safe download/upload type. API limits remain smaller per file.
2. In an operator terminal set `PLOTIZE_MIGRATION_DATABASE_URL` to the approved
   admin session-pooler DSN. Apply additive metadata migrations:

   ```powershell
   .\.venv\Scripts\python.exe -m datareel.api.migrate --check
   .\.venv\Scripts\python.exe -m datareel.api.migrate
   ```

   `002_private_imports.sql` creates owner-RLS import_sessions/uploaded_files;
   `003_review_drafts.sql` adds editable draft selections. Application queries
   still use plotize_app, never the administrator connection. Existing Phase 4
   migrations/checksums and portable projects are not rewritten.
3. Inspect existing Storage policies. In Dashboard SQL editor apply
   `deploy/private-storage-policies.sql` **once**. It adds a restrictive policy
   denying anon/authenticated operations on this bucket, even if a broad
   permissive policy exists. Other buckets are unaffected. Do not replace it
   with a permissive user-folder policy. Do not modify storage.objects directly.
4. Obtain the development project's **legacy service_role JWT** from API settings.
   Keep it server-only; this adapter uses the Storage REST API bearer contract.
   Do not substitute a database password, publishable key or browser access token.
   New-format secret-key compatibility has not been live-tested; use the documented
   legacy service_role JWT for this adapter.
5. Set only in the API's private environment:

   ```dotenv
   PLOTIZE_STORAGE_URL=https://<project-ref>.supabase.co
   PLOTIZE_STORAGE_SERVICE_KEY=<server-only-service-role-jwt>
   ```

   Keep the existing hosted auth and plotize_app PostgreSQL settings. Do not
   put the service key in NEXT_PUBLIC settings, web/renderer images, ProjectSpec,
   Git, command arguments or screenshots. Compose passes it to API only.
   Remove the admin migration DSN from the API runtime environment.
6. Restart the API and web normally. Missing storage config gives an actionable
   503 on hosted imports; it never falls back to public disk. Bucket privacy is
   checked before uploads/downloads/deletes. No bucket creation happens at startup.

Storage service_role bypasses Storage RLS: it is a trusted backend capability,
not a tenant credential. Every file/session lookup uses Principal-bound database
RLS before accessing objects. Only generated owner/session/file UUID keys enter
Storage. Original filenames are display metadata. A stolen service credential
or malicious project administrator is outside this isolation boundary.
See [Supabase Storage access control](https://supabase.com/docs/guides/storage/security/access-control).

## Workflow and Access

Hosted CSV/multiple CSV/table review returns `review_id`. The response, original
bytes, hashes and metadata persist independently of the API process. The browser
retains only a review locator in sessionStorage and reloads evidence through the
authenticated API. Valid draft selections save after a short idle delay.
Normal project import endpoints also retain originals. Existing parser and
transformation logic remains responsible for interpretation; files are not repaired.

- GET `/v1/import-reviews/{id}`: resume own nonexpired review.
- PUT `/{id}/selection`: body `{selection: {...}}`, validated editable draft.
- POST `/{id}/project`: confirm with `{selection: {...}}` using normal source
  creation handlers. Stable project identity prevents duplicate projects on retry.
  A different confirmation after the selection was committed returns 409.
- GET `/{id}/files`: owner-only metadata/opaque file IDs, no object keys.
- GET `/{id}/files/{file_id}/content`: bounded authenticated streaming, attachment,
  nosniff, sandbox and private/no-store. HTML is never executed on the app origin.
  Stream closure releases the object HTTP context; upstream timeout is bounded.
- DELETE `/{id}`: reject an uncommitted review.
- POST `/v1/import-reviews/cleanup`: explicitly remove at most 25 eligible own
  objects per call; repeat until removed=0. No bucket-wide listing/deletion.

No public or signed URLs are produced; signed-URL expiry tests are therefore
not applicable. Browser access to the Storage API must remain denied, including
list/overwrite/delete. API session/file IDs from another account return 404.
Paths, bucket names and owner IDs are never selected by request bodies.

Object writes have upsert=false. Staging metadata is committed before storage
upload, and ready metadata only after validated uploads finish. Crashes/failures
leave discoverable staging records, not invisible unmanaged keys. Downloads and
re-import verify byte count/SHA-256. A streaming checksum failure aborts the
response; it cannot retract bytes already sent. Consumers may verify the
X-Content-SHA256 header. Source filenames do not become storage keys.

## Verification With Two Accounts

1. Sign in as A, upload a CSV and stop on interpretation confirmation. Record its
   review ID from the API response. Reload or restart API; review should resume.
2. Change columns/unit, wait for draft save, reload and confirm. Creation should
   reuse the saved bytes without another upload. Repeating the confirmation with
   identical selections must return the same project ID.
3. In another browser sign in as B. Try A's review, files and download paths:
   all must return 404. B's own import must work normally.
4. Using B's access token (and separately the publishable/anon key), try direct
   Storage list/read/upload/overwrite/delete for A's known key in the development
   bucket. All must be denied. Do not disclose service credentials to this test.
5. Verify the bucket remains private and the original SHA-256 matches downloads.
   Confirm local/offline imports/exports and hosted render 503 behavior still hold.

Automated PostgreSQL tests use disposable loopback storage and an in-memory object
fixture. Transport tests use httpx mocks; no paid calls are made. The real Supabase
Storage policy/auth boundary is **not certified by these mocks**. Owner-run tests
above are required before public use. Normal workflow Playwright remains separate
from the PostgreSQL/auth smoke configuration.

```powershell
# Provision only the disposable local PostgreSQL fixture as in postgresql.md.
.\.venv\Scripts\python.exe tests/postgres_test_setup.py
.\.venv\Scripts\python.exe -m pytest -q -m 'not e2e'
.\.venv\Scripts\python.exe -m ruff check .
npm --prefix apps/web run api:check
npm --prefix apps/web run typecheck
npm --prefix apps/web run test:e2e
npm --prefix apps/web run test:postgres:e2e
```

## Retention, Backup and Limits

### Project background images and line series icons

Migration `012_design_images.sql` enables private background images in the
existing bucket. Design accepts PNG, JPEG, WebP, and GIF; animated inputs
use their first frame. The server checks the actual format, bounds direct
uploads to 5 MiB and decoding to 24 megapixels (8192 pixels per edge),
strips metadata, and normalizes to PNG within 1024 x 1024. The browser
tries resizing larger images locally before sending or retrying an upload.
The stored PNG
counts against the same storage quota as original imports. Project revisions
store only the asset ID, SHA-256, and presentation settings.

The worker may resolve only the image referenced by its currently leased
project revision. It verifies the content before passing it to a
credential-free renderer. No public bucket, signed browser URL, or additional
secret is required. Export files contain the rendered image intentionally.

Migration `013_series_icons.sql` extends the same lifecycle to per-series
line icons. Icons are saved under stable series IDs; changing display names
cannot switch an icon to a different series.

Removing or replacing an image preserves old revisions and their image
references. Images remain charged until project deletion and cleanup of
detached files. An interrupted upload is collected by the same expiry policy
as an abandoned import. Backups must include the private bucket and database
together (or the whole project directory in offline mode).

Unconfirmed reviews expire after 24 hours; rejected/expired unassociated files
are eligible for explicit bounded cleanup. Interrupted confirmations receive an
additional one-hour cleanup grace period. Completed originals remain associated
with their project. Project deletion detaches the association rather than losing
the cleanup record; expired detached objects are eligible for cleanup. Cleanup
uses row locking/SKIP LOCKED and idempotent deletion so partial failure can retry.
The HTTP cleanup route is owner-scoped; no administrator-wide sweep is exposed.

Back up PostgreSQL metadata **and bucket objects** together with checksums.
Database backups alone do not contain original bytes. Verify restores in a
separate development project. Preserve the private policy/service-secret boundary.
Do not roll back by dropping tables or moving files to a public bucket. Leave
additive migrations in place when rolling back app code. No legacy file adoption
or cloud file migration is automatic.

Remaining work/acceptance: live Supabase policy verification, full abuse/cancellation
and failure-injection coverage, multi-instance browser acceptance, operator-wide
retention tooling and account quotas. Draft restore currently restores primary
column/shape/unit choices; currency metadata/parser overrides need complete UI
restore coverage tests. Polymarket availability preview cache remains process-local;
it is not covered by the durable CSV/table review path. Phase 6 must implement
private artifacts and PostgreSQL-backed renderer jobs; do not enable the old
filesystem worker in hosted mode. This is not yet a public-launch certification.
