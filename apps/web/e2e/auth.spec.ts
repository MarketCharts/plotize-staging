import {expect, test, type Page} from "@playwright/test";

const provider = "http://127.0.0.1:8020";
const password = "fixture-password-only";
const browserDiagnostics = new WeakMap<Page, {errors: string[]; consoleErrors: string[]}>();
test.beforeEach(async ({page}) => {
  const diagnostics = {errors: [] as string[], consoleErrors: [] as string[]};
  browserDiagnostics.set(page, diagnostics);
  page.on("pageerror", error => diagnostics.errors.push(error.message));
  page.on("console", message => { if (message.type() === "error") diagnostics.consoleErrors.push(message.text()); });
});
test.afterEach(async ({page}, testInfo) => {
  const diagnostics = browserDiagnostics.get(page)!;
  await testInfo.attach("browser-diagnostics", {body: JSON.stringify(diagnostics), contentType: "application/json"});
  expect(diagnostics.errors).toEqual([]);
});
async function signIn(page: Page, email: string, value = password) {
  await page.goto("/login");
  await page.getByLabel("Email", {exact: true}).fill(email);
  await page.getByLabel("Password", {exact: true}).fill(value);
  await page.getByRole("button", {name: "Sign in", exact: true}).click();
}

test("an unavailable pricing catalog does not invent a Pro price or link to checkout", async ({page, request}) => {
  const control = `${provider}/__test/public-catalog-unavailable`;
  expect((await request.put(control, {data: {value: true}})).ok()).toBe(true);
  try {
    await page.goto("/pricing");
    await expect(page.getByText("Current pricing is temporarily unavailable.")).toBeVisible();
    await expect(page.getByRole("link", {name: "Upgrade to Pro", exact: true})).toHaveCount(0);
    await expect(page.getByText(/€19\.00|€23\.00/)).toHaveCount(0);
    await expect(page.getByRole("link", {name: "Try interactive demo", exact: true})).toBeVisible();
  } finally {await request.put(control, {data: {value: false}});}
});

test("live Polymarket import is shown only for Pro", async ({page, request}) => {
  const email = "market-upgrade@example.test";
  await request.post(`${provider}/__test/seed`, {data: {email, password}});
  await signIn(page, email);
  await expect(page).toHaveURL(/\/import$/, {timeout: 15_000});
  let plan: "free" | "pro" = "free";
  await page.route("**/api/plotize/v1/me/usage", route => route.fulfill({json: {plan, suspended: false}}));
  await page.goto("/import?source=polymarket");
  await expect(page.getByText(/Live Polymarket imports are available on Pro/)).toBeVisible();
  await expect(page.getByLabel("Polymarket event URL")).toHaveCount(0);
  await expect(page.getByRole("link", {name: "Try the market example"})).toHaveAttribute("href", "/start?template=gpt5-market");
  plan = "pro";
  await page.reload();
  await expect(page.getByLabel("Polymarket event URL")).toBeVisible();
});

test("checkout return waits for the authoritative plan", async ({page, request}, info) => {
  const email = "billing-return@example.test";
  await request.post(`${provider}/__test/seed`, {data: {email, password}});
  await signIn(page, email);
  await expect(page).toHaveURL(/\/import$/);
  let confirmed = false;
  await page.route("**/api/plotize/v1/billing", route => route.fulfill({json: {
    enabled: true, mapped: true, status: confirmed ? "active" : "none",
    monthly_cents: 1900, period_end: null, cancel_at_end: false, stale: false,
  }}));
  await page.route("**/api/plotize/v1/me/usage", route => route.fulfill({json: {
    plan: confirmed ? "pro" : "free", policy_version: 1, suspended: false,
    period_start: "2026-11-01T00:00:00Z", reset_at: "2026-12-01T00:00:00Z",
    usage: {mp4: {limit: 3, consumed: 1, reserved: 1, remaining: 1}},
    video: {short_edge: 720, long_edge: 1280, duration: 30, fps: 30, watermark: true},
    ai_enabled: true, render_enabled: true,
  }}));
  await page.goto("/account?billing=success&plan=pro");
  await expect(page.getByText(/Waiting for payment confirmation/)).toBeVisible();
  await expect(page.getByRole("heading", {name: "Free plan"})).toBeVisible();
  await expect(page.getByRole("meter", {name: "MP4 exports"})).toHaveAttribute("value", "2");
  await expect(page.getByText("1 available of 3 (1 reserved)")).toBeVisible();
  await expect(page.getByText("Pro is active.")).toHaveCount(0);
  await expect(page.getByRole("button", {name: /Upgrade to Pro/})).toBeVisible();
  await page.screenshot({path: info.outputPath("billing-confirmation-pending.png")});
  confirmed = true;
  await expect(page.getByRole("heading", {name: "Pro plan"})).toBeVisible({timeout: 10000});
  await expect(page.getByText("Pro is active.")).toBeVisible();
  await expect(page.getByRole("button", {name: "Manage subscription"})).toBeVisible();
});

