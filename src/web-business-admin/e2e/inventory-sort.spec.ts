import { expect, test } from "@playwright/test";
import { API, openAs, seedMenu } from "./helpers";

test("stock list: New stock / Old stock sort, with Default as the way back; items without a delivery stay listed", async ({ page, request }) => {
  const s = await seedMenu(request, { serviceCharge: null });
  for (const name of ["Basmati Rice", "Cooking Oil"]) {
    const r = await request.post(`${API}/inventory/items`, { headers: s.auth, data: { name, base_unit: "g", reorder_level: "0" } });
    expect(r.status()).toBe(201);
  }
  await openAs(page, s.token, "/manage?tab=inventory", s.refresh);
  const sort = page.getByRole("radiogroup", { name: "Sort" });
  await expect(sort).toBeVisible();
  await expect(sort.getByRole("radio", { name: "Default" })).toBeChecked();
  for (const label of ["New stock", "Old stock", "Default"]) {
    await sort.getByText(label, { exact: true }).click();
    await expect(sort.getByRole("radio", { name: label })).toBeChecked();
    await expect(page.getByText("Basmati Rice").first()).toBeVisible();
    await expect(page.getByText("Cooking Oil").first()).toBeVisible();
  }
});
