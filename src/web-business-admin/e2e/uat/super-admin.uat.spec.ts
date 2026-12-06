import { expect, test } from "@playwright/test";

/**
 * Live UI check of Super Admin on UAT: business Sales panel, the "Delete chosen bills" picker (opened and cancelled, nothing deleted),
 * and "Create from a prompt" on Onboarding (draft only, nothing created).
 * The account has two-step verification, so run it right after reading the authenticator code:
 *   UAT_SA_EMAIL=... UAT_SA_PASSWORD=... UAT_SA_CODE=123456 pnpm exec playwright test -c playwright.uat.config.ts e2e/uat/super-admin
 */
const ADMIN = "https://admin.testchilli.zonov.ai";
const EMAIL = process.env.UAT_SA_EMAIL, PASS = process.env.UAT_SA_PASSWORD, CODE = process.env.UAT_SA_CODE;

test("super admin: sales panel, delete picker (cancel) and onboarding by prompt", async ({ page }) => {
  if (!EMAIL || !PASS || !CODE) throw new Error("Set UAT_SA_EMAIL, UAT_SA_PASSWORD and UAT_SA_CODE");
  await page.goto(`${ADMIN}/login`);
  await page.getByLabel("Email").fill(EMAIL);
  await page.getByLabel("Password").fill(PASS);
  await page.getByRole("button", { name: /sign in|log in|continue/i }).first().click();
  await page.getByLabel("6-digit code").fill(CODE);
  await page.getByRole("button", { name: "Verify" }).click();
  await expect(page).not.toHaveURL(/login/, { timeout: 30000 });

  // 1. Sales panel on a business
  await page.goto(`${ADMIN}/businesses`);
  await page.getByRole("link", { name: /chilli demo dhaba/i }).first().click();
  await expect(page.getByRole("heading", { name: "Sales", exact: true })).toBeVisible({ timeout: 30000 });
  await expect(page.getByRole("heading", { name: "Best sellers" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Day by day" })).toBeVisible();
  await page.screenshot({ path: "test-results/super-admin-sales.png", fullPage: true });

  // 2. Delete picker: lists orders, button stays disabled until the exact name + reason are typed; cancel deletes nothing
  await page.getByRole("button", { name: /delete chosen bills/i }).click();
  const dlg = page.getByRole("dialog", { name: "Delete chosen bills" });
  await expect(dlg.getByTestId("order-picker").locator("input[type=checkbox]").first()).toBeVisible({ timeout: 30000 });
  await dlg.getByTestId("order-picker").locator("input[type=checkbox]").first().check();
  await expect(dlg.getByRole("button", { name: /^Delete 1 order$/ })).toBeDisabled();
  await dlg.getByRole("button", { name: "Cancel" }).click();
  await expect(dlg).toBeHidden();

  // 3. Onboarding by prompt (draft only)
  await page.goto(`${ADMIN}/onboarding`);
  await page.getByRole("button", { name: "Create from a prompt" }).click();
  await page.getByLabel("Business details").fill("ZZ QA Roll Express, Jaipur, Pro plan, owner Rahul Sharma 9876543210 rahul@rollexpress.in, 2 outlets: MI Road and Vaishali");
  await page.getByRole("button", { name: "Make draft" }).click();
  await expect(page.getByLabel("Business name")).toHaveValue(/Roll Express/, { timeout: 60000 });
  await expect(page.getByLabel("Email")).toHaveValue("rahul@rollexpress.in");
  await expect(page.getByText("Outlets: MI Road, Vaishali")).toBeVisible();
  await expect(page.getByRole("button", { name: "Create application" })).toBeVisible();
});
