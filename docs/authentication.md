# Plotize Authentication Setup

Phase 3 adds Supabase Auth to the existing Next.js/FastAPI ownership boundary.
It does not provision Supabase, migrate projects to PostgreSQL, add billing, or
make the application ready for public multi-user hosting. Tests use a local
Supabase protocol fixture; live email delivery requires your own configuration.

## 1. Supabase Dashboard

Use an approved development project. No service-role key, database password or
JWT signing secret belongs in the frontend or this configuration.

1. Copy the **Project URL** and **Publishable key** from the project's API
   settings. Use the current `sb_publishable_...` key, not `sb_secret_...`.
2. Enable the Email provider with email/password sign-in and **Confirm email**.
3. In Auth URL Configuration, set Site URL to `http://localhost:3000`.
   Allow these development redirect URLs:
   - `http://localhost:3000/auth/callback`
   - `http://localhost:3000/auth/callback?next=/import`
   - `http://localhost:3000/auth/callback?next=/dashboard`
   - `http://localhost:3000/auth/callback?next=/account`
   - `http://localhost:3000/auth/callback?next=/reset-password`
   Do not use a production wildcard or an unpurchased domain.
4. Use asymmetric JWT signing keys: ES256 (or RS256). Legacy HS256 signing is
   deliberately not supported. The public JWKS must expose the active key.
5. For verification links that also work on another device, set the **Confirm
   signup** email template link to:

   ```html
   <a href="{{ .SiteURL }}/auth/confirm?token_hash={{ .TokenHash }}&amp;type=email&amp;next=/import">Confirm email</a>
   ```

   That cross-device email template has a fixed destination. Replace
   `next=/import` with `next=/dashboard` to send every newly verified user to
   Dashboard instead. The normal PKCE callback retains the signup destination.

   Set the **Reset password** template link to:

   ```html
   <a href="{{ .SiteURL }}/auth/confirm?token_hash={{ .TokenHash }}&amp;type=recovery&amp;next=/reset-password">Reset password</a>
   ```

   The normal PKCE `/auth/callback?code=...` flow is also supported. It requires
   the same browser that initiated signup/recovery so the SDK can read its
   verifier cookie. Links are verified by Supabase, not locally trusted.
6. Check development email delivery/rate limits and configure SMTP before a
   real rollout. Advanced MFA, CAPTCHA and password reauthentication challenges
   do not yet have dedicated UI; enabling them requires the matching UI work.

