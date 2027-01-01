/** Uses the interface with the real server and CBMC. Only the language model is scripted. */

import { mkdirSync, mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { expect, type Page, test } from "@playwright/test";

const SOURCE = `/* Returns the average of two readings. The result lies between them. */
int average(int first, int second) {
    return (first + second) / 2;
}
`;

async function verify(page: Page, objective: string) {
  await page.goto("/");
  await page.getByLabel("Objective").fill(objective);
  const file = { name: "average.c", mimeType: "text/plain", buffer: Buffer.from(SOURCE) };
  await page.getByLabel("Code: files").setInputFiles(file);
  await page.getByRole("button", { name: "Verify" }).click();
  await expect(page.getByRole("heading", { name: objective })).toBeVisible();
  await expect(page.getByText("Complete", { exact: true })).toBeVisible();
}

test("finds a defect and proves a correction", async ({ page }) => {
  await verify(page, "The average lies between the readings.");
  await expect(page.getByText("🔴 COUNTEREXAMPLE").first()).toBeVisible();
  await expect(page.getByText("first = -2147483648").first()).toBeVisible();
  await expect(page.getByText("Running it with these values had the same result.")).toBeVisible();
  await expect(page.getByText("With this change: 🟢 PROVEN")).toBeVisible();
  for (const name of ["Report", "Evidence"]) {
    const address = await page.getByRole("link", { name, exact: true }).getAttribute("href");
    expect((await page.request.get(address ?? "")).ok()).toBe(true);
  }
});

test("takes an answer and continues", async ({ page }) => {
  await verify(page, "The average is exact.");
  await page.getByLabel("Answer to: May the result be rounded?").fill("Only towards zero.");
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByRole("button", { name: "Saved" })).toBeVisible();
  await page.reload();
  await expect(page.getByLabel("Answer to")).toHaveValue("Only towards zero.");
  await page.getByLabel("Next objective").fill("Verify it with my answer.");
  await page.getByRole("button", { name: "Continue" }).click();
  await expect(page.getByRole("heading", { name: "Verify it with my answer." })).toBeVisible();
  await expect(page.getByText("Complete", { exact: true })).toBeVisible();
});

test("verifies the chosen folder and not the repository named before", async ({ page }) => {
  const folder = join(mkdtempSync(join(tmpdir(), "theophrastus-")), "thermometer");
  mkdirSync(folder);
  writeFileSync(join(folder, "average.c"), SOURCE);
  await page.goto("/");
  await page.getByLabel("Objective").fill("The thermometer is right.");
  await page.getByLabel("Or a public GitHub repository").fill("https://github.com/owner/name");
  await page.getByLabel("Code: folder").setInputFiles(folder);
  await page.getByRole("button", { name: "Verify" }).click();
  await expect(page.getByText("Complete", { exact: true })).toBeVisible();
  await expect(page.getByRole("link", { name: "thermometer" })).toBeVisible();
  await expect(page.locator(".property article")).toContainText("in average.c.");
});

test("says what a stopped run did not verify", async ({ page }) => {
  await verify(page, "The average survives a stop.");
  await page.route("**/api/runs/*", async (route) => {
    const run = await (await route.fetch()).json();
    for (const property of run.properties) property.status = "pending";
    await route.fulfill({ json: { ...run, status: "cancelled" } });
  });
  await page.reload();
  await expect(page.getByText("Stopped", { exact: true })).toBeVisible();
  await expect(page.locator(".property > summary")).toContainText("Not verified");
});

test("manages projects", async ({ page }) => {
  await verify(page, "Nothing overflows.");
  await page.getByRole("link", { name: "average.c" }).click();
  await page.getByLabel("Search").fill("no such project");
  await expect(page.getByText("No project matches.")).toBeVisible();
  await page.getByLabel("Search").fill("overflows");
  await expect(page.locator(".project")).toHaveCount(1);
  await page.getByRole("button", { name: "Rename" }).click();
  await page.getByLabel("Name").fill("Thermometer");
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByRole("heading", { name: "Thermometer" })).toBeVisible();
  page.on("dialog", (dialog) => dialog.accept());
  await page.getByRole("button", { name: "Delete" }).click();
  await expect(page.getByRole("heading", { name: "Thermometer" })).toHaveCount(0);
});

test("explains that Docker is missing", async ({ page }) => {
  await page.route("**/api/health", async (route) => {
    const response = await route.fetch();
    const health = await response.json();
    for (const engine of health.engines) engine.ready = false;
    await route.fulfill({ json: { ...health, engine_problem: "Docker is not installed." } });
  });
  await page.goto("/setup");
  await expect(page.getByText("Docker is not installed.")).toBeVisible();
  await expect(page.getByRole("link", { name: "Get Docker" })).toBeVisible();
  await expect(page.getByText("theophrastus engines build")).toHaveCount(0);
  await page.goto("/");
  await expect(page.getByText("Docker is not installed.")).toBeVisible();
});

test("shows what is ready", async ({ page }) => {
  await page.goto("/setup");
  await expect(page.getByText("scripted is ready.")).toBeVisible();
  await expect(page.getByRole("row", { name: /^Ready CBMC/ })).toBeVisible();
});

test("explains what went wrong", async ({ page }) => {
  await page.goto("/");
  await page.getByLabel("Objective").fill("It is correct.");
  const picture = { name: "photo.png", mimeType: "image/png", buffer: Buffer.from([0, 1, 2]) };
  await page.getByLabel("Code: files").setInputFiles(picture);
  await page.getByRole("button", { name: "Verify" }).click();
  await expect(page.getByRole("alert")).toHaveText("The submission contains no usable files.");
});

test("fits a phone", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 800 });
  await verify(page, "The average is right on a small screen.");
  for (const path of [page.url(), "/", "/projects", "/setup"]) {
    await page.goto(path);
    await expect(page.locator("h1")).toBeVisible();
    const excess = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
    expect(excess).toBeLessThanOrEqual(0);
  }
});
