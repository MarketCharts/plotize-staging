import {defineConfig, devices} from "@playwright/test";

const python = process.env.PLOTIZE_TEST_PYTHON ?? (process.platform === "win32" ? ".\\.venv\\Scripts\\python.exe" : "python");
const source = process.env.PYTHONPATH ?? "src";

export default defineConfig({
  testDir: "./e2e", testMatch: /auth(?:-policy)?\.spec\.ts$/, timeout: 60_000,
  outputDir: "../../tools/ui-qa/ui-qa-results/auth-test-artifacts",
  fullyParallel: false, workers: 1,
  use: {baseURL: "http://localhost:3120", trace: "retain-on-failure"},
  projects: [{name: "chromium-auth", use: {...devices["Desktop Chrome"]}}],
  webServer: [
    {command: `${python} -m uvicorn tests.auth_e2e_server:app --host 127.0.0.1 --port 8020`,
      cwd: "../..", url: "http://127.0.0.1:8020/v1/health", reuseExistingServer: false,
      env: {PYTHONPATH: source, PYTHONUTF8: "1"}},
    {command: "npm run dev -- --port 3120", url: "http://localhost:3120/login", reuseExistingServer: false,
      env: {NEXT_DIST_DIR: ".next-auth-e2e", PLOTIZE_RUNTIME_MODE: "hosted",
        PLOTIZE_API_URL: "http://127.0.0.1:8020", NEXT_PUBLIC_SUPABASE_URL: "http://127.0.0.1:8020",
        NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY: "sb_publishable_fixture_only",
        PLOTIZE_APP_ORIGINS: "http://localhost:3120", PLOTIZE_AUTH_CALLBACK_ORIGINS: "http://localhost:3120",
        PLOTIZE_PROXY_MAX_REQUEST_BYTES: "1048576", PLOTIZE_PROXY_TIMEOUT_SECONDS: "2"}},
  ],
});