test("marketing signup opens onboarding and existing users can open their workspace", async ({page, request}, info) => {
  await page.goto("/dashboard");
  await expect(page).toHaveURL(/\/login\?next=%2Fdashboard/);
  await page.goto("/");
  await page.getByRole("navigation", {name: "Main navigation"}).getByRole("link", {name: "Start creating free", exact: true}).click();
  await expect(page.getByRole("heading", {name: "Create your Plotize account"})).toBeVisible();
  const email = "marketing-onboarding@example.test";
  await page.getByLabel("Email", {exact: true}).fill(email);
  await page.getByLabel("Password", {exact: true}).fill(password);
  await page.getByRole("button", {name: "Create account"}).click();
  await expect(page.locator("form").getByRole("status")).toContainText("Check your email");
  const state = await (await request.get(`${provider}/__test/state`)).json();
  await page.goto(state.outbox.find((item: {email: string}) => item.email === email).url);
  await expect(page).toHaveURL(/\/start$/);
  await expect(page.getByRole("heading", {name: "Start a video"})).toBeVisible();
  await expect(page.getByRole("button", {name: "Create sample project"})).toBeEnabled();
  await page.screenshot({path: info.outputPath("onboarding-new-account.png"), fullPage: true});
  await page.goto("/");
  await page.getByRole("link", {name: "Open workspace", exact: true}).click();
  await expect(page).toHaveURL(/\/dashboard$/);
  await expect(page.getByRole("heading", {name: "Welcome to Plotize"})).toBeVisible();
});

