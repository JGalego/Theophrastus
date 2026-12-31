/** Uses the built page like a visitor does. Every check runs the real engine. */

import { expect, type Page, test } from "@playwright/test";

const MISSING = "write && !(read";

test.beforeEach(async ({ page }) => {
  await page.goto("./");
});

async function replace(page: Page, label: string, from: string, to: string) {
  const editor = page.getByRole("textbox", { name: label });
  const text = await editor.evaluate((element) =>
    Array.from(element.querySelectorAll(".cm-line"), (line) => line.textContent).join("\n"),
  );
  expect(text).toContain(from);
  await editor.fill(text.replace(from, to));
}

test("finds the defect and proves the correction", async ({ page }) => {
  await page.getByRole("button", { name: "Check" }).click();
  await expect(page.getByText("🔴 COUNTEREXAMPLE")).toBeVisible();
  await expect(page.getByRole("img", { name: "Waveform" })).toBeVisible();
  await expect(page.locator(".marked")).toHaveText(/assert \(level <= 8\)/);

  await replace(page, "Design", MISSING, "write && !full && !(read");
  await expect(page.getByText("You changed something")).toBeVisible();
  await expect(page.locator(".marked")).toHaveCount(0);
  await page.getByRole("button", { name: "Check" }).click();
  await expect(page.getByText("🟢 PROVEN")).toBeVisible();
  await expect(page.getByText("the design starts in reset", { exact: true })).toBeVisible();
});

test("proves the arbiter", async ({ page }) => {
  await page.getByLabel("Example").selectOption("Arbiter");
  await page.getByRole("button", { name: "Check" }).click();
  await expect(page.getByText("🟢 PROVEN")).toBeVisible();
});

test("explains why a specification is rejected", async ({ page }) => {
  await replace(page, "Specification", "assert (level <= 8);", "");
  await page.getByRole("button", { name: "Check" }).click();
  await expect(page.getByText("🟣 ERROR")).toBeVisible();
});

test("can be stopped", async ({ page }) => {
  await page.getByRole("button", { name: "Check" }).click();
  await page.getByRole("button", { name: "Stop" }).click();
  await page.getByRole("button", { name: "Check" }).click();
  await expect(page.getByText("🔴 COUNTEREXAMPLE")).toBeVisible();
});
