import {expect, test} from "@playwright/test";
import {NextRequest} from "next/server";
import {allowedOrigin, authConfig, mutationOriginAllowed, safeDestination} from "../src/lib/auth/config";
import {proxyApi} from "../src/lib/api/proxy";
import {funnelEvents, readCampaignAttribution} from "../src/lib/funnel";
import {stagingAllowsUser} from "../src/lib/auth/staging";
import {OPTIONS as webhookOptions, POST as stripeWebhook} from "../src/app/v1/webhooks/stripe/route";

test("staging membership fails closed and uses the verified UUID", () => {
  const previous = {...process.env};
  try {
    process.env.PLOTIZE_API_ENVIRONMENT = "staging";
    process.env.PLOTIZE_STAGING_USER_IDS = "";
    expect(() => stagingAllowsUser("anything")).toThrow();
    const approved = "123e4567-e89b-12d3-a456-426614174000";
    process.env.PLOTIZE_STAGING_USER_IDS = ` ${approved.toUpperCase()} `;
    expect(stagingAllowsUser(approved)).toBe(true);
    expect(stagingAllowsUser("unapproved")).toBe(false);
  } finally {process.env = previous;}
});

test("staging chooses its HTTPS allowlist behind a standalone bind address", () => {
  const previous = {...process.env};
  try {
    const stage = "https://stage.example.test";
    Object.assign(process.env, {
      PLOTIZE_API_ENVIRONMENT: "staging",
      NEXT_PUBLIC_SUPABASE_URL: "https://fixture.supabase.co",
      NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY: "sb_publishable_test",
      PLOTIZE_APP_ORIGINS: stage, PLOTIZE_AUTH_CALLBACK_ORIGINS: stage,
    });
    const behindEdge = new Request("https://0.0.0.0:3085/auth/confirm", {
      headers: {Host: "stage.example.test", Origin: stage, "X-Forwarded-Host": "not-approved.test"},
    });
    expect(allowedOrigin(behindEdge, true)).toBe(stage);
    expect(mutationOriginAllowed(behindEdge)).toBe(true);
    const spoofed = new Request("https://0.0.0.0:3085/auth/confirm", {
      headers: {Host: "not-approved.test", Origin: stage, "X-Forwarded-Host": "stage.example.test"},
    });
    expect(() => allowedOrigin(spoofed, true)).toThrow();
    expect(mutationOriginAllowed(spoofed)).toBe(false);
  } finally {process.env = previous;}
});

test("Stripe ingress preserves signed bytes and waits for the private inbox response", async () => {
  const previous = {...process.env};
  const originalFetch = globalThis.fetch;
  const endpoint = "https://stage.example.test/v1/webhooks/stripe";
  const payload = '{ "data": "caf\u00e9" }\r\n';
  const headers = {"Content-Type": "application/json", "Stripe-Signature": "t=42,v1=fixture",
    Cookie: "must-not-forward", Authorization: "must-not-forward"};
  try {
    Object.assign(process.env, {PLOTIZE_RUNTIME_MODE: "hosted",
      PLOTIZE_API_URL: "http://plotize-api.railway.internal:8000",
      PLOTIZE_STRIPE_WEBHOOK_INGRESS: "true"});
    let responseStatus = 503;
    let calls = 0;
    globalThis.fetch = async (target, options) => {
      calls++;
      expect(target).toBe("http://plotize-api.railway.internal:8000/v1/webhooks/stripe");
      expect(options?.redirect).toBe("error");
      expect(new Headers(options?.headers).get("stripe-signature")).toBe(headers["Stripe-Signature"]);
      expect(new Headers(options?.headers).has("cookie")).toBe(false);
      expect(new Headers(options?.headers).has("authorization")).toBe(false);
      expect(Buffer.from(options?.body as Buffer).toString("utf8")).toBe(payload);
      return new Response(null, {status: responseStatus});
    };
    const post = () => stripeWebhook(new Request(endpoint, {method: "POST", headers, body: payload}));
    expect((await post()).status).toBe(503);
    responseStatus = 204;
    expect((await post()).status).toBe(204);
    const stream = new ReadableStream({start(controller) {
      controller.enqueue(new Uint8Array(256 * 1024 + 1));
      controller.close();
    }});
    const tooBig = {method: "POST", headers, body: stream, duplex: "half" as const};
    expect((await stripeWebhook(new Request(endpoint, tooBig))).status).toBe(413);
    expect(webhookOptions().status).toBe(405);
    process.env.PLOTIZE_STRIPE_WEBHOOK_INGRESS = "false";
    expect((await post()).status).toBe(404);
    expect(calls).toBe(2);
  } finally {globalThis.fetch = originalFetch; process.env = previous;}
});

