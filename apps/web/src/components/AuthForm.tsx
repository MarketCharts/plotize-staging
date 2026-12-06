"use client";

import Link from "next/link";
import {FormEvent, useEffect, useRef, useState} from "react";
import {LoadingStatus} from "@/components/LoadingStatus";

type Action = "login" | "signup" | "forgot-password" | "reset-password";
const labels: Record<Action, {title: string; action: string}> = {
  login: {title: "Welcome back", action: "Sign in"},
  signup: {title: "Create your Plotize account", action: "Create account"},
  "forgot-password": {title: "Reset your password", action: "Send reset link"},
  "reset-password": {title: "Choose a new password", action: "Save password"},
};

export function AuthForm({action, next = "/import", notice, inviteOnly = false}: {
  action: Action; next?: string; notice?: string; inviteOnly?: boolean;
}) {
  const [ready, setReady] = useState(false);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const pending = useRef(false);
  useEffect(() => {setReady(true);}, []);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (pending.current) return;
    pending.current = true; setBusy(true); setError(""); setMessage("");
    const form = new FormData(event.currentTarget);
    try {
      const response = await fetch(`/auth/${action}`, {
        method: "POST", headers: {"Content-Type": "application/json"},
        body: JSON.stringify({email: form.get("email"), password: form.get("password"),
          next: next.includes("#") ? next : next + window.location.hash}),
        signal: AbortSignal.timeout(20_000),
      });
      const result = await response.json();
      if (!response.ok) { setError(result.message ?? "Please try again."); return; }
      if (result.redirect) { window.location.assign(result.redirect); return; }
      setMessage(result.message);
    } catch { setError("Could not connect. Please try again."); }
    finally { pending.current = false; setBusy(false); }
  }
  return <section className="auth-page">
    <p className="eyebrow">Plotize account</p>
    <h1>{labels[action].title}</h1>
    {notice === "link-expired" && <p role="alert">This link has expired or was already used. Request a new one.</p>}
    <form method="post" onSubmit={submit} className="auth-form" aria-busy={busy || !ready}>
      {action !== "reset-password" && <label>Email<input type="email" name="email" autoComplete="email" required maxLength={254} disabled={!ready || busy} /></label>}
      {action !== "forgot-password" && <label>Password<input type="password" name="password" autoComplete={action === "login" ? "current-password" : "new-password"} required minLength={action === "login" ? 1 : 8} maxLength={128} disabled={!ready || busy} /></label>}
      {error && <p role="alert" className="error-message">{error}</p>}
      {message && <p role="status">{message}</p>}
      {busy && <LoadingStatus label="Please wait..." compact />}
      <button type="submit" className="primary-action" data-funnel-event={action === "signup" ? "signup_started" : undefined}
        disabled={!ready || busy}>{busy ? "Please wait..." : labels[action].action}</button>
    </form>
    <nav aria-label="Account options" className="auth-links">
      {action !== "login" && <Link href={action === "signup" ? `/login?next=${encodeURIComponent(next)}` : "/login"}>Sign in</Link>}
      {action === "login" && <>
        {!inviteOnly && <Link href={`/signup?next=${encodeURIComponent(next)}`}>Create an account</Link>}
        <Link href="/forgot-password">Forgot password?</Link>
      </>}
    </nav>
  </section>;
}
