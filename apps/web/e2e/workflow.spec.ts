import { expect, test, type Page } from "@playwright/test";
import {readFileSync} from "node:fs";
import path from "node:path";

const fixtures = path.resolve(process.cwd(), "..", "..", "tests", "fixtures");

test("Plotize branding, metadata, assets, and legacy API alias remain available", async ({page}) => {
  await page.goto("/");
  await expect(page).toHaveTitle("From raw data to ready-to-post videos | Plotize");
  await expect(page.getByRole("navigation", {name: "Main navigation"})
    .getByRole("link", {name: "Plotize", exact: true})).toBeVisible();
  await expect(page.locator('meta[property="og:site_name"]')).toHaveAttribute("content", "Plotize");
  for (const asset of ["/icon.svg", "/brand/plotize-icon.svg", "/brand/plotize-wordmark.svg", "/brand/plotize-wordmark-dark.svg"]) {
    const response = await page.request.get(asset);
    expect(response.ok()).toBeTruthy();
    expect(response.headers()["content-type"]).toContain("image/svg+xml");
  }
  const current = await page.request.get("/api/plotize/v1/health");
  const legacy = await page.request.get("/api/datareel/v1/health");
  expect(current.ok()).toBeTruthy();
  expect(await current.json()).toEqual(await legacy.json());
  expect((await page.request.get("/api/health")).ok()).toBeTruthy();
});

test("Chart recommends adaptive time and saves a compressed stock timeline", async ({page}, info) => {
  const created = await page.request.post("/api/plotize/v1/projects/csv", {multipart: {
    file: {name: "stock_intraday_gaps.csv", mimeType: "text/csv",
      buffer: readFileSync(path.join(fixtures, "stock_intraday_gaps.csv"))},
    options: JSON.stringify({
      title: "Trading sessions", input_format: "wide", time_column: "timestamp",
      value_columns: ["Alpha", "Beta"], unit: "currency",
    }),
  }});
  expect(created.ok()).toBeTruthy();
  const {project_id: id} = await created.json();
  await page.goto(`/projects/${id}/chart`);
  await expect(page.getByLabel("Time spacing")).toHaveValue("real");
  await expect(page.getByRole("option", {name: "Adaptive time (recommended)"})).toHaveCount(1);
  await page.locator(".chart-choice").filter({hasText: "line"}).getByRole("button", {name: "Select"}).click();
  await expect(page.getByRole("img", {name: /preview for Trading sessions/})).toBeVisible();
  const saved = page.waitForResponse(r => r.ok() && r.request().method() === "PUT" && r.url().endsWith("/design"));
  await page.getByLabel("Time spacing").selectOption("compressed");
  expect((await (await saved).json()).project.design_profile.time_axis_mode).toBe("compressed");
  await expect(page.getByRole("status").filter({hasText: "Preview ready"})).toBeVisible();
  await page.reload();
  await expect(page.getByLabel("Time spacing")).toHaveValue("compressed");
  await expect(page.getByRole("img", {name: /preview for Trading sessions/})).toBeVisible();
  await page.screenshot({path: info.outputPath("stock-compressed-time.png")});
});

test("gradient editor saves, previews, and reopens a radial background", async ({page}, testInfo) => {
  test.setTimeout(90_000);
  const id = await createWideCsvProject(page, "Gradient design");
  await page.goto(`/projects/${id}/chart`);
  await page.locator(".chart-choice").filter({hasText: "line"}).getByRole("button", {name: "Select"}).click();
  await expect(page.getByText("Current preview")).toBeVisible();
  await page.goto(`/projects/${id}/design`);
  await page.getByLabel("Gradient presets").selectOption("Spotlight");
  await expect(page.getByLabel("Background style")).toHaveValue("radial");
  await page.getByRole("button", {name: "Add stop", exact: true}).click();
  await expect(page.getByRole("button", {name: "50%", exact: true})).toHaveAttribute("aria-pressed", "true");
  const saved = page.waitForResponse(response => response.request().method() === "PUT" &&
    response.url().endsWith(`/v1/projects/${id}/design`) && response.ok());
  await page.getByRole("button", {name: "Apply background style"}).click();
  expect((await (await saved).json()).project.design_profile.background_gradient.stops).toHaveLength(3);
  await page.reload();
  await expect(page.getByLabel("Background style")).toHaveValue("radial");
  await expect(page.getByRole("button", {name: "50%", exact: true})).toBeVisible();
  await expect(page.getByRole("img", {name: /PNG preview of Gradient design/})).toBeVisible();
  for (const [name, width, height] of [
    ["desktop", 1440, 900], ["laptop", 1280, 800],
    ["tablet", 768, 1024], ["mobile", 390, 844],
  ] as const) {
    await page.setViewportSize({width, height});
    await page.getByLabel("Background style").scrollIntoViewIfNeeded();
    await expect(page.getByRole("button", {name: "Add stop", exact: true})).toBeVisible();
    const gradient = page.locator(".gradient-control").filter({has: page.getByLabel("Background style")});
    expect(await gradient.evaluate(node => node.scrollWidth)).toBeLessThanOrEqual(
      await gradient.evaluate(node => node.clientWidth + 1));
    await page.screenshot({path: testInfo.outputPath(`gradient-${name}.png`)});
  }
});

test("background image uploads, saves with the design, and can be removed", async ({page}, info) => {
  test.setTimeout(90_000);
  const id = await createWideCsvProject(page, "Image background");
  await page.goto(`/projects/${id}/chart`);
  await page.locator(".chart-choice").filter({hasText: "line"}).getByRole("button", {name: "Select"}).click();
  await expect(page.getByText("Current preview")).toBeVisible();
  await page.goto(`/projects/${id}/design`);
  const png = await page.evaluate(() => {
    const canvas = document.createElement("canvas");
    canvas.width = 160;
    canvas.height = 100;
    const context = canvas.getContext("2d")!;
    context.fillStyle = "#d4f0f0";
    context.fillRect(0, 0, 160, 100);
    context.fillStyle = "#e2e6ff";
    context.fillRect(80, 0, 80, 100);
    return canvas.toDataURL("image/png").split(",")[1]!;
  });
  await page.getByLabel("Background image", {exact: true}).setInputFiles({
    name: "backdrop.png", mimeType: "image/png", buffer: Buffer.from(png, "base64"),
  });
  await expect(page.getByLabel("Image fit")).toHaveValue("cover");
  await expect(page.getByLabel("Background image", {exact: true})).toBeEnabled();
  await page.getByLabel("Image fit").selectOption("contain");
  const saved = page.waitForResponse(r => r.ok() && r.request().method() === "PUT" &&
    r.url().endsWith(`/v1/projects/${id}/design`));
  await page.getByRole("button", {name: "Apply image settings"}).click();
  expect((await (await saved).json()).project.design_profile.background_image.fit).toBe("contain");
  await page.reload();
  await expect(page.getByLabel("Image fit")).toHaveValue("contain");
  await expect(page.getByRole("img", {name: /PNG preview of Image background/})).toBeVisible();
  await page.getByLabel("Image fit").scrollIntoViewIfNeeded();
  await page.screenshot({path: info.outputPath("background.png")});
  await page.getByRole("button", {name: "Remove background image"}).click();
  await expect(page.getByLabel("Image fit")).toHaveCount(0);
});

test("line series icon stays saved with its series after reload", async ({page}, info) => {
  test.setTimeout(90_000);
  const id = await createWideCsvProject(page, "Series icon design");
  await page.goto(`/projects/${id}/chart`);
  await page.locator(".chart-choice").filter({hasText: "line"}).getByRole("button", {name: "Select"}).click();
  await expect(page.getByText("Current preview")).toBeVisible();
  await page.goto(`/projects/${id}/design`);
  const card = page.locator(".series-style-card").first();
  await card.getByText("Add series icon", {exact: true}).click();
  const png = await page.evaluate(() => {
    const canvas = document.createElement("canvas");
    canvas.width = canvas.height = 5000;
    const ctx = canvas.getContext("2d")!;
    ctx.fillStyle = "#139c64";
    ctx.fillRect(500, 500, 4000, 4000);
    ctx.fillStyle = "#ffd554";
    ctx.fillRect(500, 2000, 4000, 1000);
    return canvas.toDataURL().split(",")[1]!;
  });
  const uploads: number[] = [];
  page.on("response", response => {
    if (response.url().endsWith("/design-images")) uploads.push(response.status());
  });
  const saved = page.waitForResponse(r => r.ok() && r.request().method() === "PUT" &&
    r.url().endsWith(`/v1/projects/${id}/design`));
  await card.locator('input[type="file"]').setInputFiles({
    name: "icon.png", mimeType: "image/png", buffer: Buffer.from(png, "base64"),
  });
  const project = (await (await saved).json()).project;
  expect(uploads).toEqual([422, 200]);
  expect(project.design_profile.series_styles[project.selected_series[0].source].icon.shape).toBe("circle");
  await page.reload();
  await card.getByText("Edit series icon", {exact: true}).click();
  await expect(card.getByLabel("Icon shape")).toHaveValue("circle");
  const size = card.getByRole("slider", {name: "Endpoint circle size"});
  await expect(size).toHaveValue("32");
  await size.press("End");
  await card.getByRole("button", {name: "Apply icon settings"}).click();
  await expect(card.getByRole("button", {name: "Apply icon settings"})).toHaveCount(0);
  await page.reload();
  await card.getByText("Edit series icon", {exact: true}).click();
  await expect(size).toHaveValue("72");
  await expect(page.getByRole("img", {name: /PNG preview of Series icon design/})).toBeVisible();
  await page.screenshot({path: info.outputPath("series-icon.png")});
  await page.setViewportSize({width: 390, height: 844});
  await card.getByLabel("Icon shape").scrollIntoViewIfNeeded();
  expect(await card.locator(".series-icon-editor").evaluate(
    element => element.scrollWidth - element.clientWidth)).toBeLessThanOrEqual(1);
  await page.screenshot({path: info.outputPath("series-icon-mobile.png")});
  await card.getByRole("button", {name: "Remove icon", exact: true}).click();
  await expect(card.getByText("Add series icon", {exact: true})).toBeVisible();
});

