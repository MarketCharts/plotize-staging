import { expect, test, type Page, type TestInfo } from "@playwright/test";
import fs from "node:fs/promises";
import path from "node:path";
import scenarios from "../../../tools/ui-qa/config/scenarios.json";

const qa = path.resolve(process.cwd(), "../../tools/ui-qa");
const results = path.join(qa, "ui-qa-results");

test.beforeEach(async ({ context, page }) => {
  await context.route("**/*", async (route) => {
    const url = new URL(route.request().url());
    if (["localhost", "127.0.0.1"].includes(url.hostname)) await route.continue();
    else await route.abort("blockedbyclient");
  });
  // Failures are recorded per capture rather than discarded by a new navigation.
  page.on("pageerror", (error) => browserErrors(page).push(error.message));
  page.on("console", (message) => {
    if (message.type() !== "error") return;
    if ((expectedInvalidUpload.has(page) && /status of 422\b/.test(message.text()))
      || (expectedAiFailure.has(page) && /status of 503\b/.test(message.text()))) {
      expectedErrors(page).push(message.text());
    } else browserErrors(page).push(message.text());
  });
});

const errors = new WeakMap<Page, string[]>();
const expectedInvalidUpload = new WeakSet<Page>();
const expectedAiFailure = new WeakSet<Page>();
const expected = new WeakMap<Page, string[]>();
function expectedErrors(page: Page) {
  if (!expected.has(page)) expected.set(page, []);
  return expected.get(page)!;
}
function browserErrors(page: Page) {
  if (!errors.has(page)) errors.set(page, []);
  return errors.get(page)!;
}

async function capture(page: Page, info: TestInfo, stage: string) {
  await page.evaluate(() => document.fonts.ready);
  await expect(page).toHaveTitle(new URL(page.url()).pathname === "/projects" ? "Projects | Plotize" : "Plotize");
  await expect(page.getByRole("navigation", {name: "Main navigation"})
    .getByRole("link", {name: "Plotize", exact: true})).toBeVisible();
  await expect(page.locator(".brand-mark")).toHaveJSProperty("naturalWidth", 32);
  await expect(page.locator("main")).toBeVisible();
  const workflow = page.getByRole("navigation", {name: "Project workflow"});
  if (await workflow.count()) {
    await expect(workflow.getByText("5 steps", {exact: true})).toBeVisible();
    await expect(workflow.locator('[aria-current="step"]')).toHaveCount(1);
    const url = new URL(page.url());
    await expect(workflow.locator('[aria-current="step"]')).toHaveAttribute("href", url.pathname + (url.hash === "#export" ? url.hash : ""));
    for (const link of await workflow.getByRole("link").all()) {
      const box = await link.boundingBox();
      expect(box, "Every workflow step remains visible").not.toBeNull();
      expect(box!.x).toBeGreaterThanOrEqual(0);
      expect(box!.x + box!.width).toBeLessThanOrEqual(page.viewportSize()!.width);
    }
  }
  await expect(page.getByRole("navigation", {name: "Main navigation"}).locator('[aria-current="page"]')).toHaveCount(1);
  await page.evaluate(() => window.scrollTo(0, 0));
  const slug = `${info.title}-${stage}`.replace(/[^a-zA-Z0-9_-]+/g, "-");
  const directory = path.join(results, "screenshots");
  await fs.mkdir(directory, { recursive: true });
  const screenshot = path.join(directory, `${slug}.png`);
  await page.screenshot({ path: screenshot, fullPage: true, animations: "disabled" });
  const viewportTarget = stage === "export-preview" ? page.locator(".design-live-preview")
    : /export-(loading|failure|success)/.test(stage) ? page.locator(".job-panel").first()
    : stage === "export" ? page.locator("#export")
    : /title-editor|ai-title/.test(stage) ? page.locator(".story-copy-editor.expanded")
    : stage === "story-overview" ? page.locator("#your-story")
    : stage === "design-controls" ? page.locator(".advanced-settings:not(.nested-settings) > summary")
    : stage === "design-series" ? page.locator(".series-design-section")
    : stage === "design-highlight" ? page.getByRole("heading", {name: "Highlight appearance"})
    : stage === "donut-configuration" ? page.getByRole("slider", {name: "Donut center", exact: true})
    : /configuration/.test(stage) ? page.getByRole("heading", {name: "Animation and chart settings"})
    : stage === "series-selection" ? page.locator(".chart-series-settings")
    : /review/.test(stage) ? page.locator("#import-review h2").first() : undefined;
  if (viewportTarget && await viewportTarget.count()) {
    if (/review/.test(stage)) await viewportTarget.evaluate((element) => element.scrollIntoView({block: "start"}));
    else await viewportTarget.scrollIntoViewIfNeeded();
  }
  await page.screenshot({ path: path.join(directory, `${slug}.viewport.png`), animations: "disabled" });
  await page.evaluate(() => window.scrollTo(0, 0));
  await info.attach(stage, { path: screenshot, contentType: "image/png" });
  const geometry = await page.evaluate(() => {
    const vw = document.documentElement.clientWidth;
    const outside: string[] = [], clipped: string[] = [];
    const visible = (node: Element) => {
      if (!node.checkVisibility({ checkVisibilityCSS: true })) return false;
      const closed = node.closest("details:not([open])");
      if (closed && !closed.querySelector("summary")?.contains(node)) return false;
      const style = getComputedStyle(node), box = node.getBoundingClientRect();
      return style.display !== "none" && style.visibility !== "hidden" && box.width > 0 && box.height > 0;
    };
    const inScrollLane = (node: Element) => {
      for (let parent = node.parentElement; parent; parent = parent.parentElement) {
        if (["auto", "scroll"].includes(getComputedStyle(parent).overflowX)) return true;
      }
      return false;
    };
    const root = document.querySelector('[role="dialog"][aria-modal="true"]') ?? document;
    for (const node of root.querySelectorAll("button,input,select,textarea,a")) {
      if (!visible(node) || inScrollLane(node)) continue;
      const box = node.getBoundingClientRect();
      if (box.left < -2 || box.right > vw + 2) outside.push(`${node.tagName}: ${node.textContent?.trim().slice(0, 80) || node.getAttribute("aria-label")}`);
    }
    const textBoxes: { text: string; owner: Element; x: number; y: number; right: number; bottom: number }[] = [];
    // Semantic text only: no arbitrary element-pair overlaps, nested cards, icons,
    // intentional ellipses, horizontal table scrollers, or overlay tooltips.
    for (const node of root.querySelectorAll("h1,h2,h3,button,.field>span,.profile-grid strong,.story-copy-summary q,legend")) {
      if (!visible(node) || node.closest("[role=tooltip],.info-tooltip,.series-filter") || inScrollLane(node)) continue;
      const element = node as HTMLElement;
      if (getComputedStyle(node).textOverflow === "ellipsis") continue;
      if (element.scrollWidth > element.clientWidth + 2 && getComputedStyle(node).textOverflow !== "ellipsis") clipped.push(node.textContent?.trim().slice(0, 80) ?? "");
      for (const child of node.childNodes) {
        if (child.nodeType !== Node.TEXT_NODE || !child.textContent?.trim()) continue;
        const range = document.createRange(); range.selectNode(child);
        for (const rect of range.getClientRects()) {
          textBoxes.push({ text: child.textContent.trim().slice(0, 80), owner: node, x: rect.x, y: rect.y, right: rect.right, bottom: rect.bottom });
        }
      }
    }
    const overlaps: string[] = [];
    for (let i = 0; i < textBoxes.length; i++) for (let j = i + 1; j < textBoxes.length; j++) {
      const a = textBoxes[i], b = textBoxes[j];
      if (a.owner === b.owner || a.owner.contains(b.owner) || b.owner.contains(a.owner)) continue;
      if (Math.min(a.right, b.right) - Math.max(a.x, b.x) > 3 && Math.min(a.bottom, b.bottom) - Math.max(a.y, b.y) > 3) overlaps.push(`${a.text} / ${b.text}`);
    }
    const images = Array.from(document.querySelectorAll<HTMLImageElement>("img.chart-preview"), (image) => ({ loaded: image.complete && image.naturalWidth > 0, width: image.getBoundingClientRect().width }));
    const oversizedChoices = Array.from(root.querySelectorAll('input[type="checkbox"],input[type="radio"]'))
      .filter(visible).filter((node) => {
        const box = node.getBoundingClientRect();
        return box.width > 24 || box.height > 24;
      }).map((node) => node.getAttribute("aria-label") ?? node.closest("label")?.textContent?.trim());
    return { viewportWidth: vw, pageWidth: document.documentElement.scrollWidth, outside, clipped, overlaps, images, oversizedChoices };
  });
  const diagnostics = { url: page.url(), viewport: page.viewportSize(), ...geometry, browserErrors: [...browserErrors(page)], expectedBrowserErrors: [...expectedErrors(page)] };
  await fs.mkdir(path.join(results, "diagnostics"), { recursive: true });
  const diagnosticPath = path.join(results, "diagnostics", `${slug}.json`);
  await fs.writeFile(diagnosticPath, JSON.stringify(diagnostics, null, 2));
  await info.attach(`${stage}-geometry`, { path: diagnosticPath, contentType: "application/json" });
  expect.soft(geometry.pageWidth, `${stage}: document overflow`).toBeLessThanOrEqual(geometry.viewportWidth + 2);
  expect.soft(geometry.outside, `${stage}: controls outside viewport`).toEqual([]);
  expect.soft(geometry.clipped, `${stage}: clipped text`).toEqual([]);
  expect.soft(geometry.overlaps, `${stage}: overlapping semantic text`).toEqual([]);
  expect.soft(geometry.oversizedChoices, `${stage}: compact checkbox/radio geometry`).toEqual([]);
  expect.soft(geometry.images.every((image) => image.loaded && image.width > 0), `${stage}: chart images loaded`).toBe(true);
  expect.soft(browserErrors(page), `${stage}: browser errors`).toEqual([]);
}

