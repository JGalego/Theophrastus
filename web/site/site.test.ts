/** Uses the built site like a visitor does. Every check in the playground runs the real engine. */

import { expect, type Page, test } from "@playwright/test";

const check = (page: Page) => page.getByRole("button", { name: "Check" }).click();

async function replace(page: Page, label: string, from: string, to: string) {
  const editor = page.getByRole("textbox", { name: label });
  await expect(editor).toContainText(from);
  const lines = await editor.locator(".cm-line").allTextContents();
  await editor.fill(lines.join("\n").replace(from, to));
}

test("copies a command", async ({ page, context }) => {
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  await page.goto("./");
  await page.getByRole("radio", { name: "Linux" }).check();
  await page.getByRole("button", { name: "Copy" }).click();
  await expect(page.getByRole("button", { name: "Copied" })).toBeVisible();
  expect(await page.evaluate(() => navigator.clipboard.readText())).toMatch(
    /^curl .*install.sh \| sh$/,
  );
});

test("offers the command for the system of the visitor", async ({ browser }) => {
  const page = await browser.newPage({ userAgent: "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_7)" });
  await page.goto("./");
  await expect(page.getByRole("radio", { name: "macOS" })).toBeChecked();
  await expect(page.getByText("install.ps1 | iex")).toBeHidden();
  await page.getByRole("radio", { name: "Windows" }).check();
  await expect(page.getByText("install.ps1 | iex")).toBeVisible();
  await page.close();
});

test("keeps the tagline on one line", async ({ page }) => {
  await page.goto("./");
  const tagline = page.getByRole("heading", { name: "Tests pass. Proofs hold." });
  for (const width of [320, 390, 768, 900, 1024, 1440]) {
    await page.setViewportSize({ width, height: 800 });
    const lines = await tagline.evaluate(
      (element) => element.clientHeight / Number.parseFloat(getComputedStyle(element).lineHeight),
    );
    expect(Math.round(lines), `${width} pixels`).toBe(1);
  }
});

test("turns the sections of the front page like slides", async ({ page }) => {
  await page.goto("./");
  const heading = (name: string) => page.getByRole("heading", { name });
  const next = page.getByRole("button", { name: "Next section" });
  await expect(heading("Tests pass")).toBeInViewport();
  await page.keyboard.press("ArrowRight");
  await expect(heading("The model proposes")).toBeInViewport();
  await expect(heading("Tests pass")).not.toBeInViewport();
  await next.click();
  await expect(heading("Put your code")).toBeInViewport();
  await expect(next).toBeDisabled();
  await page.keyboard.press("ArrowLeft");
  await expect(heading("The model proposes")).toBeInViewport();
  await page.mouse.move(400, 300);
  await page.mouse.wheel(0, -100);
  await expect(heading("Tests pass")).toBeInViewport();
});

test("lets the bust quote Theophrastus", async ({ page }) => {
  await page.goto("./");
  const bust = page.getByRole("button", { name: "Ask Theophrastus" });
  await bust.click();
  await expect(page.getByText("An unbridled horse")).toBeVisible();
  await expect(page.getByText("Quoted by Diogenes Laertius")).toBeVisible();
  await bust.click();
  await expect(page.getByText("Flattery may be considered")).toBeVisible();
  await page.getByText("Then it sets out").click();
  await expect(page.locator("q")).toHaveCount(0);
});

test("keeps what the bust says away from the text", async ({ page }) => {
  const windows = [
    [320, 568],
    [360, 740],
    [390, 844],
    [700, 900],
    [840, 700],
    [1024, 768],
    [1366, 620],
    [1280, 600],
    [1408, 790],
    [1920, 1080],
  ] as const;
  for (const [width, height] of windows) {
    await page.setViewportSize({ width, height });
    await page.goto("./");
    for (let saying = 0; saying < 6; saying++) {
      await page.getByRole("button", { name: "Ask Theophrastus" }).click();
      await expect(page.locator(".saying p")).toBeInViewport({ ratio: 1 });
      const covered = await page.evaluate(() => {
        const bubble = document.querySelector(".saying") as HTMLElement;
        const { left, right, top, bottom } = bubble.getBoundingClientRect();
        const others = document.querySelectorAll(
          "header, #intro h1, .lede, .links, #intro .portrait, body > footer",
        );
        return [...others].flatMap((other) => {
          const box = other.getBoundingClientRect();
          const apart =
            box.left >= right || box.right <= left || box.top >= bottom || box.bottom <= top;
          return apart ? [] : [`${other.tagName} by ${bubble.textContent}`];
        });
      });
      expect(covered, `${width} x ${height}`).toEqual([]);
    }
  }
});

