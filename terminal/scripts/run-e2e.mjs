/** Browser fixture owns per-test servers, tokens and private synthetic state. */
import { spawn } from "node:child_process";
import { access } from "node:fs/promises";
import { fileURLToPath } from "node:url";
import { resolve } from "node:path";
const root = fileURLToPath(new URL("../../", import.meta.url));
const env = { ...process.env };
if (!env.PLAYWRIGHT_CHROMIUM_EXECUTABLE && process.platform === "darwin") {
  const candidate =
    "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser";
  try {
    await access(candidate);
    env.PLAYWRIGHT_CHROMIUM_EXECUTABLE = candidate;
  } catch {}
}
const child = spawn(
  resolve(root, "terminal/node_modules/.bin/playwright"),
  ["test", ...process.argv.slice(2)],
  { cwd: resolve(root, "terminal"), env, stdio: "inherit" },
);
process.exitCode = await new Promise((resolve) =>
  child.on("exit", (code) => resolve(code ?? 1)),
);
