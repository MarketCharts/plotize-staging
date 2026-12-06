import {expect, test} from "@playwright/test";

for (const [name, width, height] of [
  ["desktop", 1440, 900], ["tablet", 768, 1024], ["mobile", 390, 844],
  ["laptop", 1280, 800],
] as const) {
  test(`public pages fit and render their own media on ${name}`, async ({page}, info) => {
    await page.setViewportSize({width, height});
    await page.emulateMedia({reducedMotion: "reduce"});
    const errors: string[] = [];
    const privateRequests: string[] = [];
    page.on("pageerror", error => errors.push(error.message));
    page.on("console", message => {
      if (message.type() === "error") errors.push(message.text());
    });
    page.on("request", request => {
      if (/\/(v1\/(me|projects|billing)|auth\/session)\b/.test(new URL(request.url()).pathname))
        privateRequests.push(request.url());
    });
    for (const [route, title] of [
      ["/", "From raw data to ready-to-post videos."],
      ["/pricing", "Free and Pro"],
      ["/examples", "Videos worth making"],
    ] as const) {
      const response = await page.goto(route);
      expect(response?.status()).toBe(200);
      await expect(page.getByRole("heading", {level: 1, name: title})).toBeVisible();
      await expect(page.locator('meta[name="robots"]')).toHaveAttribute("content", "noindex, nofollow");
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
      await page.screenshot({path: info.outputPath(`${route.slice(1) || "home"}-${name}.png`), fullPage: true, caret: "initial"});
      if (route === "/") {
        await page.screenshot({path: info.outputPath(`home-${name}-viewport.png`), caret: "initial"});
        await expect(page.getByRole("heading", {name: "Paste a market link. Create a video."})).toBeVisible();
        await expect(page.getByRole("heading", {name: "Turn charts into stories."})).toBeVisible();
        const media = page.locator("#demo-wind-story");
        const actions = page.locator(".hero-copy .marketing-actions");
        const [mediaBox, actionBox] = await Promise.all([media.boundingBox(), actions.boundingBox()]);
        if (width >= 1100) expect(mediaBox!.x).toBeGreaterThanOrEqual(actionBox!.x + actionBox!.width);
        else expect(mediaBox!.y).toBeGreaterThanOrEqual(actionBox!.y + actionBox!.height);
        expect(actionBox!.y + actionBox!.height).toBeLessThan(height);
        await expect(media.getByRole("button", {name: "Play Wind power with a movement highlight"})).toBeVisible();
        await expect(page.locator(".creator-reels video")).toHaveCount(0);
        await expect(page.getByRole("link", {name: "Try interactive demo"})).toHaveAttribute("href", "#demo");
        await expect(page.getByRole("navigation", {name: "Main navigation"}).getByRole("link", {name: "Start creating free"})).toHaveAttribute("href", "/start?join=1");
        await page.keyboard.press("Tab");
        await expect(page.getByRole("link", {name: "Skip to content"})).toBeFocused();
        await page.keyboard.press("Enter");
        await expect(page.locator("main")).toBeFocused();
        await expect.poll(() => page.evaluate(() => document.querySelector("main h1")!.getBoundingClientRect().top
          - document.querySelector(".site-header")!.getBoundingClientRect().bottom)).toBeGreaterThanOrEqual(0);
        if (name === "desktop") {
          await expect(page.getByRole("region", {name: "Video showcases"}).locator("figure:visible")).toHaveCount(3);
          await media.getByRole("button", {name: "Play Wind power with a movement highlight"}).click();
          await expect(media.getByRole("button", {name: "Pause Wind power with a movement highlight"})).toBeVisible();
          await expect(media.locator("video")).toHaveJSProperty("videoWidth", 480);
          await expect(page.locator(".creator-reels video")).toHaveCount(1);
          await page.screenshot({path: info.outputPath("hero-playing.png")});
          await page.getByRole("button", {name: "Play Who wins the EV race?"}).click();
          await expect(media.locator("video")).toHaveJSProperty("paused", true);
        }
        if (name === "mobile") {
          await page.locator("summary[aria-label='Menu']").click();
          await expect(page.getByRole("link", {name: "Features", exact: true})).toBeVisible();
          await page.screenshot({path: info.outputPath("mobile-menu.png")});
          await page.getByRole("link", {name: "Features", exact: true}).click();
          await expect(page).toHaveURL(/#features$/);
          await expect(page.locator(".marketing-menu")).not.toHaveAttribute("open");
          await page.getByRole("button", {name: "Price story", exact: true}).click();
          await expect(page.locator("#demo-wind-story")).toBeHidden();
          await expect(page.getByRole("button", {name: "Play The chip rally, in 7 days"})).toBeVisible();
          await expect(page.locator(".creator-reels video")).toHaveCount(0);
        }
      }
      if (route === "/pricing") {
        await expect(page.getByText("Pricing unavailable", {exact: true})).toHaveCount(0);
        await expect(page.getByText("Hosted plans and checkout aren’t available here.", {exact: false})).toBeVisible();
        const comparison = page.getByRole("region", {name: "Same story. Your branding."});
        await expect(comparison.locator(".sample-watermark")).toHaveCount(1);
        await expect(comparison.locator("figure")).toHaveCount(2);
        await comparison.screenshot({path: info.outputPath(`watermark-${name}.png`),
          style: ".site-header {position:static!important} nextjs-portal {display:none!important}"});
      }
    }
    expect(privateRequests).toEqual([]);
    expect(errors).toEqual([]);
  });
}

test("an example can be reviewed and saved from the public gallery", async ({page}) => {
  await page.goto("/examples");
  await page.getByRole("button", {name: "Play The reading race"}).click();
  const video = page.locator("#bar video");
  await expect(video).toHaveAttribute("src", "/showcase/bar.mp4");
  await expect.poll(() => video.evaluate((node: HTMLVideoElement) => node.currentTime), {timeout: 10_000})
    .toBeGreaterThan(0);
  await page.getByRole("link", {name: "Create a video like this: The reading race"}).click();
  await expect(page.getByRole("heading", {name: "The reading race"})).toBeVisible();
  const saved = page.waitForResponse(response => response.url().endsWith("/v1/projects/from-template") && response.request().method() === "POST");
  await page.getByRole("button", {name: "Create sample project"}).click();
  const projectId = (await (await saved).json()).project_id;
  await expect(page).toHaveURL(new RegExp(`/projects/${projectId}/design$`));
  const response = await page.request.get(`/api/plotize/v1/projects/${projectId}`);
  expect((await response.json()).project.chart_spec.chart_type).toBe("horizontal_bar");
});

test("only the featured reel autoplays and changing motion preferences pauses it", async ({page}) => {
  await page.setViewportSize({width: 1440, height: 900});
  await page.emulateMedia({reducedMotion: "no-preference"});
  const requested: string[] = [];
  page.on("request", request => {
    if (new URL(request.url()).pathname.endsWith(".mp4")) requested.push(new URL(request.url()).pathname);
  });
  await page.goto("/");
  await expect(page.getByRole("button", {name: "Pause Wind power with a movement highlight"})).toBeVisible();
  expect([...new Set(requested)]).toEqual(["/showcase/demo-wind-story.mp4"]);
  await page.emulateMedia({reducedMotion: "reduce"});
  await expect(page.locator("#demo-wind-story video")).toHaveJSProperty("paused", true);
});

test("the visible workflow plays from data to video and pauses when motion is reduced", async ({page}) => {
  await page.setViewportSize({width: 1440, height: 900});
  await page.emulateMedia({reducedMotion: "no-preference"});
  await page.goto("/");
  const workflow = page.getByRole("group", {name: "Spreadsheet to video", exact: true});
  await workflow.scrollIntoViewIfNeeded();
  await expect(workflow.getByRole("button", {name: "Video", exact: true})).toHaveAttribute("aria-pressed", "true", {timeout: 12_000});
  await expect(workflow.getByRole("link", {name: "Try this sample"})).toBeVisible();
  await workflow.getByRole("button", {name: "Replay sequence"}).click();
  await expect(workflow.getByRole("button", {name: "Pause sequence"})).toBeVisible();
  await page.emulateMedia({reducedMotion: "reduce"});
  await expect(workflow.getByRole("button", {name: "Play sequence"})).toBeVisible();
});

test("the homepage demo offers a clear handoff to real data import", async ({page}) => {
  await page.goto("/");
  await page.getByRole("link", {name: "Watch examples", exact: true}).click();
  await expect(page).toHaveURL(/#showcase$/);
  await page.getByRole("link", {name: "Try interactive demo"}).click();
  await expect(page).toHaveURL(/#demo$/);
  await page.locator("#demo").getByRole("link", {name: "Create a video with your own data"}).click();
  await expect(page.getByRole("heading", {name: "Start a video"})).toBeVisible();
  await page.getByRole("link", {name: "Import from Polymarket"}).click();
  await expect(page.getByRole("button", {name: "Load event"})).toBeVisible();
  await page.goto("/import?example=wind");
  await expect(page.getByRole("textbox", {name: "Table text"})).toHaveValue(/Date,North,Coast,Hills/);
  await page.getByRole("button", {name: "Review data"}).click();
  await expect(page.getByRole("heading", {name: "Confirm interpretation"})).toBeVisible();
  await page.getByRole("button", {name: /Continue to chart selection/}).click();
  await expect(page).toHaveURL(/\/projects\/[^/]+\/chart$/);
});

for (const [name, width, height] of [["desktop", 1440, 900], ["mobile", 390, 844]] as const) {
  test(`product demonstrations are interactive without external requests on ${name}`, async ({page}, info) => {
    await page.setViewportSize({width, height});
    await page.emulateMedia({reducedMotion: "reduce"});
    const sectionScreenshotStyle = ".site-header { position: static !important; } .skip-link { display: none !important; }";
    const unexpected: string[] = [];
    page.on("pageerror", error => unexpected.push(error.message));
    page.on("request", request => {
      const url = new URL(request.url());
      if (url.hostname !== "localhost" || request.method() !== "GET" || url.pathname.startsWith("/api/")) {
        unexpected.push(`${request.method()} ${url.pathname}`);
      }
    });
    await page.goto("/");
    const workflow = page.getByRole("group", {name: "Spreadsheet to video", exact: true});
    await expect(workflow.getByRole("table", {name: "Wind power observations"})).toBeVisible();
    await expect(workflow.getByRole("img", {name: "Wind power with a movement highlight"})).toBeVisible();
    // This first screenshot may precede hydration of the offscreen demo inputs.
    await workflow.screenshot({path: info.outputPath(`workflow-input-result-${name}.png`), style: sectionScreenshotStyle, caret: "initial"});
    await workflow.getByRole("button", {name: "Chart", exact: true}).click();
    await expect(workflow.getByRole("img", {name: "Default wind power chart"})).toBeVisible();
    await workflow.getByRole("button", {name: "Design", exact: true}).click();
    await expect(workflow.getByRole("img", {name: "Wind power studio style"})).toBeVisible();
    await expect(workflow.getByRole("heading", {name: "North takes the lead"})).toBeVisible();
    await workflow.screenshot({path: info.outputPath(`workflow-highlight-${name}.png`)});
    await workflow.getByRole("button", {name: "Video", exact: true}).click();
    await expect(workflow.getByRole("link", {name: "Try this sample"})).toHaveAttribute("href", "/start?template=wind");
    const market = page.getByRole("group", {name: "Market link to video", exact: true});
    await expect(market.getByText(/^https:\/\/polymarket\.com\/event\//)).toBeVisible();
    await market.screenshot({path: info.outputPath(`polymarket-link-${name}.png`)});
    await market.getByRole("button", {name: "Price history"}).click();
    await expect(market.getByText("99.95%", {exact: true})).toBeVisible();
    await market.screenshot({path: info.outputPath(`polymarket-history-${name}.png`)});
    await expect(market.getByRole("img", {name: "GPT-5 odds: August 7"})).toBeVisible();
    await market.getByRole("button", {name: "Video", exact: true}).click();
    await expect(market.locator("video")).toHaveCount(0);
    await market.getByRole("button", {name: "Play GPT-5 odds: August 7"}).click();
    await expect.poll(() => market.locator("video").evaluate((node: HTMLVideoElement) => node.currentTime)).toBeGreaterThan(0);
    const research = page.getByRole("region", {name: "Turn charts into stories."});
    await expect(research.getByRole("link", {name: "OpenAI introduces GPT-5"})).toHaveAttribute("href", "https://openai.com/index/introducing-gpt-5/");
    await expect(research.getByRole("button", {name: "With events"})).toHaveAttribute("aria-pressed", "true");
    await research.getByRole("button", {name: "Plain chart"}).click();
    await expect(research.getByRole("img", {name: "GPT-5 odds: August 7"})).toBeVisible();
    await research.getByRole("button", {name: "With events"}).click();
    await expect(research.getByRole("img", {name: "GPT-5 odds with release milestones"})).toBeVisible();
    await research.screenshot({path: info.outputPath(`research-events-${name}.png`), style: sectionScreenshotStyle});
    const styles = page.getByRole("region", {name: "One dataset. Your own style."});
    await styles.getByRole("button", {name: "Photo & icons"}).click();
    const photo = styles.getByRole("img", {name: "Wind power with a photo and series icons"});
    await photo.scrollIntoViewIfNeeded();
    await expect(photo).toHaveJSProperty("naturalWidth", 480);
    await styles.screenshot({path: info.outputPath(`styles-photo-${name}.png`), style: sectionScreenshotStyle});
    await styles.getByRole("button", {name: "Editorial"}).click();
    await expect(styles.getByRole("img", {name: "Wind power as a landscape bar chart"})).toHaveAttribute("width", "640");
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
    expect(unexpected).toEqual([]);
  });
}

test("policy drafts and disabled indexing are deliberate", async ({page, request}) => {
  for (const route of ["/privacy", "/terms", "/legal"]) {
    await page.goto(route);
    await expect(page.getByText("Draft for owner review.")).toBeVisible();
    await expect(page.locator('meta[name="robots"]')).toHaveAttribute("content", "noindex, nofollow");
  }
  expect(await (await request.get("/robots.txt")).text()).toContain("Disallow: /");
  expect(await (await request.get("/sitemap.xml")).text()).not.toContain("<loc>");
});

test("project library searches and pages without starting renders", async ({page}, info) => {
  const projects = Array.from({length: 14}, (_, index) => ({
    project_id: `fixture-${index}`, title: `Project ${String(index).padStart(2, "0")}`,
    revision: 2, created_at: "2026-01-01T00:00:00Z", updated_at: `2026-01-${String(index + 1).padStart(2, "0")}T00:00:00Z`,
  }));
  await page.route("**/api/plotize/v1/projects", route => route.fulfill({json: projects}));
  const renders: string[] = [];
  page.on("request", request => {if (request.method() === "POST" && request.url().endsWith("/exports")) renders.push(request.url());});
  await page.goto("/dashboard");
  await expect(page.locator(".saved-project-list li")).toHaveCount(5);
  await page.screenshot({path: info.outputPath("dashboard-recent.png"), fullPage: true});
  await page.getByRole("link", {name: "View all projects"}).click();
  await expect(page.locator(".saved-project-list li")).toHaveCount(12);
  await page.getByRole("button", {name: "Next", exact: true}).click();
  await expect(page.locator(".saved-project-list li")).toHaveCount(2);
  await page.getByLabel("Sort").selectOption("name");
  await expect(page.locator(".saved-project-list a").first()).toHaveText("Project 00");
  await page.getByLabel("Search projects").fill("Project 13");
  await expect(page.locator(".saved-project-list a")).toHaveText(["Project 13"]);
  await page.getByLabel("Search projects").fill("missing");
  await expect(page.getByText("No projects match your search.")).toBeVisible();
  expect(renders).toEqual([]);
});