test("illustrates the documentation and copies its code", async ({ page, context }) => {
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  await page.goto("docs/objectives/");
  await expect(page.locator(".prose h2:not(:has(svg))")).toHaveCount(0);
  await page.getByRole("button", { name: "Copy" }).last().click();
  await expect(page.getByRole("button", { name: "Copied" })).toBeVisible();
  const copied = await page.evaluate(() => navigator.clipboard.readText());
  expect(copied).toMatch(/^theophrastus answer .*\ntheophrastus continue .*"$/);
});

test("has no broken links", async ({ page }) => {
  await page.goto("./");
  const home = page.url();
  const published = "https://jgalego.github.io/Theophrastus/";
  const index = await (await page.request.get("llms.txt")).text();
  expect(index).toMatch(/^# Theophrastus\n\n> /);
  const waiting = [home, ...(index.match(/https:[^)]+/g) ?? [])];
  const seen = new Set<string>();
  for (const found of waiting) {
    const [address = "", anchor] = found.replace(published, home).split("#");
    if (!address.startsWith(home) || seen.has(found)) continue;
    seen.add(found);
    const reply = await page.request.get(address);
    expect(reply.ok(), found).toBe(true);
    if (!reply.headers()["content-type"]?.startsWith("text/html")) continue;
    const html = await reply.text();
    // The playground uses the anchor to choose an example.
    if (anchor && !address.includes("playground")) expect(html, found).toContain(`id="${anchor}"`);
    for (const [, link = ""] of html.matchAll(/<a [^>]*?href="([^"]+)"/g)) {
      waiting.push(new URL(link, address).href);
    }
  }
  expect(seen.size).toBeGreaterThan(30);
});

test("lets the visitor look for a counterexample", async ({ page }) => {
  await page.goto("./");
  await page.getByRole("link", { name: "Try it" }).click();
  await expect(page.getByText("Fine so far.")).toBeVisible();
  await page.getByLabel("First number").fill("255");
  await expect(page.getByText("You broke it!")).toBeVisible();
});

for (const [hash, violated, proven] of [
  ["average", "The sum does not fit", "Now nobody can break it."],
  ["vending-machine", "A free drink!", "No more free drinks."],
  ["binary-search", "Java had this bug", "Quicker than Java."],
  ["traffic-lights", "That is a crash.", "Everyone gets home."],
  ["fifo-counter", "That entry is lost.", "Every entry has a place."],
] as const) {
  test(`breaks and proves the ${hash}`, async ({ page }) => {
    await page.goto(`playground/#${hash}`);
    await check(page);
    await expect(page.getByText("🔴 COUNTEREXAMPLE")).toBeVisible();
    await expect(page.getByText(violated)).toBeVisible();
    await expect(page.locator(".marked")).toContainText("assert");
    await page.getByRole("button", { name: "Show me" }).click();
    await expect(page.getByText("🟢 PROVEN")).toBeVisible();
    await expect(page.getByText(proven)).toBeVisible();
  });
}

test("finds the way across the river", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("playground/#river-crossing");
  await check(page);
  await expect(page.getByText("🧑‍🌾 🐺 🐐 🥬")).toBeVisible();
});

test("checks a correction by the visitor", async ({ page }) => {
  await page.goto("playground/#fifo-counter");
  await check(page);
  await expect(page.getByText("🔴 COUNTEREXAMPLE")).toBeVisible();
  await replace(page, "Design", "write && !(read", "write && !full && !(read");
  await expect(page.locator(".marked")).toHaveCount(0);
  await check(page);
  await expect(page.getByText("🟢 PROVEN")).toBeVisible();
});

test("rejects a specification that checks nothing", async ({ page }) => {
  await page.goto("playground/#fifo-counter");
  await replace(page, "Specification", "assert (level <= 8);", "assume (write);");
  await check(page);
  await expect(page.getByText("🟣 ERROR")).toBeVisible();
});

test("can be stopped", async ({ page }) => {
  await page.goto("playground/");
  await check(page);
  await page.getByRole("button", { name: "Stop" }).click();
  await check(page);
  await expect(page.getByText("🔴 COUNTEREXAMPLE")).toBeVisible();
});

test("fits the screen", async ({ page }) => {
  for (const path of ["./", "playground/", "docs/objectives/", "docs/configuration/"]) {
    await page.goto(path);
    const excess = await page.evaluate(() =>
      [document.documentElement, ...document.querySelectorAll(".slides section")].map(
        (element) => element.scrollWidth - element.clientWidth,
      ),
    );
    expect(Math.max(...excess), path).toBeLessThanOrEqual(0);
  }
});