test("redirect policy rejects external, encoded and control-character destinations", () => {
  for (const value of ["https://evil.test", "//evil.test", "/\\evil.test", "/%5cevil.test", "/%252f%252fevil.test", "/\nevil", "/auth/logout", "%2fprojects"]) {
    expect(safeDestination(value)).toBe("/import");
  }
  expect(safeDestination("/projects/project-1/chart?tab=design")).toBe("/projects/project-1/chart?tab=design");
  expect(safeDestination("/projects/project-1/design#export")).toBe("/projects/project-1/design#export");
});

test("origin policy is exact, and incomplete hosted config cannot pass", () => {
  const previous = {...process.env};
  try {
    Object.assign(process.env, {NEXT_PUBLIC_SUPABASE_URL: "https://fixture.supabase.co",
      NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY: "sb_publishable_test",
      PLOTIZE_APP_ORIGINS: "https://app.example.test,https://other.example.test",
      PLOTIZE_AUTH_CALLBACK_ORIGINS: "https://app.example.test"});
    expect(mutationOriginAllowed(new Request("https://app.example.test/action", {headers: {Origin: "https://app.example.test"}}))).toBe(true);
    for (const origin of ["https://app.example.test.evil.test", "null", "https://other.example.test"]) {
      expect(mutationOriginAllowed(new Request("https://app.example.test/action", {headers: {Origin: origin}}))).toBe(false);
    }
    expect(mutationOriginAllowed(new Request("https://app.example.test/action"))).toBe(false);
    process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY = "sb_secret_should_never_be_public";
    expect(() => authConfig()).toThrow();
    process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY = "";
    expect(() => authConfig()).toThrow();
  } finally { process.env = previous; }
});

test("streamed body limit is enforced without Content-Length", async () => {
  const previous = {...process.env};
  const originalFetch = globalThis.fetch;
  let consumed = 0;
  try {
    process.env.PLOTIZE_RUNTIME_MODE = "local";
    process.env.PLOTIZE_PROXY_MAX_REQUEST_BYTES = "5";
    globalThis.fetch = async (_input, init) => {
      const reader = (init!.body as ReadableStream<Uint8Array>).getReader();
      while (true) {
        const {done, value} = await reader.read();
        if (done) break;
        consumed += value.byteLength;
      }
      return new Response("unexpected");
    };
    const init = {method: "POST", duplex: "half" as const, body: new ReadableStream({
      start(controller) { controller.enqueue(new Uint8Array(3)); controller.enqueue(new Uint8Array(3)); controller.close(); },
    })};
    const request = new NextRequest("http://localhost/api/plotize/v1/projects/csv", init);
    const response = await proxyApi(request, {params: Promise.resolve({path: ["v1", "projects", "csv"]})});
    expect(response.status).toBe(413);
    expect(consumed).toBeLessThanOrEqual(5);
  } finally { globalThis.fetch = originalFetch; process.env = previous; }
});

test("client abort is propagated rather than leaving an upstream request running", async () => {
  const previous = {...process.env};
  const originalFetch = globalThis.fetch;
  const controller = new AbortController();
  let aborted = false;
  try {
    process.env.PLOTIZE_RUNTIME_MODE = "local";
    globalThis.fetch = async (_input, init) => new Promise<Response>((_resolve, reject) => {
      init!.signal!.addEventListener("abort", () => {
        aborted = true;
        reject(new DOMException("aborted", "AbortError"));
      });
    });
    const request = new NextRequest("http://localhost/api/plotize/v1/projects/a", {signal: controller.signal});
    const pending = proxyApi(request, {params: Promise.resolve({path: ["v1", "projects", "a"]})});
    await new Promise(resolve => setTimeout(resolve, 20));
    controller.abort();
    expect((await pending).status).toBe(504);
    expect(aborted).toBe(true);
  } finally { globalThis.fetch = originalFetch; process.env = previous; }
});
test("funnel attribution only accepts approved values and verified milestones are backend events", () => {
  expect(readCampaignAttribution("?utm_source=tiktok&utm_medium=social&utm_campaign=plotize_launch&utm_content=private")).toEqual({
    utm_source: "tiktok", utm_medium: "social", utm_campaign: "plotize_launch",
  });
  expect(readCampaignAttribution("?utm_source=x&utm_source=youtube&utm_medium=someone%40example.com&utm_campaign=%2Fprivate&token=secret")).toEqual({});
  expect(funnelEvents.hero_cta_clicked.origin).toBe("client");
  for (const name of ["signup_completed", "first_project_created", "first_export_succeeded", "checkout_started", "subscription_activated"] as const)
    expect(funnelEvents[name].origin).toBe("backend");
});
