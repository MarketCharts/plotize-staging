import { expect, test } from "@playwright/test";
import path from "node:path";

const fixtures = path.resolve(process.cwd(), "..", "..", "tests", "fixtures");

test("failed imports and AI providers show clear guidance", async ({ page }) => {
  await page.goto("/import");
  await page.locator('input[type="file"]').setInputFiles(path.join(fixtures, "csv_empty.csv"));
  const failedReview = page.waitForResponse("**/api/plotize/v1/import-reviews/csv");
  await page.getByRole("button", { name: "Review data" }).click();
  expect((await failedReview).status()).toBe(422);
  await expect(page.locator(".inline-error")).toContainText("empty");
  await expect(page.locator(".loading-status")).toHaveCount(0);

  const projectId = await createProject(page, "Text failure");
  await page.goto(`/projects/${projectId}/chart`);
  await page.locator(".chart-choice").filter({ hasText: "line" }).getByRole("button", { name: "Select" }).click();
  await page.goto(`/projects/${projectId}/highlights`);
  await page.getByRole("button", { name: "Add highlight", exact: true }).first().click();
  const selected = page.locator(".movement-candidate-card.selected");
  const originalCopy = await selected.locator(".story-copy-summary q").textContent();
  await selected.getByRole("button", {name: "Create with AI", exact: true}).click();
  const contextDialog = page.getByRole("dialog", {name: "What is this data about?"});
  await contextDialog.getByLabel("What is this data about?").fill("Trigger provider failure");
  await contextDialog.getByRole("button", {name: "Save and continue"}).click();
  await expect(page.locator(".inline-error").first()).toContainText("Your current title was kept");
  await expect(selected.locator(".story-copy-summary q")).toHaveText(originalCopy ?? "");
  await page.locator(".ai-context-summary").getByRole("button", {name: "Edit"}).click();
  await contextDialog.getByLabel("What is this data about?").fill("Trigger research failure");
  await contextDialog.getByRole("button", {name: "Save", exact: true}).click();
  await page.getByRole("tab", { name: /AI Research/ }).click();
  await expect(page.getByRole("heading", { name: "Find relevant external events" })).toBeVisible();
  await page.getByRole("button", {name: "Find relevant events"}).click();
  await expect(page.locator(".inline-error").first()).toContainText("Your saved events were kept");
  await expect(page.locator(".loading-status")).toHaveCount(0);
  await page.getByRole("tab", { name: /Data movements/ }).click();
  await expect(page.locator(".movement-candidate-card.selected")).toHaveCount(1);
});

test("failed Remotion job exposes diagnostics", async ({ page }) => {
  const projectId = await createProject(page, "Remotion failure");
  await page.goto(`/projects/${projectId}/chart`);
  await page.locator(".chart-choice").filter({ hasText: "line" }).getByRole("button", { name: "Select" }).click();
  await page.goto(`/projects/${projectId}/design#export`);
  await page.getByRole("button", {name: "MP4 format", exact: true}).click();
  await page.getByRole("button", { name: "Export MP4" }).click();
  await expect(page.getByText("Remotion rendering failed: fixture codec error")).toBeVisible();
  await expect(page.locator(".loading-status")).toHaveCount(0);
  await page.getByText("Error details").click();
  await expect(page.locator("pre")).toContainText("fixture Remotion diagnostic");
});

