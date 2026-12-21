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
