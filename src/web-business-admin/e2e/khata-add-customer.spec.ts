import { expect, test } from "@playwright/test";
import { API, openAs, seedMenu } from "./helpers";

test("khata: add a customer by hand, the list stays on the side, and the customer is still there after a reload", async ({ page, request }) => {
  const s = await seedMenu(request, { serviceCharge: null });
  await page.setViewportSize({ width: 1440, height: 900 });
  await openAs(page, s.token, "/khata", s.refresh);
  await expect(page.getByTestId("khata-pick")).toBeVisible();

  await page.getByRole("button", { name: "Add customer" }).click();
  const dlg = page.getByRole("dialog");
  const save = dlg.getByRole("button", { name: "Add to khata" });
  await expect(save).toBeDisabled();
  await dlg.getByLabel("Customer name").fill("Geeta Devi");
  await dlg.getByLabel("Mobile number").fill("12345");
  await expect(dlg.getByText("Enter a 10-digit mobile number.")).toBeVisible();
  await expect(save).toBeDisabled();
  await dlg.getByLabel("Mobile number").fill("98765 43211");
  await save.click();

  const list = page.getByTestId("khata-list");
  await expect(list.getByRole("button", { name: /Geeta Devi/ })).toBeVisible();
  await expect(list.getByRole("button", { name: /Geeta Devi/ })).toContainText("No dues");
  // opened straight away, with the list still on the side
  await expect(page.getByTestId("khata-statement")).toContainText("Geeta Devi");
  await expect(page.getByTestId("khata-statement")).toContainText("No orders on udhaar yet");
  await expect(page.getByRole("button", { name: "Back to the list" })).toBeHidden(); // desktop: the list is already on the side

  // a second one: pick between them without going back
  await page.getByRole("button", { name: "Add customer" }).click();
  await page.getByRole("dialog").getByLabel("Customer name").fill("Naresh Rao");
  await page.getByRole("dialog").getByLabel("Mobile number").fill("9876543212");
  await page.getByRole("dialog").getByRole("button", { name: "Add to khata" }).click();
  await expect(page.getByTestId("khata-statement")).toContainText("Naresh Rao");
  await list.getByRole("button", { name: /Geeta Devi/ }).click();
  await expect(page.getByTestId("khata-statement")).toContainText("Geeta Devi");
  await expect(list.getByRole("button", { name: /Geeta Devi/ })).toHaveAttribute("aria-current", "true");

  // kept on the server
  const rows = (await (await request.get(`${API}/credit/customers`, { headers: s.auth })).json()) as { name: string }[];
  expect(rows.map((r) => r.name).sort()).toEqual(["Geeta Devi", "Naresh Rao"]);
  await page.reload();
  await expect(page.getByTestId("khata-list").getByRole("button", { name: /Naresh Rao/ })).toBeVisible();
});
