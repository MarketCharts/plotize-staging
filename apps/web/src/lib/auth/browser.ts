"use client";

import {createBrowserClient} from "@supabase/ssr";

/** Standard SSR cookie client, available for browser auth consumers. */
export function browserAuth() {
  const url = process.env.NEXT_PUBLIC_SUPABASE_URL;
  const key = process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY;
  if (!url || !key) throw new Error("Authentication is not configured");
  return createBrowserClient(url, key, {
    cookieOptions: {path: "/", sameSite: "lax", secure: typeof window !== "undefined" && window.location.protocol === "https:"},
  });
}