test("AI malformed responses, timeouts, and valid empty research have explicit states", async ({page}) => {
  const projectId = await createProject(page, "AI feedback states");
  await page.locator(".chart-choice").filter({hasText: "line"}).getByRole("button", {name: "Select"}).click();
  await page.goto(`/projects/${projectId}/highlights`);
  await page.getByRole("button", {name: "Add highlight", exact: true}).first().click();
  const card = page.locator(".movement-candidate-card.selected");
  const originalTitle = await card.locator(".story-copy-summary q").textContent();
  await card.getByRole("button", {name: "Create with AI", exact: true}).click();
  const dialog = page.getByRole("dialog", {name: "What is this data about?"});
  await dialog.getByLabel("What is this data about?").fill("AI model market shares");
  await dialog.getByRole("button", {name: "Save and continue"}).click();
  const suggestions = card.getByRole("radiogroup", {name: "AI title suggestions"});
  await expect(suggestions).toBeVisible();
  const count = await suggestions.getByRole("radio").count();
  await page.route("**/copy:generate-ai", route => route.fulfill({status: 502, contentType: "text/plain", body: "invalid response"}));
  await card.getByRole("button", {name: "Generate more AI titles"}).click();
  await expect(card.locator(".copy-ai-error")).toBeVisible();
  await expect(suggestions.getByRole("radio")).toHaveCount(count);
  await expect(card.locator(".story-copy-summary q")).toHaveText(originalTitle ?? "");
  await page.unroute("**/copy:generate-ai");
  await page.evaluate(() => {
    const timeout = AbortSignal.timeout.bind(AbortSignal);
    AbortSignal.timeout = (duration) => timeout(duration === 90_000 ? 150 : duration);
  });
  let requests = 0;
  await page.route("**/copy:generate-ai", async route => {
    requests += 1;
    await new Promise(resolve => setTimeout(resolve, 400));
    await route.abort("timedout");
  });
  await card.getByRole("button", {name: "Retry AI titles"}).click();
  await expect(page.locator(".inline-error").first()).toContainText("took too long");
  await expect(card.getByRole("button", {name: "Retry AI titles"})).toBeEnabled();
  await expect(page.locator(".loading-status")).toHaveCount(0);
  expect(requests).toBe(1);
  await expect(suggestions.getByRole("radio")).toHaveCount(count);

  const current = await (await page.request.get(`/api/plotize/v1/projects/${projectId}`)).json();
  await page.getByRole("tab", {name: /AI Research/}).click();
  await page.route("**/research-highlights:discover", route => route.fulfill({json: {
    ...current, project: {...current.project, research_highlights: [], research_cache_updated_at: "2026-01-01T00:00:00Z"},
  }}));
  await page.getByRole("button", {name: "Find relevant events"}).click();
  await expect(page.getByRole("heading", {name: "No strong external events were found for this timeframe."})).toBeVisible();
  await expect(page.locator(".loading-status")).toHaveCount(0);
  await page.unroute("**/research-highlights:discover");
  await page.route("**/research-highlights:discover", route => route.fulfill({status: 503, json: {detail: "AI Research could not complete the search. Your saved events were kept."}}));
  await page.getByRole("button", {name: "Refresh research"}).click();
  await expect(page.locator(".inline-error").first()).toContainText("saved events were kept");
  await expect(page.getByRole("button", {name: "Refresh research"})).toBeEnabled();
  await expect(page.locator(".loading-status")).toHaveCount(0);
  await page.unroute("**/research-highlights:discover");
  await page.route("**/research-highlights:discover", route => route.fulfill({status: 502, json: {
    code: "ai_generation_failed",
    detail: "AI Research: The provider reports a billing or API-credit problem. Check the API account balance, billing and quota. Your saved events were kept.",
  }}));
  await page.getByRole("button", {name: "Refresh research"}).click();
  await expect(page.locator(".inline-error").first()).toContainText("billing or API-credit problem");
  await expect(page.getByRole("button", {name: "Refresh research"})).toBeEnabled();
  await expect(page.locator(".loading-status")).toHaveCount(0);
});

async function createProject(page: import("@playwright/test").Page, title: string): Promise<string> {
  await page.goto("/import");
  await page.locator('input[type="file"]').setInputFiles(path.join(fixtures, "csv_multi_wide.csv"));
  const review = page.waitForResponse("**/api/plotize/v1/import-reviews/csv");
  await page.getByRole("button", { name: "Review data" }).click();
  expect((await review).status()).toBe(200);
  await page.getByLabel("Project title").fill(title);
  await page.getByLabel("Time column", {exact: true}).selectOption("timestamp");
  await page.getByLabel("Unit", {exact: true}).selectOption("percent");
  await page.getByRole("checkbox", { name: "OpenAI" }).check();
  await page.getByRole("checkbox", { name: "Anthropic" }).check();
  await page.getByRole("checkbox", { name: "Google" }).check();
  await page.getByRole("button", { name: "Continue to chart selection" }).click();
  await page.waitForURL(/\/projects\/[^/]+\/chart$/);
  return page.url().match(/\/projects\/([^/]+)\/chart$/)?.[1] ?? "";
}
