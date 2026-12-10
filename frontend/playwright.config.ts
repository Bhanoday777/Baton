// Smoke tests against the real stack: the API and database must already be running
// (`docker compose up -d db api`). Vite is started here if it is not already up.
import { defineConfig, devices } from "@playwright/test";

export default defineConfig({
  testDir: "e2e",
  timeout: 240_000, // a test may wait for a real full-day simulation
  expect: { timeout: 15_000 },
  workers: 1, // runs are simulated one at a time on the server anyway
  reporter: [["list"]],
  use: {
    ...devices["Desktop Chrome"],
    viewport: { width: 1440, height: 900 },
    baseURL: "http://localhost:5173",
    trace: "retain-on-failure",
    // headless Chromium has no GPU; draw WebGL in software
    launchOptions: { args: ["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"] },
  },
  webServer: { command: "npm run dev -- --strictPort", url: "http://localhost:5173", reuseExistingServer: true },
});