test("demo choices survive signup and email confirmation, then save an owned project", async ({page, request}, info) => {
  const email = `demo-${Date.now()}@example.test`;
  await page.goto("/#demo");
  await page.locator("#demo").getByRole("button", {name: "GPT-5 odds: August 7", exact: true}).click();
  await page.getByLabel("Video title").fill("My launch story");
  await page.getByRole("button", {name: "Midnight", exact: true}).click();
  await page.getByRole("button", {name: "Orchard", exact: true}).click();
  await page.getByLabel("Show prepared highlights").uncheck();
  await page.getByRole("button", {name: "Continue editing your video"}).click();
  await expect(page).toHaveURL(/\/login\?next=/);
  const next = new URL(page.url()).searchParams.get("next")!;
  expect(next).toMatch(/^\/start\?template=gpt5-market&intent=/);
  await page.getByRole("link", {name: "Create an account"}).click();
  await expect(page.getByRole("heading", {name: "Create your Plotize account"})).toBeVisible();
  await page.getByLabel("Email", {exact: true}).fill(email);
  await page.getByLabel("Password", {exact: true}).fill(password);
  await page.getByRole("button", {name: "Create account"}).click();
  await expect(page.locator("form").getByRole("status").filter({hasText: "Check your email"}))
    .toBeVisible({timeout: 20_000});
  const state = await (await request.get(`${provider}/__test/state`)).json();
  const emailLink = state.outbox.find((item: {email: string}) => item.email === email).url;
  // An email client typically opens a new tab in the default browser.
  const editorTab = await page.context().newPage();
  await editorTab.goto(emailLink);
  await expect(editorTab).toHaveURL(new URL(next, page.url()).href);
  await expect(editorTab.getByRole("heading", {name: "My launch story"})).toBeVisible();
  const before = await (await editorTab.request.get("/api/plotize/v1/projects")).json();
  expect(before.map((project: {title: string}) => project.title)).toEqual(["Example project"]);
  await editorTab.screenshot({path: info.outputPath("demo-onboarding.png"), fullPage: true});
  await editorTab.setViewportSize({width: 390, height: 844});
  expect(await editorTab.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await editorTab.screenshot({path: info.outputPath("demo-onboarding-mobile.png"), fullPage: true});
  const saved = editorTab.waitForResponse(response => response.url().endsWith("/v1/projects/from-template") && response.request().method() === "POST");
  await editorTab.getByRole("button", {name: "Create sample project"}).click();
  const result = await saved;
  expect(result.ok()).toBe(true);
  const {project_id: id} = await result.json();
  await expect(editorTab).toHaveURL(new RegExp(`/projects/${id}/design$`));
  const {project} = await (await editorTab.request.get(`/api/plotize/v1/projects/${id}`)).json();
  expect(project.title).toBe("My launch story");
  expect(project.design_profile.background).toBe("#131A34");
  expect(Object.values(project.design_profile.series_styles)).toContainEqual(expect.objectContaining({color: "#A3BAFF"}));
  expect(project.research_highlights).toHaveLength(2);
  expect(project.research_highlights.every((event: {selected: boolean}) => !event.selected)).toBe(true);
  const after = await (await editorTab.request.get("/api/plotize/v1/projects")).json();
  expect(after).toHaveLength(before.length + 1);
  expect(after).toContainEqual(expect.objectContaining({project_id: id, title: "My launch story"}));
});

test("login preserves the template when demo drafts are unavailable", async ({page, request}) => {
  const email = "demo-cross-device@example.test";
  await request.post(`${provider}/__test/seed`, {data: {email, password}});
  await page.goto("/start?template=city&intent=82c8fbb7-a5d7-48d0-822f-4efb707f468d");
  await page.getByLabel("Email", {exact: true}).fill(email);
  await page.getByLabel("Password", {exact: true}).fill(password);
  await page.getByRole("button", {name: "Sign in", exact: true}).click();
  await expect(page.getByRole("heading", {name: "How a city moves"})).toBeVisible();
  await expect(page.getByRole("status")).toContainText("Demo edits stay in the browser you used");
  await expect(page.getByRole("button", {name: "Create sample project"})).toBeEnabled();
});

test("account opens mocked Checkout for Free and Portal for Pro", async ({page, request}) => {
  const email = "subscription-actions@example.test";
  await request.post(`${provider}/__test/seed`, {data: {email, password}});
  await signIn(page, email);
  await expect(page).toHaveURL(/\/import$/);
  let plan = "free";
  const started: string[] = [];
  await page.route("**/api/plotize/v1/me/usage", route => route.fulfill({json: {
    plan, suspended: false, reset_at: "2026-12-01T00:00:00Z",
    usage: {}, video: {short_edge: 720, long_edge: 1280, duration: 30, fps: 30},
  }}));
  await page.route("**/api/plotize/v1/billing", route => route.fulfill({json: {
    enabled: true, mapped: plan === "pro", stale: false, cancel_at_end: false,
    status: plan === "pro" ? "active" : "none", monthly_cents: 1900,
  }}));
  for (const action of ["checkout", "portal"]) {
    await page.route(`**/api/plotize/v1/billing/${action}`, route => {
      started.push(action);
      return route.fulfill({json: {url: `/examples?mock=${action}`}});
    });
  }
  await page.goto("/account");
  await page.getByRole("button", {name: /Upgrade to Pro/}).click();
  await expect(page).toHaveURL(/mock=checkout/);
  plan = "pro";
  await page.goto("/account");
  await expect(page.getByRole("button", {name: /Upgrade to Pro/})).toHaveCount(0);
  await page.getByRole("button", {name: "Manage subscription"}).click();
  await expect(page).toHaveURL(/mock=portal/);
  expect(started).toEqual(["checkout", "portal"]);
});

test("hosted pricing uses the published catalog and keeps the upgrade destination", async ({page}, info) => {
  await page.goto("/pricing");
  const catalog = page.getByRole("table", {name: "Free and Pro plan allowances"});
  await expect(catalog.getByRole("row", {name: /Saved projects/}).getByRole("cell")).toHaveText(["4", "24"]);
  await expect(catalog.getByRole("row", {name: /Video watermark/}).getByRole("cell")).toHaveText(["Included", "No watermark"]);
  await expect(page.getByText("€23.00", {exact: false})).toBeVisible();
  await page.screenshot({path: info.outputPath("pricing-hosted.png"), fullPage: true});
  await page.setViewportSize({width: 390, height: 844});
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await page.screenshot({path: info.outputPath("pricing-hosted-mobile.png"), fullPage: true});
  await expect(catalog.getByRole("row", {name: "Video length"}).getByRole("cell")).toHaveText(["Up to 30 seconds", "Up to 120 seconds"]);
  await expect(catalog.getByRole("row", {name: "AI Research"}).getByRole("cell")).toHaveText(["Not included", "8 requests per month"]);
  await expect(catalog.getByRole("row", {name: "Live Polymarket import"}).getByRole("cell")).toHaveText(["Not included", "Included"]);
  const details = page.getByText("See all allowances", {exact: true});
  await details.focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("table", {name: "Additional plan allowances"})).toBeVisible();
  await page.getByRole("link", {name: "Upgrade to Pro", exact: true}).click();
  await expect(page).toHaveURL(/\/login\?next=%2Faccount$/);
});

