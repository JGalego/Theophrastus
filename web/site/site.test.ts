/** Uses the built site like a visitor does. Every check in the playground runs the real engine. */

import { readFile } from "node:fs/promises";
import { runInNewContext } from "node:vm";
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
  const published = "https://theophrastus.fun/";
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

test("has a picture for link previews", async ({ page }) => {
  await page.goto("./");
  const picture = await page.locator('meta[property="og:image"]').getAttribute("content");
  const { origin, pathname } = new URL(picture ?? "");
  expect(origin).toBe("https://theophrastus.fun");
  const reply = await page.request.get(pathname);
  expect(reply.headers()["content-type"]).toBe("image/png");
});

test("shows an example before any script has arrived", async ({ browser }) => {
  const page = await browser.newPage({ javaScriptEnabled: false });
  await page.goto("playground/");
  await expect(page.getByText("size_t heartbeat(")).toBeVisible();
  await expect(page.getByText("void harness(void)")).toBeVisible();
  await page.close();
});

test("offers examples in several languages", async ({ page }) => {
  await page.goto("playground/");
  const menu = page.locator(".picker summary");
  await menu.click();
  for (const language of ["C", "C++", "Rust", "Verilog"]) {
    const example = page.locator(".picker a", { has: page.getByText(language, { exact: true }) });
    await expect(example.first().locator("svg")).toBeVisible();
  }
  await page.keyboard.press("Escape");
  await expect(page.getByRole("link", { name: "Leap year" })).toBeHidden();
  await menu.click();
  await page.getByRole("link", { name: "Leap year" }).click();
  await expect(page.getByRole("link", { name: "Leap year" })).toBeHidden();
  await expect(menu).toContainText("Leap year");
  await expect(page.getByRole("textbox", { name: "Code" })).toContainText("is_leap_year_fast");
});

for (const [hash, violated, proven] of [
  ["heartbleed", "Half a million websites", "Your secrets are safe."],
  ["binary-search", "Java had this bug", "Quicker than Java."],
  ["bank-transfer", "Sending money to yourself pays.", "You have to earn it after all."],
  ["order-book", "Small orders cost nothing.", "Everybody pays."],
  ["vending-machine", "A free drink!", "No more free drinks."],
  ["fifo-counter", "That entry is lost.", "Every entry has a place."],
] as const) {
  test(`breaks and proves the ${hash}`, async ({ page }) => {
    await page.goto(`playground/#${hash}`);
    await check(page);
    await expect(page.getByText("🔴 COUNTEREXAMPLE")).toBeVisible();
    await expect(page.getByText(violated)).toBeVisible();
    await expect(page.locator(".marked")).toHaveCount(1);
    await page.getByRole("button", { name: "Show me" }).click();
    await expect(page.getByText("🟢 PROVEN")).toBeVisible();
    await expect(page.getByText(proven)).toBeVisible();
  });
}

for (const [hash, verdict, proven, violated] of [
  ["leap-year", "🟢 PROVEN", "It looks wrong, yet it holds", "Excel makes the same mistake"],
  ["sorting", "🔵 BOUNDED PASS", "Every hand of up to four", "The first card never moves."],
  ["traffic-lights", "🟢 PROVEN", "Everyone gets home.", "That is a crash."],
] as const) {
  test(`accepts and breaks the ${hash}`, async ({ page }) => {
    await page.goto(`playground/#${hash}`);
    await check(page);
    await expect(page.getByText(verdict)).toBeVisible();
    await expect(page.getByText(proven)).toBeVisible();
    await page.getByRole("button", { name: "Break it" }).click();
    await expect(page.getByText("🔴 COUNTEREXAMPLE")).toBeVisible();
    await expect(page.getByText(violated)).toBeVisible();
  });
}

test("finds the way across the river", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("playground/#river-crossing");
  await check(page);
  // Without motion, the trace opens on its last cycle. The first one has everybody on this bank.
  const bank = (name: string) => page.locator(".picture div", { hasText: name }).locator("dd");
  await expect(bank("Far bank")).toHaveText("🧑‍🌾 🐺 🐐 🥬");
  await expect(bank("This bank")).toHaveText("–");
});

test("says that the result for Rust is a recording", async ({ page }) => {
  await page.goto("playground/#order-book");
  await expect(page.getByText("Kani does not run in a browser")).toBeVisible();
  await expect(page.getByRole("radio")).toHaveCount(0);
  await expect(page.getByLabel("Code")).toHaveAttribute("contenteditable", "false");
});

