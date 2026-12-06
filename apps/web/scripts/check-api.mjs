import {spawnSync} from "node:child_process";
import {readFileSync, mkdtempSync, unlinkSync, rmdirSync, existsSync} from "node:fs";
import {tmpdir} from "node:os";
import {join, resolve} from "node:path";
import {fileURLToPath} from "node:url";

const root = fileURLToPath(new URL("../../..", import.meta.url));
const python = process.env.PLOTIZE_TEST_PYTHON ?? (process.platform === "win32" ? resolve(root, ".venv/Scripts/python.exe") : "python");
const check = spawnSync(python, ["apps/web/scripts/export-openapi.py", "--check"], {
  cwd: root, env: {...process.env, PYTHONPATH: "src"}, stdio: "inherit",
});
if (check.status !== 0) process.exit(check.status ?? 1);
const directory = mkdtempSync(join(tmpdir(), "plotize-api-check-"));
const output = join(directory, "schema.ts");
try {
  const result = spawnSync(process.execPath, [
    resolve(root, "apps/web/node_modules/openapi-typescript/bin/cli.js"),
    resolve(root, "apps/web/openapi.json"), "-o", output,
  ], {stdio: "inherit"});
  if (result.status !== 0) process.exitCode = result.status ?? 1;
  else if (!readFileSync(output).equals(readFileSync(resolve(root, "apps/web/src/lib/api/schema.ts")))) {
    console.error("TypeScript client drift: run npm run api:generate.");
    process.exitCode = 1;
  }
} finally {
  if (existsSync(output)) unlinkSync(output);
  rmdirSync(directory);
}
