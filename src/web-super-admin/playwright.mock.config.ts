import { defineConfig } from "@playwright/test";

// Super Admin against its in-memory mock backend (HQ_API_MODE=mock, demo accounts: src/server/mock/seed.ts). No platform-core, no
// database. Starts `next dev` on 3100 (or reuses one that is already running):
//   pnpm exec playwright test -c playwright.mock.config.ts
export default defineConfig({
  testDir: "./e2e",
  testMatch: /.*\.mock\.spec\.ts/,
  timeout: 120_000,
  expect: { timeout: 15_000 },
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [["list"]],
  use: { baseURL: "http://localhost:3100", trace: "retain-on-failure" },
  webServer: { command: "HQ_API_MODE=mock next dev -p 3100", url: "http://localhost:3100/login", reuseExistingServer: true, timeout: 120_000 },
});
