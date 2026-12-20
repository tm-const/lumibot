import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "./tests/e2e",
  timeout: 120000,
  expect: { timeout: 20000 },
  workers: 1,
  fullyParallel: false,
  retries: 0,
  reporter: [
    ["list"],
    ["json", { outputFile: "../artifacts/phase6/playwright.json" }],
  ],
  use: {
    actionTimeout: 15000,
    baseURL: process.env.QUANT_TERMINAL_TEST_URL ?? "http://127.0.0.1:8766",
    viewport: { width: 1440, height: 1000 },
    trace: "off",
    video: "off",
    screenshot: "off",
    launchOptions: {
      executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE,
      args: [
        "--disable-background-networking",
        "--no-first-run",
        "--disable-default-apps",
        "--use-angle=swiftshader",
      ],
    },
  },
});
