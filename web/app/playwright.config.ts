import { mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { defineConfig, devices } from "@playwright/test";

const URL = "http://127.0.0.1:8090";
const MODEL = "http://127.0.0.1:8091";

const DATA = mkdtempSync(join(tmpdir(), "theophrastus-"));
// A second model to choose. It is the same scripted one under another name.
writeFileSync(
  join(DATA, "models.toml"),
  `[second]\nprovider = "openai"\nurl = "${MODEL}"\nmodel = "scripted"\n`,
);

export default defineConfig({
  testDir: import.meta.dirname,
  outputDir: "../dist/test-results",
  workers: 1,
  timeout: 60_000,
  expect: { timeout: 45_000 },
  use: { baseURL: URL, ...devices["Desktop Chrome"] },
  webServer: [
    { command: "uv run app/model.py", cwd: "..", url: MODEL },
    {
      command: "uv run theophrastus serve --port 8090",
      cwd: "..",
      url: `${URL}/api/health`,
      env: {
        THEOPHRASTUS_DATA_DIR: DATA,
        THEOPHRASTUS_MODEL_PROVIDER: "openai",
        THEOPHRASTUS_MODEL_URL: MODEL,
        THEOPHRASTUS_MODEL_NAME: "scripted",
      },
    },
  ],
});
