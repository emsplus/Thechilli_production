import { expect, test, type APIRequestContext } from "@playwright/test";
import { signIn } from "../helpers";

/**
 * Live verification on the real UAT stack (pnpm exec playwright test -c playwright.uat.config.ts e2e/uat), not a
 * throwaway local database: menu favourites + POS quick-codes, and table-QR self-ordering
 * (pos-service docs/MENU_QUICK_CODES.md, docs/TABLE_QR_ORDERING.md). Self-registration is disabled on UAT, so this
 * logs in as an existing test account instead of seeding a fresh restaurant.
 *
 * Credentials come from the environment (UAT_OWNER_EMAIL / UAT_OWNER_PASSWORD), never hardcoded here -- this file is
 * committed to the repo.
 *
 * Every piece of data this spec creates is clearly labelled ("ZZ QA E2E...") and torn down in afterAll, whether the
 * tests passed or not -- this restaurant is real, shared UAT data, not a disposable sandbox.
 */
const API = "https://api.testchilli.zonov.ai/api/v1";
const OWNER_EMAIL = process.env.UAT_OWNER_EMAIL;
const OWNER_PASSWORD = process.env.UAT_OWNER_PASSWORD;

let token: string;
let refresh: string;
let auth: { Authorization: string };
let catId: string;
let itemId: string;
let tableId: string;
let orderingWasEnabled: boolean;
let qrToken: string;
let createdOrderId: string | null = null;

test.beforeAll(async ({ request }) => {
  if (!OWNER_EMAIL || !OWNER_PASSWORD) {
    throw new Error("Set UAT_OWNER_EMAIL and UAT_OWNER_PASSWORD in the environment before running this spec.");
  }
  const r = await request.post(`${API}/auth/login`, { data: { email: OWNER_EMAIL, password: OWNER_PASSWORD } });
  expect(r.status(), await r.text()).toBe(200);
  const pair = await r.json();
  token = pair.access_token; refresh = pair.refresh_token;
  auth = { Authorization: `Bearer ${token}` };

  // Category/item/table names all stay unique even while inactive, so a leftover from an earlier run (its own
  // afterAll deactivated everything, there is no delete anywhere in this API) must be reactivated, not recreated
  // under the same name -- every lookup below asks for inactive rows too, for exactly that reason.
  const cats = await (await request.get(`${API}/menu/categories?include_inactive=true`, { headers: auth })).json();
  const existingCat = (cats as { id: string; name: string; is_active: boolean }[]).find((c) => c.name === "ZZ QA E2E");
  if (existingCat) {
    catId = existingCat.id;
    if (!existingCat.is_active) await request.patch(`${API}/menu/categories/${catId}`, { headers: auth, data: { is_active: true } });
  } else {
    const r = await request.post(`${API}/menu/categories`, { headers: auth, data: { name: "ZZ QA E2E", sort_order: 999 } });
    expect(r.status(), await r.text()).toBe(201);
    catId = (await r.json()).id;
  }

  const items = await (await request.get(`${API}/menu/items?include_inactive=true`, { headers: auth })).json();
  const existingItem = (items as { id: string; name: string; is_active: boolean; is_favorite: boolean }[]).find((i) => i.name === "ZZ QA Dish");
  if (existingItem) {
    itemId = existingItem.id;
    if (!existingItem.is_active) await request.patch(`${API}/menu/items/${itemId}/active`, { headers: auth, data: { is_active: true } });
    if (existingItem.is_favorite) await request.patch(`${API}/menu/items/${itemId}`, { headers: auth, data: { is_favorite: false } }); // test 1 sets this itself
  } else {
    const r = await request.post(`${API}/menu/items`, { headers: auth, data: { category_id: catId, name: "ZZ QA Dish", price: "1.00", variants: [] } });
    expect(r.status(), await r.text()).toBe(201);
    itemId = (await r.json()).id;
  }

  const tables = await (await request.get(`${API}/tables?include_inactive=true`, { headers: auth })).json();
  const existing = (tables as { id: string; label: string; is_active: boolean }[]).find((t) => t.label === "ZZ QA E2E");
  if (existing) {
    tableId = existing.id;
    if (!existing.is_active) await request.patch(`${API}/tables/${tableId}`, { headers: auth, data: { is_active: true } });
  } else {
    const r = await request.post(`${API}/tables`, { headers: auth, data: { label: "ZZ QA E2E", seats: 2, area: "indoor" } });
    expect(r.status(), await r.text()).toBe(201);
    tableId = (await r.json()).id;
  }

  const settings = await (await request.get(`${API}/table-qr/settings`, { headers: auth })).json();
  orderingWasEnabled = settings.ordering_enabled;
  if (!orderingWasEnabled) {
    const put = await request.put(`${API}/table-qr/settings`, { headers: auth, data: { ordering_enabled: true } });
    expect(put.status(), await put.text()).toBe(200);
  }

  // Mints this table's current QR token directly (bumps its generation) rather than searching /table-qr's overview
  // list, which scopes by outlet and could miss a just-created table on a multi-outlet restaurant.
  const regen = await request.post(`${API}/table-qr/tables/${tableId}/regenerate`, { headers: auth });
  expect(regen.status(), await regen.text()).toBe(200);
  const row = await regen.json();
  qrToken = (row.menu_url as string).split("/m/")[1];
});