test("CSV project completes review, story, design, export, reload, and re-export", async ({ page }) => {
  test.setTimeout(90_000);
  const projectId = await createWideCsvProject(page, "Browser CSV project");

  await page.goto(`/projects/${projectId}/chart`);
  await page.locator(".chart-choice").filter({ hasText: "line" }).getByRole("button", { name: "Select" }).click();
  await expect(page.getByText("Current preview")).toBeVisible();

  await page.goto(`/projects/${projectId}/highlights`);
  await expect(page.getByRole("navigation", { name: "Project workflow" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Build your story" })).toBeVisible();
  await expect(page.getByText("Data movements", {exact: true})).toBeVisible();
  await expect(page.getByText("AI Research").first()).toBeVisible();
  const movementHelp = page.getByRole("button", {name: "Movement highlights help"});
  await movementHelp.focus();
  await expect(page.getByRole("tooltip").filter({hasText: "notable rises, falls, and turning points"})).toBeVisible();
  await expect(page.locator(".movement-candidate-card").first().locator(".mini-preview-frame")).toBeVisible();
  await page.getByRole("button", { name: "Add highlight", exact: true }).first().click();
  const detectedCard = page.locator(".movement-candidate-card.selected");
  await expect(detectedCard.getByText("Default title suggestions")).toBeVisible();
  await expect(detectedCard.getByRole("button", {name: "Default title suggestions help"})).toBeVisible();
  await expect(detectedCard.getByRole("button", {name: "Create with AI help"})).toBeVisible();
  await expect(detectedCard.getByRole("button", {name: "Manual title editing help"})).toBeVisible();
  await expect(detectedCard.locator(".title-choice-divider")).toHaveText("OR");
  await expect(page.getByRole("button", {name: "Create with AI", exact: true})).toBeVisible();
  const defaultTitles = detectedCard.getByRole("radiogroup", {name: "Default title suggestions"}).getByRole("radio");
  const selectedDefaultTitle = await defaultTitles.nth(1).innerText();
  await defaultTitles.nth(1).click();
  await expect(detectedCard.locator(".story-copy-summary q")).toHaveText(selectedDefaultTitle);
  const detectedTitle = await detectedCard.locator(".story-copy-summary q").textContent();
  await detectedCard.getByRole("button", {name: "Done"}).last().click();
  await expect(detectedCard.getByText("Default title suggestions")).not.toBeVisible();
  await expect(detectedCard.getByRole("button", {name: "Edit title"})).toBeVisible();
  await expect(detectedCard.locator(".story-copy-summary q")).toHaveText(detectedTitle ?? "");
  await detectedCard.getByRole("button", {name: "Edit title"}).click();
  await expect(detectedCard.getByText("Default title suggestions")).toBeVisible();
  await expect(page.getByRole("heading", {name: "Selected highlights"})).toBeVisible();
  await page.getByRole("tab", {name: /AI Research/}).click();
  await expect(page.getByRole("heading", {name: "Find relevant external events"})).toBeVisible();
  await page.getByRole("button", {name: "AI Research help"}).focus();
  await expect(page.getByRole("tooltip").filter({hasText: "concrete, dated events"})).toBeVisible();
  await page.getByRole("tab", {name: /Data movements/}).click();
  await expect(page.locator(".movement-candidate-card.selected")).toHaveCount(1);
  await page.getByRole("button", {name: "Remove Anthropic"}).click();
  await expect(page.locator(".movement-candidate-card.selected")).toHaveCount(0);
  const manual = page.locator(".manual-highlight-disclosure");
  await manual.locator("summary").click();
  await manual.locator("select").selectOption({ index: 1 });
  await manual.getByLabel("Start timestamp (UTC)").fill("2026-01-01T00:00");
  await manual.getByLabel("End timestamp (UTC)").fill("2026-02-01T00:00");
  await manual.getByRole("button", { name: "Add manual highlight" }).click();
  await expect(page.getByRole("status").filter({hasText: "Manual highlight added with a default title."})).toBeVisible();
  const selectedCard = page.locator(".manual-story-moment");
  await expect(selectedCard.getByText("Default title suggestions")).toBeVisible();
  const copyInput = selectedCard.getByLabel("Current title", {exact: true});
  await copyInput.fill("A manual\nverified highlight.");
  await selectedCard.getByRole("button", {name: "Done"}).last().click();
  await expect(page.getByRole("status").filter({hasText: "Manual title saved."})).toBeVisible();
  await expect(selectedCard.getByRole("button", {name: "Edit title"})).toBeVisible();
  await expect(selectedCard.locator(".story-copy-summary q")).toHaveText("A manual verified highlight.");
  await selectedCard.getByRole("button", {name: "Edit title"}).click();
  await expect(selectedCard.getByLabel("Current title", {exact: true})).toHaveValue("A manual\nverified highlight.");
  await expect(page.getByRole("navigation", {name: "Project workflow"}).getByText("Text", {exact: true})).toHaveCount(0);
  await page.goto(`/projects/${projectId}/text`);
  await expect(page).toHaveURL(`/projects/${projectId}/highlights`);

  await page.goto(`/projects/${projectId}/design`);

  await expect(page.getByRole("button", {name: "Aspect ratio help"})).toHaveCount(0);
  await expect(page.getByRole("button", {name: "Video duration help"})).toHaveCount(0);
  await expect(page.getByRole("button", {name: "Line animation help"})).toBeVisible();
  await page.getByRole("button", { name: /dark/i }).click();
  await expect(page.getByText("Preview ready.")).toBeVisible();
  await page.getByRole("link", {name: "Continue to export", exact: true}).first().click();
  const exportUrl = page.url();
  await page.getByRole("link", {name: "Skip to content", exact: true}).focus();
  await page.keyboard.press("Enter");
  await expect(page.locator("main")).toBeFocused();
  await expect(page).toHaveURL(exportUrl);
  await expect(page.getByRole("heading", {name: "Export your chart", exact: true})).toBeVisible();
  await page.getByRole("button", {name: "Aspect ratio help"}).hover();
  await expect(page.getByRole("tooltip").filter({hasText: "same shape"})).toBeVisible();
  await expect(page.getByRole("button", {name: "Video duration help"})).toBeVisible();
  await exportFormat(page, "html");
  await exportFormat(page, "mp4");
  const artifacts = page.locator(".export-download-list");
  await expect(artifacts.getByText("PNG", { exact: true }).first()).toBeVisible();
  await expect(artifacts.getByText("HTML", { exact: true })).toBeVisible();
  await expect(artifacts.getByText("MP4", { exact: true })).toBeVisible();
  await expect(page.getByRole("link", { name: "Download HTML" })).toBeVisible();

  await page.reload();
  await expect(page.getByRole("heading", {name: "Downloads", exact: true})).toBeVisible();
  await exportFormat(page, "html");
  await expect(page.getByText("HTML export complete.")).toBeVisible();
});

test("design without a selected chart has an actionable empty state", async ({page}) => {
  const id = await createWideCsvProject(page, "Choose a chart first");
  await page.goto(`/projects/${id}/design`);
  await expect(page.locator(".design-preview-placeholder")).toHaveAttribute("aria-busy", "false");
  await expect(page.getByRole("link", {name: "Choose a chart", exact: true})).toHaveAttribute("href", `/projects/${id}/chart`);
  await expect(page.getByText("Preparing preview...", {exact: true})).toHaveCount(0);
  await expect(page.getByRole("button", {name: /Export PNG|Export MP4/})).toHaveCount(0);
  await page.getByRole("link", {name: "Continue to export", exact: true}).first().click();
  await expect(page.getByRole("button", {name: "Export MP4", exact: true})).toBeDisabled();
  await expect(page.getByText("Choose a compatible chart before exporting.")).toBeVisible();
  await page.getByRole("link", {name: "Choose a chart", exact: true}).click();
  await expect(page).toHaveURL(`/projects/${id}/chart`);
});

test("all supported import sources can be reviewed and persisted", async ({ page }) => {
  await createCsvFilesProject(page);
  await createTableProject(page);
  await createPolymarketProject(page);
});

test("Polymarket refresh preserves compatible selections and range", async ({ page }) => {
  await page.goto("/import");
  await page.getByRole("button", { name: "Polymarket URL" }).click();
  await page.getByLabel("Event URL").fill("https://polymarket.com/event/fixture-event");
  await page.getByRole("button", { name: "Load event" }).click();
  await expect(page.getByRole("checkbox", { name: "Alpha" })).toBeChecked();
  await page.getByRole("checkbox", { name: "Alpha" }).uncheck();
  const selectedStart = await page.getByLabel("Start date and time").inputValue();
  await page.getByRole("button", { name: "Load event" }).click();

  await expect(page.getByRole("checkbox", { name: "Alpha" })).not.toBeChecked();
  await expect(page.getByRole("checkbox", { name: "Beta" })).toBeChecked();
  await expect(page.getByLabel("Start date and time")).toHaveValue(selectedStart);
});

test("Polymarket continue reuses the loaded preview until revalidation is needed", async ({ page }) => {
  let previewRequests = 0;
  page.on("request", (request) => {
    if (request.method() === "POST" && request.url().includes("/v1/imports/polymarket/preview")) previewRequests += 1;
  });
  await page.goto("/import");
  await page.getByRole("button", { name: "Polymarket URL" }).click();
  await page.getByLabel("Event URL").fill("https://polymarket.com/event/fixture-event");
  await page.getByRole("button", { name: "Load event" }).click();
  await expect(page.getByText("Fixture Polymarket event")).toBeVisible();
  await page.getByRole("button", { name: "Continue to chart selection" }).click();
  await page.waitForURL(/\/projects\/[^/]+\/chart$/);

  expect(previewRequests).toBe(1);
});

test("export status connection failure can resume without a duplicate job", async ({page}) => {
  const id = await createWideCsvProject(page, "Export connection recovery");
  await page.goto(`/projects/${id}/chart`);
  await page.locator('[data-chart-choice="line"] button').click();
  await expect(page.getByRole("button", {name: "Refresh preview", exact: true})).toBeEnabled();
  await page.goto(`/projects/${id}/design#export`);
  await expect(page.locator("#export .save-status")).toHaveText("Preview ready.");
  let interrupted = false;
  let submitted = 0;
  page.on("request", call => {
    if (call.method() === "POST" && call.url().endsWith(`/projects/${id}/exports`) && call.postDataJSON().format === "mp4") submitted += 1;
  });
  await page.route("**/api/plotize/v1/jobs/*", async route => {
    const response = await route.fetch();
    const data = await response.json();
    if (data.format === "mp4" && !interrupted) {
      interrupted = true;
      await route.abort("failed");
    } else await route.fulfill({response});
  });
  await page.getByRole("button", {name: "Export MP4", exact: true}).click();
  await expect(page.locator(".inline-error")).toContainText("Could not check progress");
  await expect(page.getByRole("progressbar")).toHaveCount(0);
  await expect(page.locator(".loading-status")).toHaveCount(0);
  await expect(page.getByRole("button", {name: "Export MP4", exact: true})).toBeDisabled();
  await page.getByRole("button", {name: "Check export status", exact: true}).click();
  await expect(page.locator("#export .save-status")).toHaveText("MP4 export complete.");
  await expect(page.getByRole("link", {name: "Download MP4", exact: true}).first()).toBeVisible();
  expect(submitted).toBe(1);
});

test("an old preview remains visible and a stuck refresh does not block MP4 export", async ({page}) => {
  const id = await createWideCsvProject(page, "Saved project preview");
  await page.goto(`/projects/${id}/chart`);
  await page.locator('[data-chart-choice="line"] button').click();
  await expect(page.getByRole("button", {name: "Refresh preview", exact: true})).toBeEnabled();
  await page.route(`**/api/plotize/v1/projects/${id}/artifacts`, async route => {
    const response = await route.fetch();
    const artifacts = await response.json();
    await route.fulfill({response, json: artifacts.map((artifact: {format: string}) =>
      artifact.format === "png" ? {...artifact, current_renderer: false} : artifact)});
  });
  const queuedPreview = (job: {format: string}) => job.format === "png"
    ? {...job, status: "queued", artifact_id: null} : job;
  await page.route(`**/api/plotize/v1/projects/${id}/exports`, async route => {
    const response = await route.fetch();
    await route.fulfill({response, json: queuedPreview(await response.json())});
  });
  let previewPolls = 0;
  await page.route("**/api/plotize/v1/jobs/*", async route => {
    const response = await route.fetch();
    const result = await response.json();
    if (result.format === "png") previewPolls += 1;
    await route.fulfill({response, json: queuedPreview(result)});
  });
  await page.clock.install();
  await page.goto(`/projects/${id}/design#export`);
  const preview = page.locator("#design-preview");
  await expect(preview.getByRole("img", {name: /PNG preview of Saved project preview/})).toBeVisible();
  await expect(preview.getByText("Updating preview...", {exact: true})).toBeVisible();
  const exportButton = page.getByRole("button", {name: "Export MP4", exact: true});
  await expect(exportButton).toBeEnabled();
  await expect.poll(() => previewPolls).toBeGreaterThan(0);
  await page.clock.fastForward(46_000);
  await expect(preview.getByRole("alert")).toContainText("Preview is still queued");
  const refresh = preview.getByRole("button", {name: "Refresh preview", exact: true});
  await expect(refresh).toBeEnabled();
  await refresh.click();
  await expect(preview.getByText("Updating preview...", {exact: true})).toBeVisible();
  await exportButton.click();
  await expect(page.locator("#export .save-status")).toHaveText("MP4 export complete.");
  await expect(preview.getByText("Updating preview...", {exact: true})).toHaveCount(0);
});

test("a rejected queued cancellation does not stop export progress", async ({page}) => {
  const id = await createWideCsvProject(page, "Cancellation race");
  await page.goto(`/projects/${id}/chart`);
  await page.locator('[data-chart-choice="line"] button').click();
  await expect(page.getByRole("link", {name: "Continue to highlights"})).toBeVisible({timeout: 20_000});
  await page.goto(`/projects/${id}/design#export`);
  await expect(page.locator("#export .save-status")).toHaveText("Preview ready.", {timeout: 20_000});
  let markHeld!: () => void;
  let release!: () => void;
  const held = new Promise<void>(resolve => {markHeld = resolve;});
  const gate = new Promise<void>(resolve => {release = resolve;});
  await page.route("**/api/plotize/v1/jobs/*", async route => {
    const response = await route.fetch();
    if ((await response.json()).format === "mp4") {markHeld(); await gate;}
    await route.fulfill({response});
  });
  try {
    await page.getByRole("button", {name: "Export MP4", exact: true}).click();
    await held;
    const cancelled = page.waitForResponse(response => response.request().method() === "POST" && response.url().endsWith(":cancel"));
    await page.getByRole("button", {name: "Cancel export", exact: true}).click();
    expect((await cancelled).status()).toBe(409);
    await expect(page.getByRole("progressbar", {name: "Export progress"})).toBeVisible();
    await expect(page.getByRole("button", {name: "Working...", exact: true})).toBeDisabled();
    release();
    await expect(page.locator("#export .save-status")).toHaveText("MP4 export complete.");
    await expect(page.getByRole("progressbar")).toHaveCount(0);
    await expect(page.locator(".loading-status")).toHaveCount(0);
    await expect(page.locator(".inline-error")).toHaveCount(0);
  } finally {release();}
});

test("long operations show loaders and disable duplicate actions", async ({ page }) => {
  await page.route("**/api/plotize/v1/imports/polymarket/preview", async (route) => {
    await new Promise((resolve) => setTimeout(resolve, 250));
    await route.continue();
  });
  await page.route(/research-highlights.*discover/, async (route) => {
    await new Promise((resolve) => setTimeout(resolve, 300));
    await route.continue();
  });
  await page.goto("/import");
  await page.getByRole("button", { name: "Polymarket URL" }).click();
  await page.getByLabel("Event URL").fill("https://polymarket.com/event/fixture-event");
  await page.getByRole("button", { name: "Load event" }).click();
  await expect(page.getByRole("status").filter({ hasText: "Loading Polymarket data" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Loading event..." })).toBeDisabled();
  await expect(page.getByText("Fixture Polymarket event")).toBeVisible();
  await expect(page.getByRole("status").filter({ hasText: "Loading Polymarket data" })).toHaveCount(0);

  const projectId = await createWideCsvProject(page, "Loading states");
  await page.goto(`/projects/${projectId}/chart`);
  await page.locator(".chart-choice").filter({ hasText: "line" }).getByRole("button", { name: "Select" }).click();
  await page.goto(`/projects/${projectId}/highlights`);
  await page.getByRole("button", { name: "Add highlight", exact: true }).first().click();
  await page.getByRole("tab", { name: /AI Research/ }).click();
  await page.getByRole("button", { name: "Find relevant events" }).click();
  const dialog = page.getByRole("dialog", { name: "What is this data about?" });
  await dialog.getByLabel("What is this data about?").fill("Model market shares");
  await dialog.getByRole("button", { name: "Save and continue" }).click();
  await expect(page.getByRole("status").filter({ hasText: "Researching external events" })).toBeVisible();
  await expect(page.locator(".research-discovery .primary-action")).toBeDisabled();
  await expect(page.locator(".research-event-card")).toHaveCount(1);
  await expect(page.getByRole("status").filter({ hasText: "Researching external events" })).toHaveCount(0);

  await page.goto(`/projects/${projectId}/design#export`);
  await page.getByRole("button", {name: "MP4 format", exact: true}).click();
  await page.getByRole("button", { name: "Export MP4" }).click();
  await expect(page.getByRole("status").filter({ hasText: "Rendering video" })).toBeVisible();
  await expect(page.getByRole("button", { name: /Working/ })).toBeDisabled();
  await expect(page.locator("#export .save-status")).toHaveText("MP4 export complete.");
  await expect(page.locator("#export .save-status")).toBeVisible();
  await expect(page.getByRole("status").filter({ hasText: "Rendering video" })).toHaveCount(0);
});

test("confident import suggestions are visible without hiding diagnostics", async ({ page }) => {
  await page.goto("/import");
  await page.locator('input[type="file"]').setInputFiles(path.join(fixtures, "csv_multi_wide.csv"));
  await page.getByRole("button", { name: "Review data" }).click();

  await expect(page.getByRole("heading", { name: "We found a multi-series time series" })).toBeVisible();
  await expect(page.getByText("High confidence").first()).toBeVisible();
  await expect(page.locator(".diagnostics details")).not.toHaveAttribute("open");
  await page.getByText("Data preview and issues", {exact: true}).click();
  await expect(page.getByRole("region", {name: "Selected data preview"}).getByRole("columnheader", {name: "timestamp"})).toBeVisible();
  await page.getByText("Data preview and issues", {exact: true}).click();
  await expect(page.getByRole("heading", { name: "Confirm interpretation" })).toBeVisible();
  await expect(page.getByLabel("Data shape", {exact: true})).toHaveValue("wide");
  await expect(page.getByLabel("Time column", {exact: true})).toHaveValue("timestamp");
  await expect(page.getByRole("checkbox", { name: "OpenAI" })).toBeChecked();
  await expect(page.getByRole("checkbox", { name: "Anthropic" })).toBeChecked();
  await expect(page.getByRole("button", { name: "Change interpretation" })).toHaveCount(0);
  await expect(page.locator(".review-section details").last()).not.toHaveAttribute("open", "");

  const importHelp = page.getByRole("button", { name: "CSV file help" });
  await importHelp.hover();
  const importTooltip = page.getByRole("tooltip").filter({ hasText: "CSV, TSV, or TXT" });
  await expect(importTooltip).toBeVisible();
  const tooltipLayout = await importTooltip.evaluate((element) => {
    const bounds = element.getBoundingClientRect();
    return {
      bottom: bounds.bottom,
      fitsHeight: element.scrollHeight <= element.clientHeight + 1,
      fitsWidth: element.scrollWidth <= element.clientWidth + 1,
      left: bounds.left,
      right: bounds.right,
      top: bounds.top,
    };
  });
  const viewport = page.viewportSize();
  expect(tooltipLayout.fitsHeight).toBe(true);
  expect(tooltipLayout.fitsWidth).toBe(true);
  expect(tooltipLayout.left).toBeGreaterThanOrEqual(0);
  expect(tooltipLayout.top).toBeGreaterThanOrEqual(0);
  expect(tooltipLayout.right).toBeLessThanOrEqual(viewport?.width ?? 1280);
  expect(tooltipLayout.bottom).toBeLessThanOrEqual(viewport?.height ?? 720);
  const fieldLayout = await importHelp.locator("xpath=../..").evaluate((field) => {
    const label = field.querySelector("label > span")?.getBoundingClientRect();
    const icon = field.querySelector(".info-tooltip-trigger")?.getBoundingClientRect();
    return label && icon
      ? Math.abs(label.top + label.height / 2 - (icon.top + icon.height / 2))
      : Number.POSITIVE_INFINITY;
  });
  expect(fieldLayout).toBeLessThanOrEqual(4);
  await page.mouse.move(0, 0);
  await importHelp.click();
  await expect(importTooltip).toBeVisible();
  await importHelp.press("Escape");
  await expect(importTooltip).toHaveCount(0);
  await expect(importHelp).toBeFocused();
  await page.getByRole("button", { name: "Interpretation help" }).focus();
  await expect(page.getByRole("tooltip").filter({ hasText: "proposes how to use your table" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Simple time series help" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Multi-series / wide help" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Long / tidy help" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Static categorical help" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Time series with multiple value columns help" })).toBeVisible();
  await expect(page.getByText("Plotize parses and validates every source in the API")).toHaveCount(0);
});

test("review keeps numeric value columns visible and editable", async ({ page }) => {
  await page.goto("/import");
  await page.locator('input[type="file"]').setInputFiles(path.join(fixtures, "csv_multi_wide.csv"));
  await page.getByRole("button", { name: "Review data" }).click();

  await expect(page.getByRole("checkbox", { name: "OpenAI" })).toBeVisible();
  await expect(page.getByRole("checkbox", { name: "Anthropic" })).toBeVisible();
  await page.getByLabel("Unit", {exact: true}).selectOption("percent");
  await page.getByRole("checkbox", { name: "OpenAI" }).check();
  await page.getByRole("checkbox", { name: "Anthropic" }).check();
  await page.getByRole("checkbox", { name: "Google" }).check();
  await page.getByRole("button", { name: "Continue to chart selection" }).click();
  await page.waitForURL(/\/projects\/[^/]+\/chart$/);
  await expect(page.getByRole("navigation", { name: "Project workflow" }).getByText("Confirm interpretation")).toHaveCount(0);
});

test("ambiguous table import keeps confirmation visible", async ({ page }) => {
  await page.goto("/import");
  await page.getByRole("button", { name: "Pasted table" }).click();
  await page.getByLabel("Table text", {exact: true}).fill("when,value\n03/04/2026,1\n04/05/2026,2");
  await page.getByRole("button", { name: "Review data" }).click();
  await expect(page.getByRole("heading", { name: "Confirm interpretation" })).toBeVisible();
  await expect(page.getByLabel("Data shape", {exact: true})).toBeVisible();
  await expect(page.getByLabel("Time column", {exact: true})).toBeVisible();
});

test("design waits for a pause before saving a title and persists display labels", async ({ page }) => {
  const projectId = await createWideCsvProject(page, "Debounced design");
  await page.goto(`/projects/${projectId}/chart`);
  await page.locator(".chart-choice").filter({ hasText: "line" }).getByRole("button", { name: "Select" }).click();
  await page.goto(`/projects/${projectId}/design`);

  let designSaves = 0;
  page.on("request", (request) => {
    if (request.method() === "PUT" && request.url().includes(`/v1/projects/${projectId}/design`)) designSaves += 1;
  });
  await page.getByRole("textbox", { name: "Chart title" }).fill("A patient title preview");
  await page.waitForTimeout(250);
  expect(designSaves).toBe(0);
  await expect.poll(() => designSaves, { timeout: 5000 }).toBe(1);

  await page.getByText("More chart controls").click();
  await expect(page.getByRole("button", {name: "Responsive sizing help"})).toBeVisible();
  await expect(page.getByRole("button", {name: "Show axis titles help"})).toBeVisible();
  await expect(page.getByRole("button", {name: "Highlight settings help"})).toBeVisible();
  const label = page.getByLabel("OpenAI display name");
  await label.fill("OpenAI\\nLabs");
  await expect(label).toHaveValue("OpenAI\nLabs");
  await page.waitForTimeout(250);
  expect(designSaves).toBe(1);
  await expect.poll(() => designSaves, { timeout: 5000 }).toBe(2);
  await expect(page.getByText("24 px", { exact: true }).first()).toBeVisible();
});

test("dynamic value axis defaults on for bars and persists across line selection", async ({page}) => {
  const projectId = await createWideCsvProject(page, "Dynamic axis settings");
  await page.goto(`/projects/${projectId}/chart`);
  await page.locator('[data-chart-choice="horizontal_bar"]').getByRole("button", {name: "Select"}).click();
  await page.goto(`/projects/${projectId}/design`);
  const toggle = page.getByRole("checkbox", {name: "Dynamic value axis", exact: true});
  await expect(toggle).toBeChecked();
  await expect(toggle).toBeEnabled();
  const disabled = page.waitForResponse((response) => response.request().method() === "PUT" && response.url().includes(`/v1/projects/${projectId}/design`) && response.status() === 200);
  await toggle.uncheck();
  await disabled;
  await expect(toggle).not.toBeChecked();
  await page.reload();
  await expect(toggle).not.toBeChecked();
  await page.goto(`/projects/${projectId}/chart`);
  await page.locator(".chart-choice").filter({hasText: "line"}).getByRole("button", {name: "Select"}).click();
  await page.goto(`/projects/${projectId}/design`);
  await expect(toggle).not.toBeChecked();
  await expect(toggle).toBeEnabled();
  const enabled = page.waitForResponse((response) => response.request().method() === "PUT" && response.url().includes(`/v1/projects/${projectId}/design`) && response.status() === 200);
  await toggle.check();
  await enabled;
  await page.reload();
  await expect(toggle).toBeChecked();
});

test("design can apply and reset presentation-only data scaling", async ({ page }) => {
  const projectId = await createWideCsvProject(page, "Scaled presentation");
  await page.goto(`/projects/${projectId}/chart`);
  await page.locator(".chart-choice").filter({ hasText: "line" }).getByRole("button", { name: "Select" }).click();
  await page.goto(`/projects/${projectId}/design`);

  const scaling = page.getByLabel("Data scaling start value");
  await expect(scaling).toBeVisible();
  await scaling.fill("1000");
  await page.getByRole("button", { name: "Apply", exact: true }).click();
  await expect(page.getByRole("button", { name: "Reset", exact: true })).toBeVisible();

  await page.reload();
  await expect(page.getByLabel("Data scaling start value")).toHaveValue("1000");
  await page.getByRole("button", { name: "Reset", exact: true }).click();
  await expect(page.getByLabel("Data scaling start value")).toHaveValue("");
});

test("text debounce resets for three seconds and blur, navigation, and export flush drafts", async ({page}) => {
  const projectId = await createWideCsvProject(page, "Draft flushes");
  await page.goto(`/projects/${projectId}/chart`);
  await page.locator(".chart-choice").filter({hasText: "line"}).getByRole("button", {name: "Select"}).click();
  await page.goto(`/projects/${projectId}/design`);
  const title = page.getByRole("textbox", {name: "Chart title"});
  await expect(title).toBeEnabled();
  await expect(page.locator("img.design-preview")).toBeVisible();
  let saves = 0;
  page.on("request", (request) => {
    if (request.method() === "PUT" && request.url().includes(`/v1/projects/${projectId}/design`)) saves++;
  });
  await title.fill("First draft");
  await page.waitForTimeout(1600);
  await title.fill("Final draft");
  await page.waitForTimeout(1600);
  expect(saves).toBe(0);
  await expect(title).toHaveValue("Final draft");
  await expect.poll(() => saves, {timeout: 2500}).toBe(1);
  await expect(page.getByText("Preview ready.", {exact: true})).toBeVisible({timeout: 20_000});
  await title.fill("Flushed on blur");
  await title.press("Tab");
  await expect.poll(() => saves, {timeout: 5000}).toBe(2);
  await expect(title).toBeEnabled();
  await title.fill("Flushed on navigation");
  await page.getByRole("navigation", {name: "Main navigation"}).getByRole("link", {name: "Projects", exact: true}).click();
  await expect(page).toHaveURL(/\/projects$/);
  expect(saves).toBe(3);
  await page.goto(`/projects/${projectId}/design`);
  await expect(title).toHaveValue("Flushed on navigation");
  await expect(title).toBeEnabled();
  await title.fill("Flushed before export");
  await page.getByRole("link", {name: "Continue to export", exact: true}).first().dispatchEvent("click");
  await expect.poll(() => saves, {timeout: 1500}).toBe(4);
  await expect(page).toHaveURL(`/projects/${projectId}/design#export`);
  await page.getByRole("button", {name: "PNG format", exact: true}).click();
  await page.getByRole("button", {name: "Export PNG", exact: true}).click();
  await expect(page.locator("#export .save-status")).toHaveText("PNG export complete.", {timeout: 15000});
  await expect(page.locator("#export .save-status")).toBeVisible();
  await expect(page.locator(".loading-status")).toHaveCount(0);
  await page.reload();
  await page.getByRole("link", {name: "Back to design", exact: true}).click();
  await expect(title).toHaveValue("Flushed before export");
});

test("Design can reuse an earlier project's style without replacing the current title", async ({page}) => {
  const source = await createWideCsvProject(page, "Earlier design");
  const sourcePath = `/api/plotize/v1/projects/${source}`;
  const sourceProject = await (await page.request.get(sourcePath)).json();
  expect((await page.request.put(`${sourcePath}/design`, {
    data: {expected_revision: sourceProject.revision, background_color: "#332244", chart_title: "Do not copy"},
  })).ok()).toBeTruthy();
  const target = await createWideCsvProject(page, "Current chart");
  await page.goto(`/projects/${target}/chart`);
  await page.locator('[data-chart-choice="line"] button').click();
  await page.goto(`/projects/${target}/design`);
  await page.getByText("Reuse a project design", {exact: true}).click();
  const select = page.getByLabel("Copy from project");
  await expect(select.locator(`option[value="${source}"]`)).toHaveCount(1);
  await expect(select.locator(`option[value="${target}"]`)).toHaveCount(0);
  await select.selectOption(source);
  await page.getByRole("button", {name: "Apply saved design"}).click();
  await expect(page.getByText("Design applied.", {exact: true})).toBeVisible();
  await expect(page.getByLabel("Background color hex value")).toHaveValue("#332244");
  await expect(page.getByRole("textbox", {name: "Chart title"})).not.toHaveValue("Do not copy");
  await expect(page.getByRole("img", {name: /PNG preview of Current chart/})).toBeVisible();
  await page.reload();
  await expect(page.getByLabel("Background color hex value")).toHaveValue("#332244");
});

test("color controls debounce valid hex and reject invalid input", async ({page}) => {
  const projectId = await createWideCsvProject(page, "Color controls");
  await page.goto(`/projects/${projectId}/chart`);
  await page.locator(".chart-choice").filter({hasText: "line"}).getByRole("button", {name: "Select"}).click();
  await page.goto(`/projects/${projectId}/design`);
  let designSaves = 0;
  page.on("request", (request) => {
    if (request.method() === "PUT" && request.url().includes(`/v1/projects/${projectId}/design`)) designSaves += 1;
  });

  const hex = page.getByLabel("Background color hex value");
  await expect(page.getByText("Preview ready.", {exact: true})).toBeVisible({timeout: 20_000});
  await hex.fill("#FF6600");
  await page.waitForTimeout(100);
  expect(designSaves).toBe(0);
  await expect.poll(() => designSaves, {timeout: 5000}).toBe(1);
  await hex.fill("not-a-color");
  await expect(hex).toHaveAttribute("aria-invalid", "true");
  await page.waitForTimeout(350);
  expect(designSaves).toBe(1);
});

test("dragging a color picker saves the final color and refreshes preview once", async ({page}) => {
  const projectId = await createWideCsvProject(page, "Picker debounce");
  await page.goto(`/projects/${projectId}/chart`);
  await page.locator(".chart-choice").filter({hasText: "line"}).getByRole("button", {name: "Select"}).click();
  await page.goto(`/projects/${projectId}/design`);
  await expect(page.getByRole("img", {name: /PNG preview of Picker debounce/})).toBeVisible();
  const colors: string[] = [];
  let previewRequests = 0;
  page.on("request", (request) => {
    if (request.method() === "PUT" && request.url().endsWith(`/v1/projects/${projectId}/design`)) {
      colors.push(request.postDataJSON().background_color);
    }
    if (request.method() === "POST" && request.url().endsWith(`/v1/projects/${projectId}/exports`)) {
      previewRequests += 1;
    }
  });
  const picker = page.getByLabel("Background color picker");
  await page.clock.install();
  await page.clock.pauseAt(new Date(Date.now() + 1000));
  await picker.evaluate((input: HTMLInputElement) => {
    const setValue = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!;
    for (const color of ["#662211", "#995522", "#bb8833"]) {
      setValue.call(input, color);
      input.dispatchEvent(new Event("input", {bubbles: true}));
      input.dispatchEvent(new Event("change", {bubbles: true}));
    }
  });
  await page.clock.runFor(2900);
  expect(colors).toEqual([]);
  expect(previewRequests).toBe(0);
  await page.clock.resume();
  await expect.poll(() => colors, {timeout: 6000}).toEqual(["#BB8833"]);
  await expect.poll(() => previewRequests).toBe(1);
  await expect(page.getByText("Preview ready.", {exact: true})).toBeVisible({timeout: 20_000});
  expect(colors).toEqual(["#BB8833"]);
  expect(previewRequests).toBe(1);
});

test("highlight titles autosave after three seconds and keep the chosen text across navigation", async ({page}) => {
  const projectId = await createWideCsvProject(page, "Highlight draft saves");
  await page.goto(`/projects/${projectId}/chart`);
  await page.locator(".chart-choice").filter({hasText: "line"}).getByRole("button", {name: "Select"}).click();
  await page.goto(`/projects/${projectId}/highlights`);
  await page.getByRole("button", {name: "Add highlight", exact: true}).first().click();
  const card = page.locator(".movement-candidate-card.selected");
  const title = card.getByRole("textbox", {name: "Current title", exact: true});
  await title.fill("A patiently saved highlight title");
  await page.waitForTimeout(1200);
  await expect(card.locator(".story-copy-summary q")).not.toHaveText("A patiently saved highlight title");
  await expect(card.locator(".story-copy-summary q")).toHaveText("A patiently saved highlight title", {timeout: 5000});
  await title.fill("This title is flushed by Done");
  await card.getByRole("button", {name: "Done", exact: true}).last().click();
  await expect(title).not.toBeVisible();
  await expect(card.locator(".story-copy-summary q")).toHaveText("This title is flushed by Done");
  await card.getByRole("button", {name: "Edit title"}).click();
  await title.fill("Retained across navigation");
  await page.getByRole("navigation", {name: "Project workflow"}).getByRole("link", {name: /Design/}).click();
  await expect(page).toHaveURL(`/projects/${projectId}/design`);
  await page.goto(`/projects/${projectId}/highlights`);
  await expect(card.locator(".story-copy-summary q")).toHaveText("Retained across navigation");
});

test("failed text saves retain recoverable drafts across a hard reload", async ({page}) => {
  const projectId = await createWideCsvProject(page, "Recoverable title");
  await page.goto(`/projects/${projectId}/chart`);
  await page.locator(".chart-choice").filter({hasText: "line"}).getByRole("button", {name: "Select"}).click();
  await expect(page.getByRole("button", {name: "Refresh preview", exact: true})).toBeEnabled();
  await expect(page.locator("img.chart-preview")).toBeVisible();
  await page.goto(`/projects/${projectId}/design`);
  await expect(page.locator("img.design-preview")).toBeVisible();
  const title = page.getByRole("textbox", {name: "Chart title"});
  await page.route(`**/v1/projects/${projectId}/design`, async (route) => {
    if (route.request().method() === "PUT") await route.fulfill({status: 503, contentType: "application/json", body: JSON.stringify({detail: "Temporary save failure"})});
    else await route.continue();
  });
  await title.fill("My recovered title");
  await title.press("Tab");
  await expect(page.locator(".inline-error[role=alert]")).toBeVisible();
  await page.reload();
  await expect(title).toHaveValue("My recovered title");
  await page.unroute(`**/v1/projects/${projectId}/design`);
  const saved = page.waitForResponse((response) => response.request().method() === "PUT" && response.url().includes(`/v1/projects/${projectId}/design`) && response.status() === 200);
  await title.press("Tab");
  await saved;
  await expect(page.locator(".inline-error[role=alert]")).toHaveCount(0);
  await page.reload();
  await expect(title).toHaveValue("My recovered title");
});

test("design exposes direct title controls and keeps series color controls spacious", async ({page}) => {
  const projectId = await createWideCsvProject(page, "Presentation controls");
  await page.goto(`/projects/${projectId}/chart`);
  await page.locator(".chart-choice").filter({hasText: "line"}).getByRole("button", {name: "Select"}).click();
  await page.goto(`/projects/${projectId}/design`);

  await expect(page.getByRole("slider", {name: "Title size"})).toBeVisible();
  await expect(page.getByLabel("Title color hex value")).toBeVisible();
  await expect(page.getByRole("slider", {name: "Title border size"})).toBeVisible();
  await expect(page.getByLabel("Title border color hex value")).toBeVisible();
  await expect(page.getByText("Title style", {exact: true})).toHaveCount(0);
  await expect(page.getByLabel("Background image", {exact: true})).toBeEnabled();

  await page.getByText("More chart controls").click();
  const card = page.locator(".series-style-card").first();
  const label = card.getByLabel("OpenAI display name");
  const hex = card.getByRole("textbox", {name: /color hex value/i});
  const labelBox = await label.boundingBox();
  const hexBox = await hex.boundingBox();
  expect(labelBox).not.toBeNull();
  expect(hexBox).not.toBeNull();
  expect(hexBox!.x).toBeGreaterThan(labelBox!.x + labelBox!.width);
  expect(hexBox!.width).toBeGreaterThan(100);
});

test("AI context is requested once, reused, editable, and persisted", async ({page}) => {
  const projectId = await createWideCsvProject(page, "AI context project");
  await page.goto(`/projects/${projectId}/chart`);
  await page.locator(".chart-choice").filter({hasText: "line"}).getByRole("button", {name: "Select"}).click();
  await page.goto(`/projects/${projectId}/highlights`);
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await page.getByRole("button", {name: "Add highlight", exact: true}).first().click();

  await page.getByRole("tab", {name: /AI Research/}).click();
  await page.getByRole("button", {name: "Find relevant events"}).click();
  const dialog = page.getByRole("dialog", {name: "What is this data about?"});
  await expect(dialog).toBeVisible();
  const contextInput = dialog.getByLabel("What is this data about?");
  await expect(contextInput).toHaveValue("");
  await contextInput.fill("US consumer price index");
  await dialog.getByRole("button", {name: "Save and continue"}).click();

  await expect(page.locator(".research-event-card")).toHaveCount(1);
  await expect(page.getByText("A long raw search snippet that should never be the card summary.")).toHaveCount(0);
  await expect(page.locator(".research-event-card").getByText("1 source")).toBeVisible();
  await page.locator(".research-event-card").getByText("Sources and evidence").click();
  await expect(page.getByText("Event evidence / Fixture News")).toBeVisible();
  await expect(page.getByText("Date evidence / Fixture News")).toBeVisible();
  await expect(page.getByText("The event occurred on January 14.")).toBeVisible();
  await expect(page.getByText("AI context: US consumer price index")).toBeVisible();
  await page.locator(".ai-context-summary").getByRole("button", {name: "Edit"}).click();
  await contextInput.fill("US headline consumer price index");
  await dialog.getByRole("button", {name: "Save", exact: true}).click();
  await expect(page.getByText("AI context: US headline consumer price index")).toBeVisible();
  await page.getByRole("tab", {name: /Data movements/}).click();
  await page.getByRole("button", {name: "Create with AI", exact: true}).click();
  await expect(page.getByText("AI title suggestions")).toBeVisible();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await page.getByRole("button", {name: "Generate more AI titles"}).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);

  await page.getByRole("tab", {name: /AI Research/}).click();
  await page.getByRole("button", {name: "Search this focus"}).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(page.locator(".research-event-card").getByRole("heading", {name: "Context for US headline consumer price", exact: true})).toBeVisible();
  await expect(page.locator(".research-event-card").getByRole("heading", {name: "Context for US consumer price index", exact: true})).toBeVisible();
  await expect(page.locator(".research-event-card")).toHaveCount(2);
  await page.reload();
  await expect(page.getByText("AI context: US headline consumer price index")).toBeVisible();
});

for (const viewport of [{name: "desktop", width: 1440, height: 900}, {name: "mobile", width: 390, height: 844}]) {
  test(`custom highlights create, edit, reload and remove at ${viewport.name}`, async ({page}) => {
    test.setTimeout(90_000);
    await page.setViewportSize(viewport);
    const aiCalls: string[] = [];
    page.on("request", (request) => { if (/ai-options|research-highlights:discover|text:generate/.test(request.url())) aiCalls.push(request.url()); });
    const id = await createWideCsvProject(page, "Custom highlight test");
    await page.locator(".chart-choice").filter({hasText: "Follow changes over time"}).getByRole("button", {name: "Select", exact: true}).click();
    await page.goto(`/projects/${id}/highlights`);
    await expect(page.getByRole("form", {name: "Custom highlight"})).toHaveCount(0);
    await page.getByRole("button", {name: "+ Create custom highlight", exact: true}).click();
    const form = page.getByRole("form", {name: "Custom highlight"});
    await form.getByLabel("Title", {exact: true}).fill("My custom time range");
    await expect(form.getByLabel("Series (optional)")).toHaveValue("");
    await form.getByLabel("Start (UTC)").fill("2026-01-10T00:00");
    await form.getByLabel("End (UTC)").fill("2026-01-05T00:00");
    await form.getByRole("button", {name: "Add to your story"}).click();
    await expect(form.getByRole("alert")).toHaveText("Start must be before or equal to End.");
    await form.getByLabel("Start (UTC)").fill("2025-01-01T00:00");
    await form.getByRole("button", {name: "Add to your story"}).click();
    await expect(form.getByRole("alert")).toHaveText("Choose dates within the displayed data range.");
    await form.getByLabel("Start (UTC)").fill("2026-01-04T03:07");
    await form.getByLabel("End (UTC)").fill("2026-01-06T11:14");
    await form.scrollIntoViewIfNeeded();
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
    await page.screenshot({path: path.resolve(process.cwd(), `../../tools/ui-qa/ui-qa-results/screenshots/custom-highlight-${viewport.name}-form.viewport.png`)});
    await form.getByRole("button", {name: "Add to your story"}).click();
    await expect(form).toHaveCount(0);
    const story = page.getByRole("region", {name: "Selected story moments"});
    const row = story.locator('[data-story-type="manual"]');
    await expect(row.locator("q")).toHaveText("My custom time range");
    let saved = await (await page.request.get(`/api/plotize/v1/projects/${id}`)).json();
    const customId = saved.project.custom_highlights[0].id;
    expect(saved.project.custom_highlights[0].source_type).toBe("manual");
    expect(saved.project.custom_highlights[0].start_value).toBeUndefined();
    expect(saved.project.custom_highlights[0].series_id).toBeNull();
    await row.getByRole("button", {name: "Edit highlight"}).click();
    await form.getByLabel("Title", {exact: true}).fill("Edited custom title");
    await form.getByLabel("Series (optional)").selectOption({label: "Anthropic"});
    await form.getByRole("button", {name: "Save highlight"}).click();
    await expect(row.locator("q")).toHaveText("Edited custom title");
    await page.reload();
    await expect(row.locator("q")).toHaveText("Edited custom title");
    saved = await (await page.request.get(`/api/plotize/v1/projects/${id}`)).json();
    expect(saved.project.custom_highlights[0].id).toBe(customId);
    expect(saved.project.custom_highlights[0].series_id).toBeNull();
    expect(saved.project.custom_highlights[0].presentation_override.series_ids).toEqual([saved.project.selected_series[1].source]);
    await page.getByRole("button", {name: "+ Create custom highlight", exact: true}).click();
    await form.getByLabel("Title", {exact: true}).fill("Earlier custom moment");
    await form.getByLabel("Start (UTC)").fill("2026-01-02T12:00");
    await form.getByLabel("End (UTC)").fill("2026-01-03T12:00");
    await form.getByRole("button", {name: "Add to your story"}).click();
    await expect(story.locator("q")).toHaveText(["Earlier custom moment", "Edited custom title"]);
    await story.locator("li").filter({hasText: "Earlier custom moment"}).getByRole("button", {name: "Remove Custom highlight", exact: true}).click();
    await expect(row).toHaveCount(1);
    const previewResponse = page.waitForResponse(response =>
      response.url().includes("/v1/artifacts/") &&
      response.url().includes("/content") &&
      response.headers()["content-type"]?.startsWith("image/png") === true &&
      response.ok(),
    );
    await page.goto(`/projects/${id}/design`);
    await previewResponse;
    await expect(page.locator(".design-preview-status")).toHaveText("Preview ready.");
    await expect(page.locator("img.design-preview")).toBeVisible();
    await page.goto(`/projects/${id}/highlights`);
    await expect(row.locator("q")).toHaveText("Edited custom title");
    await story.scrollIntoViewIfNeeded();
    await page.screenshot({path: path.resolve(process.cwd(), `../../tools/ui-qa/ui-qa-results/screenshots/custom-highlight-${viewport.name}-story.viewport.png`)});
    await row.getByRole("button", {name: "Remove Anthropic", exact: true}).click();
    await expect(row).toHaveCount(0);
    expect((await (await page.request.get(`/api/plotize/v1/projects/${id}`)).json()).project.custom_highlights).toEqual([]);
    expect(aiCalls).toEqual([]);
  });
}

for (const viewport of [{name: "desktop", width: 1440, height: 900}, {name: "mobile", width: 390, height: 844}]) {
  test(`movement presentation edits preserve original facts at ${viewport.name}`, async ({page}) => {
    test.setTimeout(90_000);
    await page.setViewportSize(viewport);
    const id = await createWideCsvProject(page, "Adjust movement display");
    await page.locator(".chart-choice").filter({hasText: "Follow changes over time"}).getByRole("button", {name: "Select", exact: true}).click();
    await page.goto(`/projects/${id}/highlights`);
    await page.getByRole("button", {name: "Add highlight", exact: true}).first().click();
    const story = page.getByRole("region", {name: "Selected story moments"});
    const row = story.locator('[data-story-type="movement"]');
    await expect(row).toHaveCount(1);
    const read = async () => (await (await page.request.get(`/api/plotize/v1/projects/${id}`)).json());
    const before = await read();
    const original = before.project.highlights[0];
    const form = page.getByRole("form", {name: "Edit highlight", exact: true});
    await row.getByRole("button", {name: "Edit highlight"}).click();
    await expect(form.getByLabel("Title", {exact: true})).toHaveValue(original.active_copy.text);
    await expect.poll(async () => Date.parse(`${await form.getByLabel("Start (UTC)").inputValue()}Z`)).toBe(Date.parse(original.start_timestamp));
    await form.getByLabel("Title", {exact: true}).fill("Discarded edit");
    await form.getByLabel("Start (UTC)").fill("2026-01-08T04:30");
    await form.getByRole("button", {name: "Cancel", exact: true}).click();
    await expect(form).toHaveCount(0);
    expect((await read()).revision).toBe(before.revision);
    await row.getByRole("button", {name: "Edit highlight"}).click();
    await form.getByLabel("Title", {exact: true}).fill("My adjusted movement\nfor the story");
    await form.getByLabel("Start (UTC)").fill("2026-01-08T04:30");
    await form.getByLabel("End (UTC)").fill("2026-01-10T09:45");
    await form.getByLabel("Series (optional)").selectOption({label: "Google"});
    await form.scrollIntoViewIfNeeded();
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
    await page.screenshot({path: path.resolve(process.cwd(), `../../tools/ui-qa/ui-qa-results/screenshots/highlight-edit-${viewport.name}.viewport.png`)});
    await form.getByRole("button", {name: "Save highlight"}).click();
    await expect(form).toHaveCount(0);
    await expect(row.locator("q")).toHaveText("My adjusted movement for the story");
    await expect(row.getByText(/Display timing adjusted/)).toBeVisible();
    let saved = await read();
    expect(saved.project.highlights[0].start_timestamp).toBe(original.start_timestamp);
    expect(saved.project.highlights[0].end_timestamp).toBe(original.end_timestamp);
    expect(saved.project.highlights[0].signed_change).toBe(original.signed_change);
    expect(saved.project.highlights[0].presentation_override.series_ids).toEqual([saved.project.selected_series[2].source]);
    await page.reload();
    await expect(row.locator("q")).toHaveText("My adjusted movement for the story");
    await row.getByRole("button", {name: "Edit highlight"}).click();
    await expect(form.getByLabel("Start (UTC)")).toHaveValue("2026-01-08T04:30");
    await form.getByRole("button", {name: "Restore original timing"}).click();
    await form.getByRole("button", {name: "Save highlight"}).click();
    await expect(row.getByText(/Display timing adjusted/)).toHaveCount(0);
    saved = await read();
    expect(saved.project.highlights[0].presentation_override).toBeNull();
    expect(saved.project.highlights[0].active_copy.text).toBe("My adjusted movement\nfor the story");
    await row.getByRole("button", {name: "Edit title", exact: true}).click();
    const quickTitle = page.locator(".movement-candidate-card.selected").getByLabel("Current title", {exact: true});
    await expect(quickTitle).toHaveValue("My adjusted movement\nfor the story");
    await quickTitle.fill("Latest quick title");
    await row.getByRole("button", {name: "Edit highlight"}).click();
    await expect(form.getByLabel("Title", {exact: true})).toHaveValue("Latest quick title");
    await form.getByRole("button", {name: "Cancel", exact: true}).click();
  });
}

test("research display edits survive refresh without changing cited event evidence", async ({page}) => {
  test.setTimeout(90_000);
  const id = await createWideCsvProject(page, "Adjust researched event");
  await page.locator(".chart-choice").filter({hasText: "Follow changes over time"}).getByRole("button", {name: "Select", exact: true}).click();
  await page.goto(`/projects/${id}/highlights`);
  await page.getByRole("tab", {name: /AI Research/}).click();
  await page.getByRole("button", {name: "Find relevant events"}).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("What is this data about?").fill("Model adoption shares");
  await dialog.getByRole("button", {name: "Save and continue"}).click();
  const eventCard = page.locator(".research-event-card");
  await eventCard.getByRole("button", {name: "Add event", exact: true}).click();
  const row = page.getByRole("region", {name: "Selected story moments"}).locator('[data-story-type="research"]');
  const read = async () => (await (await page.request.get(`/api/plotize/v1/projects/${id}`)).json());
  const original = (await read()).project.research_highlights[0];
  await row.getByRole("button", {name: "Edit highlight"}).click();
  const form = page.getByRole("form", {name: "Edit highlight", exact: true});
  await expect(form.getByText("This changes where the highlight appears. The researched event date and sources stay unchanged.")).toBeVisible();
  await form.getByLabel("Title", {exact: true}).fill("My chosen event title");
  await form.getByLabel("Start (UTC)").fill("2026-01-18T03:00");
  await form.getByLabel("End (UTC)").fill("2026-01-19T03:00");
  await form.getByLabel("Series (optional)").selectOption({label: "OpenAI"});
  await form.scrollIntoViewIfNeeded();
  await page.screenshot({path: path.resolve(process.cwd(), "../../tools/ui-qa/ui-qa-results/screenshots/highlight-edit-research.viewport.png")});
  await form.getByRole("button", {name: "Save highlight"}).click();
  await expect(row.locator("q")).toHaveText("My chosen event title");
  await expect(row.getByText(/Researched event:/)).toBeVisible();
  await page.getByRole("button", {name: "Refresh research", exact: true}).click();
  await expect(page.getByRole("status").filter({hasText: "Research refreshed."})).toBeVisible();
  let saved = (await read()).project.research_highlights[0];
  expect(saved.citations).toEqual(original.citations);
  expect(saved.event_date).toBe(original.event_date);
  expect(saved.start_timestamp).toBe(original.start_timestamp);
  expect(saved.active_copy.text).toBe("My chosen event title");
  expect(saved.presentation_override.start_timestamp).toBe("2026-01-18T03:00:00Z");
  await page.reload();
  await expect(row.locator("q")).toHaveText("My chosen event title");
  await row.getByRole("button", {name: "Edit highlight"}).click();
  await form.getByRole("button", {name: "Restore original timing"}).click();
  await form.getByRole("button", {name: "Save highlight"}).click();
  await expect(row.getByText(/Display timing adjusted/)).toHaveCount(0);
  saved = (await read()).project.research_highlights[0];
  expect(saved.presentation_override).toBeNull();
  expect(saved.citations).toEqual(original.citations);
});

for (const viewport of [{name: "desktop", width: 1440, height: 900}, {name: "mobile", width: 390, height: 844}]) {
  test(`research offers twelve ranked choices without duplicate summaries at ${viewport.name}`, async ({page}) => {
    test.setTimeout(120_000);
    await page.setViewportSize(viewport);
    const id = await createWideCsvProject(page, "Twelve research choices");
    await page.locator(".chart-choice").filter({hasText: "Follow changes over time"}).getByRole("button", {name: "Select", exact: true}).click();
    await page.goto(`/projects/${id}/highlights`);
    await page.getByRole("tab", {name: /AI Research/}).click();
    const discovery = page.waitForResponse((response) => response.url().endsWith("research-highlights:discover") && response.request().method() === "POST");
    await page.getByRole("button", {name: "Find relevant events", exact: true}).click();
    const dialog = page.getByRole("dialog");
    await dialog.getByLabel("What is this data about?").fill("AI industry research coverage fixture");
    await dialog.getByRole("button", {name: "Save and continue"}).click();
    const result = await discovery;
    expect(result.status()).toBe(200);
    expect(result.request().postDataJSON().max_results).toBe(12);
    expect((await result.json()).project.research_highlights).toHaveLength(12);
    const panel = page.locator("#research-candidates");
    const cards = panel.locator(".research-event-card");
    await expect(cards).toHaveCount(8);
    await expect(cards.first().getByRole("heading", {level: 3})).toHaveText("Court opens competition hearing");
    await expect(panel.locator(".research-event-summary")).toHaveCount(1);
    await expect(panel.locator(".research-event-summary")).toHaveText("New transparency rules apply to participating research laboratories.");
    await panel.getByRole("button", {name: "Show more", exact: true}).click();
    await expect(cards).toHaveCount(12);
    await expect(panel.getByRole("button", {name: "Show more", exact: true})).toHaveCount(0);
    await expect(panel.locator(".research-event-summary")).toHaveCount(1);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
    await panel.getByRole("heading", {name: /Find relevant external events/}).scrollIntoViewIfNeeded();
    await page.screenshot({path: path.resolve(process.cwd(), `../../tools/ui-qa/ui-qa-results/screenshots/research-choices-${viewport.name}.viewport.png`)});
    for (let count = 1; count <= 12; count++) {
      await panel.getByRole("button", {name: "Add event", exact: true}).first().click();
      await expect(panel.locator(".research-event-card.selected")).toHaveCount(count);
    }
    let saved = (await (await page.request.get(`/api/plotize/v1/projects/${id}`)).json()).project;
    expect(saved.research_highlights.filter((event: {selected: boolean}) => event.selected)).toHaveLength(12);
    await page.reload();
    await expect(page.getByRole("region", {name: "Selected story moments"}).locator('[data-story-type="research"]')).toHaveCount(12);
    saved = (await (await page.request.get(`/api/plotize/v1/projects/${id}`)).json()).project;
    expect(saved.research_highlights.filter((event: {selected: boolean}) => event.selected)).toHaveLength(12);
  });
}

async function createWideCsvProject(page: Page, title: string): Promise<string> {
  await page.goto("/import");
  await page.locator('input[type="file"]').setInputFiles(path.join(fixtures, "csv_multi_wide.csv"));
  const review = page.waitForResponse("**/api/plotize/v1/import-reviews/csv");
  await page.getByRole("button", { name: "Review data" }).click();
  expect((await review).status()).toBe(200);
  await expect(page.getByRole("heading", { name: "We found a multi-series time series" })).toBeVisible();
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

async function createCsvFilesProject(page: Page): Promise<void> {
  await page.goto("/import");
  await page.getByRole("button", { name: "Multiple files" }).click();
  await page.locator('input[type="file"][multiple]').setInputFiles([
    path.join(fixtures, "csv_multi_openai.csv"),
    path.join(fixtures, "csv_multi_anthropic.csv"),
  ]);
  await page.getByRole("button", { name: "Review data" }).click();
  await expect(page.getByText("We found a time series")).toBeVisible();
  await page.getByLabel("Project title").fill("Browser CSV files");
  await page.getByLabel("Time column", {exact: true}).selectOption("timestamp");
  await page.getByLabel("Unit", {exact: true}).selectOption("percent");
  await page.getByRole("radio", { name: "value" }).check();
  await page.getByRole("button", { name: "Continue to chart selection" }).click();
  await page.waitForURL(/\/projects\/[^/]+\/chart$/);
}

async function createTableProject(page: Page): Promise<void> {
  await page.goto("/import");
  await page.getByRole("button", { name: "Pasted table" }).click();
  await page.getByLabel("Table text", {exact: true}).fill("timestamp,category,value\n2026-01-01T00:00:00Z,Alpha,20\n2026-01-02T00:00:00Z,Alpha,30\n2026-01-01T00:00:00Z,Beta,40\n2026-01-02T00:00:00Z,Beta,35");
  await page.getByRole("button", { name: "Review data" }).click();
  await page.getByLabel("Project title").fill("Browser table");
  await page.getByLabel("Data shape", {exact: true}).selectOption("long");
  await page.getByLabel("Time column", {exact: true}).selectOption("timestamp");
  await page.getByLabel("Category column", {exact: true}).selectOption("category");
  await page.getByLabel("Unit", {exact: true}).selectOption("percent");
  await page.getByRole("radio", { name: "value" }).check();
  await page.getByRole("button", { name: "Continue to chart selection" }).click();
  await page.waitForURL(/\/projects\/[^/]+\/chart$/);
}

async function createPolymarketProject(page: Page): Promise<void> {
  await page.goto("/import");
  await page.getByRole("button", { name: "Polymarket URL" }).click();
  await page.getByLabel("Event URL").fill("https://polymarket.com/event/fixture-event");
  await page.getByRole("button", { name: "Load event" }).click();
  await expect(page.getByText("Fixture Polymarket event")).toBeVisible();
  await expect(page.getByRole("checkbox", { name: "Alpha" })).toBeChecked();
  await expect(page.getByRole("checkbox", { name: "Beta" })).toBeChecked();
  await expect(page.getByText("Available shared range:")).toBeVisible();
  await expect(page.getByLabel("Start date and time")).toHaveAttribute("min", /2026-01-01T00:00/);
  await expect(page.getByLabel("Start date and time")).toHaveAttribute("step", "1");
  await expect(page.getByLabel("End date and time")).toHaveAttribute("step", "1");
  await page.getByRole("radio", { name: "Both" }).check();
  await expect(page.getByRole("checkbox", { name: "Beta" })).toBeDisabled();
  await page.getByRole("radio", { name: "Yes" }).check();
  await page.getByRole("button", { name: "Clear all" }).click();
  await expect(page.getByText("Select at least one market")).toBeVisible();
  await page.getByRole("button", { name: "Select all" }).click();
  await page.getByLabel("Project title").fill("Browser Polymarket");
  await page.getByRole("button", { name: "Continue to chart selection" }).click();
  await page.waitForURL(/\/projects\/[^/]+\/chart$/);
}

async function exportFormat(page: Page, format: "png" | "html" | "mp4"): Promise<void> {
  await page.getByRole("button", {name: `${format.toUpperCase()} format`, exact: true}).click();
  await page.getByRole("button", { name: `Export ${format.toUpperCase()}` }).click();
  await expect(page.getByText(`${format.toUpperCase()} export complete.`)).toBeVisible();
}
