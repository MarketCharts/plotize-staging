import {createServerClient, type CookieOptions} from "@supabase/ssr";
import {NextRequest, NextResponse} from "next/server";
import {authConfig, allowedOrigin} from "./config";
import {stagingAllowsUser, stagingEnabled} from "./staging";

/** Per-request SDK instance; never share session state between users. */
export function requestAuth(request: NextRequest) {
  const {url, key} = authConfig();
  const origin = allowedOrigin(request);
  const deadline = AbortSignal.any([request.signal, AbortSignal.timeout(15_000)]);
  const pending = new Map<string, {value: string; options: CookieOptions}>();
  const client = createServerClient(url, key, {
    global: {fetch: (input, init) => fetch(input, {
      ...init, cache: "no-store", redirect: "error",
      signal: AbortSignal.any([deadline, AbortSignal.timeout(10_000), ...(init?.signal ? [init.signal] : [])]),
    })},
    cookieOptions: {
      path: "/", sameSite: "lax", secure: origin.startsWith("https:"),
      ...(stagingEnabled() ? {httpOnly: true} : {}),
    },
    cookies: {
      getAll: () => request.cookies.getAll(),
      setAll: (cookies) => {
        for (const {name, value, options} of cookies) {
          request.cookies.set(name, value);
          pending.set(name, {value, options});
        }
      },
    },
  });
  function apply(response: NextResponse) {
    for (const [name, {value, options}] of pending) response.cookies.set(name, value, options);
    response.headers.set("Cache-Control", "private, no-store");
    response.headers.set("Pragma", "no-cache");
    response.headers.set("Expires", "0");
    response.headers.set("Referrer-Policy", "no-referrer");
    response.headers.set("Vary", "Cookie, Authorization");
    return response;
  }
  async function verifiedSession() {
    // getSession alone trusts cookie data. getUser first verifies it remotely.
    const {data: {user}, error} = await client.auth.getUser();
    if (error && (!error.status || error.status >= 500)) throw new Error("Auth service unavailable");
    if (error || !user || !stagingAllowsUser(user.id)) return null;
    const {data: {session}, error: sessionError} = await client.auth.getSession();
    if (sessionError && (!sessionError.status || sessionError.status >= 500)) throw new Error("Auth service unavailable");
    if (sessionError || !session || session.user.id !== user.id) return null;
    return {user, accessToken: session.access_token};
  }
  return {client, apply, verifiedSession};
}
