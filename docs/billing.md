# Stripe Billing (Phase 8)

Stripe billing is opt-in for hosted Plotize. Free is EUR 0; the initial Pro
price is EUR 19/month through one allowlisted Stripe Price. No annual plan,
free trial, custom payment form, or live billing is enabled by this change.
Local/offline mode still works without Stripe credentials.

## 1. Configure your Stripe sandbox

1. Select a **sandbox**, not live mode, in Stripe Dashboard. In **Product
   catalog**, add **Plotize Pro** with a flat recurring **EUR 19.00 monthly**
   Price, quantity one. Do not add trials, annual prices or alternate currency
   prices. Copy the sandbox `price_...` ID. The API validates the fixed
   Price ID, currency, cent amount and recurrence before Checkout. To change the
   provisional price later, review the migration of existing subscriptions:
   a Price that is no longer allowlisted does not grant Pro.
2. In **Settings > Billing > Customer portal**, configure and save a sandbox
   portal configuration. Enable payment method updates, invoice history and
   cancellation (at period end is recommended). Leave price/quantity switching,
   pausing, coupons and unrelated options off. Use the fixed
   `bpc_...` configuration ID (for example, retrieve it with
   `stripe billing_portal configurations list --limit 10` in the same sandbox).
   See [Stripe's portal settings](https://docs.stripe.com/customer-management/configure-portal).
3. Copy a sandbox secret API key (or appropriately restricted key). API access
   needs customer creation, Price read, subscription list, Checkout create/read
   and Portal session create. The reconciler only needs subscription read;
   provision a separate restricted key where available. Do not put any key in
   Next.js variables, screenshots, Git, renderer configuration or client code.

## 2. Migrate the development database

Back up the approved **development** Supabase database. From the repository
root use the trusted operator TLS DSN in `PLOTIZE_MIGRATION_DATABASE_URL`.
The session pooler is appropriate for the IPv4-only Windows setup.

```powershell
.\.venv\Scripts\python.exe -m pip install -e '.[dev]'
.\.venv\Scripts\python.exe -m datareel.api.migrate --check
.\.venv\Scripts\python.exe -m datareel.api.migrate
```

Migration `010_stripe_billing.sql` creates separate-mode mappings, fenced
projection and event inbox. `011_billing_usage_windows.sql` connects the
projection to the existing entitlement resolver and ledger. No project data,
artifacts or historical charges are deleted. Apply with the same trusted
migration owner as Phase 7.

In an operator psql session, or using equivalent secure admin tooling:

```sql
ALTER ROLE plotize_billing LOGIN;
\password plotize_billing
UPDATE plotize.billing_authority SET mode='test' WHERE singleton;
```

`\password` is a psql command and prompts without recording the password in
shell history. Do not grant elevated memberships. Save a dedicated TLS
`plotize_billing.<project-ref>` DSN for the shared session pooler; direct
connections use `plotize_billing`. Keep the migration DSN out of both
runtime environments. Keep separate databases, Stripe accounts/sandboxes,
prices, signing secrets and credentials for test and live.

## 3. Forward webhooks and start the app on Windows

Use [Stripe CLI](https://docs.stripe.com/webhooks#test-webhook-endpoints) in
the sandbox in a separate terminal. Do not use `--live`.

```powershell
stripe login
stripe listen --events checkout.session.completed,checkout.session.async_payment_succeeded,checkout.session.async_payment_failed,customer.subscription.created,customer.subscription.updated,customer.subscription.deleted,customer.subscription.paused,customer.subscription.resumed,invoice.paid,invoice.payment_failed --forward-to http://127.0.0.1:8000/v1/webhooks/stripe
```

Use the CLI listener's `whsec_...`, not a Dashboard endpoint secret. The
direct endpoint is `POST /v1/webhooks/stripe` on **FastAPI**, not Next's
`/api/plotize` proxy. For any future deployed endpoint, register the exact
event list above from **Workbench > Webhooks > Create event destination**,
select **Your account**, **Snapshot** payload, and pin **2026-09-30.endive**.
Use HTTPS; expose only the necessary API ingress. SDK `stripe==16.0.1` and
the outgoing API version are pinned independently of account defaults.

Add to your existing server-only API `.env`:

```dotenv
PLOTIZE_RUNTIME_MODE=hosted
PLOTIZE_API_ENVIRONMENT=development
PLOTIZE_BILLING_ENABLED=true
PLOTIZE_BILLING_MODE=test
PLOTIZE_BILLING_RETURN_ORIGIN=http://localhost:3000
PLOTIZE_STRIPE_SECRET_KEY=<sandbox-key>
PLOTIZE_STRIPE_WEBHOOK_SECRET=<CLI-signing-secret>
PLOTIZE_STRIPE_PRO_PRICE_ID=<sandbox-monthly-eur-price>
PLOTIZE_STRIPE_PORTAL_CONFIG_ID=<sandbox-portal-config>
PLOTIZE_STRIPE_PRO_MONTHLY_CENTS=1900
```

Keep your existing hosted auth, Storage, and application DB settings. The
return origin is fixed by trusted config, never the request's host, origin,
query or body. Use the same exact origin in the web auth config. Test mode
accepts HTTP only on loopback; future live mode requires HTTPS.

Put the matching hosted mode, API environment, billing switch/mode, price ID,
price amount and Stripe read credential in a separate ignored
`.env.billing-worker`. Add `PLOTIZE_BILLING_DATABASE_URL=<dedicated TLS DSN>`
there. This worker does **not** need the webhook secret, portal config, auth
signing keys, AI keys or Storage keys.

```powershell
# API terminal
.\.venv\Scripts\python.exe -m uvicorn datareel.api.app:create_app --factory --env-file .env --host 127.0.0.1 --port 8000
# Reconciliation terminal
.\.venv\Scripts\python.exe -m datareel.api.billing_worker run --env-file .env.billing-worker
# Web terminal
npm --prefix apps/web run dev -- --port 3000
```

The Stripe worker does not run the rendering queue; keep Phase 6 render
workers running if you also want hosted preview/export. Compose includes the
opt-in `hosted-billing` profile for the reconciler. In sandbox Compose use
`PLOTIZE_API_ENVIRONMENT=development`; the normal production default rejects
sandbox authority. Run the API, web and billing services explicitly when
testing that profile. Use a dedicated worker-only secret set for production.

## 4. Verify sandbox Checkout and renewals

1. Sign in at http://localhost:3000 and open **Account**. Use **Upgrade to Pro**.
   Complete Stripe Checkout with test card **4242 4242 4242 4242**, a future
   expiry and any valid-format CVC. Never use real card details for tests.
   See [Stripe test cards](https://docs.stripe.com/testing).
2. Confirm that the return page first shows pending if the worker hasn't
   reconciled yet. The signed event returns 204 after PostgreSQL commit.
   After reconciliation the server reports Pro and a verified period end.
   Visiting `/account?billing=success` without payment must not grant access.
   Test leaving Checkout and confirm no plan change; an open session can be
   resumed without creating a second subscription.
3. Open **Manage subscription**. Check payment methods, invoices, and return
   to Account. Schedule cancellation; Pro must remain until the verified paid
   end. To test immediate cancellation, cancel the sandbox subscription in
   Dashboard. After reconciliation, Account must return to Free and existing
   projects/artifacts must remain accessible.
4. For renewal/failure, use [Stripe subscription simulations](https://docs.stripe.com/billing/testing/test-clocks/simulate-subscriptions)
   and [Billing test cards](https://docs.stripe.com/billing/testing). Test
   a successful renewal, then a renewal with a payment method that attaches
   but declines on charge. Verify `active` / `past_due` and invoice events in
   Dashboard. Replace the payment method and retry the invoice to recover.
   When using a test clock for end-to-end entitlements, use a dedicated sandbox
   customer mapped to a test user by a trusted operator and start the clock far
   enough in the past that the simulated renewal boundary does not exceed real
   UTC. Plotize intentionally won't grant entitlement for a future paid start.
   Stripe CLI synthetic invoice events alone usually reference an unmapped
   customer; they verify delivery, not entitlement changes.

## Policy and recovery

If Checkout returns 503, look for the backend's `billing_operation_failed`
record. It reports the failing stage, a category and, when supplied, Stripe's
error code and HTTP status. It does not log credentials or raw provider messages.
For a Price lookup, use the actual allowlisted Price ID in the same Sandbox;
`price_YOUR_ID` in examples is only a placeholder.

- Billing authority lives in the database. In `off` (development only),
  Phase 7 manual plans still work. In `test` or `live`, manual plan assignments
  and manual billing dates are ignored. Suspension remains independent; a
  successful payment cannot change it. Hosted production startup requires
  `live` authority even when billing endpoints are disabled.
- Exactly one eligible subscription is required: current, active, not paused,
  auto-collected, one monthly EUR item matching the config. A scheduled cancel
  retains access to its effective end. Past due, unpaid, incomplete, trialing,
  paused, canceled, unexpected prices or duplicate active subscriptions do not
  grant access. Operator review is needed for unexpected subscriptions.
- Free uses UTC calendar months; Pro uses Stripe's verified item period.
  Existing settled and reserved entries from overlapping original periods
  count toward the current window, at most once per entry. This conservative
  rule prevents upgrades, downgrades or resubscriptions from resetting quotas.
  At an ordinary non-overlapping renewal the previous paid-period usage
  drops out; carryover from another still-overlapping window can remain.
  Cancellations/failures still release reserved units under Phase 7 rules.
  Original reservations are never moved or copied. UTC spend budgets don't
  change. New work uses the effective plan; accepted jobs and saved data stay.
- The worker re-reads current Stripe state, ignores event payloads as state,
  and checks history every 30 minutes or at the known period end. Failures
  back off up to an hour; event arrival can wake a retry. A projection expires
  at the paid end or after 24 hours without successful verification, whichever
  comes first. No outages grant new Pro or extend access indefinitely.
- Deliveries are signature-checked against their exact raw bytes with a 256 KiB
  limit and five-minute timestamp tolerance. The inbox stores only event ID,
  type, customer ID, mode and processing metadata. It is not a log of payment
  or event payloads. Unknown customers are not adopted automatically.
- A 60-minute Checkout slot and durable idempotency key prevent concurrent
  sessions. If a Stripe Customer create is ambiguous and remains unbound
  beyond the key safety window, review the customer in Dashboard instead of
  issuing a fresh create. Resuming the same Checkout does not activate Pro.

```powershell
.\.venv\Scripts\python.exe -m datareel.api.billing_worker failed --limit 25 --env-file .env.billing-worker
.\.venv\Scripts\python.exe -m datareel.api.billing_worker reconcile --limit 25 --env-file .env.billing-worker
.\.venv\Scripts\python.exe -m datareel.api.billing_worker reconcile --owner '<Supabase-user-UUID>' --env-file .env.billing-worker
```

Batch reconciliation processes due accounts only; owner reconciliation can
force a fresh lookup if no other worker holds that owner's lease. Replaying
events doesn't fabricate a new subscription. Keep the worker running to
process queued work, and monitor pending events, failed attempts and stale
projections. Do not delete mappings or reset rows to silence errors.

## Rotation and launch gates

Rotate API keys per process in the matching Stripe environment. For webhook
rotation use Stripe's signing-secret overlap, update the API secret and verify
delivery before retiring the previous secret. A new local CLI secret may need
an API restart. Never switch a sandbox database or keys to live in place.
To temporarily disable new Checkout/Portal and webhook intake, set
`PLOTIZE_BILLING_ENABLED=false`; don't switch authority to `off` to bypass
Stripe. Restore operation and run reconciliation before projections expire.
Existing Stripe subscriptions aren't cancelled by disabling Plotize endpoints.

Before live activation, review tax/VAT calculation and EUR price display,
merchant activation, invoicing/legal terms/refunds, dunning and support,
retention and alerting, restricted credentials, production ingress and backup
restore. There is no tax automation in this milestone. Live and Sandbox
acceptance are operator-run; the automated suite uses mocked Stripe API results
and real signature verification with disposable PostgreSQL.