test("replays the recording that belongs to the code", async ({ page }) => {
  await page.goto("playground/#order-book");
  await check(page);
  await page.getByRole("button", { name: "Show me" }).click();
  await expect(page.getByLabel("Code")).toContainText("div_ceil");
  await check(page);
  await expect(page.getByText("🟢 PROVEN")).toBeVisible();
  await expect(page.getByText("🔴 COUNTEREXAMPLE")).toBeHidden();
});

test("knows the standard library of C", async ({ page }) => {
  await page.goto("playground/#leap-year");
  await page.getByRole("textbox", { name: "Specification" }).fill(`#include <stdlib.h>
#include <string.h>
void harness(void) {
    INPUT(int, year);
    const char *word = is_leap_year(year) ? "oak" : "elm";
    CHECK(strlen(word) == 3, "both words have three letters");
    int *years = calloc(1, sizeof(int));
    REQUIRE(years != NULL, "there is enough memory");
    memcpy(years, &year, sizeof(int));
    int *more = realloc(years, 2 * sizeof(int));
    REQUIRE(more != NULL, "there is enough memory");
    CHECK(more[0] == year, "the first moved");
    free(more);
}`);
  await check(page);
  await expect(page.getByText("🟢 PROVEN")).toBeVisible();
});

test("explains what the compiler would reject", async ({ page }) => {
  await page.goto("playground/#heartbleed");
  await replace(page, "Specification", "#include <stdlib.h>", "");
  await check(page);
  await expect(page.getByText("🟣 ERROR")).toBeVisible();
  await expect(page.getByText("function 'malloc' is not declared").first()).toBeVisible();
});

test("keeps what the visitor wrote when a model needs the page again", async ({ page }) => {
  await page.goto("playground/#fifo-counter");
  await replace(page, "Code", "// Occupancy counter", "// My counter");
  await page.getByRole("radio", { name: "Plain English" }).check();
  await page.waitForFunction(() => crossOriginIsolated);
  await expect(page.getByLabel("Objective")).toBeVisible();
  await expect(page.getByRole("textbox", { name: "Code" })).toContainText("// My counter");
});

test("isolates the playground and no other page", async ({ page }) => {
  await page.goto("playground/");
  await page.getByRole("radio", { name: "Plain English" }).check();
  await page.waitForFunction(() => crossOriginIsolated);
  await page.goto("docs/");
  expect(await page.evaluate(() => crossOriginIsolated)).toBe(false);
});

test("passes a redirect of the playground on as it is", async () => {
  const worker = await readFile(`${import.meta.dirname}/public/isolation.js`, "utf8");
  const listeners: Record<string, (event: unknown) => void> = {};
  // A redirect has no status. This is the only response like that which a script can make.
  const redirect = Response.error();
  runInNewContext(worker, {
    URL,
    Headers,
    Response,
    location: new URL("https://example.org/isolation.js"),
    addEventListener: (type: string, listener: (event: unknown) => void) => {
      listeners[type] = listener;
    },
    fetch: async () => redirect,
  });
  const answers: Promise<Response>[] = [];
  listeners.fetch?.({
    request: { url: "https://example.org/playground/", mode: "navigate" },
    respondWith: (answer: Promise<Response>) => answers.push(answer),
  });
  expect(await answers[0]).toBe(redirect);
});

test("offers only the models that fit the machine", async ({ page }) => {
  await page.addInitScript(() => {
    Object.defineProperty(navigator, "deviceMemory", { value: 8 });
    navigator.storage.estimate = async () => ({ quota: 1e9, usage: 0 });
  });
  await page.goto("playground/");
  await page.getByRole("radio", { name: "Plain English" }).check();
  await expect(page.getByRole("radio", { name: "0.8B" })).toBeChecked();
  await expect(page.getByRole("radio", { name: "2B Needs 1.3 GB of storage" })).toBeDisabled();
  await expect(page.getByRole("radio", { name: "4B Needs 16 GB of memory" })).toBeDisabled();
  await expect(page.getByText("8 GB of memory", { exact: true })).toBeVisible();
});

