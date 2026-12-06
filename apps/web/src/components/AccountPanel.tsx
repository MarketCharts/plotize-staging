"use client";

import {useEffect, useRef, useState} from "react";
import Link from "next/link";
import {apiClient} from "@/lib/api/client";
import {useAccountUsage} from "@/lib/api/usage";
import {marketingCopy} from "@/lib/marketing";
import type {components} from "@/lib/api/schema";

const allowances = [
  ["projects", "Saved projects"], ["storage", "Private storage"],
  ["mp4", "MP4 exports"], ["png", "PNG renders"], ["html", "HTML exports"],
  ["ai_title", "AI titles"], ["ai_research", "AI research"],
] as const;

export function AccountPanel() {
  const [billing, setBilling] = useState<components["schemas"]["BillingStatus"]>();
  const [billingReturn, setBillingReturn] = useState("");
  const [billingError, setBillingError] = useState("");
  const [billingBusy, setBillingBusy] = useState(false);
  const [refresh, setRefresh] = useState(0);
  const {usage, failed} = useAccountUsage(refresh);
  const billingPending = useRef(false);
  const [email, setEmail] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const pending = useRef(false);
  useEffect(() => {
    const controller = new AbortController();
    fetch("/auth/session", {cache: "no-store", signal: controller.signal}).then(async response => {
      if (!response.ok) throw new Error("session");
      setEmail((await response.json()).user.email ?? "Signed in");
    }).catch(() => { if (!controller.signal.aborted) setError("Could not load your account. Refresh to try again."); });
    return () => controller.abort();
  }, []);
  useEffect(() => {
    const query = new URLSearchParams(window.location.search).get("billing") ?? "";
    setBillingReturn(query);
    const controller = new AbortController();
    let timer: number | undefined;
    async function reload(attempt = 0) {
      try {
        const response = await apiClient.GET("/v1/billing", {signal: controller.signal});
        if (controller.signal.aborted) return;
        if (!response.data) throw new Error("billing");
        setBilling(response.data);
        setBillingError("");
        if (response.data.enabled) setRefresh(current => current + 1);
      } catch {
        if (controller.signal.aborted) return;
        setBillingError("Could not refresh billing. Reload to try again.");
      }
      if ((query === "success" || query === "portal") && attempt < 7) {
        timer = window.setTimeout(() => void reload(attempt + 1), 3000);
      }
    }
    void reload();
    return () => { controller.abort(); window.clearTimeout(timer); };
  }, []);
  async function startBilling(action: "checkout" | "portal") {
    if (billingPending.current) return;
    billingPending.current = true;
    setBillingBusy(true); setBillingError("");
    try {
      const result = await apiClient.POST(
        action === "checkout" ? "/v1/billing/checkout" : "/v1/billing/portal",
        {signal: AbortSignal.timeout(120_000)},
      );
      if (!result.data) {
        const problem = result.error as {detail?: string} | undefined;
        setBillingError(typeof problem?.detail === "string"
          ? problem.detail : "Could not open billing. Please try again.");
        return;
      }
      window.location.assign(result.data.url);
    } catch {
      setBillingError("Could not open billing. Please try again.");
    } finally {
      setBillingBusy(false);
      billingPending.current = false;
    }
  }
  async function logout() {
    if (pending.current) return;
    pending.current = true;
    setBusy(true); setError("");
    try {
      const result = await fetch("/auth/logout", {method: "POST", signal: AbortSignal.timeout(20_000)});
      if (!result.ok) throw new Error("logout");
      window.location.assign("/login");
    } catch { setError("Could not sign out. Please try again."); }
    finally { pending.current = false; setBusy(false); }
  }
  return <section className="auth-page account-page"><p className="eyebrow">Workspace / Account</p><h1>Your account</h1>
    <p aria-live="polite">{email || "Loading account..."}</p>
    {failed && <p role="status">Plan usage could not be loaded. Refresh to try again.</p>}
    {billing?.enabled && <section className="account-section" aria-label="Subscription">
      <h2>Subscription</h2>
      {billingReturn === "cancelled" && <p role="status">Checkout cancelled. Your plan has not changed.</p>}
      {billingReturn === "success" && usage?.plan !== "pro"
        && <p role="status">Waiting for payment confirmation. Your plan will update after Stripe verifies the subscription.</p>}
      {billingReturn === "success" && usage?.plan === "pro"
        && <p role="status">Pro is active.</p>}
      <p>Status: {billing.stale ? "Awaiting verification" : ({
        none: "No subscription", active: "Active", canceled: "Cancelled",
        past_due: "Payment past due", incomplete: "Payment pending",
        incomplete_expired: "Checkout expired", paused: "Paused",
        unpaid: "Unpaid", trialing: "Trial", unexpected: "Needs review",
      } as Record<string, string>)[billing.status] ?? "Needs review"}</p>
      {billing.period_end && !billing.stale && <p>
        {billing.cancel_at_end ? "Ends" : billing.status === "active" ? "Next billing" : "Last known period end"}{" "}
        {new Intl.DateTimeFormat(undefined, {dateStyle: "medium", timeZone: "UTC"}).format(new Date(billing.period_end))} (UTC)
      </p>}
      <div className="auth-links">
        {usage?.plan === "free" && !usage.suspended && billing.monthly_cents != null
          && <button className="primary-action" disabled={billingBusy} onClick={() => void startBilling("checkout")}>
            {marketingCopy.upgradeAction} · {new Intl.NumberFormat(undefined, {style: "currency", currency: "EUR"}).format(billing.monthly_cents / 100)}/month
          </button>}
        {billing.mapped && <button className="secondary-action" disabled={billingBusy} onClick={() => void startBilling("portal")}>Manage subscription</button>}
      </div>
      {billingBusy && <p role="status">Opening Stripe…</p>}
    </section>}
    {billing?.enabled === false && <p role="status">Billing is unavailable in this environment.</p>}
    {billingError && <p role="alert">{billingError}</p>}
    {usage && <section className="account-section" aria-label="Plan and usage">
      <h2>{usage.plan === "pro" ? "Pro" : "Free"} plan</h2>
      {usage.suspended && <p role="status">Account suspended. Your saved data is still available.</p>}
      <p>Monthly allowances reset {new Intl.DateTimeFormat(undefined, {dateStyle: "medium", timeZone: "UTC"}).format(new Date(usage.reset_at))} (UTC).</p>
      <dl className="account-usage">{allowances.map(([key, label]) => {
        const item = usage.usage[key];
        if (!item) return null;
        const amount = (n: number) => key === "storage" ? `${(n / 1_000_000).toLocaleString(undefined, {maximumFractionDigits: 1})} MB` : n;
        return <div key={key}>
          <dt id={`allowance-${key}`}>{label}</dt>
          <dd><span>{amount(item.remaining)} available of {amount(item.limit)}{item.reserved > 0 ? ` (${amount(item.reserved)} reserved)` : ""}</span>
            <small className="allowance-consumed">{amount(item.consumed)} used</small></dd>
          {item.limit > 0 ? <dd className="account-meter">
            <meter aria-labelledby={`allowance-${key}`} min={0} max={item.limit}
              value={Math.min(item.limit, item.consumed + item.reserved)} />
          </dd> : null}
        </div>;
      })}</dl>
    </section>}
    {error && <p role="alert">{error}</p>}
    <div className="auth-links"><Link href="/forgot-password">Change password</Link>
      <button className="secondary-action" onClick={logout} disabled={busy}>{busy ? "Signing out..." : "Sign out"}</button></div>
  </section>;
}
