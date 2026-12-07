import { expect, test, type APIRequestContext, type Page } from "@playwright/test";
import { API, openAs, rememberPair } from "./helpers";

/**
 * Menu item favourites and POS keyboard quick-codes (pos-service docs/MENU_QUICK_CODES.md):
 * favourites sort first in GET /menu/items, and that order is the fixed-width numeric code shown on each POS card --
 * typing it on a keyboard adds the dish instantly. Also checks the quick-code buffer never hijacks a digit meant for
 * the search box (the exact regression a false positive here would be worst: adding a random dish while someone
 * types a dish name containing digits, e.g. "7UP").
 */
async function seedThree(request: APIRequestContext) {
  const email = `favcode-${Date.now()}-${Math.floor(Math.random() * 1e6)}@example.in`;
  const reg = await request.post(`${API}/auth/register-restaurant`, { data: {
    restaurant_name: "Fav Code Test", country: "IN", owner_email: email, owner_name: "Owner", owner_password: "supersecret123" } });
  expect(reg.status(), await reg.text()).toBe(201);
  const pair = await reg.json();
  const token = pair.access_token as string;
  const auth = { Authorization: `Bearer ${token}` };
  const cat = await (await request.post(`${API}/menu/categories`, { headers: auth, data: { name: "Mains" } })).json();
  const names = ["Zebra Cola", "Aata Roti", "Momos"] as const;
  const items: Record<string, { id: string }> = {};
  for (const name of names) {
    const r = await request.post(`${API}/menu/items`, { headers: auth, data: { category_id: cat.id, name, price: "50.00" } });
    expect(r.status(), await r.text()).toBe(201);
    items[name] = await r.json();
  }
  rememberPair(token, pair.refresh_token);
  return { token, refresh: pair.refresh_token as string, auth, items };
}

async function openPos(page: Page, token: string, refresh: string) {
  await openAs(page, token, "/pos", refresh);
  await expect(page.getByRole("button", { name: /^Zebra Cola,/ })).toBeVisible();
}

test("a favourited item gets the lowest quick-code and sorts first", async ({ page, request }) => {
  const s = await seedThree(request);
  const patch = await request.patch(`${API}/menu/items/${s.items["Momos"].id}`, { headers: s.auth, data: { is_favorite: true } });
  expect(patch.status(), await patch.text()).toBe(200);

  await openPos(page, s.token, s.refresh);
  const grid = page.getByTestId("menu-grid");
  const cardNames = await grid.locator("h3").allTextContents();
  // Momos (favourite) first, then alphabetical among the rest.
  expect(cardNames[0]).toContain("Momos");
  expect(cardNames.indexOf(cardNames.find((n) => n.includes("Aata Roti"))!)).toBeLessThan(cardNames.indexOf(cardNames.find((n) => n.includes("Zebra Cola"))!));
});

test("typing the quick-code on the keyboard adds that dish, no click needed", async ({ page, request }) => {
  const s = await seedThree(request);
  await request.patch(`${API}/menu/items/${s.items["Momos"].id}`, { headers: s.auth, data: { is_favorite: true } });
  await openPos(page, s.token, s.refresh);

  // Momos is favourited -> code "01". Click away from any field first so the digits go to the page, not an input.
  await page.locator("body").click({ position: { x: 5, y: 5 } });
  await page.keyboard.press("0");
  await page.keyboard.press("1");
  await expect(page.getByRole("button", { name: /^Momos,.*1 in order/ })).toBeVisible();
});

test("digits typed into the search box never add a dish by mistake", async ({ page, request }) => {
  const s = await seedThree(request);
  await request.patch(`${API}/menu/items/${s.items["Momos"].id}`, { headers: s.auth, data: { is_favorite: true } });
  await openPos(page, s.token, s.refresh);

  const search = page.getByRole("searchbox", { name: "Search menu" });
  await search.click();
  await search.type("01"); // Momos's own code, typed as a SEARCH query -- must not add it
  await expect(page.getByRole("button", { name: /^Momos,.*1 in order/ })).toHaveCount(0);
});

test("the owner's menu order decides the POS cards and quick-codes; the Position box in the dish form sets it", async ({ page, request }) => {
  const s = await seedThree(request);
  // owner order: Zebra Cola = 1, Momos = 2 (Aata Roti has no place: after them)
  const put = await request.put(`${API}/menu/item-order`, { headers: s.auth, data: { item_ids: [s.items["Zebra Cola"].id, s.items["Momos"].id] } });
  expect(put.status(), await put.text()).toBe(200);
  await openPos(page, s.token, s.refresh);
  const cards = await page.getByTestId("menu-grid").locator("h3").allTextContents();
  expect(cards.map((n) => n.replace(/^\d+\s*/, "")).slice(0, 3)).toEqual(["Zebra Cola", "Momos", "Aata Roti"]);
  await page.locator("body").click({ position: { x: 5, y: 5 } });
  await page.keyboard.press("0");
  await page.keyboard.press("2");
  await expect(page.getByRole("button", { name: /^Momos,.*1 in order/ })).toBeVisible(); // code 02 = second in the owner's order

  // the dish form: Aata Roti -> position 1
  await openAs(page, s.token, "/manage?tab=menu", s.refresh);
  await page.getByRole("button", { name: "Edit Aata Roti" }).first().click();
  await page.getByTestId("item-position").fill("1");
  await page.getByRole("button", { name: /^Save/ }).click();
  await expect.poll(async () => ((await (await request.get(`${API}/menu/items`, { headers: s.auth })).json()) as { name: string }[]).map((i) => i.name)).toEqual(["Aata Roti", "Zebra Cola", "Momos"]);
});
