import {expect, test} from "@playwright/test";

for (const [view, width, height] of [["desktop", 1440, 900], ["mobile", 390, 844]] as const) {
  test(`public sample is editable and playable without backend requests on ${view}`, async ({page}, info) => {
    await page.setViewportSize({width, height});
    await page.emulateMedia({reducedMotion: "reduce"});
    const unexpected: string[] = [];
    const diagnostics: string[] = [];
    page.on("pageerror", error => diagnostics.push(error.message));
    page.on("console", message => {if (message.type() === "error") diagnostics.push(message.text());});
    page.on("request", request => {
      const url = new URL(request.url());
      if (request.method() !== "GET" || url.pathname.startsWith("/api/") || url.hostname !== "localhost")
        unexpected.push(`${request.method()} ${request.url()}`);
    });
    await page.goto("/");
    await expect(page.locator("#demo iframe")).toHaveCount(0);
    await page.getByRole("link", {name: "Try interactive demo"}).click();
    const section = page.locator("#demo");
    const preview = section.frameLocator("iframe");
    await expect(preview.locator("tspan").filter({hasText: /^A week of wind power$/})).toBeVisible({timeout: 15_000});
    await expect(preview.getByRole("button", {name: "Play", exact: true})).toBeVisible();
    await expect(preview.locator("text").filter({hasText: /North takes the lead/}).first()).toBeVisible();
    await expect(preview.getByRole("button", {name: "Pause", exact: true})).toHaveCount(0);
    await expect(section.getByRole("button", {name: "Try it yourself"})).toBeVisible();
    const scrubber = preview.getByRole("slider", {name: "Animation timeline"});
    await expect(scrubber).toHaveAttribute("aria-valuetext", /seconds$/);
    const screenshotStyle = ".site-header {position:static!important} .skip-link, nextjs-portal {display:none!important}";
    await section.screenshot({path: info.outputPath(`public-demo-original-${view}.png`), caret: "initial", style: screenshotStyle});


    await section.getByRole("button", {name: "Paper", exact: true}).click();
    await expect(section.getByRole("button", {name: "Continue editing your video"})).toBeVisible();
    await expect(preview.locator('[style*="rgb(244, 239, 231)"]').first()).toBeVisible();
    await section.getByRole("button", {name: "Orchard", exact: true}).click();
    for (const color of ["#355AC0", "#427320", "#AA3F38"]) {
      await expect(preview.locator(`path[stroke="${color}"]`).first()).toBeVisible();
    }
    await section.getByRole("button", {name: "GPT-5 odds: August 7", exact: true}).click();
    await expect.poll(async () => (
      await preview.locator("text:has(> tspan)").first().locator("tspan").allTextContents()
    ).join(" ")).toBe("GPT-5 odds: August 7");
    await section.getByLabel("Video title").fill("The launch countdown");
    const chartTitle = preview.locator("text:has(> tspan)").first();
    await expect(chartTitle).toBeVisible();
    await expect.poll(async () => (await chartTitle.locator("tspan").allTextContents()).join(" ")).toBe("The launch countdown");
    const withoutHighlights = page.waitForResponse(response => response.url().endsWith("/gpt5-market-paper-0.json"));
    await section.getByLabel("Show prepared highlights").uncheck();
    expect((await withoutHighlights).ok()).toBe(true);
    await expect(preview.getByText("OpenAI introduces GPT-5", {exact: true})).toHaveCount(0);
    await expect(preview.getByText("99.95%", {exact: true})).toBeVisible();
    await scrubber.focus();
    await scrubber.press("Home");
    await expect(scrubber).toHaveAttribute("aria-valuetext", "0.0 seconds");
    await scrubber.press("End");
    await expect(preview.getByText("99.95%", {exact: true})).toBeVisible();
    await section.screenshot({path: info.outputPath(`public-demo-${view}.png`), caret: "initial", style: screenshotStyle});
    await preview.getByRole("button", {name: "Play", exact: true}).click();
    await expect(preview.getByRole("button", {name: "Pause", exact: true})).toBeVisible();
    await preview.getByRole("button", {name: "Pause", exact: true}).click();
    await expect(preview.getByRole("button", {name: "Play", exact: true})).toBeVisible();
    await preview.getByRole("button", {name: "Replay", exact: true}).click();
    await expect(preview.getByRole("button", {name: "Pause", exact: true})).toBeVisible();
    await preview.getByRole("button", {name: "Pause", exact: true}).click();
    await section.getByLabel("Show prepared highlights").check();
    await expect(preview.locator("text").filter({hasText: /OpenAI releases/}).first()).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
    expect(unexpected).toEqual([]);
    expect(diagnostics).toEqual([]);
  });
}
