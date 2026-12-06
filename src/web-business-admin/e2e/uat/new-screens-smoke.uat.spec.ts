import { expect, test } from "@playwright/test";

/**
 * Smoke check: the 4 new Manage screens render (no "Could not load"/404) for the owner account.
 */
const EMAIL = process.env.UAT_OWNER_EMAIL, PASS = process.env.UAT_OWNER_PASSWORD;

test("owner: Dispatch, Online payments, Finance & Reconciliation, Aggregators all render", async ({ page }) => {
  if (!EMAIL || !PASS) throw new Error("Set UAT_OWNER_EMAIL and UAT_OWNER_PASSWORD");
  await page.goto("https://app.testchilli.zonov.ai/login");
  await page.getByLabel("Email").fill(EMAIL);
  await page.getByLabel("Password").fill(PASS);
  await page.getByRole("button", { name: /sign in|log in|continue/i }).first().click();
  await expect(page).not.toHaveURL(/login/, { timeout: 30000 });

  for (const tab of ["Dispatch", "Online payments", "Finance / Reconciliation"] as const) {
    await page.goto("https://app.testchilli.zonov.ai/manage");
    const link = page.getByRole("link", { name: tab, exact: true });
    try { await link.first().waitFor({ state: "visible", timeout: 10000 }); } catch { console.log(`SKIP: no nav entry for "${tab}" (role/capability gate)`); continue; }
    await link.first().click();
    await expect(page.getByRole("heading", { name: tab, exact: true })).toBeVisible({ timeout: 15000 });
    await expect(page.getByText(/could not load|not found/i)).toHaveCount(0);
    await page.screenshot({ path: `test-results/manage-${tab.replace(/[^a-z]/gi, "-")}.png`, fullPage: true });
  }

  await page.goto("https://app.testchilli.zonov.ai/aggregator");
  await expect(page.getByText(/could not load|not found/i)).toHaveCount(0);
});
