import { expect, test } from "@playwright/test";
import { signIn } from "../helpers";

/**
 * Live UI check on UAT for: Udhaar/Khata screen, "Add with a prompt" (menu + stock) and the common-QR ordering switch.
 * Run: UAT_OWNER_EMAIL=... UAT_OWNER_PASSWORD=... pnpm exec playwright test -c playwright.uat.config.ts e2e/uat/khata-prompt-qr
 * Credentials come from the environment (never committed). Test data is labelled "ZZ QA" and no draft is saved.
 */
const API = "https://api.testchilli.zonov.ai/api/v1";
const EMAIL = process.env.UAT_OWNER_EMAIL, PASS = process.env.UAT_OWNER_PASSWORD;
let auth: { Authorization: string }, access = "", refresh = "", itemId = "";

test.beforeAll(async ({ request }) => {
  if (!EMAIL || !PASS) throw new Error("Set UAT_OWNER_EMAIL and UAT_OWNER_PASSWORD");
  const r = await request.post(`${API}/auth/login`, { data: { email: EMAIL, password: PASS } });
  expect(r.status(), await r.text()).toBe(200);
  const j = await r.json(); access = j.access_token; refresh = j.refresh_token; auth = { Authorization: `Bearer ${access}` };
  const items = await (await request.get(`${API}/menu/items`, { headers: auth })).json();
  itemId = (Array.isArray(items) ? items : items.items)[0].id;
});

test.beforeEach(async ({ page }) => { await signIn(page, access, refresh, { domain: "app.testchilli.zonov.ai", secure: true }); });

test("khata: a customer with dues is listed, opens to a statement and a payment clears it", async ({ page, request }) => {
  const phone = "98765" + String(Math.floor(10000 + Math.random() * 89999));
  const o = await (await request.post(`${API}/orders`, { headers: auth, data: { client_uuid: crypto.randomUUID(), order_type: "takeaway", lines: [{ item_id: itemId, quantity: 1 }] } })).json();
  const bill = await (await request.post(`${API}/orders/${o.id}/bill`, { headers: auth })).json();
  const put = await request.post(`${API}/credit/bills/${bill.id}`, { headers: auth, data: { name: "ZZ QA Khata " + phone, phone } });
  expect(put.status(), await put.text()).toBe(200);

  await page.goto("/khata");
  await expect(page.getByRole("heading", { name: /udhaar \/ khata/i })).toBeVisible();
  const row = page.getByTestId("khata-list").getByRole("button", { name: new RegExp("ZZ QA Khata " + phone) });
  await expect(row).toBeVisible();
  await row.click();
  await expect(page.getByText(bill.invoice_number)).toBeVisible();
  await page.getByRole("button", { name: /payment received|payment mil gaya/i }).click();
  await expect(page.getByText(/payment recorded|payment darj hua/i)).toBeVisible();
  const dues = await (await request.get(`${API}/credit/customers`, { headers: auth })).json();
  expect(dues.find((d: { name: string }) => d.name === "ZZ QA Khata " + phone)).toBeUndefined();
});

test("udhaar from the payment sheet: name + number puts the bill on khata, then it shows in the Khata list", async ({ page, request }) => {
  const phone = "98764" + String(Math.floor(10000 + Math.random() * 89999));
  await page.goto("/pos");
  await page.getByRole("button", { name: /^Butter Naan,/ }).first().click();
  await page.getByRole("button", { name: "Place order" }).click();
  await page.getByRole("button", { name: "Make bill" }).click();
  await page.getByRole("button", { name: "Other amount / split" }).click();
  const sheet = page.getByRole("dialog", { name: "Take payment" });
  await sheet.getByRole("button", { name: /put on udhaar|udhaar \(khata\) mein dalein/i }).click();
  await page.getByLabel(/customer name|customer ka naam/i).fill("ZZ QA Udhaar");
  await page.getByLabel(/mobile number/i).fill(phone);
  await page.getByRole("button", { name: /put on khata|khata mein dalein/i }).click();
  await expect.poll(async () => (await (await request.get(`${API}/credit/customers`, { headers: auth })).json()).some((d: { name: string }) => d.name === "ZZ QA Udhaar"), { timeout: 20000 }).toBe(true);
  await page.goto("/khata");
  await expect(page.getByTestId("khata-list").getByRole("button", { name: /ZZ QA Udhaar/ })).toBeVisible();
  // clean up: settle it through the API so no dues are left behind
  const c = (await (await request.get(`${API}/credit/customers`, { headers: auth })).json()).find((d: { name: string }) => d.name === "ZZ QA Udhaar");
  await request.post(`${API}/credit/customers/${c.customer_id}/collect`, { headers: auth, data: { idempotency_key: crypto.randomUUID(), method: "cash", amount: c.balance } });
});

for (const [tab, button, text, expectRe] of [
  ["menu", /add (dishes )?with a prompt|prompt se add karein/i, "Masala Chai 20 rupees, Samosa 30 under Snacks", /Masala Chai/],
  ["inventory", /add (stock )?with a prompt|prompt se add karein|prompt se stock/i, "Doodh 20 litre, cheeni 5 kg", /Doodh/i],
] as const) {
  test(`prompt add (${tab}): a draft is made from text and shown for review`, async ({ page }) => {
    await page.goto(`/manage?tab=${tab}`);
    await page.getByRole("button", { name: button }).first().click();
    await page.getByRole("textbox").last().fill(text);
    await page.getByRole("button", { name: /make a draft|draft banayein/i }).click();
    await expect(page.getByText(/nothing is saved until|kuch save nahi/i)).toBeVisible({ timeout: 60000 });
    await expect(page.getByRole("dialog").getByText(expectRe).first()).toBeVisible();
    await expect(page.getByRole("button", { name: /^save \d|save karein/i })).toBeVisible();
  });
}

test("common QR: the owner can switch guest ordering on", async ({ page, request }) => {
  await page.goto("/manage?tab=reviews");
  await page.getByTestId("reviews-qr-open").click();
  const sw = page.getByRole("switch", { name: /guests can order from the qr|guest qr se order/i });
  await expect(sw).toBeVisible({ timeout: 20000 });
  const before = (await (await request.get(`${API}/table-qr`, { headers: auth })).json()).ordering_enabled;
  await sw.click();
  await expect.poll(async () => (await (await request.get(`${API}/table-qr`, { headers: auth })).json()).ordering_enabled).not.toBe(before);
  await sw.click();
});
