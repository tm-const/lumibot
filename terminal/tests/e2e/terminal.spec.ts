import { expect, type Page } from "@playwright/test";
import { test } from "./backend";
import AxeBuilder from "@axe-core/playwright";
import { mkdir, writeFile } from "node:fs/promises";
import { resolve } from "node:path";
const screenshots = resolve("../artifacts/phase6/screenshots");
test("offline evidence, hypothesis and untrusted-source workflow", async ({
  page,
}) => {
  await login(page);
  await navigate(page, "AI research");
  await expect(
    page.getByRole("heading", { name: "Native agent qualification" }),
  ).toBeVisible();
  await page
    .getByRole("button", { name: "Load synthetic evidence example" })
    .click();
  const input = page.getByLabel("Evidence provenance JSON");
  const source = JSON.parse(await input.inputValue());
  source.summary =
    '<img src=x onerror="window.researchInjection=true"> Synthetic untrusted source text.';
  await input.fill(JSON.stringify(source));
  const saved = page.waitForResponse(
    (r) =>
      r.url().endsWith("/api/v1/evidence") && r.request().method() === "POST",
  );
  await page
    .getByRole("button", { name: "Save evidence", exact: true })
    .click();
  const response = await saved;
  expect(response.status()).toBe(201);
  const id = (await response.json()).data.id;
  await page
    .getByRole("button", { name: /^Synthetic research evidence/ })
    .click();
  await expect(page.getByText(source.summary, { exact: true })).toBeVisible();
  await page
    .getByLabel("Evidence as-of UTC")
    .fill(new Date(Date.parse(source.available_at) - 86400000).toISOString());
  await expect(
    page.getByText("No evidence available at this cutoff", { exact: true }),
  ).toBeVisible();
  await expect(
    page.getByText(source.summary, { exact: true }),
  ).not.toBeVisible();
  await page.getByLabel("Evidence as-of UTC").fill(source.available_at);
  await page
    .getByRole("button", { name: /^Synthetic research evidence/ })
    .click();
  expect(
    await page.evaluate(
      () =>
        (window as Window & { researchInjection?: boolean }).researchInjection,
    ),
  ).toBeUndefined();
  await page.getByLabel("Hypothesis definition JSON").fill(
    JSON.stringify({
      title: "Browser synthetic hypothesis",
      thesis: "A deliberately synthetic, unverified proposition",
      supporting_evidence: [id],
      contradictory_evidence: [],
      invalidation_conditions: ["A counterexample"],
      evaluation_method: "Predefined held-out test",
      mode: "historical",
      as_of: source.available_at,
    }),
  );
  await page
    .getByRole("button", { name: "Save hypothesis", exact: true })
    .click();
  await expect(
    page.getByRole("status").filter({ hasText: "Research hypothesis saved" }),
  ).toBeVisible();
  const download = page.waitForEvent("download");
  await page.getByRole("link", { name: "Export licensed summary" }).click();
  expect((await download).suggestedFilename()).toBe("evidence-summary.json");
  const researchScreens = resolve("../artifacts/phase8/screenshots");
  await mkdir(researchScreens, { recursive: true });
  await page.evaluate(() => {
    (document.activeElement as HTMLElement | null)?.blur();
    window.scrollTo(0, 0);
  });
  await page.waitForTimeout(200);
  await page.screenshot({
    path: resolve(researchScreens, "research-workspace.png"),
    fullPage: false,
  });
  await page
    .getByRole("button", { name: "Remove evidence", exact: true })
    .click();
  await expect(
    page.getByText("No evidence available at this cutoff", { exact: true }),
  ).toBeVisible();
  source.title = "Short-lived browser evidence";
  source.version_id = "v2";
  source.retention_hours = 0.001;
  source.summary = "Explicit short-retention fixture";
  await input.fill(JSON.stringify(source));
  await page
    .getByRole("button", { name: "Save evidence", exact: true })
    .click();
  await page
    .getByRole("button", { name: /^Short-lived browser evidence/ })
    .click();
  await expect(page.getByText(source.summary, { exact: true })).toBeVisible();
  await expect(page.getByText(source.summary, { exact: true })).not.toBeVisible(
    { timeout: 10000 },
  );
});
test("saved polling preferences restore after reload", async ({ page }) => {
  await login(page);
  await navigate(page, "Settings");
  await page.getByLabel("Preferred polling interval (seconds)").fill("2");
  await page
    .getByRole("button", { name: "Save preferences", exact: true })
    .click();
  await expect(
    page.getByRole("status").filter({ hasText: "Preferences saved" }),
  ).toBeVisible();
  await page.reload();
  await expect(
    page.getByLabel("Preferred polling interval (seconds)"),
  ).toHaveValue("2");
});
test("validation, daily reporting and controlled replay", async ({ page }) => {
  await login(page);
  await navigate(page, "Backtesting");
  await page.getByRole("tab", { name: "Walk-forward", exact: true }).click();
  await page
    .getByRole("button", { name: "Load synthetic validation example" })
    .click();
  await expect(page.getByLabel("Walk-forward request JSON")).not.toHaveValue(
    "",
  );
  await page
    .getByRole("button", { name: "Run walk-forward", exact: true })
    .click();
  await expect(
    page.getByRole("figure", {
      name: "Separate validation and out-of-sample scores",
    }),
  ).toBeVisible({ timeout: 60000 });
  await page.getByRole("tab", { name: "Monte Carlo", exact: true }).click();
  await page
    .getByRole("button", { name: "Run Monte Carlo", exact: true })
    .click();
  await expect(
    page.getByRole("figure", {
      name: "Monte Carlo terminal-capital percentiles",
    }),
  ).toBeVisible({ timeout: 60000 });
  await page.getByRole("tab", { name: "Backtest", exact: true }).click();
  await page
    .getByLabel("Saved experiment template")
    .selectOption({ label: "Daily portfolio research — configuration" });
  await page.getByRole("button", { name: "Run backtest", exact: true }).click();
  await expect(
    page.getByRole("figure", { name: "Backtest equity result" }),
  ).toBeVisible({ timeout: 60000 });
  await page
    .getByRole("button", { name: "Generate QuantStats HTML report" })
    .click();
  await expect(page.getByTitle("Sandboxed QuantStats tear sheet")).toBeVisible({
    timeout: 60000,
  });
  await navigate(page, "Testing & replay");
  await page
    .getByLabel("Testing experiment template")
    .selectOption({ label: "Options laboratory — configuration" });
  await page
    .getByRole("button", { name: "Create simulation", exact: true })
    .click();
  await expect(
    page.getByRole("button", { name: "Play replay", exact: true }),
  ).toBeEnabled();
  await page.getByRole("button", { name: "Play replay", exact: true }).click();
  await expect(
    page.getByRole("figure", { name: "Controlled replay equity" }),
  ).toBeVisible({ timeout: 30000 });
  await expect(
    page.getByRole("button", { name: "Step event", exact: true }),
  ).toBeDisabled({ timeout: 30000 });
});
async function login(page: Page) {
  await page.route("**/*", (route) => {
    const url = route.request().url();
    if (
      new URL(url).origin === process.env.QUANT_TERMINAL_TEST_URL ||
      url.startsWith("blob:") ||
      url.startsWith("data:")
    )
      return route.continue();
    return route.abort();
  });
  await page.goto("/");
  await page
    .getByLabel("Local access token")
    .fill(process.env.QUANT_TERMINAL_TEST_TOKEN!);
  await page
    .getByRole("button", { name: "Open terminal", exact: true })
    .click();
  await expect(
    page.getByRole("heading", { name: "Overview", exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "Portfolio equity", exact: true }),
  ).toBeVisible();
}
async function navigate(page: Page, label: string) {
  const link = page.getByRole("link", { name: label, exact: true });
  if (!(await link.isVisible()))
    await page.getByRole("button", { name: "Toggle navigation" }).click();
  await link.click();
}

