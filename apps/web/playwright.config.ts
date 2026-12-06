import { defineConfig, devices } from "@playwright/test";

const visual = (process.env.PLOTIZE_UI_VISUAL ?? process.env.DATAREEL_UI_VISUAL) === "1";

export default defineConfig({
  testDir: "./e2e",
  testIgnore: ["auth.spec.ts", "auth-policy.spec.ts", "postgres-projects.spec.ts"],
  testMatch: visual ? "ui-visual.spec.ts" : /(?<!ui-visual)\.spec\.ts$/,
  timeout: 45_000,
  fullyParallel: false,
  workers: 1,
  ...(visual ? {
    timeout: 120_000,
    outputDir: "../../tools/ui-qa/ui-qa-results/test-artifacts",
    reporter: [
      ["list"],
      ["html", { outputFolder: "../../tools/ui-qa/ui-qa-results/html", open: "never" }],
      ["json", { outputFile: "../../tools/ui-qa/ui-qa-results/report.json" }],
    ] as import("@playwright/test").PlaywrightTestConfig["reporter"],
  } : {}),
  use: {
    baseURL: "http://localhost:3100",
    trace: "retain-on-failure",
    ...(visual ? { actionTimeout: 10_000, screenshot: "only-on-failure" as const } : {}),
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: [
    {
      command: ".\\.venv\\Scripts\\python.exe -m uvicorn tests.web_e2e_server:app --host 127.0.0.1 --port 8010",
      cwd: "../..",
      url: "http://127.0.0.1:8010/v1/health",
      reuseExistingServer: false,
      env: {
        PLOTIZE_RUNTIME_MODE: "local",
        PLOTIZE_API_EXPENSIVE_REQUESTS_PER_MINUTE: "200",
        PLOTIZE_API_EXPORT_REQUESTS_PER_MINUTE: "100",
        PLOTIZE_WEB_E2E_STORAGE: "apps/web/.web-e2e-storage",
        ...(visual ? { PLOTIZE_WEB_E2E_EPHEMERAL: "1" } : {}),
      },
    },
    {
      command: "npm run dev -- --port 3100",
      url: "http://localhost:3100",
      reuseExistingServer: false,
      env: {
        PLOTIZE_RUNTIME_MODE: "local",
        PLOTIZE_API_URL: "http://127.0.0.1:8010",
        NEXT_DIST_DIR: ".next-e2e",
      },
    },
  ],
});
