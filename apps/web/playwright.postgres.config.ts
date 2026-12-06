import {defineConfig} from "@playwright/test";
import auth from "./playwright.auth.config";

if (!process.env.PLOTIZE_TEST_DATABASE_URL) throw new Error("Set PLOTIZE_TEST_DATABASE_URL to a disposable PostgreSQL database first.");

const servers = Array.isArray(auth.webServer) ? auth.webServer : [auth.webServer!];
export default defineConfig({
  ...auth,
  testMatch: /postgres-projects\.spec\.ts$/,
  outputDir: "../../tools/ui-qa/ui-qa-results/postgres-test-artifacts",
  webServer: servers.map((server, index) => index === 0 ? {
    ...server, env: {...server.env, PLOTIZE_AUTH_TEST_DATABASE_URL: process.env.PLOTIZE_TEST_DATABASE_URL!},
  } : server),
});