test.afterAll(async ({ request }) => {
  if (!auth) return; // beforeAll never got past login (missing env vars): nothing to clean up
  if (createdOrderId) {
    await request.post(`${API}/orders/${createdOrderId}/cancel`, { headers: auth, data: { reason: "QA e2e cleanup" } }).catch(() => {});
  }
  if (!orderingWasEnabled) {
    await request.put(`${API}/table-qr/settings`, { headers: auth, data: { ordering_enabled: false } }).catch(() => {});
  }
  // Unconditional, not gated on createdTable/createdCat/createdItem: a run that overlaps with manual debugging (or a
  // previous run's own afterAll failing partway) must still always converge back to "nothing of ours left active",
  // not "only if this exact run thinks it was the one that created it".
  if (tableId) await request.patch(`${API}/tables/${tableId}`, { headers: auth, data: { is_active: false } }).catch(() => {});
  if (itemId) await request.patch(`${API}/menu/items/${itemId}`, { headers: auth, data: { is_favorite: false } }).catch(() => {});
  if (itemId) await request.patch(`${API}/menu/items/${itemId}/active`, { headers: auth, data: { is_active: false } }).catch(() => {});
  if (catId) await request.patch(`${API}/menu/categories/${catId}`, { headers: auth, data: { is_active: false } }).catch(() => {});
});

test("menu favourite sorts first and gets the lowest POS quick-code, on real UAT data", async ({ page, request }) => {
  const patch = await request.patch(`${API}/menu/items/${itemId}`, { headers: auth, data: { is_favorite: true } });
  expect(patch.status(), await patch.text()).toBe(200);

  await signIn(page, token, refresh, { domain: "app.testchilli.zonov.ai", secure: true });
  await page.goto("/pos");
  // The card itself and its own "Add ..." footer button both match this name: .first() is the card.
  await expect(page.getByRole("button", { name: /ZZ QA Dish/ }).first()).toBeVisible({ timeout: 30_000 });

  const grid = page.getByTestId("menu-grid");
  const names = await grid.locator("h3").allTextContents();
  expect(names[0]).toContain("ZZ QA Dish"); // the only favourited item: lowest code, sorts first

  // Click away from the search box so digit keys reach the page, then type the lowest code ("01" on this menu size).
  await page.locator("body").click({ position: { x: 5, y: 5 } });
  await page.keyboard.press("0");
  await page.keyboard.press("1");
  await expect(page.getByRole("button", { name: /ZZ QA Dish,.*1 in order/ })).toBeVisible();
});

test("a guest can order via the real table-QR page and it reaches the kitchen", async ({ page, request }) => {
  await page.goto(`https://api.testchilli.zonov.ai/m/${qrToken}`);
  const dishItem = page.locator(".item").filter({ hasText: "ZZ QA Dish" });
  await expect(dishItem).toBeVisible({ timeout: 30_000 });

  // Scoped to THIS dish's own card: the menu has dozens of other real items with their own "Add" steppers.
  await dishItem.locator(".stepper button.add").click();
  await expect(page.locator("#cartbar")).toBeVisible();
  await page.locator("#cartbtn").click();
  await expect(page.locator("#checkout")).toBeVisible();
  await page.locator("#gname").fill("QA E2E Bot");
  await page.locator("#placeorder").click();
  await expect(page.locator("#orderdone")).toBeVisible({ timeout: 30_000 });

  const orders = await (await request.get(`${API}/orders`, { headers: auth })).json();
  const order = (orders as { id: string; table_id: string; status: string; lines: { item_name: string }[] }[])
    .find((o) => o.table_id === tableId);
  expect(order, "the guest order should appear in GET /orders").toBeTruthy();
  expect(order!.status).toBe("sent_to_kitchen");
  expect(order!.lines.some((l) => l.item_name.includes("ZZ QA Dish"))).toBe(true);
  createdOrderId = order!.id; // cancelled in afterAll
});
