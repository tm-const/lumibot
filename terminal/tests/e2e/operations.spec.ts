import { expect } from "@playwright/test";
import { test } from "./backend";

test.use({ deploymentMode: "research" });
test("empty research deployment keeps setup and system routes accessible", async ({
  page,
  backend,
}) => {
  await page.route("**/*", (route) =>
    new URL(route.request().url()).origin === backend.url
      ? route.continue()
      : route.abort(),
  );
  await page.goto("/");
  await page.getByLabel("Local access token").fill(backend.token);
  await page
    .getByRole("button", { name: "Open terminal", exact: true })
    .click();
  await expect(
    page.getByText("No retained historical dataset", { exact: true }),
  ).toBeVisible();
  await page.getByRole("link", { name: "Settings", exact: true }).click();
  await expect(page.getByLabel("HistoricalDataset JSON")).toBeVisible();
  await page.getByRole("link", { name: "System health", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Feature and dependency status" }),
  ).toBeVisible();
  await expect(
    page.getByText("Paper and live submission", { exact: true }),
  ).toBeVisible();
});

test.describe("operational recovery", () => {
  test.use({ backupConfigured: true });
  test("admin pause persists and encrypted backup verifies an isolated restore", async ({
    page,
    backend,
  }) => {
    await page.route("**/*", (route) =>
      new URL(route.request().url()).origin === backend.url
        ? route.continue()
        : route.abort(),
    );
    await page.goto("/");
    await page.getByLabel("Local access token").fill(backend.token);
    await page
      .getByRole("button", { name: "Open terminal", exact: true })
      .click();
    await page
      .getByRole("link", { name: "System health", exact: true })
      .click();
    await expect(
      page.getByRole("heading", {
        name: "Operational administration",
        exact: true,
      }),
    ).toBeVisible();
    await page
      .getByRole("button", { name: "Pause research admission", exact: true })
      .click();
    await expect(
      page.getByRole("button", {
        name: "Resume research admission",
        exact: true,
      }),
    ).toBeVisible();
    await page.reload();
    await page
      .getByRole("link", { name: "System health", exact: true })
      .click();
    await expect(
      page.getByRole("button", {
        name: "Resume research admission",
        exact: true,
      }),
    ).toBeVisible();
    await page
      .getByRole("button", { name: "Create encrypted backup", exact: true })
      .click();
    await expect(
      page.getByRole("button", { name: /^Verify restore / }),
    ).toBeVisible();
    await page.getByRole("button", { name: /^Verify restore / }).click();
    await expect(
      page.getByText(
        "Isolated restore verified. Running state was preserved.",
        { exact: true },
      ),
    ).toBeVisible();
    await expect(
      page.getByRole("cell", { name: "restore_verified", exact: true }),
    ).toBeVisible();
    await expect(
      page.getByRole("button", {
        name: "Resume research admission",
        exact: true,
      }),
    ).toBeVisible();
    await page
      .getByRole("heading", { name: "Operational administration", exact: true })
      .click();
    await page.screenshot({
      path: "../docs/phase-10/screenshots/operations-desktop.png",
      fullPage: false,
    });
    await page.setViewportSize({ width: 390, height: 844 });
    await page
      .getByRole("heading", { name: "Operational administration", exact: true })
      .locator("../..")
      .screenshot({
        path: "../docs/phase-10/screenshots/operations-mobile.png",
      });
    await page.getByRole("button", { name: "Switch to light theme", exact: true }).click();
    await page
      .getByRole("heading", { name: "Operational administration", exact: true })
      .locator("../..")
      .screenshot({
        path: "../docs/phase-10/screenshots/operations-mobile-light.png",
      });
  });
});