test("quantitative features, chronological models and registry workflow", async ({
  page,
}) => {
  await login(page);
  await page
    .getByRole("combobox", { name: "Dataset", exact: true })
    .selectOption({ label: "Daily portfolio research" });
  await navigate(page, "Quantitative laboratory");
  await page
    .getByRole("button", { name: "Load daily research configuration" })
    .click();
  await expect(
    page.getByLabel("Quantitative research configuration JSON"),
  ).toHaveValue(/return_1/);
  await page.getByRole("button", { name: "Run bounded research" }).click();
  await expect(
    page.getByRole("status").filter({ hasText: "Research job: succeeded" }),
  ).toBeVisible({ timeout: 60000 });
  await expect(
    page.getByRole("table", { name: "Feature availability and distributions" }),
  ).toBeVisible();
  await expect(
    page.getByRole("figure", { name: "Point-in-time feature history" }),
  ).toBeVisible();
  const output = resolve("../artifacts/phase9/screenshots");
  await mkdir(output, { recursive: true });
  await page
    .getByRole("heading", { name: "Research job result", exact: true })
    .evaluate((element) => element.scrollIntoView({ block: "start" }));
  await page.screenshot({
    path: resolve(output, "features-dark.png"),
    fullPage: false,
  });
  await page
    .getByRole("tab", { name: "Model laboratory", exact: true })
    .click();
  await page
    .getByRole("button", { name: "Load daily research configuration" })
    .click();
  await expect(page.getByLabel("Research hypothesis")).toHaveValue(
    /Compare delayed/,
  );
  await page
    .getByLabel("Research hypothesis")
    .fill("Synthetic delayed-return research; no profitability assertion");
  await page.getByLabel("Final-test access").selectOption("true");
  const requested = page.waitForResponse(
    (r) => r.url().endsWith("/api/v1/jobs") && r.request().method() === "POST",
  );
  await page.getByRole("button", { name: "Run bounded research" }).click();
  const modelId = (await (await requested).json()).data.id;
  await expect(
    page.getByRole("status").filter({ hasText: "Research job: succeeded" }),
  ).toBeVisible({ timeout: 60000 });
  await expect(
    page.getByRole("table", { name: "Preserved model trials" }),
  ).toBeVisible();
  await page
    .getByRole("heading", { name: "Research job result", exact: true })
    .evaluate((element) => element.scrollIntoView({ block: "start" }));
  await page.screenshot({
    path: resolve(output, "models-dark.png"),
    fullPage: false,
  });
  await page.getByRole("button", { name: "Switch to light theme" }).click();
  await page
    .getByRole("heading", { name: "Research job result", exact: true })
    .evaluate((element) => element.scrollIntoView({ block: "start" }));
  await page.screenshot({
    path: resolve(output, "models-light.png"),
    fullPage: false,
  });
  await page.setViewportSize({ width: 390, height: 844 });
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth + 2,
    ),
  ).toBeTruthy();
  await page
    .getByRole("heading", { name: "Research job result", exact: true })
    .evaluate((element) => element.scrollIntoView({ block: "start" }));
  await page.screenshot({
    path: resolve(output, "models-mobile.png"),
    fullPage: false,
  });
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.getByRole("button", { name: "Switch to dark theme" }).click();
  await page
    .getByRole("tab", { name: "Registry & monitoring", exact: true })
    .click();
  await page.getByLabel("Inspect model").selectOption(modelId);
  await expect(
    page.getByRole("button", { name: "Run retrospective drift diagnostics" }),
  ).toBeVisible();
  await page.getByLabel("Review state").selectOption("rejected");
  await page
    .getByLabel("Review note")
    .fill(
      "Synthetic model still lacks independent strategy and risk qualification",
    );
  await page.getByRole("button", { name: "Record model review" }).click();
  await expect(
    page.getByRole("status").filter({ hasText: "Model review recorded" }),
  ).toBeVisible();
  await page
    .getByRole("button", { name: "Run retrospective drift diagnostics" })
    .click();
  await expect(
    page.getByRole("status").filter({ hasText: "Research job: succeeded" }),
  ).toBeVisible({ timeout: 60000 });
  await page.getByRole("tab", { name: "Experiments", exact: true }).click();
  await expect(page.getByText(/model_training · succeeded/)).toBeVisible();
  const report = await new AxeBuilder({ page }).analyze();
  expect(report.violations).toEqual([]);
});