test("Free limits offer specific alternatives without changing the saved project; Pro can use those settings", async ({page, request}, info) => {
  const email = "contextual-limits@example.test";
  await request.post(`${provider}/__test/seed`, {data: {email, password}});
  await signIn(page, email);
  await expect(page).toHaveURL(/\/import$/);
  const id = await page.evaluate(async () => {
    const response = await fetch("/api/plotize/v1/projects/from-template", {method: "POST",
      headers: {"content-type": "application/json"}, body: JSON.stringify({template: "wind", intent: crypto.randomUUID()})});
    if (!response.ok) throw new Error("Test template not saved");
    return (await response.json()).project_id;
  });
  let plan: "free" | "pro" = "free";
  await page.route("**/api/plotize/v1/me/usage", route => route.fulfill({json: {
    plan, policy_version: 1, suspended: false, ai_enabled: true, render_enabled: true, reset_at: "2027-01-01T00:00:00Z",
    usage: {mp4: {remaining: 0, limit: 2, consumed: 2, reserved: 0}, ai_research: {remaining: 0, limit: 2, consumed: 2, reserved: 0}},
    video: plan === "free" ? {short_edge: 720, long_edge: 1280, duration: 30, fps: 30, watermark: true}
      : {short_edge: 1080, long_edge: 1920, duration: 120, fps: 60, watermark: false},
  }}));
  await page.goto(`/projects/${id}/design#export`);
  await page.getByRole("button", {name: "MP4 format"}).click();
  await expect(page.getByText(/No new MP4 renders remain/)).toBeVisible();
  await expect(page.getByText(/Pro includes.*watermark-free MP4s/)).toBeVisible();
  await page.getByLabel("Export video duration").selectOption("60");
  await expect(page.getByText(/Your saved settings are unchanged/)).toContainText("duration (up to 30 seconds)");
  await expect(page.getByRole("button", {name: "Export MP4", exact: true})).toBeDisabled();
  await page.locator("#export").screenshot({path: info.outputPath("free-export-options.png"),
    style: ".site-header {position:static!important} .skip-link, nextjs-portal {display:none!important}"});
  await page.getByRole("button", {name: "Fit video to my plan"}).click();
  await expect(page.getByLabel("Export video duration")).toHaveValue("30");
  await page.goto(`/projects/${id}/highlights`);
  await page.getByRole("tab", {name: /AI Research/}).click();
  await expect(page.getByText(/New AI Research is available on Pro/)).toBeVisible();
  await expect(page.getByRole("link", {name: "Compare plans"})).toHaveAttribute("href", "/pricing");
  plan = "pro";
  await page.goto(`/projects/${id}/design#export`);
  await page.getByRole("button", {name: "MP4 format"}).click();
  await expect(page.getByLabel("Video resolution").locator("option[value='1080']")).toBeEnabled();
  await expect(page.getByRole("link", {name: "Upgrade to Pro", exact: true})).toHaveCount(0);
});

