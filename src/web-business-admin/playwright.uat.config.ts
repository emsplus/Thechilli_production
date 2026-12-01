import { defineConfig } from "@playwright/test";

// Runs against the real, already-deployed UAT stack (app.testchilli.zonov.ai / api.testchilli.zonov.ai) -- no local
// webServer, no self-registration (UAT has self-register disabled; specs log in as an existing account instead).
// Usage: pnpm exec playwright test -c playwright.uat.config.ts e2e/uat
export default defineConfig({
  testDir: "./e2e/uat",
  timeout: 120_000,
  expect: { timeout: 20_000 },
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [["list"]],
  use: { baseURL: "https://app.testchilli.zonov.ai", serviceWorkers: "allow", trace: "retain-on-failure" },
});
