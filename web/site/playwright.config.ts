import { defineConfig, devices } from "@playwright/test";

const URL = "http://localhost:4173/Theophrastus/";

export default defineConfig({
  testDir: import.meta.dirname,
  outputDir: "../dist/test-results",
  fullyParallel: true,
  timeout: 60_000,
  expect: { timeout: 45_000 },
  use: { baseURL: URL },
  projects: [
    { name: "desktop", use: devices["Desktop Chrome"] },
    { name: "phone", use: devices["Pixel 7"], grep: /fits the screen|heartbleed/ },
  ],
  webServer: {
    command: "npm run preview -- --port 4173",
    cwd: "..",
    url: URL,
    reuseExistingServer: !process.env.CI,
  },
});