See the official [SSR setup](https://supabase.com/docs/guides/auth/server-side/creating-a-client?queryGroups=framework&framework=nextjs),
[password flows](https://supabase.com/docs/guides/auth/passwords),
[redirect URL guide](https://supabase.com/docs/guides/auth/redirect-urls), and
[JWT guide](https://supabase.com/docs/guides/auth/jwts).

## 2. Backend: Root `.env`

Keep existing AI settings unchanged. Add these values to the ignored `.env` in
the repository root, replacing only the project placeholder:

```dotenv
PLOTIZE_RUNTIME_MODE=hosted
PLOTIZE_AUTH_ISSUER=https://YOUR_PROJECT.supabase.co/auth/v1
PLOTIZE_AUTH_AUDIENCE=authenticated
PLOTIZE_AUTH_JWKS_URL=https://YOUR_PROJECT.supabase.co/auth/v1/.well-known/jwks.json
PLOTIZE_AUTH_JWKS_CACHE_SECONDS=300
PLOTIZE_API_STORAGE_ROOT=plotize-api-storage
```

The separate storage root keeps authentication testing away from your existing
local projects. Those legacy files remain readable in local mode and are not
automatically assigned to the first signed-in user. Do not delete or move them.
No ownership adoption endpoint is included in Phase 3.

Install the added Python dependencies using the checked-in baseline and refresh
the editable install if the checkout moved:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-ci.txt
.\.venv\Scripts\python.exe -m pip install --no-build-isolation --no-deps -e .
.\.venv\Scripts\python.exe -m uvicorn datareel.api.app:create_app --factory --env-file .env --host 127.0.0.1 --port 8000
```

`--env-file .env` explicitly loads the root file. Python-dotenv is included for
this command. Hosted API startup rejects missing/invalid issuer, audience, JWKS
or cache configuration. Nothing falls back to local access after auth failure.

## 3. Frontend: `apps/web/.env.local`

Next.js does **not** use the repository-root `.env` for this app. Configure the
ignored `apps/web/.env.local` separately:

```dotenv
PLOTIZE_RUNTIME_MODE=hosted
PLOTIZE_API_URL=http://127.0.0.1:8000
NEXT_PUBLIC_SUPABASE_URL=https://YOUR_PROJECT.supabase.co
NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY=sb_publishable_YOUR_VALUE
PLOTIZE_APP_ORIGINS=http://localhost:3000
PLOTIZE_AUTH_CALLBACK_ORIGINS=http://localhost:3000
PLOTIZE_PROXY_MAX_REQUEST_BYTES=23068672
PLOTIZE_PROXY_TIMEOUT_SECONDS=300
```

Both API and web runtime modes must agree. `local` is intentionally an offline,
single-user mode, not a safe setting for an internet-facing API. Use only the
configured `localhost` origin, not an interchangeable `127.0.0.1` browser URL;
cookie hosts and callback allowlists are exact. HTTPS is required outside
explicit loopback development. No production domain is assumed.

In another terminal:

```powershell
npm --prefix apps/web ci
npm --prefix apps/web run dev -- --hostname 127.0.0.1 --port 3000
```

Open `http://localhost:3000/signup`. Verify email, then create a new test project.
Sign out under **Account**. Verify that `/projects` now redirects to login, then
sign in again and reopen the project's saved URL. Test **Forgot password?** and
the recovery email. No AI provider or billing account is required.

If an existing Docker stack already owns ports 3000/8000, these source changes
do not automatically update its images. Rebuild/restart that local stack after
configuration, or stop it yourself before using the source-server commands.
Do not mix a hosted-mode web server with an older anonymous/local API. Alternate
ports require matching app origins, callback URLs and Supabase redirect settings.

To return to offline mode, set **both** runtime modes to `local`, select the
original storage root and restart the processes. Do not use this as an auth
failure workaround on a hosted/public deployment.

## 4. Docker Configuration

Compose uses the root `.env` for both services, including the frontend settings
listed above. Publishable URL/key build arguments are public, not credentials;
rebuild the web image after changing `NEXT_PUBLIC_*` settings. Real secrets stay
out of images. Templates only were changed; no images/resources were deployed.

For a separate local auth experiment, choose a separate
`PLOTIZE_STORAGE_VOLUME=plotize-auth-storage` before starting Compose rather than
reusing an existing project volume. The worker remains a trusted raw-store
service, not an HTTP user. PostgreSQL/private storage are later migrations.

## 5. Security Behavior

- `@supabase/ssr` manages PKCE and session cookies. Per-request server clients
  call `getUser()` before using `getSession()` to forward a token. No unverified
  cookie user object or browser-supplied Authorization header grants access.
- Next's `proxy.ts` protects Import, Projects and Account before rendering.
  Server-rendered workflow navigation uses the same verified API path.
  Safe login destinations preserve internal paths, queries and workflow anchors.
- Both `/api/plotize` and `/api/datareel` share one bounded streaming proxy.
  Cookie-authenticated mutations require an exact same-origin Origin header.
  Upload limits also apply without Content-Length; timeouts/client aborts reach
  the upstream fetch. Downloads stream instead of buffering the entire video.
- Supabase cookies are host-only, SameSite=Lax and Secure on HTTPS. The standard
  browser/server SSR cookie mechanism is retained rather than creating another
  token store. They are not claimed to be HttpOnly browser-inaccessible cookies.
- FastAPI independently verifies signature, algorithm, issuer, audience,
  expiration, issued-at, UUID subject and authenticated role. It authenticates
  protected routes before parsing uploads. Principal comes only from `sub`.
- JWKS documents are limited to 64 KiB/16 keys with a 30-600s configured TTL.
  Unknown-key refreshes are rate bounded to one attempt per ten seconds. This
  may briefly reject a newly rotated key immediately after a refresh; retry
  after that interval. Failed/expired retrievals never use stale-key grace.
  Token-provided URLs and symmetric/unsigned tokens cannot select trust.
- Private responses are no-store. Callback query strings are excluded from
  Next's request log. Errors do not include tokens/provider response bodies.
  Hosted HTML artifacts download as attachments with sandbox headers instead
  of executing as documents on the authenticated app origin.
- Logout clears browser cookies and revokes the refresh session. A stateless
  JWT accepted directly by FastAPI can remain valid until expiry; choose an
  appropriate access-token lifetime. Immediate global revocation/account
  suspension for direct API calls needs an additional authoritative account
  check, not a claim that local JWT verification can revoke issued tokens.

Do not expose this stage publicly. Owner-scoped PostgreSQL/RLS, private object
storage, production worker hardening, quotas and launch gates remain incomplete.

## 6. Verification Commands

```powershell
.\.venv\Scripts\python.exe -m pytest -q -m "not e2e"
.\.venv\Scripts\python.exe -m ruff check .
npm --prefix apps/web run typecheck
npm --prefix apps/web run api:check
npm --prefix apps/web run build
npm --prefix apps/renderer run typecheck
npm --prefix apps/renderer test
npm --prefix apps/web run test:auth:e2e
npm --prefix apps/web run test:e2e
```

Auth smoke tests start a local Supabase **protocol fixture**, real hosted API
and Next server on isolated ports 8020/3120. They verify SDK flows against fake
users/mail, not a live Supabase tenant. No real authentication/AI credentials or
paid calls are used. Normal local workflow tests remain separate. If the moved
checkout's old virtualenv points to the previous path, refresh its editable
install first or set `PYTHONPATH` to this checkout's absolute `src` directory.
# Phase 4 storage update

Hosted mode additionally requires the PostgreSQL setup in
[postgresql.md](postgresql.md). Authentication settings alone no longer start a
normal hosted API. Local mode remains SQLite; injected fixture stores in auth
tests are trusted test dependencies, not a production fallback.

