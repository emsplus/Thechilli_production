import { expect, test, type Page } from "@playwright/test";
import { API, openMenuPos, seedMenu } from "./helpers";

// Udhaar from the till: the customer chosen on the order is NOT asked for again, khata customers sit first in the picker with what
// they owe, the udhaar sheet is a card (not a bar across the page), and the bill slip says ON UDHAAR with the remaining due.

const dish = (page: Page, name: string) => page.getByRole("button", { name: new RegExp(`^${name},`) });

test("order with a chosen customer goes on udhaar without asking the customer again; khata customers come first with what they owe", async ({ page, request }) => {
  const s = await seedMenu(request, { serviceCharge: null });
  // a khata customer who already owes, and a plain customer
  const owes = await request.post(`${API}/credit/customers`, { headers: s.auth, data: { name: "Zed Debtor", phone: "9876500111" } });
  expect(owes.ok()).toBeTruthy();
  const plain = await request.post(`${API}/customers`, { headers: s.auth, data: { name: "Amar Plain", phone: "9876500222" } });
  expect(plain.ok()).toBeTruthy();

  await openMenuPos(page, s);
  await dish(page, "Coke").click();
  await page.getByRole("button", { name: "Add customer (optional)" }).click();
  const dlg = page.getByRole("dialog", { name: "Choose a customer" });
  await expect(dlg.getByTestId("khata-tag").first()).toBeVisible();
  const names = await dlg.getByRole("list", { name: "Customers" }).getByRole("button").allInnerTexts();
  expect(names[0]).toContain("Zed Debtor"); // khata customer first although "Amar" sorts earlier
  await dlg.getByRole("button", { name: /Zed Debtor/ }).click();
  await page.getByRole("button", { name: "Place order" }).click();
  await page.getByRole("button", { name: "Make bill" }).click();
  // Udhaar is a tile beside Cash / Card / UPI, not hidden inside the pay sheet
  await expect(page.getByTestId("pay-row").getByRole("button", { name: "Card" })).toBeVisible();
  await page.getByTestId("pay-udhaar").click();

  // the customer is already on the order: no sheet, no confirm; it goes straight on the khata
  await expect(page.getByRole("dialog", { name: "Put on udhaar (khata)" })).toHaveCount(0);
  await expect(page.getByText("Put on khata").first()).toBeVisible();
  // done like a paid ticket: New order is offered, no Cash / Card / UPI left on it
  await expect(page.getByRole("button", { name: "New order" })).toBeVisible();
  await expect(page.getByTestId("pay-row")).toHaveCount(0);

  const dues = (await (await request.get(`${API}/credit/customers`, { headers: s.auth })).json()) as { name: string; balance: string }[];
  expect(dues.find((d) => d.name === "Zed Debtor")!.balance).not.toBe("0.00");
  expect(dues.map((d) => d.name)).not.toContain("Amar Plain");

  // the bill is settled on the khata: Orders shows it as paid, never under "Awaiting payment"
  await page.goto("/orders");
  await expect(page.getByRole("radio", { name: /^Awaiting payment/ })).toContainText("0");
});

test("a restaurant that switched Card off sees no Card tile", async ({ page, request }) => {
  const s = await seedMenu(request, { serviceCharge: null });
  const r = (await (await request.get(`${API}/restaurant`, { headers: s.auth })).json()) as { name: string; trn: string | null; address?: string | null };
  const up = await request.put(`${API}/restaurant`, { headers: s.auth, data: { name: r.name, trn: r.trn, address: r.address ?? null, payment_methods_off: ["card"] } });
  expect(up.ok()).toBeTruthy();
  await openMenuPos(page, s);
  await dish(page, "Coke").click();
  await page.getByRole("button", { name: "Place order" }).click();
  await page.getByRole("button", { name: "Make bill" }).click();
  const row = page.getByTestId("pay-row");
  await expect(row.getByRole("button", { name: "UPI" })).toBeVisible();
  await expect(row.getByRole("button", { name: "Card" })).toHaveCount(0);
});

test("no customer on the order: the sheet finds old customers by name and one tap puts the bill on their khata", async ({ page, request }) => {
  const s = await seedMenu(request, { serviceCharge: null });
  const mk = await request.post(`${API}/credit/customers`, { headers: s.auth, data: { name: "Zed Debtor", phone: "9876500111" } });
  expect(mk.ok()).toBeTruthy();
  await openMenuPos(page, s);
  await dish(page, "Coke").click();
  await page.getByRole("button", { name: "Place order" }).click();
  await page.getByRole("button", { name: "Make bill" }).click();
  await page.getByTestId("pay-udhaar").click();
  const sheet = page.getByRole("dialog", { name: "Put on udhaar (khata)" });
  await sheet.getByLabel("Customer name").fill("zed");
  await sheet.getByRole("list", { name: "Existing customers" }).getByRole("button", { name: /Zed Debtor/ }).click();
  await expect(page.getByRole("button", { name: "New order" })).toBeVisible();
  const dues = (await (await request.get(`${API}/credit/customers`, { headers: s.auth })).json()) as { name: string; balance: string }[];
  expect(dues.find((d) => d.name === "Zed Debtor")!.balance).not.toBe("0.00");
});