async function projectId(page: Page) {
  await page.waitForURL(/\/projects\/[^/]+\/chart$/);
  return page.url().match(/\/projects\/([^/]+)\/chart$/)![1];
}

async function selectChart(page: Page, chart: string) {
  const choice = chart === "bar" ? "horizontal_bar" : chart;
  const card = page.locator(`[data-chart-choice="${choice}"]`);
  await card.getByRole("button", { name: /^(Select|Selected)$/ }).click();
  await expect(page.locator("img.chart-preview")).toBeVisible();
  await expect(page.getByRole("button", { name: "Refresh preview" })).toBeEnabled();
  await page.locator("img.chart-preview").evaluate(async (image) => (image as HTMLImageElement).decode());
}

async function setSlider(page: Page, label: string, value: string) {
  const slider = page.getByRole("slider", {name: label, exact: true});
  await slider.evaluate((node, next) => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(node, next);
    node.dispatchEvent(new Event("input", {bubbles: true}));
  }, value);
  await slider.dispatchEvent("pointerup");
}

for (const viewport of scenarios.viewports) {
  test.describe(viewport.name, () => {
    test.use({ viewport: { width: viewport.width, height: viewport.height } });
    for (const fixture of scenarios.cases) {
      test(`${viewport.name} ${fixture.file}`, async ({ page, request }, info) => {
        let id: string | undefined;
        try {
          await page.goto("/import");
          await page.getByLabel("CSV file", { exact: true }).setInputFiles(path.join(qa, "fixtures", fixture.file));
          await page.getByRole("button", { name: "Review data", exact: true }).click();
          await expect(page.getByRole("heading", { name: "Confirm interpretation" })).toBeVisible({timeout: 15_000});
          await expect(page.locator("#import-review").locator("xpath=ancestor::details")).toHaveCount(0);
          await expect(page.getByRole("heading", {name: "Data interpretation", exact: true})).toBeVisible();
          await expect(page.getByLabel("Data shape", {exact: true})).toBeVisible();
          await expect(page.locator(".diagnostics details")).not.toHaveAttribute("open");
          await expect(page.locator(".parser-overrides")).not.toHaveAttribute("open");
          if (fixture.shape === "wide") {
            await page.getByLabel("Data shape", {exact: true}).selectOption("single");
            await expect(page.locator(".value-columns input:checked")).toHaveCount(0);
            const values = page.locator(".value-columns").getByRole("radio");
            await values.first().check();
            await values.nth(1).check();
            await expect(values.first()).not.toBeChecked();
            await expect(values.nth(1)).toBeChecked();
            await page.getByLabel("Data shape", {exact: true}).selectOption("wide");
            for (const value of await page.locator(".value-columns").getByRole("checkbox").all()) await value.check();
          }
          await page.getByLabel("Data shape", { exact: true }).selectOption(fixture.shape);
          await page.getByLabel(/^Project title/).fill(fixture.title);
          await page.getByLabel("Unit", { exact: true }).selectOption(fixture.unit);
          if (fixture.shape === "static") await page.getByLabel("Category column", { exact: true }).selectOption("Category");
          else await page.getByLabel("Time column", { exact: true }).selectOption("Date");
          const checkedValues = await page.locator(".value-columns input:checked").count();
          await page.getByText("Data preview and issues", {exact: true}).click();
          await expect(page.getByRole("region", {name: "Selected data preview", exact: true})).toBeVisible();
          await page.getByText("Data preview and issues", {exact: true}).click();
          await expect(page.getByLabel("Data shape", {exact: true})).toHaveValue(fixture.shape);
          await expect(page.getByLabel("Unit", {exact: true})).toHaveValue(fixture.unit);
          await expect(page.locator(".value-columns input:checked")).toHaveCount(checkedValues);
          await capture(page, info, "import-review");
          await page.getByRole("button", { name: "Continue to chart selection" }).click();
          id = await projectId(page);
          await selectChart(page, fixture.chart);
          await expect(page.locator(".chart-choice")).toHaveCount(5);
          await expect(page.locator('.chart-choice button[aria-pressed="true"]')).toHaveCount(1);
          if (fixture.shape === "static") {
            await expect(page.locator('[data-chart-choice="line"]')).toContainText("requires selected timestamped series");
            await expect(page.locator('[data-chart-choice="line"] button')).toBeDisabled();
            await expect(page.getByRole("combobox", {name: "Video duration", exact: true})).toHaveCount(0);
          }
          await capture(page, info, "chart");
          if (fixture.chart === "bar") {
            await selectChart(page, "vertical_bar");
            await capture(page, info, "vertical-bar-chart");
            await selectChart(page, "bar");
          }
          // Exercise both circular chart choices using the same verified fixture.
          if (fixture.chart === "donut") {
            await selectChart(page, "pie");
            await capture(page, info, "pie-chart");
            await selectChart(page, "donut");
          }
          await page.getByRole("link", { name: "Continue to highlights" }).click();
          await expect(page.getByRole("heading", { name: "Build your story" })).toBeVisible();
          const add = page.getByRole("button", { name: "Add highlight", exact: true });
          if (await add.count()) {
            await add.first().click();
            await expect(page.locator(".movement-candidate-card.selected")).toHaveCount(1);
            await capture(page, info, "highlight-editor");
            await page.locator(".movement-candidate-card.selected").getByRole("button", { name: "Done", exact: true }).last().click();
          }
          await capture(page, info, "highlights");
          await page.getByRole("navigation", { name: "Project workflow" }).getByRole("link", { name: /Design/ }).click();
          await expect(page.getByLabel("Chart title", { exact: true })).toBeVisible();
          await page.getByLabel("Chart title", { exact: true }).fill(`${fixture.title}\nVisual QA`);
          await page.getByLabel("Chart title", { exact: true }).blur();
          await expect(page.locator(".save-status").filter({ hasText: /^Preview ready\.$/ })).toBeVisible();
          const exercisePreviewRace = viewport.name === "laptop" && fixture.file === "bar_race_wide.csv";
          const previewsDuringSave: string[] = [];
          let savingGrid = false;
          if (exercisePreviewRace) {
            page.on("request", (request) => {
              if (savingGrid && request.method() === "POST" && request.url().endsWith(`/projects/${id}/exports`)) {
                previewsDuringSave.push(request.postData() ?? "");
              }
            });
            await page.route(`**/projects/${id}/design`, async (route) => {
              if (route.request().method() !== "PUT" || route.request().postDataJSON().show_grid === undefined) {
                await route.continue();
                return;
              }
              savingGrid = true;
              // Deliberately exceed the 350ms preview debounce, keeping the
              // old preview timer inside an unfinished revision mutation.
              await new Promise((resolve) => setTimeout(resolve, 650));
              const response = await route.fetch();
              await route.fulfill({ response });
              savingGrid = false;
            });
          }
          if (fixture.chart === "bar") {
            const saved = page.waitForResponse((response) => response.request().method() === "PUT"
              && response.url().endsWith(`/projects/${id}/design`)
              && response.request().postDataJSON().bar_orientation === "horizontal");
            await page.getByRole("combobox", { name: /^Bar orientation/ }).selectOption("horizontal");
            expect((await saved).ok()).toBe(true);
            await expect(page.getByRole("combobox", { name: /^Bar orientation/ })).toHaveValue("horizontal");
            // Ordinary edits wait for the automatic preview's disabled form.
            // Keep the deliberate laptop save/preview race unsynchronized.
            if (!exercisePreviewRace) await expect(page.locator(".save-status").filter({hasText: /^Preview ready\.$/})).toBeVisible();
          }
          await page.getByText("More chart controls", { exact: true }).click();
          if (fixture.chart === "line" || fixture.chart === "bar") {
            const grid = page.getByRole("checkbox", { name: "Show horizontal grid lines", exact: true });
            const checked = !await grid.isChecked();
            const gridSaved = page.waitForResponse((response) => response.request().method() === "PUT"
              && response.url().endsWith(`/projects/${id}/design`)
              && response.request().postDataJSON().show_grid === checked);
            // This controlled field reflects the saved server response, not an
            // optimistic DOM toggle. Await the persisted state explicitly.
            await grid.click();
            expect((await gridSaved).ok(), "Grid visibility must be persisted").toBe(true);
            await expect(grid).toBeChecked({ checked });
            await expect(page.locator(".save-status").filter({ hasText: /^Preview ready\.$/ })).toBeVisible();
            expect(previewsDuringSave, "No stale preview may submit during a design save").toEqual([]);
          }
          await capture(page, info, "design-controls");
          await page.getByRole("navigation", { name: "Project workflow" }).getByRole("link", { name: /Export/ }).click();
          await expect(page).toHaveURL(new RegExp(`/projects/${id}/design#export$`));
          await expect(page.getByLabel("Chart title", { exact: true })).toHaveValue(`${fixture.title}\nVisual QA`);
          await page.getByRole("button", {name: "PNG format", exact: true}).click();
          await page.getByRole("button", { name: "Export PNG", exact: true }).click();
          await expect(page.getByText("PNG export complete.", { exact: true })).toBeVisible();
          await expect(page.getByRole("link", { name: "Download PNG" }).first()).toBeVisible();
          await capture(page, info, "export");
          await page.reload();
          await expect(page.getByLabel("Chart title", { exact: true })).toHaveValue(`${fixture.title}\nVisual QA`);
        } finally {
          if (id) expect((await request.delete(`http://127.0.0.1:8010/_test/projects/${id}`)).ok()).toBe(true);
        }
      });
    }
    test(`${viewport.name} chart configuration persists`, async ({page, request}, info) => {
      let id: string | undefined;
      const previewRequests: string[] = [];
      page.on("request", (request) => {
        if (request.method() === "POST" && request.url().endsWith(`/projects/${id}/exports`)) previewRequests.push(request.postData() ?? "");
      });
      try {
        await page.goto("/import");
        await page.getByLabel("CSV file", {exact: true}).setInputFiles(path.join(qa, "fixtures", "bar_race_wide.csv"));
        await page.getByRole("button", {name: "Review data", exact: true}).click();
        await expect(page.getByLabel("Data shape", {exact: true})).toHaveValue("wide");
        await expect(page.locator(".value-columns input:checked")).toHaveCount(6);
        await expect(page.locator(".diagnostics details")).not.toHaveAttribute("open");
        await page.getByRole("button", {name: "Continue to chart selection", exact: true}).click();
        id = await projectId(page);
        await expect(page.locator('[data-chart-choice="line"]')).toContainText("Recommended");
        await expect(page.getByRole("button", {name: "Continue to highlights", exact: true})).toBeDisabled();
        await selectChart(page, "line");
        const saveSetting = async (setting: string, value: unknown, interaction: () => Promise<unknown>) => {
          const saved = page.waitForResponse((response) => response.request().method() === "PUT"
            && response.url().endsWith(`/projects/${id}/design`)
            && response.request().postDataJSON()[setting] === value);
          await interaction();
          expect((await saved).ok()).toBe(true);
          await expect(page.getByRole("button", {name: "Refresh preview", exact: true})).toBeEnabled();
          await expect(page.locator(".save-status")).toHaveText("Preview ready.");
        };
        await page.getByRole("navigation", {name: "Project workflow"}).getByRole("link", {name: /Design/}).click();
        await saveSetting("line_animation_mode", "expanding-domain", () => page.getByRole("combobox", {name: "Line animation", exact: true}).selectOption("expanding-domain"));
        await saveSetting("dynamic_axis_scaling", false, () => page.getByRole("checkbox", {name: "Dynamic value axis", exact: true}).click());
        await saveSetting("font_family", "Spectral", () => page.getByLabel("Font", {exact: true}).selectOption("Spectral"));
        await page.getByLabel("Value-axis minimum mode", {exact: true}).selectOption("custom");
        await saveSetting("axis_minimum", 0, async () => {
          await page.getByRole("spinbutton", {name: "Custom minimum", exact: true}).fill("0");
          await page.getByRole("spinbutton", {name: "Custom minimum", exact: true}).blur();
        });
        await expect(page.getByRole("checkbox", {name: "Dynamic value axis", exact: true})).not.toBeChecked();
        await capture(page, info, "line-configuration");
        await page.getByRole("navigation", {name: "Project workflow"}).locator(`a[href="/projects/${id}/chart"]`).click();
        await selectChart(page, "vertical_bar");
        await page.getByRole("navigation", {name: "Project workflow"}).getByRole("link", {name: /Design/}).click();
        await expect(page.getByRole("combobox", {name: "Line animation", exact: true})).toHaveCount(0);
        await expect(page.getByRole("checkbox", {name: "Dynamic value axis", exact: true})).not.toBeChecked();
        await saveSetting("bar_race_top_n", 3, () => page.getByRole("spinbutton", {name: "Bars shown in race", exact: true}).fill("3"));
        await page.getByRole("link", {name: "Continue to export", exact: true}).first().click();
        await saveSetting("video_duration_seconds", 12.25, async () => {
          await page.getByLabel("Custom video duration", {exact: true}).fill("12.25");
          await page.getByLabel("Custom video duration", {exact: true}).blur();
        });
        await page.reload();
        await expect(page.getByLabel("Custom video duration", {exact: true})).toHaveValue("12.25");
        await saveSetting("video_duration_seconds", 60, () => page.getByLabel("Export video duration", {exact: true}).selectOption("60"));
        await page.getByRole("link", {name: "Back to design", exact: true}).click();
        await page.getByText("More chart controls", {exact: true}).click();
        await saveSetting("show_bar_axes", true, () => page.getByRole("checkbox", {name: "Show bar axes", exact: true}).click());
        await expect(page.getByRole("checkbox", {name: "Show bar axes", exact: true})).toBeChecked();
        await capture(page, info, "bar-configuration");
        const beforeReload = previewRequests.length;
        await page.reload();
        await expect(page.getByRole("combobox", {name: "Bar orientation", exact: true})).toHaveValue("vertical");
        await expect(page.getByRole("spinbutton", {name: "Bars shown in race", exact: true})).toHaveValue("3");
        const output = await (await page.request.get(`/api/plotize/v1/projects/${id}`)).json();
        expect(output.project.export_settings.video_duration_seconds).toBe(60);
        await expect(page.locator("img.chart-preview")).toBeVisible();
        expect(previewRequests.length, "Reload reuses the saved-revision PNG rather than submitting another preview").toBe(beforeReload);
        await page.getByRole("navigation", {name: "Project workflow"}).locator(`a[href="/projects/${id}/chart"]`).click();
        await selectChart(page, "bar");
        await page.getByRole("navigation", {name: "Project workflow"}).getByRole("link", {name: /Design/}).click();
        await expect(page.getByRole("spinbutton", {name: "Bars shown in race", exact: true})).toHaveValue("3");
        await page.getByRole("navigation", {name: "Project workflow"}).locator(`a[href="/projects/${id}/chart"]`).click();
        await selectChart(page, "donut");
        await page.getByRole("navigation", {name: "Project workflow"}).getByRole("link", {name: /Design/}).click();
        await expect(page.getByRole("checkbox", {name: "Bar chart race", exact: true})).toHaveCount(0);
        await expect(page.getByRole("checkbox", {name: "Dynamic value axis", exact: true})).toHaveCount(0);
        await page.getByText("More chart controls", {exact: true}).click();
        await saveSetting("donut_inner_radius", 0.6, () => setSlider(page, "Donut center", "0.6"));
        await capture(page, info, "donut-configuration");
        await page.getByRole("navigation", {name: "Project workflow"}).getByRole("link", {name: /Highlights/}).click();
        await expect(page.getByRole("heading", {name: "Build your story"})).toBeVisible();
        await page.getByRole("navigation", {name: "Project workflow"}).locator(`a[href="/projects/${id}/chart"]`).click();
        await expect(page.locator('[data-chart-choice="donut"] button')).toHaveAttribute("aria-pressed", "true");
        await page.getByText("Included series", {exact: false}).click();
        const included = page.locator(".chart-series-settings input[type=checkbox]");
        await included.first().uncheck();
        await expect(page.getByRole("button", {name: "Continue to highlights", exact: true})).toBeDisabled();
        await page.getByRole("button", {name: "Discard changes", exact: true}).click();
        await expect(included.first()).toBeChecked();
        await expect(page.getByRole("link", {name: "Continue to highlights", exact: true})).toBeVisible();
        await included.first().uncheck();
        await page.getByRole("button", {name: "Save included series", exact: true}).click();
        await expect(page.getByRole("button", {name: "Save included series", exact: true})).toHaveCount(0);
        await expect(page.locator('.chart-choice button[aria-pressed="true"]')).toHaveCount(0);
        await expect(included).toHaveCount(5);
        await selectChart(page, "bar");
        await capture(page, info, "series-selection");
      } finally {
        if (id) expect((await request.delete(`http://127.0.0.1:8010/_test/projects/${id}`)).ok()).toBe(true);
      }
    });
    test(`${viewport.name} chart switching during preview`, async ({page, request}, info) => {
      let id: string | undefined;
      let release!: () => void;
      const held = new Promise<void>((resolve) => { release = resolve; });
      let intercepted = false;
      try {
        await page.goto("/import");
        await page.getByLabel("CSV file", {exact: true}).setInputFiles(path.join(qa, "fixtures", "bar_race_wide.csv"));
        await page.getByRole("button", {name: "Review data", exact: true}).click();
        await page.getByRole("button", {name: "Continue to chart selection", exact: true}).click();
        id = await projectId(page);
        await page.route(`**/projects/${id}/exports`, async (route) => {
          if (intercepted) { await route.continue(); return; }
          intercepted = true;
          const response = await route.fetch();
          await held;
          await route.fulfill({response});
        });
        await page.locator('[data-chart-choice="line"] button').click();
        await expect.poll(() => intercepted).toBe(true);
        await expect(page.locator('[data-chart-choice="horizontal_bar"] button')).toBeEnabled();
        for (const choice of ["horizontal_bar", "vertical_bar", "pie", "donut"]) {
          await page.locator(`[data-chart-choice="${choice}"] button`).click();
          await expect(page.locator(`[data-chart-choice="${choice}"] button`)).toHaveAttribute("aria-pressed", "true");
        }
        release();
        await expect(page.getByRole("button", {name: "Refresh preview", exact: true})).toBeEnabled();
        await expect(page.locator("img.chart-preview")).toHaveAttribute("alt", /Donut preview/);
        await page.reload();
        await expect(page.locator('[data-chart-choice="donut"] button')).toHaveAttribute("aria-pressed", "true");
        await expect(page.locator(".chart-series-settings input:checked")).toHaveCount(6);
        await capture(page, info, "chart-switching");
      } finally {
        release();
        if (id) expect((await request.delete(`http://127.0.0.1:8010/_test/projects/${id}`)).ok()).toBe(true);
      }
    });
    test(`${viewport.name} highlights titles and story persist`, async ({page, request}, info) => {
      let id: string | undefined;
      try {
        await page.goto("/import");
        await page.getByLabel("CSV file", {exact: true}).setInputFiles(path.resolve(process.cwd(), "../../tests/fixtures/csv_multi_wide.csv"));
        await page.getByRole("button", {name: "Review data", exact: true}).click();
        await page.getByRole("button", {name: "Continue to chart selection", exact: true}).click();
        id = await projectId(page);
        await selectChart(page, "bar");
        await page.getByRole("link", {name: "Continue to highlights", exact: true}).click();
        await page.getByRole("button", {name: "Add highlight", exact: true}).first().click();
        const selected = page.locator(".movement-candidate-card.selected").first();
        const movementId = await selected.getAttribute("data-movement-id");
        const card = page.locator(`[data-movement-id="${movementId}"]`);
        const choices = card.getByRole("radiogroup", {name: "Default title suggestions"}).getByRole("radio");
        const alternative = (await choices.nth(1).textContent())!.trim();
        await choices.nth(1).click();
        await expect(card.getByLabel("Current title", {exact: true})).toHaveValue(alternative);
        await expect(card.locator(".title-choice-divider")).toHaveText("OR");
        const manual = "The title I chose for my story";
        await card.getByLabel("Current title", {exact: true}).fill(manual);
        await card.getByRole("button", {name: "Done", exact: true}).last().click();
        await expect(card.locator(".story-copy-editor")).not.toHaveClass(/expanded/);
        await expect(card.locator(".story-copy-summary q")).toHaveText(manual);
        const label = (await card.locator(".candidate-series").textContent())!.trim();
        const filters = page.locator(".series-filter button");
        let hidden = false;
        for (const filter of (await filters.all()).slice(1)) {
          if (!(await filter.textContent())!.includes(label)) { await filter.click(); hidden = true; break; }
        }
        expect(hidden, "Fixture provides a different series filter").toBe(true);
        await expect(card).toHaveCount(0);
        await page.locator("#your-story").getByRole("button", {name: "Edit title", exact: true}).click();
        await expect(card.getByLabel("Current title", {exact: true})).toHaveValue(manual);
        await capture(page, info, "title-editor");
        if (viewport.width > 850) {
          await card.locator(".story-copy-editor").scrollIntoViewIfNeeded();
          const header = await page.locator(".site-header").boundingBox();
          const storyHeading = await page.locator("#your-story h2").boundingBox();
          expect(storyHeading!.y, "Sticky story heading stays below the app header").toBeGreaterThanOrEqual(header!.y + header!.height + 8);
        }
        await card.getByRole("button", {name: "Create with AI", exact: true}).click();
        const context = page.getByRole("dialog", {name: "What is this data about?"});
        await context.getByLabel("What is this data about?", {exact: true}).fill("Company performance over time");
        let releaseTitles!: () => void;
        const heldTitles = new Promise<void>((resolve) => { releaseTitles = resolve; });
        await page.route("**/copy:generate-ai", async (route) => { await heldTitles; await route.continue(); });
        await context.getByRole("button", {name: "Save and continue"}).click();
        try {
          await expect(card.locator(".loading-status")).toBeVisible();
          await expect(card.getByRole("button", {name: "Generating titles...", exact: true})).toBeDisabled();
          await capture(page, info, "ai-title-loading");
        } finally { releaseTitles(); }
        const ai = card.getByRole("radiogroup", {name: "AI title suggestions"}).getByRole("radio");
        await expect(ai.first()).toBeVisible();
        await expect(card.getByLabel("Current title", {exact: true})).toHaveValue(manual);
        await ai.first().click();
        await expect(ai.first()).toHaveAttribute("aria-checked", "true");
        await capture(page, info, "ai-title-success");
        await card.getByRole("button", {name: "Done", exact: true}).last().click();
        await page.getByRole("button", {name: "Add highlight", exact: true}).first().click();
        await page.locator(".story-copy-editor.expanded").getByRole("button", {name: "Done", exact: true}).last().click();
        await page.getByRole("tab", {name: /AI Research/}).click();
        await page.getByRole("button", {name: "Find relevant events", exact: true}).click();
        await expect(page.locator(".research-event-card")).toHaveCount(1);
        await expect(context).toHaveCount(0);
        await page.getByRole("button", {name: "Add event", exact: true}).click();
        const event = page.locator(".research-event-card");
        await expect(event.getByLabel("Current title", {exact: true})).not.toBeEmpty();
        await event.getByRole("button", {name: "Done", exact: true}).last().click();
        await expect(page.locator("#your-story li")).toHaveCount(3);
        await capture(page, info, "story-overview");
        expectedAiFailure.add(page);
        await page.route("**/research-highlights:discover", async (route) => {
          await route.fulfill({status: 503, json: {detail: "Research is temporarily unavailable. Your saved events were kept."}});
        });
        await page.getByRole("button", {name: "Refresh research", exact: true}).click();
        await expect(page.locator(".story-phase4 .inline-error[role=alert]")).toContainText("Your saved events were kept");
        await expect(page.locator(".loading-status")).toHaveCount(0);
        await expect(page.locator("#your-story li")).toHaveCount(3);
        await capture(page, info, "research-error");
        await page.reload();
        await expect(page.locator("#your-story li")).toHaveCount(3);
        const dates = await page.locator("#your-story time").evaluateAll((nodes) => nodes.map((node) => Date.parse(node.getAttribute("datetime")!)));
        expect(dates).toEqual([...dates].sort((a, b) => a - b));
        await page.locator('#your-story li[data-story-type="research"]').getByRole("button", {name: "Edit title", exact: true}).click();
        await expect(page.getByRole("tab", {name: /AI Research/})).toHaveAttribute("aria-selected", "true");
        await expect(page.locator(".research-event-card .story-copy-editor")).toHaveClass(/expanded/);
        await page.locator(".research-event-card").getByRole("button", {name: "Remove event", exact: true}).click();
        await expect(page.locator("#your-story li")).toHaveCount(2);
        await page.getByRole("tab", {name: /Data movements/}).click();
        await page.locator(".movement-candidate-card.selected").first().getByRole("button", {name: "Remove highlight", exact: true}).click();
        await expect(page.locator("#your-story li")).toHaveCount(1);
        await page.getByRole("navigation", {name: "Project workflow"}).getByRole("link", {name: /Design/}).click();
        await page.getByRole("navigation", {name: "Project workflow"}).getByRole("link", {name: /Highlights/}).click();
        await expect(page.locator("#your-story li")).toHaveCount(1);
      } finally {
        if (id) expect((await request.delete(`http://127.0.0.1:8010/_test/projects/${id}`)).ok()).toBe(true);
      }
    });
    test(`${viewport.name} single series only offers meaningful line charts`, async ({page, request}, info) => {
      let id: string | undefined;
      try {
        await page.goto("/import");
        await page.getByLabel("CSV file", {exact: true}).setInputFiles({name: "Bitcoin prices.csv", mimeType: "text/csv", buffer: Buffer.from("timestamp,Bitcoin\n2026-01-01,55000\n2026-01-02,58000\n2026-01-03,53000\n2026-01-04,70000\n")});
        await page.getByRole("button", {name: "Review data", exact: true}).click();
        await page.getByLabel("Unit", {exact: true}).selectOption("currency");
        await page.getByRole("button", {name: "Continue to chart selection", exact: true}).click();
        id = await projectId(page);
        await expect(page.locator('[data-chart-choice="line"] button')).toBeEnabled();
        for (const choice of ["vertical_bar", "horizontal_bar", "pie", "donut"]) await expect(page.locator(`[data-chart-choice="${choice}"] button`)).toBeDisabled();
        await expect(page.locator('[data-chart-choice="vertical_bar"]')).toContainText("Use Line");
        await selectChart(page, "line");
        const saved = await (await page.request.get(`/api/plotize/v1/projects/${id}`)).json();
        expect(saved.project.chart_spec.chart_type).toBe("line");
        expect(saved.project.selected_series[0].points.map((point: {value: number}) => point.value)).toEqual([55000, 58000, 53000, 70000]);
        const unsupported = await page.request.put(`/api/plotize/v1/projects/${id}/chart`, {data: {expected_revision: saved.revision, chart_type: "bar"}});
        expect(unsupported.status()).toBe(422);
        const after = await (await page.request.get(`/api/plotize/v1/projects/${id}`)).json();
        expect(after).toEqual(saved);
        await capture(page, info, "single-series-compatibility");
        await page.reload();
        await expect(page.locator('[data-chart-choice="line"] button')).toHaveAttribute("aria-pressed", "true");
        await expect(page.locator('[data-chart-choice="horizontal_bar"] button')).toBeDisabled();
      } finally {
        if (id) expect((await request.delete(`http://127.0.0.1:8010/_test/projects/${id}`)).ok()).toBe(true);
      }
    });
    test(`${viewport.name} design editor saves appearance and keeps preview available`, async ({page, request}, info) => {
      let id: string | undefined;
      try {
        await page.goto("/import");
        await page.getByLabel("CSV file", {exact: true}).setInputFiles(path.resolve(process.cwd(), "../../tests/fixtures/csv_multi_wide.csv"));
        await page.getByRole("button", {name: "Review data", exact: true}).click();
        await page.getByRole("button", {name: "Continue to chart selection", exact: true}).click();
        id = await projectId(page);
        await selectChart(page, "line");
        await page.getByRole("link", {name: "Continue to highlights", exact: true}).click();
        await page.getByRole("button", {name: "Add highlight", exact: true}).first().click();
        await page.locator(".story-copy-editor.expanded").getByRole("button", {name: "Done", exact: true}).last().click();
        await page.getByRole("navigation", {name: "Project workflow"}).getByRole("link", {name: /Design/}).click();
        const image = page.locator("img.design-preview");
        await expect(image).toBeVisible();
        await expect(page.locator(".design-preview-status")).toHaveText("Preview ready.");
        const save = async (key: string, value: unknown, act: () => Promise<unknown>) => {
          const before = await image.getAttribute("src");
          const response = page.waitForResponse((result) => result.request().method() === "PUT"
            && result.url().endsWith(`/projects/${id}/design`)
            && JSON.stringify(result.request().postDataJSON()[key]) === JSON.stringify(value));
          await act();
          expect((await response).ok(), `${key} is saved`).toBe(true);
          await expect(image).not.toHaveAttribute("src", before!);
          await expect(page.locator(".design-preview-status")).toHaveText("Preview ready.");
          await image.evaluate((node) => (node as HTMLImageElement).decode());
        };
        await save("font_family", "Georgia", () => page.getByLabel("Font", {exact: true}).selectOption("Georgia"));
        await save("title_weight", 600, () => page.getByLabel("Title boldness", {exact: true}).selectOption("600"));
        await save("text_weight", 500, () => page.getByLabel("Chart text boldness", {exact: true}).selectOption("500"));
        const size = page.getByRole("slider", {name: "Title size", exact: true});
        await save("title_size", Number(await size.inputValue()) + 1, () => size.press("ArrowRight"));
        await save("title_color", "#143B46", async () => {
          await page.getByLabel("Title color hex value", {exact: true}).fill("#143b46");
          await page.getByLabel("Title color hex value", {exact: true}).blur();
        });
        await save("background_color", "#F2F7FA", () => page.getByLabel("Background color picker", {exact: true}).evaluate((node) => {
          const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!;
          setter.call(node, "#f2f7fa");
          node.dispatchEvent(new Event("input", {bubbles: true}));
          node.dispatchEvent(new Event("change", {bubbles: true}));
        }));
        await expect(page.getByLabel("Background color hex value", {exact: true})).toHaveValue("#F2F7FA");
        const border = page.getByRole("slider", {name: "Title border size", exact: true});
        await save("title_stroke_size", Number(await border.inputValue()) + 0.5, () => border.press("ArrowRight"));
        await capture(page, info, "design-editor");
        const data = await (await page.request.get(`/api/plotize/v1/projects/${id}`)).json();
        const seriesId = data.project.selected_series[0].source;
        await save("series_labels", {[seriesId]: "Alpha\nLabs"}, async () => {
          await page.getByLabel("OpenAI display name", {exact: true}).fill("Alpha\\nLabs");
          await page.getByLabel("OpenAI display name", {exact: true}).blur();
        });
        await save("series_colors", {[seriesId]: "#2D6878"}, async () => {
          await page.getByLabel("OpenAI color hex value", {exact: true}).fill("#2D6878");
          await page.getByLabel("OpenAI color hex value", {exact: true}).blur();
        });
        await capture(page, info, "design-series");
        if (viewport.width > 950) {
          await page.locator(".series-design-section").scrollIntoViewIfNeeded();
          const preview = await page.locator(".design-live-preview").boundingBox();
          expect(preview!.y).toBeGreaterThanOrEqual(80);
          expect(preview!.y + preview!.height).toBeLessThanOrEqual(viewport.height);
        }
        await page.getByText("More chart controls", {exact: true}).click();
        await save("highlight_zone_color", "#E1B74B", async () => {
          await page.getByLabel("Highlight zone color hex value", {exact: true}).fill("#E1B74B");
          await page.getByLabel("Highlight zone color hex value", {exact: true}).blur();
        });
        await capture(page, info, "design-highlight");
        if (viewport.width > 950) {
          await page.getByRole("heading", {name: "Highlight appearance"}).scrollIntoViewIfNeeded();
          const preview = await page.locator(".design-live-preview").boundingBox();
          expect(preview!.y).toBeGreaterThanOrEqual(80);
          expect(preview!.y + preview!.height).toBeLessThanOrEqual(viewport.height);
        }
        await page.reload();
        await expect(page.getByLabel("Font", {exact: true})).toHaveValue("Georgia");
        await expect(page.getByLabel("Title boldness", {exact: true})).toHaveValue("600");
        await expect(page.getByLabel("OpenAI display name", {exact: true})).toHaveValue("Alpha\nLabs");
        await expect(page.getByLabel("OpenAI color hex value", {exact: true})).toHaveValue("#2D6878");
        const saved = await (await page.request.get(`/api/plotize/v1/projects/${id}`)).json();
        expect(saved.project.design_profile.highlight_visuals.zone_color).toBe("#E1B74B");
        expect(saved.project.selected_series).toEqual(data.project.selected_series);
      } finally {
        if (id) expect((await request.delete(`http://127.0.0.1:8010/_test/projects/${id}`)).ok()).toBe(true);
      }
    });
    test(`${viewport.name} export formats progress downloads and recovery`, async ({page, request}, info) => {
      let id: string | undefined;
      let release: (() => void) | undefined;
      try {
        await page.goto("/import");
        await page.getByLabel("CSV file", {exact: true}).setInputFiles(path.resolve(process.cwd(), "../../tests/fixtures/csv_multi_wide.csv"));
        await page.getByRole("button", {name: "Review data", exact: true}).click();
        await page.getByLabel(/^Project title/).fill("Remotion failure");
        await page.getByRole("button", {name: "Continue to chart selection", exact: true}).click();
        id = await projectId(page);
        await selectChart(page, "line");
        const original = await (await page.request.get(`/api/plotize/v1/projects/${id}`)).json();
        await page.getByRole("navigation", {name: "Project workflow"}).getByRole("link", {name: /Export/}).click();
        await expect(page.getByRole("heading", {name: "Export your chart", exact: true})).toBeVisible();
        await expect(page.locator("#export")).toBeFocused();
        await expect(page.getByLabel("Chart title", {exact: true})).toBeHidden();
        await expect(page.getByRole("button", {name: "MP4 format", exact: true})).toHaveAttribute("aria-pressed", "true");
        await expect(page.getByLabel("Export video duration", {exact: true})).toBeVisible();
        const image = page.locator("img.design-preview");
        await expect(image).toBeVisible();
        await expect(page.locator("#export .save-status")).toHaveText("Preview ready.");
        await page.getByRole("button", {name: "PNG format", exact: true}).click();
        await expect(page.getByLabel("Export video duration", {exact: true})).toHaveCount(0);
        const save = async (key: string, value: unknown, act: () => Promise<unknown>) => {
          const before = await image.getAttribute("src");
          const response = page.waitForResponse((result) => result.request().method() === "PUT" && result.url().endsWith(`/projects/${id}/design`) && result.request().postDataJSON()[key] === value);
          await act();
          expect((await response).ok()).toBe(true);
          await expect(image).not.toHaveAttribute("src", before!);
          await expect(page.locator("#export .save-status")).toHaveText("Preview ready.");
          await image.evaluate((node) => (node as HTMLImageElement).decode());
        };
        await save("aspect_ratio", "1:1", () => page.getByLabel("Export aspect ratio", {exact: true}).selectOption("1:1"));
        expect(await image.evaluate((node) => (node as HTMLImageElement).naturalWidth === (node as HTMLImageElement).naturalHeight)).toBe(true);
        const sized = await (await page.request.get(`/api/plotize/v1/projects/${id}`)).json();
        expect(await image.evaluate((node) => [(node as HTMLImageElement).naturalWidth, (node as HTMLImageElement).naturalHeight])).toEqual([sized.project.export_settings.width, sized.project.export_settings.height]);
        await save("transparent_background", true, () => page.getByLabel("Export transparent background", {exact: true}).click());
        await expect(page.getByRole("button", {name: "MP4 format", exact: true})).toBeDisabled();
        expect(await image.evaluate((node) => {
          const canvas = document.createElement("canvas"); canvas.width = 1; canvas.height = 1;
          const context = canvas.getContext("2d")!; context.drawImage(node as HTMLImageElement, 0, 0);
          return context.getImageData(0, 0, 1, 1).data[3];
        })).toBe(0);
        expect(await image.evaluate((node) => getComputedStyle(node).backgroundColor)).toBe("rgba(0, 0, 0, 0)");
        await capture(page, info, "export-formats");
        await page.getByRole("button", {name: "View preview", exact: true}).click();
        await expect(page.locator(".design-live-preview")).toBeInViewport();
        await capture(page, info, "export-preview");
        await page.getByRole("button", {name: "HTML format", exact: true}).click();
        await expect(page.getByLabel("Export frames per second")).toHaveCount(0);
        await page.getByRole("button", {name: "Export HTML", exact: true}).click();
        await expect(page.locator("#export .save-status")).toHaveText("HTML export complete.");
        const html = await page.request.get(await page.getByRole("link", {name: "Download HTML", exact: true}).first().getAttribute("href") ?? "");
        expect(html.ok()).toBe(true);
        expect((await html.text()).toLowerCase()).toContain("<html");
        await page.getByRole("button", {name: "PNG format", exact: true}).click();
        await page.getByRole("button", {name: "Export PNG", exact: true}).click();
        await expect(page.locator("#export .save-status")).toHaveText("PNG export complete.");
        const downloadEvent = page.waitForEvent("download");
        await page.getByRole("link", {name: "Download PNG", exact: true}).first().click();
        const download = await downloadEvent;
        expect(download.suggestedFilename()).toMatch(/\.png$/);
        const downloadedPath = await download.path();
        expect(downloadedPath).not.toBeNull();
        expect((await fs.readFile(downloadedPath!)).subarray(0, 4).toString("hex")).toBe("89504e47");
        await capture(page, info, "export-success");
        await save("transparent_background", false, () => page.getByLabel("Export transparent background", {exact: true}).click());
        await page.getByRole("button", {name: "MP4 format", exact: true}).click();
        await save("video_duration_seconds", 15, () => page.getByLabel("Export video duration", {exact: true}).selectOption("15"));
        let attempts = 0;
        page.on("request", (call) => { if (call.method() === "POST" && call.url().endsWith(`/projects/${id}/exports`) && call.postDataJSON().format === "mp4") attempts += 1; });
        let markHeld!: () => void;
        const held = new Promise<void>((resolve) => {markHeld = resolve;});
        const gate = new Promise<void>((resolve) => {release = resolve;});
        let intercepted = false;
        await page.route("**/api/plotize/v1/jobs/*", async (route) => {
          const response = await route.fetch();
          const data = await response.json();
          if (data.format === "mp4" && !intercepted) {intercepted = true; markHeld(); await gate;}
          await route.fulfill({response});
        });
        await page.getByRole("button", {name: "Export MP4", exact: true}).click();
        await held;
        await expect(page.getByRole("progressbar", {name: "Export progress"})).toBeVisible();
        await expect(page.getByRole("progressbar")).not.toHaveAttribute("aria-valuenow");
        await expect(page.getByRole("button", {name: "Working...", exact: true})).toBeDisabled();
        await expect(page.getByRole("button", {name: "PNG format", exact: true})).toBeDisabled();
        expect(attempts).toBe(1);
        await capture(page, info, "export-loading");
        release!();
        await expect(page.getByText("Remotion rendering failed: fixture codec error", {exact: true})).toBeVisible();
        await expect(page.getByRole("progressbar")).toHaveCount(0);
        await expect(page.locator(".loading-status")).toHaveCount(0);
        await page.getByText("Error details", {exact: true}).click();
        await expect(page.locator(".job-panel pre")).toContainText("fixture Remotion diagnostic");
        await capture(page, info, "export-failure");
        await page.getByRole("button", {name: "PNG format", exact: true}).click();
        await page.getByRole("button", {name: "Retry export", exact: true}).click();
        await expect(page.getByRole("button", {name: "MP4 format", exact: true})).toHaveAttribute("aria-pressed", "true");
        await expect(page.getByText("Remotion rendering failed: fixture codec error", {exact: true})).toBeVisible();
        await expect.poll(() => attempts).toBe(2);
        await page.reload();
        await expect(page.getByRole("button", {name: "MP4 format", exact: true})).toHaveAttribute("aria-pressed", "true");
        await expect(page.getByLabel("Export aspect ratio", {exact: true})).toHaveValue("1:1");
        await expect(page.getByLabel("Export video duration", {exact: true})).toHaveValue("15");
        const saved = await (await page.request.get(`/api/plotize/v1/projects/${id}`)).json();
        expect(saved.project.selected_series).toEqual(original.project.selected_series);
        await page.getByRole("link", {name: "Back to design", exact: true}).click();
        await expect(page.getByLabel("Chart title", {exact: true})).toBeVisible();
      } finally {
        release?.();
        if (id) expect((await request.delete(`http://127.0.0.1:8010/_test/projects/${id}`)).ok()).toBe(true);
      }
    });
    test(`${viewport.name} complete journey keeps design and export separate`, async ({page, request}, info) => {
      let id: string | undefined;
      const chart = ({desktop: "line", laptop: "horizontal_bar", tablet: "pie", mobile: "donut"} as const)[viewport.name as "desktop" | "laptop" | "tablet" | "mobile"];
      const ratio = ({desktop: "16:9", laptop: "4:5", tablet: "1:1", mobile: "9:16"} as const)[viewport.name as "desktop" | "laptop" | "tablet" | "mobile"];
      try {
        await page.goto("/import");
        await page.getByLabel("CSV file", {exact: true}).setInputFiles(path.resolve(process.cwd(), "../../tests/fixtures/csv_multi_wide.csv"));
        await page.getByRole("button", {name: "Review data", exact: true}).click();
        await expect(page.getByLabel("Data shape", {exact: true})).toHaveValue("wide");
        await expect(page.locator(".value-columns input:checked")).toHaveCount(3);
        await page.getByRole("button", {name: "Continue to chart selection", exact: true}).click();
        id = await projectId(page);
        await selectChart(page, chart);
        await expect(page.getByRole("combobox", {name: /Video duration|Line animation/})).toHaveCount(0);
        await expect(page.getByRole("checkbox", {name: "Dynamic value axis", exact: true})).toHaveCount(0);
        await page.getByRole("link", {name: "Continue to highlights", exact: true}).click();
        await page.getByRole("button", {name: "Add highlight", exact: true}).first().click();
        const card = page.locator(".movement-candidate-card.selected");
        await card.getByRole("button", {name: "Create with AI", exact: true}).click();
        const context = page.getByRole("dialog", {name: "What is this data about?"});
        await context.getByLabel("What is this data about?").fill("AI model market shares");
        await context.getByRole("button", {name: "Save and continue", exact: true}).click();
        await expect(card.getByRole("radiogroup", {name: "AI title suggestions"})).toBeVisible();
        await card.getByLabel("Current title", {exact: true}).fill("A verified movement\nWorth watching");
        await card.getByRole("button", {name: "Done", exact: true}).last().click();
        await expect(card.locator(".story-copy-summary q")).toHaveText("A verified movement Worth watching");
        const story = await (await page.request.get(`/api/plotize/v1/projects/${id}`)).json();
        await page.getByRole("link", {name: "Continue to design", exact: true}).first().click();
        await expect(page.locator(".design-preview-status")).toHaveText("Preview ready.");
        await expect(page.locator("#export")).toHaveCount(0);
        await expect(page.getByRole("button", {name: /^(PNG|HTML|MP4) format$/})).toHaveCount(0);
        await expect(page.getByRole("link", {name: /^Download /})).toHaveCount(0);
        await expect(page.getByRole("combobox", {name: /Aspect ratio|Video duration|Frames per second/})).toHaveCount(0);
        const title = `A finished ${chart} chart`;
        await page.getByLabel("Chart title", {exact: true}).fill(title);
        await page.getByRole("link", {name: "Continue to export", exact: true}).first().click();
        await expect(page.getByRole("heading", {name: "Export your chart", exact: true})).toBeVisible();
        await expect(page.getByLabel("Chart title", {exact: true})).toBeHidden();
        await expect(page.getByLabel("Font", {exact: true})).toBeHidden();
        await expect(page.getByRole("button", {name: /^(PNG|HTML|MP4) format$/})).toHaveCount(3);
        await page.getByRole("link", {name: "Skip to content", exact: true}).focus();
        await page.keyboard.press("Enter");
        await expect(page.locator("main")).toBeFocused();
        await expect(page).toHaveURL(`/projects/${id}/design#export`);
        await expect(page.getByLabel("Chart title", {exact: true})).toBeHidden();
        const save = async (key: string, value: unknown, act: () => Promise<unknown>) => {
          const response = page.waitForResponse(call => call.request().method() === "PUT" && call.url().endsWith(`/projects/${id}/design`) && call.request().postDataJSON()[key] === value);
          await act();
          expect((await response).ok()).toBe(true);
          await expect(page.locator("#export .save-status")).toHaveText("Preview ready.");
        };
        await save("aspect_ratio", ratio, () => page.getByLabel("Export aspect ratio", {exact: true}).selectOption(ratio));
        await save("video_duration_seconds", 15, () => page.getByLabel("Export video duration", {exact: true}).selectOption("15"));
        await save("fps", 24, () => page.getByLabel("Export frames per second", {exact: true}).selectOption("24"));
        await capture(page, info, "journey-output");
        await page.getByRole("button", {name: "PNG format", exact: true}).click();
        await page.getByRole("button", {name: "Export PNG", exact: true}).click();
        await expect(page.locator("#export .save-status")).toHaveText("PNG export complete.");
        const event = page.waitForEvent("download");
        await page.getByRole("link", {name: "Download PNG", exact: true}).first().click();
        expect((await event).suggestedFilename()).toMatch(/\.png$/);
        await page.getByRole("link", {name: "Back to design", exact: true}).click();
        await expect(page.getByLabel("Chart title", {exact: true})).toHaveValue(title);
        await expect(page.locator("#design-title")).toBeFocused();
        await expect(page.getByText("PNG export complete.", {exact: true})).toHaveCount(0);
        await expect(page.locator(".job-panel,.export-downloads,#export")).toHaveCount(0);
        await capture(page, info, "journey-design");
        await page.getByRole("link", {name: "Continue to export", exact: true}).first().click();
        await expect(page.getByLabel("Export aspect ratio", {exact: true})).toHaveValue(ratio);
        await page.goBack();
        await expect(page.getByRole("heading", {name: "Shape your chart", exact: true})).toBeVisible();
        await page.goForward();
        await expect(page.getByRole("heading", {name: "Export your chart", exact: true})).toBeVisible();
        await page.getByRole("button", {name: "MP4 format", exact: true}).click();
        await page.getByRole("button", {name: "Export MP4", exact: true}).click();
        await expect(page.locator("#export .save-status")).toHaveText("MP4 export complete.");
        await expect(page.getByRole("link", {name: "Download MP4", exact: true}).first()).toBeVisible();
        await page.reload();
        await expect(page.getByLabel("Export video duration", {exact: true})).toHaveValue("15");
        await expect(page.getByLabel("Export frames per second", {exact: true})).toHaveValue("24");
        await expect(page.getByRole("link", {name: "Download MP4", exact: true}).first()).toBeVisible();
        await page.goto(`/projects/${id}`);
        await expect(page.locator(`[data-chart-choice="${chart}"] button`)).toHaveAttribute("aria-pressed", "true");
        const saved = await (await page.request.get(`/api/plotize/v1/projects/${id}`)).json();
        expect(saved.project.selected_series).toEqual(story.project.selected_series);
        expect(saved.project.datasets).toEqual(story.project.datasets);
        expect(saved.project.highlights).toEqual(story.project.highlights);
        expect(saved.project.ai_context).toBe("AI model market shares");
        expect(saved.project.design_profile.chart_title).toBe(title);
        expect(saved.project.export_settings).toMatchObject({aspect_ratio: ratio, video_duration_seconds: 15, fps: 24});
      } finally {
        if (id) expect((await request.delete(`http://127.0.0.1:8010/_test/projects/${id}`)).ok()).toBe(true);
      }
    });
    test(`${viewport.name} empty loading and error states`, async ({ page }, info) => {
      await page.goto("/projects");
      await page.keyboard.press("Tab");
      await expect(page.getByRole("link", {name: "Skip to content"})).toBeFocused();
      await page.keyboard.press("Enter");
      await expect(page.locator("main")).toBeFocused();
      await capture(page, info, "project-list");
      await page.goto("/import");
      await capture(page, info, "empty-import");
      await expect(page.getByRole("button", {name: "Review data", exact: true})).toBeDisabled();
      const upload = page.getByLabel("CSV file", {exact: true});
      for (const extension of ["tsv", "txt"]) {
        await upload.setInputFiles({name: `Quarterly results (final).${extension}`, mimeType: "text/plain", buffer: Buffer.from(`${extension === "txt" ? "Quarterly report\n" : ""}Date\tRevenue\n2026-01-01\t100\n2026-02-01\t120`)});
        if (extension === "txt") {
          await page.getByText("Advanced file settings", {exact: true}).click();
          await page.getByLabel("Header row", {exact: true}).fill("1");
        }
        await page.getByRole("button", {name: "Review data", exact: true}).click();
        await expect(page.getByLabel("Time column", {exact: true})).toHaveValue("Date");
        await expect(page.getByRole("radio", {name: "Revenue", exact: true})).toBeChecked();
        await expect(page.getByRole("dialog", {name: "What is this data about?"})).toHaveCount(0);
        await capture(page, info, `${extension}-review`);
      }
      await page.getByLabel(/^Project title/).fill("My reviewed data");
      await page.getByText("Advanced file settings", {exact: true}).click();
      await page.getByRole("button", {name: "Reparse with these options", exact: true}).click();
      await expect(page.getByRole("button", {name: "Reparse with these options", exact: true})).toBeEnabled();
      await expect(page.getByLabel(/^Project title/)).toHaveValue("My reviewed data");
      await page.getByRole("button", {name: "Multiple files", exact: true}).click();
      const files = ["csv_multi_openai.csv", "csv_multi_anthropic.csv"].map((name) => path.resolve(process.cwd(), "../../tests/fixtures", name));
      await page.getByLabel("CSV files", {exact: true}).setInputFiles(files);
      await page.getByRole("button", {name: "Remove csv_multi_openai.csv", exact: true}).click();
      await expect.poll(() => page.getByLabel("CSV files", {exact: true}).evaluate((element) => Array.from((element as HTMLInputElement).files ?? [], (file) => file.name))).toEqual(["csv_multi_anthropic.csv"]);
      await expect(page.getByRole("button", {name: "Review data", exact: true})).toBeDisabled();
      await page.getByLabel("CSV files", {exact: true}).setInputFiles(files);
      await expect(page.getByRole("button", {name: "Review data", exact: true})).toBeEnabled();
      await page.getByRole("button", {name: "Review data", exact: true}).click();
      await expect(page.getByRole("heading", {name: "Confirm interpretation"})).toBeVisible();
      await expect(page.getByLabel("Imported files")).toContainText("2 rows");
      await capture(page, info, "multiple-files-review");
      await page.getByRole("button", {name: "Pasted table", exact: true}).click();
      await page.getByLabel("Table text", {exact: true}).fill("when,amount\n03/04/2026,5\n04/05/2026,9");
      await page.getByRole("button", {name: "Review data", exact: true}).click();
      await expect(page.getByRole("heading", {name: "Confirm interpretation"})).toBeVisible();
      await expect(page.getByLabel("Data shape", {exact: true})).toBeVisible();
      await expect(page.locator(".diagnostics details")).not.toHaveAttribute("open");
      await expect(page.locator(".import-validation-summary")).toContainText("Check before continuing");
      await page.getByText("Data preview and issues", {exact: true}).click();
      await expect(page.getByRole("heading", {name: "Items to review", exact: true})).toBeVisible();
      await page.getByText("Data preview and issues", {exact: true}).click();
      await expect(page.getByLabel("Data shape", {exact: true})).toBeVisible();
      await capture(page, info, "ambiguous-table-review");
      await page.getByText("Advanced file settings", {exact: true}).click();
      await page.getByLabel("Ambiguous date format", {exact: true}).selectOption("dmy");
      await page.getByRole("button", {name: "Reparse with these options", exact: true}).click();
      await expect(page.getByLabel("Time column", {exact: true})).toHaveValue("when");
      await expect(page.getByRole("button", {name: "Continue to chart selection", exact: true})).toBeEnabled();
      await capture(page, info, "corrected-table-review");
      await page.getByRole("button", { name: "Polymarket URL", exact: true }).click();
      await page.getByLabel("Event URL").fill("https://polymarket.com/event/fixture-event");
      let release!: () => void;
      const held = new Promise<void>((resolve) => { release = resolve; });
      await page.route("**/v1/imports/polymarket/preview", async (route) => { await held; await route.continue(); });
      await page.getByRole("button", { name: "Load event", exact: true }).click();
      try {
        await expect(page.getByRole("button", { name: "Loading event...", exact: true })).toBeDisabled();
        await capture(page, info, "polymarket-loading");
      } finally { release(); }
      await expect(page.getByText("Fixture Polymarket event", { exact: true })).toBeVisible();
      const proceed = page.getByRole("button", {name: "Continue to chart selection", exact: true});
      await expect(proceed).toBeEnabled();
      await page.getByLabel("Search markets").fill("No matching market");
      await expect(page.getByText("No markets match your search.", {exact: true})).toBeVisible();
      await page.getByLabel("Search markets").fill("");
      let releaseRange!: () => void;
      const heldRange = new Promise<void>((resolve) => { releaseRange = resolve; });
      await page.route("**/v1/imports/polymarket/range", async (route) => {
        if (route.request().postDataJSON().selected_market_ids.length === 1) await heldRange;
        await route.continue();
      });
      await page.getByRole("checkbox", {name: "Beta", exact: true}).uncheck();
      await expect(page.getByText("Checking available dates...", {exact: true})).toBeVisible();
      await expect(proceed).toBeDisabled();
      await page.getByRole("checkbox", {name: "Alpha", exact: true}).uncheck();
      const staleRange = page.waitForResponse((response) => response.url().endsWith("/v1/imports/polymarket/range") && response.request().postDataJSON().selected_market_ids.length === 1);
      releaseRange();
      await staleRange;
      await expect(page.getByText("Select at least one market", {exact: false})).toBeVisible();
      await expect(proceed).toBeDisabled();
      await page.getByRole("button", {name: "Select all", exact: true}).click();
      await expect(proceed).toBeEnabled();
      const end = page.getByLabel("End date and time", {exact: true});
      const savedEnd = await end.inputValue();
      await end.fill(await page.getByLabel("Start date and time", {exact: true}).inputValue());
      await expect(page.getByText("Choose an end date after the start date.", {exact: true})).toBeVisible();
      await expect(proceed).toBeDisabled();
      await end.fill(savedEnd);
      await expect(proceed).toBeEnabled();
      await capture(page, info, "polymarket-loaded");
      await page.goto("/import");
      await page.getByLabel("CSV file", { exact: true }).setInputFiles({ name: "empty.csv", mimeType: "text/csv", buffer: Buffer.from("") });
      expectedInvalidUpload.add(page);
      await page.getByRole("button", { name: "Review data", exact: true }).click();
      await expect(page.locator(".inline-error[role=alert]")).toContainText(/empty/i);
      await expect(page.locator(".inline-error[role=alert]")).not.toContainText(/temporary-imports|AppData|datareel-ui-qa/);
      await expect(page.getByRole("button", { name: "Review data", exact: true })).toBeEnabled();
      await capture(page, info, "import-error");
    });
  });
}