test("signup, verification, persistent login, recovery and logout", async ({page, request}, testInfo) => {
  const email = "new-user@example.test";
  await page.goto("/projects");
  await expect(page).toHaveURL(/\/login\?next=/);
  await page.goto("/signup");
  await page.screenshot({path: testInfo.outputPath("signup-desktop.png"), fullPage: true});
  await page.getByLabel("Email", {exact: true}).fill(email);
  await page.getByLabel("Password", {exact: true}).fill(password);
  await page.getByRole("button", {name: "Create account"}).click();
  await expect(page.getByRole("status")).toContainText("Check your email");
  const state = await (await request.get(`${provider}/__test/state`)).json();
  await page.goto(state.outbox.find((m: {email: string}) => m.email === email).url);
  await expect(page).toHaveURL(/\/import$/);
  await page.goto("/account");
  await expect(page.getByText(email, {exact: true})).toBeVisible();
  await page.screenshot({path: testInfo.outputPath("account-desktop.png"), fullPage: true});
  await page.reload();
  await expect(page.getByText(email, {exact: true})).toBeVisible();
  await page.getByRole("button", {name: "Sign out", exact: true}).click();
  await expect(page).toHaveURL(/\/login$/);
  await signIn(page, email, "incorrect-password");
  await expect(page.locator(".auth-page").getByRole("alert")).toContainText("Could not sign in");
  await expect(page.getByRole("button", {name: "Sign in", exact: true})).toBeEnabled();
  await signIn(page, email);
  await expect(page).toHaveURL(/\/import$/);
  await page.goto("/forgot-password");
  await page.getByLabel("Email", {exact: true}).fill(email);
  await page.getByRole("button", {name: "Send reset link"}).click();
  await expect(page.getByRole("status")).toContainText("reset link");
  const updated = await (await request.get(`${provider}/__test/state`)).json();
  const link = [...updated.outbox].reverse().find((m: {email: string; kind: string}) => m.email === email && m.kind === "recovery");
  await page.goto(link.url);
  await expect(page).toHaveURL(/\/reset-password$/);
  await page.getByLabel("Password", {exact: true}).fill("updated-fixture-password");
  await page.getByRole("button", {name: "Save password"}).click();
  await expect(page).toHaveURL(/\/account$/);
  await page.getByRole("button", {name: "Sign out", exact: true}).click();
  await expect(page).toHaveURL(/\/login$/);
  await page.goto("/projects");
  await expect(page).toHaveURL(/\/login/);
  await signIn(page, email, "updated-fixture-password");
  await expect(page).toHaveURL(/\/import$/);
});

test("both proxy aliases, direct API, CSRF and two users", async ({page, request}) => {
  const a = await (await request.post(`${provider}/__test/seed`, {data: {email: "owner-a@example.test", password}})).json();
  const b = await (await request.post(`${provider}/__test/seed`, {data: {email: "owner-b@example.test", password}})).json();
  const owned = `project-${a.user.id}`, foreign = `project-${b.user.id}`;
  expect((await request.get(`${provider}/v1/projects/${owned}`)).status()).toBe(401);
  expect((await request.get(`${provider}/v1/projects/${owned}`, {headers: {Authorization: `Bearer ${a.access_token}`}})).status()).toBe(200);
  await signIn(page, "owner-a@example.test");
  await expect(page).toHaveURL(/\/import$/);
  await page.goto("/dashboard");
  await expect(page.locator(".saved-project-list a").first()).toHaveAttribute("href", `/projects/${owned}/chart`);
  await expect(page.locator(`a[href="/projects/${foreign}/chart"]`)).toHaveCount(0);
  for (const alias of ["plotize", "datareel"]) {
    const good = await page.request.get(`/api/${alias}/v1/projects/${owned}`, {headers: {Authorization: `Bearer ${b.access_token}`, "X-User-ID": b.user.id}});
    expect(good.status()).toBe(200);
    expect(good.headers()["cache-control"]).toContain("no-store");
    expect((await page.request.get(`/api/${alias}/v1/projects/${foreign}`)).status()).toBe(404);
    expect((await page.request.get(`/api/${alias}/v1/jobs/${b.fixture.job_id}`)).status()).toBe(404);
    expect((await page.request.get(`/api/${alias}/v1/artifacts/${b.fixture.artifact_id}/content`)).status()).toBe(404);
    const html = await page.request.get(`/api/${alias}/v1/artifacts/${a.fixture.artifact_id}/content`);
    expect(html.status()).toBe(200);
    expect(html.headers()["content-disposition"]).toContain("attachment");
    expect(await html.text()).toContain("Private fixture");
    expect((await page.request.put(`/api/${alias}/v1/projects/${owned}/chart`, {headers: {Origin: "https://attacker.invalid"}, data: {expected_revision: 1, chart_type: "bar"}})).status()).toBe(403);
    expect((await page.request.put(`/api/${alias}/v1/projects/${owned}/chart`, {data: {expected_revision: 1, chart_type: "bar"}})).status()).toBe(403);
  }
  const update = await page.request.put(`/api/plotize/v1/projects/${owned}/ai-context`, {
    headers: {Origin: "http://localhost:3120"}, data: {expected_revision: 1, ai_context: "Fixture observations"},
  });
  expect(update.status()).toBe(200);
  await page.goto(`/projects/${owned}/chart`);
  await expect(page.getByRole("navigation", {name: "Project workflow"})).toBeVisible();
  expect((await page.request.post("/auth/logout", {headers: {Origin: "https://attacker.invalid"}})).status()).toBe(403);
  expect((await page.request.get("/auth/logout")).status()).toBe(405);
  await page.goto("/account");
  await expect(page.getByText("owner-a@example.test", {exact: true})).toBeVisible();
});

