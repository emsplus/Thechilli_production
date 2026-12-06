import { expect, test } from "@playwright/test";
import { API, openAs, seedMenu } from "./helpers";

test("recipes: the dish list stays on the side, and picking another dish switches the recipe without going back", async ({ page, request }) => {
  const s = await seedMenu(request, { serviceCharge: null });
  const r = await request.post(`${API}/inventory/items`, { headers: s.auth, data: { name: "Flour", base_unit: "g", reorder_level: "0" } });
  expect(r.status()).toBe(201);
  await page.setViewportSize({ width: 1440, height: 900 });
  await openAs(page, s.token, "/manage?tab=recipes", s.refresh);
  const list = page.getByTestId("recipe-dish-list");
  await expect(list).toBeVisible();
  await list.getByRole("button", { name: /Lamb Karahi/ }).click();
  await expect(page.getByRole("heading", { name: "Lamb Karahi" })).toBeVisible();
  // the list is still there, the open dish is marked, and the other dishes can be clicked straight away
  await expect(list).toBeVisible();
  await expect(page.getByRole("button", { name: "All dishes" })).toBeVisible(); // still the way to the overview (AI drafts, save all)
  await expect(list.getByRole("button", { name: /Lamb Karahi/ })).toHaveAttribute("aria-current", "true");
  await list.getByRole("button", { name: /Cucumber Salad/ }).click();
  await expect(page.getByRole("heading", { name: "Cucumber Salad" })).toBeVisible();
  await expect(list.getByRole("button", { name: /Cucumber Salad/ })).toHaveAttribute("aria-current", "true");
  await expect(list.getByRole("button", { name: /Lamb Karahi/ })).not.toHaveAttribute("aria-current", "true");
  await expect(list).toBeVisible();
});

test("recipes on a phone: opening a dish shows its recipe, with All dishes to go back (the list does not squeeze in)", async ({ page, request }) => {
  const s = await seedMenu(request, { serviceCharge: null });
  await request.post(`${API}/inventory/items`, { headers: s.auth, data: { name: "Flour", base_unit: "g", reorder_level: "0" } });
  await page.setViewportSize({ width: 390, height: 800 });
  await openAs(page, s.token, "/manage?tab=recipes", s.refresh);
  await page.getByTestId("recipe-dish-list").getByRole("button", { name: /Lamb Karahi/ }).click();
  await expect(page.getByRole("heading", { name: "Lamb Karahi" })).toBeVisible();
  await expect(page.getByTestId("recipe-dish-list")).toBeHidden();
  await page.getByRole("button", { name: "All dishes" }).click();
  await expect(page.getByTestId("recipe-dish-list")).toBeVisible();
});
