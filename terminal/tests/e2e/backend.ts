/** Each workflow gets production defaults and its own private synthetic server. */
import { test as base } from "@playwright/test";
import { spawn } from "node:child_process";
import { randomBytes } from "node:crypto";
import { mkdir, open } from "node:fs/promises";
import { createServer } from "node:net";
import { resolve } from "node:path";
import { fileURLToPath } from "node:url";
const root = fileURLToPath(new URL("../../../", import.meta.url));
export const test = base.extend<{
  backend: { url: string; token: string };
  deploymentMode: "demo" | "research";
  backupConfigured: boolean;
}>({
  deploymentMode: ["demo", { option: true }],
  backupConfigured: [false, { option: true }],
  backend: [
    async ({ deploymentMode, backupConfigured }, use, info) => {
      const socket = createServer();
      await new Promise<void>((done, reject) => {
        socket.once("error", reject);
        socket.listen(0, "127.0.0.1", done);
      });
      const address = socket.address();
      if (!address || typeof address === "string")
        throw new Error("Local test port unavailable");
      const port = address.port;
      await new Promise<void>((done, reject) =>
        socket.close((err) => (err ? reject(err) : done())),
      );
      const url = "http://127.0.0.1:" + port;
      const token = randomBytes(32).toString("hex");
      const state = resolve(
        root,
        ".cache/phase8/browser-" +
          Date.now() +
          "-" +
          randomBytes(5).toString("hex"),
      );
      await mkdir(info.outputDir, { recursive: true });
      const log = await open(info.outputPath("server.log"), "w");
      const env = {
        ...process.env,
        QUANT_TERMINAL_ADMIN_TOKEN: token,
        QUANT_TERMINAL_ORIGIN: url,
        ...(backupConfigured
          ? {
              QUANT_TERMINAL_BACKUP_KEY: randomBytes(32)
                .toString("base64")
                .replaceAll("+", "-")
                .replaceAll("/", "_"),
            }
          : {}),
        PYTHON_DOTENV_DISABLED: "1",
        LUMIBOT_DISABLE_DOTENV: "1",
        MPLCONFIGDIR: resolve(root, ".matplotlib"),
        XDG_CACHE_HOME: resolve(root, ".cache"),
        LUMIBOT_CACHE_FOLDER: resolve(root, ".cache/lumibot"),
      };
      const server = spawn(
        resolve(root, ".venv/bin/python"),
        [
          "-m",
          "quant_lab.terminal",
          ...(deploymentMode === "demo" ? ["--demo"] : []),
          "--state-dir",
          state,
          "--port",
          String(port),
        ],
        { cwd: root, env, stdio: ["ignore", log.fd, log.fd] },
      );
      const previousURL = process.env.QUANT_TERMINAL_TEST_URL;
      const previousToken = process.env.QUANT_TERMINAL_TEST_TOKEN;
      process.env.QUANT_TERMINAL_TEST_URL = url;
      process.env.QUANT_TERMINAL_TEST_TOKEN = token;
      try {
        let ready = false;
        for (let n = 0; n < 240; n++) {
          if (server.exitCode !== null)
            throw new Error(
              "Synthetic server stopped; inspect its private test log",
            );
          try {
            if ((await fetch(url + "/api/v1/system/health")).ok) {
              ready = true;
              break;
            }
          } catch {}
          await new Promise((done) => setTimeout(done, 250));
        }
        if (!ready) throw new Error("Synthetic server startup timed out");
        await use({ url, token });
      } finally {
        server.kill("SIGTERM");
        await new Promise((done) => setTimeout(done, 500));
        if (server.exitCode === null) server.kill("SIGKILL");
        await log.close();
        if (previousURL === undefined)
          delete process.env.QUANT_TERMINAL_TEST_URL;
        else process.env.QUANT_TERMINAL_TEST_URL = previousURL;
        if (previousToken === undefined)
          delete process.env.QUANT_TERMINAL_TEST_TOKEN;
        else process.env.QUANT_TERMINAL_TEST_TOKEN = previousToken;
      }
    },
    { timeout: 90000 },
  ],
  baseURL: async ({ backend }, use) => {
    await use(backend.url);
  },
});
