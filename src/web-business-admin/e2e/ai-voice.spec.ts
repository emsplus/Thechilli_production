import { expect, test } from "@playwright/test";
import { openMenuPos, seedMenu } from "./helpers";

test("AI assistant: ask by voice (mic button) and read answers aloud (switch)", async ({ page, request }) => {
  await page.addInitScript(() => { (window as unknown as Record<string, unknown>).webkitSpeechRecognition = class { start() {} stop() {} abort() {} }; });
  const s = await seedMenu(request, { serviceCharge: null });
  await openMenuPos(page, s);
  await page.getByRole("button", { name: /AI assistant|Chilli Agent/ }).first().click().catch(() => {});
  const aside = page.getByRole("complementary", { name: "AI assistant" });
  await expect(aside).toBeVisible();
  await expect(aside.getByRole("button", { name: "Ask by voice" })).toBeVisible();
  await expect(aside.getByLabel("Read answers aloud")).not.toBeChecked();
  await aside.getByLabel("Read answers aloud").check();
  await expect(aside.getByLabel("Read answers aloud")).toBeChecked();
});
