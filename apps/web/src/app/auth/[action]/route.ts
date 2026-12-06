import {NextRequest, NextResponse} from "next/server";
import {allowedOrigin, hostedMode, mutationOriginAllowed, safeDestination} from "@/lib/auth/config";
import {requestAuth} from "@/lib/auth/server";
import {onboardingDestination} from "@/lib/public-templates";
import {stagingAllowsUser, stagingEnabled} from "@/lib/auth/staging";

export const runtime = "nodejs";

function problem(status: number, message: string) {
  return NextResponse.json({message}, {status, headers: {"Cache-Control": "private, no-store"}});
}

export async function POST(request: NextRequest, {params}: {params: Promise<{action: string}>}) {
  let auth: ReturnType<typeof requestAuth> | undefined;
  try {
    if (!hostedMode()) return problem(404, "Account sign-in is disabled in local mode.");
    if (!mutationOriginAllowed(request)) return problem(403, "Refresh this page and try again.");
    const {action} = await params;
    if (action === "signup" && stagingEnabled()) return problem(403, "Staging is invite-only.");
    if (!["login", "signup", "forgot-password", "reset-password", "logout"].includes(action)) return problem(404, "Unknown account action.");
    const bytes: Uint8Array[] = [];
    const reader = request.body?.getReader();
    let length = 0;
    if (reader) {
      while (true) {
        const {done, value} = await reader.read();
        if (done) break;
        length += value.byteLength;
        if (length > 8192) { await reader.cancel(); return problem(413, "This form is too large."); }
        bytes.push(value);
      }
    }
    const raw = Buffer.concat(bytes).toString("utf8");
    const body = raw ? JSON.parse(raw) : {};
    if (!body || typeof body !== "object" || Array.isArray(body)) return problem(422, "Check the form and try again.");
    const email = typeof body.email === "string" ? body.email.trim() : "";
    const password = typeof body.password === "string" ? body.password : "";
    if (["login", "signup", "forgot-password"].includes(action) && (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email) || email.length > 254)) return problem(422, "Enter a valid email address.");
    if (["login", "signup", "reset-password"].includes(action) && (!password || password.length > 128 || (action !== "login" && password.length < 8))) return problem(422, "Use a password with 8 to 128 characters.");
    const origin = allowedOrigin(request, true);
    auth = requestAuth(request);
    if (action === "logout") {
      const {error} = await auth.client.auth.signOut({scope: "local"});
      if (error) return auth.apply(problem(503, "Could not sign out. Please try again."));
      return auth.apply(NextResponse.json({redirect: "/login"}));
    }
    if (action === "reset-password") {
      if (!await auth.verifiedSession()) return auth.apply(problem(401, "Open the password reset link from your email first."));
      const {error} = await auth.client.auth.updateUser({password});
      if (error) return auth.apply(problem(422, "Could not update your password. Use a new password or request another link."));
      return auth.apply(NextResponse.json({redirect: "/account", message: "Password updated."}));
    }
    if (action === "forgot-password") {
      const {error} = await auth.client.auth.resetPasswordForEmail(email, {redirectTo: `${origin}/auth/callback?next=/reset-password`});
      if (error) return auth.apply(problem(503, "Could not send a reset link. Please try again shortly."));
      return auth.apply(NextResponse.json({message: "If an account exists, a reset link is on its way. Check your email."}));
    }
    if (action === "signup") {
      const next = safeDestination(typeof body.next === "string" ? body.next : null);
      const destination = onboardingDestination(next) ?? (["/dashboard", "/account"].includes(next) ? next : "/import");
      const callback = new URL("/auth/callback", origin);
      callback.searchParams.set("next", destination);
      const {error} = await auth.client.auth.signUp({email, password, options: {emailRedirectTo: callback.href}});
      if (error) return auth.apply(problem(422, "Could not create an account. Check your details or try signing in."));
      return auth.apply(NextResponse.json({message: "Check your email to verify your account, then return to Plotize."}));
    }
    const {data, error} = await auth.client.auth.signInWithPassword({email, password});
    if (error && (!error.status || error.status >= 500)) return auth.apply(problem(503, "Sign-in is temporarily unavailable. Please try again."));
    if (error) return auth.apply(problem(error.status === 429 ? 429 : 401, "Could not sign in. Check your email, password, and email verification."));
    if (data.user && !stagingAllowsUser(data.user.id)) {
      await auth.client.auth.signOut({scope: "local"});
      return auth.apply(problem(403, "This account is not approved for staging."));
    }
    return auth.apply(NextResponse.json({redirect: safeDestination(typeof body.next === "string" ? body.next : null)}));
  } catch (error) {
    const response = problem(error instanceof SyntaxError ? 422 : 503,
      error instanceof SyntaxError ? "Check the form and try again." : "Sign-in is temporarily unavailable. Please try again.");
    return auth ? auth.apply(response) : response;
  }
}

export async function GET(request: NextRequest, {params}: {params: Promise<{action: string}>}) {
  let auth: ReturnType<typeof requestAuth> | undefined;
  try {
    if (!hostedMode()) return problem(404, "Account sign-in is disabled in local mode.");
    const {action} = await params;
    if (!["callback", "confirm", "session"].includes(action)) return problem(405, "Use the account form to continue.");
    const origin = allowedOrigin(request, true);
    auth = requestAuth(request);
    if (action === "session") {
      const session = await auth.verifiedSession();
      return auth.apply(session ? NextResponse.json({user: {id: session.user.id, email: session.user.email}}) : problem(401, "Sign in to continue."));
    }
    const code = request.nextUrl.searchParams.get("code");
    const hash = request.nextUrl.searchParams.get("token_hash");
    const type = request.nextUrl.searchParams.get("type");
    const supportedType = type === "email" || type === "signup" || type === "recovery"
      || (type === "invite" && stagingEnabled());
    let success = false;
    if (action === "callback" && code && code.length < 4096) {
      const {error} = await auth.client.auth.exchangeCodeForSession(code);
      success = !error;
    } else if (action === "confirm" && hash && hash.length < 4096 && supportedType) {
      const {error} = await auth.client.auth.verifyOtp({token_hash: hash, type});
      success = !error;
    }
    if (success && stagingEnabled() && !await auth.verifiedSession()) {
      await auth.client.auth.signOut({scope: "local"});
      return auth.apply(problem(403, "This account is not approved for staging."));
    }
    if (!success) {
      const login = new URL("/login?notice=link-expired", origin);
      const onboarding = onboardingDestination(safeDestination(request.nextUrl.searchParams.get("next")));
      if (onboarding) login.searchParams.set("next", onboarding);
      return auth.apply(NextResponse.redirect(login));
    }
    const fallback = type === "recovery" || type === "invite" ? "/reset-password" : "/import";
    const destination = safeDestination(request.nextUrl.searchParams.get("next"), fallback);
    return auth.apply(NextResponse.redirect(new URL(destination, origin)));
  } catch {
    return auth ? auth.apply(problem(503, "This link could not be verified. Please try again.")) : problem(503, "Sign-in is temporarily unavailable.");
  }
}
