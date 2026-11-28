import { defineConfig, devices } from "@playwright/test";

// Seam 2: the built web app in a real browser, against a hand-written snapshot fixture
// (tests/fixtures/snapshot.json) served in place of data/snapshot.json.
export default defineConfig({
  testDir: "tests",
  fullyParallel: true,
  reporter: process.env.CI ? "github" : "list",
  use: {
    baseURL: "http://localhost:4173",
    ...devices["Desktop Chrome"],
    viewport: { width: 1440, height: 1000 },
    locale: "en-GB",
  },
  webServer: {
    command: "npx vite build && npx vite preview --port 4173 --strictPort",
    url: "http://localhost:4173",
    reuseExistingServer: !process.env.CI,
    timeout: 120_000,
  },
});
