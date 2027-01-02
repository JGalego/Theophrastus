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
  // The answer comes first and says what to do about it.
  const answer = page.getByRole("region", { name: "Answer" });
  await expect(answer.getByRole("heading", { name: "🔴 It does not hold." })).toBeVisible();
  await expect(answer).toContainText("first = -2147483648");
  await expect(answer).toContainText("With the fix, the same check gives 🟢 PROVEN.");
  await page.locator(".property > summary").click();
  await expect(page.getByText("Running it with these values had the same result.")).toBeVisible();
  await expect(page.getByText("With this change: 🟢 PROVEN")).toBeVisible();
  for (const name of ["Report", "Evidence"]) {
    const address = await page.getByRole("link", { name, exact: true }).getAttribute("href");
    expect((await page.request.get(address ?? "")).ok()).toBe(true);
  }
});

test("follows a run while it is written and then shows the answer", async ({ page }) => {
  await page.setViewportSize({ width: 1000, height: 500 });
  await page.goto("/");
  await page.getByLabel("Objective").fill("The average is followed.");
  const file = { name: "average.c", mimeType: "text/plain", buffer: Buffer.from(SOURCE) };
  await page.getByLabel("Code: files").setInputFiles(file);
  await page.getByRole("button", { name: "Verify" }).click();
  const writing = page.getByRole("region", { name: "The model is writing" });
  await expect(writing).toContainText("Two large readings");
  await expect(writing).toBeInViewport();
  await expect(page.getByRole("button", { name: "Stop" })).toBeInViewport();
  const answer = page.getByRole("heading", { name: "🔴 It does not hold." });
  await expect(answer).toBeInViewport();
});

test("takes an answer and continues", async ({ page }) => {
  await verify(page, "The average is exact.");
  await page.getByLabel("Answer to: May the result be rounded?").fill("Only towards zero.");
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByRole("button", { name: "Saved" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Verify again with them" })).toBeVisible();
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
  await page.getByLabel("Or a public GitHub repo").fill("https://github.com/owner/name");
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
  // A request that is still under way when the test ends has nothing left to answer.
  await page.unrouteAll({ behavior: "ignoreErrors" });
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
  for (const model of ["scripted", "second"]) {
    const line = page
      .getByRole("paragraph")
      .filter({ has: page.getByText(model, { exact: true }) });
    await expect(line).toContainText("🟢");
  }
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

test("checks an example without a model and starts a run from it", async ({ page }) => {
  await page.goto("/examples");
  await page.getByRole("link", { name: /^Binary search/ }).click();
  await page.getByRole("button", { name: "Check" }).click();
  await expect(page.getByText("🔴 COUNTEREXAMPLE")).toBeVisible();
  await page.getByRole("button", { name: "New run" }).click();
  await expect(page.getByLabel("Objective")).toHaveValue(
    "Show that middle always lies between low and high.",
  );
  await expect(page.getByText("binary_search.c")).toBeVisible();
});

test("offers example questions before a conversation begins", async ({ page }) => {
  await page.goto("/chat");
  await page.getByRole("button", { name: "Can a stranger read your memory?" }).click();
  await expect(page.getByLabel("Message")).toHaveValue(/Show that the response/);
  const attached = page.getByRole("list", { name: "Attached files" }).getByRole("listitem");
  await expect(attached).toHaveText(["heartbleed.cCode", "heartbleed.spec.cSpecification"]);
  await page.getByRole("button", { name: "Remove heartbleed.spec.c" }).click();
  await expect(attached).toHaveText(["heartbleed.cCode"]);
  await expect(page.getByRole("list", { name: "Example questions" })).toHaveCount(0);

  await page.goto("/examples/sorting");
  await page.getByRole("button", { name: "Chat" }).click();
  await expect(page.getByLabel("Message")).toHaveValue(/Show that the values ascend/);
  await expect(attached).toHaveText(["sorting.cCode", "sorting.spec.cSpecification"]);
});

test("keeps a conversation in which each reply is verified", async ({ page, context }) => {
  await page.setViewportSize({ width: 1000, height: 600 });
  await page.goto("/chat");
  const file = { name: "average.c", mimeType: "text/plain", buffer: Buffer.from(SOURCE) };
  await page.getByLabel("Code to attach").setInputFiles(file);
  await page.getByLabel("Message").fill("The average lies between the readings.");
  await page.getByLabel("Message").press("Enter");

  // The words of the model show while it writes them.
  const writing = page.getByRole("region", { name: "The model is writing" });
  await expect(writing).toContainText(/\d+ of at most 8,192 tokens/);
  await expect(page.locator(".progress")).toContainText("Planning what to verify.");
  await expect(writing).toContainText("Two large readings");
  await expect(writing).toBeInViewport();
  await expect(page.getByRole("button", { name: "Stop" })).toBeInViewport();
  const answer = page.getByRole("heading", { name: "🔴 It does not hold." });
  await expect(answer).toBeInViewport();
  await expect(writing).toHaveCount(0);
  await expect(page.locator(".progress").getByText("Queued.").first()).toBeVisible();

  // An answer comes with the means to act on it.
  await page.getByLabel("Answer to: May the result be rounded?").fill("Only towards zero.");
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText("Your answers count from the next run.")).toBeVisible();

  // Every call to the model can be read, down to what it thought.
  await page.getByText("Model thinking and replies").click();
  await page.getByText("Thinking", { exact: true }).first().click();
  await expect(page.getByText("do not fit into an int together").first()).toBeVisible();

  await page.getByLabel("Message").fill("Why does it fail?");
  await page.getByRole("button", { name: "Send" }).click();
  await expect(page.getByText("overflows before it is halved")).toBeVisible();
  await expect(page.getByText("From scripted, not a verdict.")).toBeVisible();

  // The next message can go to another model.
  await page.getByRole("combobox", { name: "Model" }).selectOption("second");
  await page.getByRole("radio", { name: "Verify" }).check();
  await page.getByLabel("Message").fill("Check it once more.");
  await page.getByRole("button", { name: "Send" }).click();
  await expect(page.locator(".said")).toHaveCount(3);

  // The whole conversation can be copied and saved.
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  await page.getByRole("button", { name: "Copy", exact: true }).click();
  await expect(page.getByRole("button", { name: "Copied" })).toBeVisible();
  const copied = await page.evaluate(() => navigator.clipboard.readText());
  for (const said of ["Why does it fail?", "Check it once more.", "COUNTEREXAMPLE"]) {
    expect(copied).toContain(said);
  }
  const address = await page.getByRole("link", { name: "Export" }).getAttribute("href");
  expect(await (await page.request.get(address ?? "")).text()).toContain("Prompt");
  await page.reload();
  await expect(page.locator(".said")).toHaveText([
    "The average lies between the readings.",
    "Why does it fail?",
    "Check it once more.",
  ]);
});

test("fits a phone", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 800 });
  await verify(page, "The average is right on a small screen.");
  for (const path of [
    page.url(),
    "/",
    "/chat",
    "/examples",
    "/examples/heartbleed",
    "/projects",
    "/setup",
  ]) {
    await page.goto(path);
    await expect(page.locator("h1")).toBeVisible();
    const excess = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
    expect(excess).toBeLessThanOrEqual(0);
  }
});
