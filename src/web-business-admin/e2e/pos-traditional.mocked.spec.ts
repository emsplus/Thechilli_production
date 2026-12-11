import { expect, test, type Page, type Route } from "@playwright/test";
import { signIn } from "./helpers";

// Traditional counter design (computer): table floor first -> tap a table -> order window with the table chosen -> Place order -> kitchen
// ticket (automatic with a kitchen printer on auto, else the "Send to kitchen" tap) -> back to the floor. Every API call is mocked.
const b64 = (o: unknown) => Buffer.from(JSON.stringify(o)).toString("base64url");
const fakeJwt = () => `${b64({ alg: "none" })}.${b64({ sub: "u1", rid: "r1", exp: Math.floor(Date.now() / 1000) + 3600 })}.sig`;
const ME = { id: "u1", email: "o@example.in", full_name: "Owner", role: "owner", is_active: true, restaurant_name: "Spice Garden", business_types: ["restaurant"],
  permissions: ["settings.owner", "settings.view", "orders.create", "orders.view", "bills.finalize", "payments.record"],
  capabilities: { dine_in: true, outdoor: true, takeaway: true, delivery_orders: false, tables: true, reservations: false, order_types: ["indoor", "outdoor", "takeaway"] } };
const REST = { name: "Spice Garden", trn: null, address: null, currency: "INR", timezone: "Asia/Kolkata", country: "IN", currency_symbol: "₹", prices_include_tax: false, pos_design: "traditional" };
const CATS = [{ id: "c1", name: "Mains", sort_order: 1, is_active: true }];
const MENU = [{ id: "m1", category_id: "c1", name: "Paneer Tikka", price: "250.00", is_active: true, variants: [] }];
const TABLES = [{ id: "t1", label: "T1", seats: 4, area: "indoor" }, { id: "t2", label: "T2", seats: 4, area: "indoor" }, { id: "g1", label: "G1", seats: 4, area: "outdoor" }];

async function open(page: Page, autoKot: boolean) {
  const st = { orders: [] as { id: string; table_id: string | null }[], kots: 0, bodies: [] as { table_id: string | null; allow_second_order?: boolean }[] };
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.route("**/api/v1/**", async (route: Route) => {
    const req = route.request();
    const path = new URL(req.url()).pathname.replace(/^.*\/api\/v1/, "");
    if (path === "/auth/me") return route.fulfill({ json: ME });
    if (path === "/restaurant") return route.fulfill({ json: REST });
    if (path === "/billing/tax-config") return route.fulfill({ json: { country: "IN", currency: "INR", currency_symbol: "₹", timezone: "Asia/Kolkata", prices_include_tax: false, vat_registered: false,
      tax_number_label: "GSTIN", rates: [{ code: "standard", name: "GST", rate_percent: "5" }], rules: { eat_in: "x", takeaway: {}, eat_in_order_types: [] } } });
    if (path === "/menu/items") return route.fulfill({ json: MENU });
    if (path === "/menu/categories") return route.fulfill({ json: CATS });
    if (path === "/tables") return route.fulfill({ json: TABLES });
    if (path === "/tables/status") return route.fulfill({ json: TABLES.map((t) => {
      const os = st.orders.filter((x) => x.table_id === t.id);
      return { table_id: t.id, label: t.label, seats: 4, area: t.area, status: os.length ? "occupied" : "free",
        orders: os.map((o) => ({ order_id: o.id, status: "open", subtotal: "250.00", item_count: 1, kot_sent: st.kots > 0, opened_at: new Date().toISOString(), bill_id: null })) };
    }) });
    if (path === "/print/printers/available") return route.fulfill({ json: autoKot ? [{ id: "p1", name: "Kitchen", role: "kitchen", auto_bill: false, auto_kot: true }] : [] });
    if (path === "/orders" && req.method() === "POST") {
      const b = req.postDataJSON() as { client_uuid: string; order_type: string; table_id: string | null; allow_second_order?: boolean; lines: { item_id: string; quantity: number }[] };
      st.bodies.push(b);
      if (b.table_id && !b.allow_second_order && st.orders.some((o) => o.table_id === b.table_id)) {
        return route.fulfill({ status: 409, json: { detail: "That table already has an open order", error: { code: "table_has_open_order", message: "That table already has an open order" }, code: "table_has_open_order" } });
      }
      const id = "o" + (st.orders.length + 1);
      st.orders.push({ id, table_id: b.table_id });
      return route.fulfill({ status: 201, json: { id, client_uuid: b.client_uuid, order_type: b.order_type, table_id: b.table_id, status: "open", subtotal: "250.00",
        lines: b.lines.map((l, i) => ({ id: `l${i}`, item_id: l.item_id, item_name: "Paneer Tikka", unit_price: "250.00", quantity: l.quantity, note: null })) } });
    }
    if (/^\/orders\/[^/]+\/kot$/.test(path) && req.method() === "POST") {
      st.kots += 1;
      return route.fulfill({ status: 201, json: { id: "k" + st.kots, order_id: path.split("/")[2], number: st.kots, status: "pending", payload: [], print: { status: "printed", needs_reprint: false } } });
    }
    return route.fulfill({ json: [] });
  });
  await signIn(page, fakeJwt());
  await page.goto("/pos");
  return st;
}

