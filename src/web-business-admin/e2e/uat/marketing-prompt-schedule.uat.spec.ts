import { expect, test } from "@playwright/test";

/**
 * Live UI check of the Partner/Marketing portal on UAT: "Schedule with a prompt" on a lead.
 * Run: UAT_PARTNER_EMAIL=... UAT_PARTNER_PASSWORD=... pnpm exec playwright test -c playwright.uat.config.ts e2e/uat/marketing-prompt-schedule
 * Uses the existing test lead "E2E Test Cafe" (created by the API checks) and adds one demo + one follow-up to it.
 */
const PARTNER = "https://partner.testchilli.zonov.ai";
const EMAIL = process.env.UAT_PARTNER_EMAIL, PASS = process.env.UAT_PARTNER_PASSWORD;

test("lead: a prompt becomes a demo and a follow-up after review", async ({ page }) => {
  if (!EMAIL || !PASS) throw new Error("Set UAT_PARTNER_EMAIL and UAT_PARTNER_PASSWORD");
  await page.goto(`${PARTNER}/login`);
  await page.getByLabel(/email/i).fill(EMAIL);
  await page.getByLabel(/password/i).fill(PASS);
  await page.getByRole("button", { name: /sign in|log in/i }).click();
  await expect(page).not.toHaveURL(/login/, { timeout: 30000 });
  await page.goto(`${PARTNER}/leads`);
  await page.getByRole("link", { name: "E2E Test Cafe" }).first().click();
  await page.getByRole("button", { name: "Schedule with a prompt" }).click();
  await page.getByLabel(/what to schedule/i).fill("kal shaam 4 baje online demo, parso subah follow-up call");
  await page.getByRole("button", { name: "Make draft" }).click();
  await expect(page.getByText(/Demo:/)).toBeVisible({ timeout: 60000 });
  await expect(page.getByText(/Follow-up:/)).toBeVisible();
  await page.getByRole("button", { name: "Save all" }).click();
  await expect(page.getByText("Scheduled", { exact: true }).first()).toBeVisible();
});