test.describe("other import sources", () => {
  test.use({ viewport: { width: 1440, height: 900 } });
  for (const source of ["CSV files", "Pasted table", "Polymarket URL"]) {
    test(`desktop ${source}`, async ({ page, request }, info) => {
      let id: string | undefined;
      try {
        await page.goto("/import");
        await page.getByRole("button", { name: source === "CSV files" ? "Multiple files" : source, exact: true }).click();
        if (source === "Polymarket URL") {
          await page.getByLabel("Event URL").fill("https://polymarket.com/event/fixture-event");
          await page.getByRole("button", { name: "Load event", exact: true }).click();
          await expect(page.getByRole("checkbox", { name: "Alpha", exact: true })).toBeChecked();
          await expect(page.getByRole("checkbox", { name: "Beta", exact: true })).toBeChecked();
        } else {
          if (source === "CSV files") {
            const fixtures = path.resolve(process.cwd(), "../../tests/fixtures");
            await page.getByLabel("CSV files", { exact: true }).setInputFiles([
              path.join(fixtures, "csv_multi_openai.csv"), path.join(fixtures, "csv_multi_anthropic.csv"),
            ]);
          } else {
            await page.getByLabel("Table text", { exact: true }).fill(await fs.readFile(path.resolve(process.cwd(), "../../tests/fixtures/csv_multi_wide.csv"), "utf8"));
          }
          await page.getByRole("button", { name: "Review data", exact: true }).click();
          await expect(page.getByRole("heading", { name: "Confirm interpretation" })).toBeVisible();
          await page.getByLabel("Unit", { exact: true }).selectOption("percent");
        }
        await capture(page, info, "source-review");
        await page.getByRole("button", { name: "Continue to chart selection" }).click();
        id = await projectId(page);
        await selectChart(page, "line");
        await capture(page, info, "source-chart");
        if (source === "Pasted table") {
          await page.getByRole("link", { name: "Continue to highlights" }).click();
          await page.getByRole("button", { name: "Add highlight", exact: true }).first().click();
          await page.getByRole("button", { name: "Create with AI", exact: true }).click();
          const context = page.getByRole("dialog", { name: "What is this data about?" });
          await expect(context).toBeVisible();
          await capture(page, info, "ai-context");
          await context.getByLabel("What is this data about?", { exact: true }).fill("Model market shares");
          await context.getByRole("button", { name: "Save and continue" }).click();
          await expect(page.getByRole("radiogroup", { name: "AI title suggestions" })).toBeVisible();
          await capture(page, info, "ai-titles");
          await page.getByRole("tab", { name: /AI Research/ }).click();
          await page.getByRole("button", { name: "Find relevant events", exact: true }).click();
          await expect(page.locator(".research-event-card")).toHaveCount(1);
          await capture(page, info, "ai-research");
        }
      } finally {
        if (id) expect((await request.delete(`http://127.0.0.1:8010/_test/projects/${id}`)).ok()).toBe(true);
      }
    });
  }
});