test("grows a beard while a model downloads", async ({ page }) => {
  // Half of the model arrives and then the connection stalls.
  await page.addInitScript(() => {
    const request = window.fetch;
    window.fetch = async (input, options) => {
      const { href } = new URL(input instanceof Request ? input.url : input, location.href);
      if (!href.startsWith("https://huggingface.co")) return request(input, options);
      if (!href.includes("/resolve/")) return new Response(null, { status: 404 });
      const half = new ReadableStream({
        start(body) {
          body.enqueue(new Uint8Array(1e6));
          setTimeout(() => body.enqueue(new Uint8Array(4e6)), 500);
        },
      });
      return new Response(half, { headers: { "content-length": "10000000" } });
    };
  });
  await page.goto("playground/");
  await page.getByRole("radio", { name: "Plain English" }).check();
  await page.waitForFunction(() => crossOriginIsolated);
  await page.getByRole("button", { name: "Investigate" }).click();
  await expect(page.getByText("Downloading the model")).toBeVisible();
  await expect(page.getByRole("progressbar")).toHaveJSProperty("position", 0.5);
  await expect(page.getByText("the item that costs most is time")).toBeVisible();
  const grown = await page
    .locator(".download .leaf")
    .evaluateAll((leaves) => leaves.map((leaf) => (leaf as SVGElement).style.scale));
  expect(grown[0]).toBe("1");
  expect(grown.at(-1)).toBe("0");
  await page.getByRole("button", { name: "Stop" }).click();
  await expect(page.getByRole("button", { name: "Investigate" })).toBeEnabled();
});

/** Stands in for the language model. The engine is real. */
const MODEL = `const SPECIFICATION = \`reg started = 0;
always @(posedge clk) begin
    started <= 1;
    if (!started) assume (rst);
    if (started) assert (level <= 8);
end\`;
const DIAGNOSIS = { explanation: "It ignores \`full\`.", cause: "defect_in_code", advice: "" };
export const downloaded = async () => [];
export const loadModel = async (model, signal, onProgress, onRead, onText) => async (request) => {
  onRead({ loaded: 1, total: 2 });
  await new Promise((resolve) => setTimeout(resolve, 500));
  const wantsForm = JSON.parse(request).response_format;
  const content = wantsForm ? JSON.stringify(DIAGNOSIS) : "\`\`\`\\n" + SPECIFICATION + "\\n\`\`\`";
  onText(content);
  await new Promise((resolve) => setTimeout(resolve, 1000));
  return JSON.stringify({ choices: [{ message: { content } }] });
};`;

test("shows what the model and the engine do", async ({ page, context }) => {
  await context.route(/llama\.[^/]*\.js$/, (route) =>
    route.fulfill({ contentType: "text/javascript", body: MODEL }),
  );
  await page.goto("playground/#fifo-counter");
  await page.getByRole("radio", { name: "Plain English" }).check();
  await page.waitForFunction(() => crossOriginIsolated);
  await page.getByRole("button", { name: "Investigate" }).click();
  const journal = page.getByRole("list", { name: "Journal" });
  await expect(journal.getByText("Writing a Yosys specification")).toBeVisible();
  await expect(journal.getByRole("progressbar", { name: "Read" })).toBeVisible();
  await expect(journal.getByRole("textbox", { name: "Draft" })).toContainText("level <= 8");
  await expect(journal.getByText("🔴")).toBeVisible();
  await expect(journal.getByText("Explaining the counterexample.")).toBeVisible();
  const explanation = journal.getByRole("listitem").filter({ hasText: "It ignores full." });
  const icon = await explanation.locator("svg").boundingBox();
  const code = await explanation.locator("code").boundingBox();
  expect(code?.x).toBeGreaterThan(icon?.x as number);
  await expect(page.getByRole("button", { name: "Investigate" })).toBeVisible();
  await expect(journal).toHaveCount(0);
  await expect(page.getByText("🔴 COUNTEREXAMPLE")).toBeVisible();
  await expect(page.getByLabel("Specification by the model")).toContainText("level <= 8");
});

test("checks a correction by the visitor", async ({ page }) => {
  await page.goto("playground/#fifo-counter");
  await check(page);
  await expect(page.getByText("🔴 COUNTEREXAMPLE")).toBeVisible();
  await replace(page, "Code", "write && !(read", "write && !full && !(read");
  await expect(page.locator(".marked")).toHaveCount(0);
  await check(page);
  await expect(page.getByText("🟢 PROVEN")).toBeVisible();
});

test("rejects a specification that checks nothing", async ({ page }) => {
  await page.goto("playground/#fifo-counter");
  await replace(page, "Specification", "assert (level <= 8);", "assume (write);");
  await check(page);
  await expect(page.getByText("🟣 ERROR")).toBeVisible();
  await expect(page.getByText("A specification needs at least one")).toBeVisible();
});

test("can be stopped", async ({ page }) => {
  await page.goto("playground/");
  await check(page);
  await page.getByRole("button", { name: "Stop" }).click();
  // A check that went on would also end in time for a patient test.
  await expect(page.getByRole("button", { name: "Check" })).toBeVisible({ timeout: 1000 });
  await expect(page.getByRole("status")).toBeEmpty();
  await expect(page.locator(".evidence")).toHaveCount(0);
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
