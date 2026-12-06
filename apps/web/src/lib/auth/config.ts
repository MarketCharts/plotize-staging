export function hostedMode(): boolean {
  const mode = process.env.PLOTIZE_RUNTIME_MODE ?? process.env.DATAREEL_RUNTIME_MODE ?? "local";
  if (mode !== "local" && mode !== "hosted") throw new Error("Invalid runtime mode");
  if (process.env.PLOTIZE_API_ENVIRONMENT === "staging" && mode !== "hosted")
    throw new Error("Staging requires hosted mode");
  return mode === "hosted";
}

export function authConfig() {
  const url = process.env.NEXT_PUBLIC_SUPABASE_URL ?? "";
  const key = process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY ?? "";
  const origins = (process.env.PLOTIZE_APP_ORIGINS ?? "").split(",").map(s => s.trim()).filter(Boolean);
  const callbacks = (process.env.PLOTIZE_AUTH_CALLBACK_ORIGINS ?? "").split(",").map(s => s.trim()).filter(Boolean);
  const parsed = new URL(url);
  if (process.env.PLOTIZE_API_ENVIRONMENT === "staging" &&
      (parsed.protocol !== "https:" || origins.some(value => !value.startsWith("https:"))))
    throw new Error("Staging authentication requires HTTPS");
  if ((parsed.protocol !== "https:" && !(parsed.protocol === "http:" && ["localhost", "127.0.0.1"].includes(parsed.hostname))) || parsed.username || parsed.password || parsed.pathname !== "/" || parsed.search || parsed.hash) throw new Error("Invalid auth URL");
  if (!key.startsWith("sb_publishable_") || !origins.length || !callbacks.length) throw new Error("Authentication configuration is incomplete");
  for (const origin of [...origins, ...callbacks]) {
    const value = new URL(origin);
    if (value.origin !== origin || (value.protocol !== "https:" && !(value.protocol === "http:" && ["localhost", "127.0.0.1"].includes(value.hostname)))) throw new Error("Invalid application origin");
  }
  if (callbacks.some(origin => !origins.includes(origin))) throw new Error("Callback origin is not an application origin");
  return {url: parsed.origin, key, origins, callbacks};
}

export function safeDestination(value: string | null | undefined, fallback = "/import"): string {
  if (!value || value.length > 2048) return fallback;
  let decoded = value;
  try {
    for (let i = 0; i < 3; i++) {
      if (!decoded.startsWith("/") || decoded.startsWith("//") || /[\\\u0000-\u0020\u007f]/.test(decoded)) return fallback;
      const next = decodeURIComponent(decoded);
      if (next === decoded) break;
      decoded = next;
    }
    const url = new URL(decoded, "https://internal.invalid");
    if (url.origin !== "https://internal.invalid" || url.pathname.startsWith("/auth/")) return fallback;
    return url.pathname + url.search + url.hash;
  } catch { return fallback; }
}

function matchingOrigin(request: Request, allowed: string[]) {
  if (process.env.PLOTIZE_API_ENVIRONMENT === "staging") {
    // Standalone Next builds request.url from the listen address behind TLS.
    // Match the edge Host to an approved HTTPS origin, never X-Forwarded-Host.
    const host = request.headers.get("host")?.toLowerCase();
    return allowed.find(origin => new URL(origin).host === host);
  }
  const origin = new URL(request.url).origin;
  return allowed.includes(origin) ? origin : undefined;
}

export function allowedOrigin(request: Request, callback = false): string {
  const config = authConfig();
  const origin = matchingOrigin(request, callback ? config.callbacks : config.origins);
  if (!origin) throw new Error("Untrusted application origin");
  return origin;
}

export function mutationOriginAllowed(request: Request): boolean {
  const origin = request.headers.get("origin");
  return !!origin && origin === matchingOrigin(request, authConfig().origins)
    && request.headers.get("sec-fetch-site") !== "cross-site";
}
