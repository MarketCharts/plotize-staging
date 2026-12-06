import { spawn } from "node:child_process";
import { mkdir, rename } from "node:fs/promises";
import { fileURLToPath } from "node:url";

// Use the application's Playwright installation and its existing server config.
const cwd = fileURLToPath(new URL("../../../apps/web/", import.meta.url));
const cli = fileURLToPath(new URL("../../../apps/web/node_modules/@playwright/test/cli.js", import.meta.url));
const results = new URL("../ui-qa-results/", import.meta.url);
const archive = new URL(`archive/${new Date().toISOString().replace(/[:.]/g, "-")}/`, results);
await mkdir(archive, { recursive: true });
for (const name of ["screenshots", "diagnostics", "html", "report.json", "test-artifacts"]) {
  try { await rename(new URL(name, results), new URL(name, archive)); }
  catch (error) { if (error.code !== "ENOENT") throw error; }
}
const child = spawn(process.execPath, [cli, "test", ...process.argv.slice(2)], {
  cwd, stdio: "inherit", env: { ...process.env, PLOTIZE_UI_VISUAL: "1" },
});
child.on("error", (error) => { console.error(error.message); process.exitCode = 1; });
child.on("exit", (code) => { process.exitCode = code ?? 1; });