test("Traditional, kitchen printer off auto: floor -> table -> place -> Send to kitchen -> back on the floor", async ({ page }) => {
  await open(page, false);
  const floor = page.getByTestId("table-floor");
  await expect(floor).toBeVisible();
  await expect(floor.getByRole("heading", { name: "Indoor" })).toBeVisible();
  await expect(floor.getByRole("heading", { name: "Outdoor" })).toBeVisible();
  await floor.locator('[data-table="T1"]').click();
  await expect(floor).toBeHidden();
  await expect(page.getByTestId("back-to-tables")).toBeVisible();
  await page.getByRole("button", { name: /^Add/ }).first().click();
  await page.getByRole("button", { name: /^Place order/ }).click();
  // placed, but the kitchen has not got it: the order window stays, with the big Send to kitchen button
  const send = page.getByRole("button", { name: /Send to kitchen/ });
  await expect(send).toBeVisible();
  await expect(floor).toBeHidden();
  await send.click();
  await expect(floor).toBeVisible();
  await expect(floor.locator('[data-table="T1"]')).toHaveAttribute("data-busy", "");
});

test("Traditional, kitchen printer on auto: Place order sends the kitchen ticket and returns to the floor by itself", async ({ page }) => {
  const st = await open(page, true);
  const floor = page.getByTestId("table-floor");
  await floor.locator('[data-table="G1"]').click();
  await page.getByRole("button", { name: /^Add/ }).first().click();
  await page.getByRole("button", { name: /^Place order/ }).click();
  await expect(floor).toBeVisible({ timeout: 10_000 });
  expect(st.kots).toBe(1);
});

test("Traditional: the Tables button goes back; a table with unplaced dishes says so and reopens its draft", async ({ page }) => {
  await open(page, false);
  const floor = page.getByTestId("table-floor");
  await floor.locator('[data-table="T2"]').click();
  await page.getByRole("button", { name: /^Add/ }).first().click();
  await page.getByTestId("back-to-tables").click();
  await expect(floor).toBeVisible();
  await expect(floor.locator('[data-table="T2"]')).toContainText("Not placed");
  await floor.locator('[data-table="T2"]').click();
  await expect(floor).toBeHidden();
  await expect(page.getByText("Paneer Tikka").first()).toBeVisible();
});

test("Traditional: a second group on a running table gets its own sub-order (right-click or the + on the card), with its own bill", async ({ page }) => {
  const st = await open(page, true);
  const floor = page.getByTestId("table-floor");
  await floor.locator('[data-table="T1"]').click();
  await page.getByRole("button", { name: /^Add/ }).first().click();
  await page.getByRole("button", { name: /^Place order/ }).click();
  await expect(floor).toBeVisible({ timeout: 10_000 });
  await expect(floor.getByTestId("sub-T1")).toBeVisible();          // only a running table has the +
  await expect(floor.getByTestId("sub-T2")).toHaveCount(0);
  // right-click -> New sub-order
  await floor.locator('[data-table="T1"]').click({ button: "right" });
  await page.getByTestId("menu-sub-order").click();
  await expect(floor).toBeHidden();
  await page.getByRole("button", { name: /^Add/ }).first().click();
  await page.getByRole("button", { name: /^Place order/ }).click();
  await expect(floor).toBeVisible({ timeout: 10_000 });
  expect(st.bodies.map((b) => b.allow_second_order ?? false)).toEqual([false, true]);
  await expect(floor.locator('[data-table="T1"]')).toContainText("2 orders");
  if (process.env.SHOT_DIR) await page.screenshot({ path: `${process.env.SHOT_DIR}/floor.png` });
  // a tap on a table with two orders asks which one; the small + starts a third
  await floor.locator('[data-table="T1"]').click();
  await expect(page.getByRole("dialog")).toContainText("Table T1 has 2 orders");
  await page.getByRole("button", { name: /New sub-order/ }).click();
  await expect(floor).toBeHidden();
});