test("session refresh, safe redirects, expired links and mobile layout", async ({page, request}, testInfo) => {
  await request.post(`${provider}/__test/seed`, {data: {email: "refresh-user@example.test", password}});
  await page.setViewportSize({width: 390, height: 844});
  await page.goto("/login?next=https://attacker.invalid");
  await page.screenshot({path: testInfo.outputPath("login-mobile.png"), fullPage: true, caret: "initial"});
  await page.getByLabel("Email", {exact: true}).fill("refresh-user@example.test");
  await page.getByLabel("Password", {exact: true}).fill(password);
  await page.getByRole("button", {name: "Sign in", exact: true}).click();
  await expect(page).toHaveURL(/\/import$/);
  await page.goto("/account");
  await expect(page.getByText("refresh-user@example.test", {exact: true})).toBeVisible();
  await page.screenshot({path: testInfo.outputPath("account-mobile.png"), fullPage: true});
  const state = await (await request.get(`${provider}/__test/state`)).json();
  expect(state.refresh_count).toBeGreaterThan(0);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBeTruthy();
  await page.goto("/auth/confirm?token_hash=invalid&type=email&next=//attacker.invalid");
  await expect(page).toHaveURL(/\/login\?notice=link-expired/);
  await expect(page.locator(".auth-page").getByRole("alert")).toContainText("expired");
});

test("PKCE callback, intended destination and sanitized failures", async ({page, request}) => {
  await page.goto("/signup");
  await page.getByLabel("Email", {exact: true}).fill("pkce-user@example.test");
  await page.getByLabel("Password", {exact: true}).fill(password);
  await page.getByRole("button", {name: "Create account"}).click();
  await expect(page.getByRole("status")).toContainText("Check your email");
  const state = await (await request.get(`${provider}/__test/state`)).json();
  const link = state.outbox.find((entry: {kind: string}) => entry.kind === "pkce");
  await page.goto(link.url);
  await expect(page).toHaveURL(/\/account$/);
  await expect(page.getByText("pkce-user@example.test", {exact: true})).toBeVisible();
  await page.getByRole("button", {name: "Sign out", exact: true}).click();
  await expect(page).toHaveURL(/\/login$/);
  await page.goto("/account#details");
  await expect(page).toHaveURL(/\/login\?next=.*#details$/);
  await page.getByLabel("Email", {exact: true}).fill("pkce-user@example.test");
  await page.getByLabel("Password", {exact: true}).fill(password);
  await page.getByRole("button", {name: "Sign in", exact: true}).click();
  await expect(page).toHaveURL(/\/account#details$/);
  await page.getByRole("button", {name: "Sign out", exact: true}).click();
  await expect(page).toHaveURL(/\/login$/);
  await signIn(page, "outage-user@example.test");
  await expect(page.locator(".auth-page").getByRole("alert")).toContainText("temporarily unavailable");
  await expect(page.getByRole("button", {name: "Sign in", exact: true})).toBeEnabled();
});

test("bounded uploads, proxy timeouts and no identity fallback", async ({page, request}) => {
  await request.post(`${provider}/__test/seed`, {data: {email: "limits@example.test", password}});
  await signIn(page, "limits@example.test");
  await expect(page).toHaveURL(/\/import$/);
  for (const alias of ["plotize", "datareel"]) {
    const large = await page.request.post(`/api/${alias}/v1/projects/csv`, {
      headers: {Origin: "http://localhost:3120"}, data: "x".repeat(1048577),
    });
    expect(large.status()).toBe(413);
    const slow = await page.request.get(`/api/${alias}/v1/fixture/slow`);
    expect(slow.status()).toBe(504);
  }
  await page.context().clearCookies();
  for (const alias of ["plotize", "datareel"]) {
    expect((await page.request.get(`/api/${alias}/v1/projects/project-1`, {headers: {Authorization: "Bearer fake", "X-User-ID": "user-a"}})).status()).toBe(401);
  }
  await page.goto("/projects");
  await expect(page).toHaveURL(/\/login/);
});