test("core research workflow through save and export", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await login(page);
  const resultId = await page.getByLabel("Portfolio result").inputValue();
  const source = (
    await (await page.request.get("/api/v1/portfolio/" + resultId)).json()
  ).data;
  const equity = page
    .getByRole("figure", { name: "Portfolio equity curve" })
    .locator(".js-plotly-plot");
  await expect
    .poll(() =>
      equity.evaluate(
        (element) =>
          (element as HTMLElement & { data?: Array<{ y: number[] }> }).data?.[0]
            .y,
      ),
    )
    .toEqual(source.equity.map((p: { equity: number }) => p.equity));
  await expect(
    page
      .getByText(
        "$" +
          source.nav.toLocaleString("en-US", {
            minimumFractionDigits: 2,
            maximumFractionDigits: 2,
          }),
        { exact: true },
      )
      .first(),
  ).toBeVisible();
  await navigate(page, "Markets");
  await expect(
    page.getByRole("heading", { name: "DEMO · OHLCV" }),
  ).toBeVisible();
  await page.getByLabel("Symbol search").fill("DEMO");
  await page.getByLabel("Symbol search").press("Enter");
  await expect(
    page.getByRole("figure", { name: "Historical candlestick chart" }),
  ).toBeVisible();
  await navigate(page, "Options chain");
  await expect(page.getByRole("table")).toBeVisible();
  await page.getByLabel("Option type", { exact: true }).selectOption("call");
  await page.getByLabel("Minimum strike").fill("100");
  await expect(page.locator("tbody tr").first()).toContainText("call");
  await page
    .getByRole("checkbox", { name: /^Compare / })
    .first()
    .check();
  await page
    .getByRole("button", { name: "Compare with European model" })
    .click();
  await expect(
    page.getByRole("table", { name: "Backend European model comparison" }),
  ).toBeVisible();
  await navigate(page, "Strategy builder");
  await page
    .getByRole("button", { name: "Analyze package", exact: true })
    .click();
  await expect(
    page.getByRole("figure", { name: "Same-expiry package payoff" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Run scenario", exact: true }).click();
  await expect(
    page.getByRole("figure", { name: "Price versus volatility P&L heatmap" }),
  ).toBeVisible();
  await page
    .getByRole("button", { name: "Save configuration", exact: true })
    .click();
  await expect(
    page
      .getByRole("status")
      .filter({ hasText: "Draft strategy configuration saved" }),
  ).toBeVisible();
  await navigate(page, "Backtesting");
  await expect(
    page.getByLabel("Experiment JSON · sizing, entries, exits and assumptions"),
  ).not.toHaveValue("");
  await page.getByRole("button", { name: "Run backtest", exact: true }).click();
  await expect(
    page.getByRole("figure", { name: "Backtest equity result" }),
  ).toBeVisible({ timeout: 60000 });
  await page.getByLabel("Experiment name").fill("Browser research acceptance");
  await page
    .getByRole("button", { name: "Save experiment", exact: true })
    .click();
  await navigate(page, "Risk management");
  await expect(
    page.getByRole("heading", { name: "Risk events and rejection reasons" }),
  ).toBeVisible();
  await navigate(page, "Research library");
  await page
    .getByLabel("Search title or tags")
    .fill("Browser research acceptance");
  await page
    .getByRole("button", { name: /Browser research acceptance/ })
    .click();
  const download = page.waitForEvent("download");
  await page.getByRole("link", { name: "Export JSON", exact: true }).click();
  expect((await download).suggestedFilename()).toBe("research.json");
  expect(errors).toEqual([]);
});

test("scanner uses existing liquidity filters and risk-gated ranking", async ({
  page,
}) => {
  await login(page);
  await navigate(page, "Strategy scanner");
  await page
    .getByRole("button", { name: "Scan snapshot", exact: true })
    .click();
  await expect(
    page.getByText("Eligible contracts", { exact: true }),
  ).toBeVisible();
  await page
    .getByRole("button", { name: "Load synthetic ranking example" })
    .click();
  await expect(page.getByLabel("Typed ranking request JSON")).not.toHaveValue(
    "",
  );
  await page
    .getByRole("button", { name: "Rank research candidates", exact: true })
    .click();
  await expect(page.getByLabel("Strategy ranking result")).toContainText(
    "decision",
    { timeout: 60000 },
  );
  await expect(page.getByLabel("Strategy ranking result")).toContainText(
    "no execution authority",
  );
});

test("navigation, themes, responsive layouts and measured rendering", async ({
  page,
}) => {
  await mkdir(screenshots, { recursive: true });
  const start = performance.now();
  await login(page);
  await page
    .getByLabel("Portfolio result")
    .selectOption({ label: "Daily portfolio research — results" });
  await page.locator(".js-plotly-plot").first().waitFor();
  const ready = performance.now() - start;
  await page.screenshot({
    path: resolve(screenshots, "overview-dark.png"),
    fullPage: true,
  });
  await page.getByRole("button", { name: "Switch to light theme" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
  await page.waitForTimeout(300);
  await page.screenshot({
    path: resolve(screenshots, "overview-light.png"),
    fullPage: true,
  });
  for (const label of [
    "Markets",
    "Options chain",
    "Volatility",
    "Strategy builder",
    "Strategy scanner",
    "Market regimes",
    "Backtesting",
    "Portfolio",
    "Risk management",
    "AI research",
    "Research library",
    "Data providers",
    "System health",
    "Settings",
  ]) {
    await navigate(page, label);
    await expect(
      page.getByRole("heading", { name: label, exact: true }),
    ).toBeVisible();
  }
  await navigate(page, "Overview");
  await page.getByRole("button", { name: "Switch to dark theme" }).click();
  await page.setViewportSize({ width: 834, height: 1112 });
  await page.waitForTimeout(300);
  await page.screenshot({
    path: resolve(screenshots, "overview-tablet.png"),
    fullPage: false,
  });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.waitForTimeout(300);
  await page.screenshot({
    path: resolve(screenshots, "overview-mobile.png"),
    fullPage: false,
  });
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBe(true);
  await navigate(page, "Options chain");
  await expect(page.getByRole("table")).toBeVisible();
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBe(true);
  await writeFile(
    resolve("../artifacts/phase6/browser-performance.json"),
    JSON.stringify(
      {
        dashboard_ready_including_login_ms: ready,
        viewport: "1440x1000",
        browser: await page.context().browser()?.version(),
        note: "Local synthetic fixture; actual browser timing, not a service-level guarantee",
      },
      null,
      2,
    ),
  );
});

test("accessibility, no auth material in browser storage, and server-side execution denial", async ({
  page,
}) => {
  await login(page);
  const violations = (
    await new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
      .analyze()
  ).violations;
  expect(
    violations.map((v) => ({ id: v.id, nodes: v.nodes.map((n) => n.target) })),
  ).toEqual([]);
  const storage = await page.evaluate(() => JSON.stringify(localStorage));
  expect(storage).not.toContain(process.env.QUANT_TERMINAL_TEST_TOKEN!);
  const session = await page.request.get("/api/v1/auth/session");
  const csrf = (await session.json()).data.csrf;
  const denied = await page.request.post("/api/v1/execution/live", {
    data: { enabled: true },
    headers: {
      Origin: process.env.QUANT_TERMINAL_TEST_URL!,
      "X-CSRF-Token": csrf,
    },
  });
  expect(denied.status()).toBe(403);
});
