import { expect, test } from "@playwright/test";
import { API, openMenuPos, seedMenu } from "./helpers";

// QR guest orders: with "Staff confirm guest orders first" ON the order waits in the bell (Accept / Reject) and only an accept sends it
// to the kitchen; with it OFF it goes straight to the kitchen and the bell shows it until Seen.

test("guest order waits in the bell until a waiter accepts it; rejected ones never reach the kitchen", async ({ page, request }) => {
  const s = await seedMenu(request, { serviceCharge: null });
  expect((await request.put(`${API}/table-qr/settings`, { headers: s.auth, data: { ordering_enabled: true, confirm_by_staff: true } })).ok()).toBeTruthy();
  const ov = await (await request.get(`${API}/table-qr`, { headers: s.auth })).json() as { tables: { table_id: string; menu_url: string }[] };
  const tok = ov.tables.find((t) => t.table_id === s.tableId)!.menu_url.split("/m/")[1];
  const place = async () => (await request.post(`${API}/table-qr/public/order/${tok}`, { data: { guest_name: "Anita", lines: [{ item_id: s.itemId, quantity: 2 }] } }));
  const r1 = await place();
  expect(r1.status()).toBe(201);
  expect((await r1.json()).pending).toBe(true);

  await openMenuPos(page, s);
  await page.getByTestId("notification-bell").click();
  const row = page.getByTestId("guest-order").first();
  await expect(row).toContainText("waiting for you");
  await expect(row).toContainText("2 ×");
  expect(((await (await request.get(`${API}/orders`, { headers: s.auth })).json()) as unknown[]).length).toBe(0);
  await row.getByRole("button", { name: "Accept and send to kitchen" }).click();
  await expect(page.getByTestId("guest-order")).toHaveCount(0);
  const orders = (await (await request.get(`${API}/orders`, { headers: s.auth })).json()) as { status: string }[];
  expect(orders).toHaveLength(1);
  expect(orders[0].status).toBe("sent_to_kitchen");

  await place();
  await page.keyboard.press("Escape");
  await page.getByTestId("notification-bell").click();
  await expect(page.getByTestId("guest-order")).toHaveCount(1, { timeout: 15_000 });
  await page.getByTestId("guest-order").first().getByRole("button", { name: "Reject" }).click();
  await expect(page.getByTestId("guest-order")).toHaveCount(0);
  expect(((await (await request.get(`${API}/orders`, { headers: s.auth })).json()) as unknown[]).length).toBe(1);
});

test("without the switch the guest order goes straight to the kitchen and the bell shows it until Seen", async ({ page, request }) => {
  const s = await seedMenu(request, { serviceCharge: null });
  await request.put(`${API}/table-qr/settings`, { headers: s.auth, data: { ordering_enabled: true } });
  const ov = await (await request.get(`${API}/table-qr`, { headers: s.auth })).json() as { tables: { table_id: string; menu_url: string }[] };
  const tok = ov.tables.find((t) => t.table_id === s.tableId)!.menu_url.split("/m/")[1];
  expect((await request.post(`${API}/table-qr/public/order/${tok}`, { data: { lines: [{ item_id: s.itemId, quantity: 1 }] } })).status()).toBe(201);
  expect(((await (await request.get(`${API}/orders`, { headers: s.auth })).json()) as unknown[]).length).toBe(1);
  await openMenuPos(page, s);
  await page.getByTestId("notification-bell").click();
  const row = page.getByTestId("guest-order").first();
  await expect(row).toContainText("sent to the kitchen");
  await row.getByRole("button", { name: "Seen" }).click();
  await expect(page.getByTestId("guest-order")).toHaveCount(0);
});

test("owner sees the 'Staff confirm guest orders first' switch under Guests can order from the QR", async ({ page, request }) => {
  const s = await seedMenu(request, { serviceCharge: null });
  await request.put(`${API}/table-qr/settings`, { headers: s.auth, data: { ordering_enabled: true } });
  const { openAs } = await import("./helpers");
  await openAs(page, s.token, "/manage?tab=tables", s.refresh);
  await page.getByTestId("table-qr-open").click();
  const sw = page.getByLabel("Staff confirm guest orders first");
  await expect(sw).toBeVisible();
  await sw.click();
  await expect.poll(async () => ((await (await request.get(`${API}/table-qr/settings`, { headers: s.auth })).json()) as { confirm_by_staff: boolean }).confirm_by_staff).toBe(true);
});

test("the guest's phone follows the order: waiting for the staff, then accepted", async ({ page, request }) => {
  const s = await seedMenu(request, { serviceCharge: null });
  await request.put(`${API}/table-qr/settings`, { headers: s.auth, data: { ordering_enabled: true, confirm_by_staff: true } });
  const ov = await (await request.get(`${API}/table-qr`, { headers: s.auth })).json() as { tables: { table_id: string; menu_url: string }[] };
  await page.goto(ov.tables.find((t) => t.table_id === s.tableId)!.menu_url);
  await page.getByRole("button", { name: /^More /i }).first().click();
  await page.locator("#cartbtn").click();
  await page.getByRole("button", { name: "Send to the kitchen" }).click();
  const done = page.locator("#orderdone");
  await expect(done).toContainText("Waiting for the staff");
  await expect(page.locator("#track .tclock")).toContainText(/Waiting \d+:\d\d/); // a live timer, so the guest sees time moving
  await expect(page.locator("#track .steps li")).toHaveText(["Order placed", "Cooking", "Bill"]);
  await expect(page.locator("#track svg.scene-bell")).toBeVisible(); // the animated picture for this stage
  expect(await page.locator('script[src*="menu.js"]').getAttribute("src")).toMatch(/menu\.js\?v=\d+/); // a changed script is never served from an old cache
  const gid = ((await (await request.get(`${API}/table-qr/guest-orders`, { headers: s.auth })).json()) as { id: string }[])[0].id;
  expect((await request.post(`${API}/table-qr/guest-orders/${gid}/accept`, { headers: s.auth })).ok()).toBeTruthy();
  await expect(done).toContainText("Cooking now", { timeout: 15_000 });

  // the guest leaves and comes back: the order is still tracked on the page (kept on the phone), and the bill shows up once it is made
  await page.reload();
  const track = page.locator("#track");
  await expect(track).toBeVisible();
  await expect(track).toContainText("Cooking now");
  await expect(track).toContainText("1 ×");
  // Minimise never loses the order: it shrinks to a bar that stays on screen and opens again with one tap
  await track.getByRole("button", { name: "Minimise" }).click();
  await expect(track.getByRole("button", { name: /View order/ })).toBeVisible();
  await expect(track).not.toContainText("1 ×");
  await page.reload();
  await track.getByRole("button", { name: /View order/ }).isVisible().catch(() => false);
  await expect(track).toBeVisible();
  if (await track.getByRole("button", { name: /View order/ }).count()) await track.getByRole("button", { name: /View order/ }).click();
  await expect(track).toContainText("1 ×");
  const order = ((await (await request.get(`${API}/orders`, { headers: s.auth })).json()) as { id: string }[])[0];
  expect((await request.post(`${API}/orders/${order.id}/bill`, { headers: s.auth })).ok()).toBeTruthy();
  await expect(track).toContainText("Your bill is ready", { timeout: 15_000 });
  await expect(track).toContainText("To pay");
  await expect(track).toContainText("₹");
});


test("a waiting guest order keeps ringing until someone accepts or rejects it", async ({ page, request }) => {
  await page.addInitScript(() => {
    const w = window as unknown as { __tones: number; AudioContext: typeof AudioContext };
    w.__tones = 0;
    const proto = w.AudioContext.prototype;
    const orig = proto.createOscillator;
    proto.createOscillator = function (this: AudioContext) { w.__tones++; return orig.call(this); };
  });
  const s = await seedMenu(request, { serviceCharge: null });
  await request.put(`${API}/table-qr/settings`, { headers: s.auth, data: { ordering_enabled: true, confirm_by_staff: true } });
  const ov = await (await request.get(`${API}/table-qr`, { headers: s.auth })).json() as { tables: { table_id: string; menu_url: string }[] };
  const tok = ov.tables.find((t) => t.table_id === s.tableId)!.menu_url.split("/m/")[1];
  await openMenuPos(page, s);
  await page.mouse.click(5, 5); // browsers need one tap before they play sound
  await request.post(`${API}/table-qr/public/order/${tok}`, { data: { lines: [{ item_id: s.itemId, quantity: 1 }] } });
  const tones = () => page.evaluate(() => (window as unknown as { __tones: number }).__tones);
  await expect.poll(tones, { timeout: 15_000 }).toBeGreaterThanOrEqual(8); // rings every second, not just once
  const gid = ((await (await request.get(`${API}/table-qr/guest-orders`, { headers: s.auth })).json()) as { id: string }[])[0].id;
  await request.post(`${API}/table-qr/guest-orders/${gid}/reject`, { headers: s.auth, data: {} });
  await page.waitForTimeout(8000); // the bell notices within one poll (3 s)
  const after = await tones();
  await page.waitForTimeout(6000);
  expect(await tones()).toBe(after); // silent once handled
});

test("two orders from one phone: each has its own card; the slicing game runs between orders; a paid bill leaves nothing saved", async ({ page, request }) => {
  const s = await seedMenu(request, { serviceCharge: null });
  await request.put(`${API}/table-qr/settings`, { headers: s.auth, data: { ordering_enabled: true } });
  const ov = await (await request.get(`${API}/table-qr`, { headers: s.auth })).json() as { tables: { table_id: string; menu_url: string }[] };
  await page.goto(ov.tables.find((t) => t.table_id === s.tableId)!.menu_url);
  const order = async () => {
    await page.getByRole("button", { name: /^More /i }).first().click();
    await page.locator("#cartbtn").click();
    await page.getByRole("button", { name: "Send to the kitchen" }).click();
    await page.getByRole("button", { name: "Order more" }).click();
  };
  await order();
  await expect(page.locator("#track .track")).toHaveCount(1);
  await order();
  await expect(page.locator("#track .track")).toHaveCount(2); // the second order does not replace the first
  await page.reload();
  await expect(page.locator("#track .track")).toHaveCount(2);

  // games: four to pick from, 1-4 players, minimise / maximise
  const game = page.locator("#tqgame");
  await expect(game).toBeVisible();
  await expect(game.locator("[data-game]")).toHaveCount(4);
  await game.locator("[data-players='2']").click();
  await game.locator("[data-game='slice']").click();
  await expect(game.getByRole("button", { name: "Player 1: Start" })).toBeVisible();
  await game.getByRole("button", { name: "Player 1: Start" }).click();
  const canvas = game.locator("canvas");
  await expect(canvas).toBeVisible();
  const box = (await canvas.boundingBox())!;
  for (let i = 0; i < 4; i++) { await page.mouse.move(box.x + 5, box.y + 30 + i * 50); await page.mouse.down(); await page.mouse.move(box.x + box.width - 5, box.y + 30 + i * 50, { steps: 12 }); await page.mouse.up(); await page.waitForTimeout(400); }
  await game.getByRole("button", { name: "Stop" }).click();      // player 1 done -> player 2's turn
  await expect(game.getByRole("button", { name: "Player 2: Start" })).toBeVisible();
  await game.getByRole("button", { name: "Player 2: Start" }).click();
  await game.getByRole("button", { name: "Maximise games" }).click();
  await expect(game).toHaveAttribute("data-view", "full");
  expect((await game.boundingBox())!.height).toBeGreaterThan(500);
  await game.getByRole("button", { name: "Stop" }).click();
  await expect(game.getByRole("button", { name: "Play again" })).toBeVisible();
  await game.getByRole("button", { name: "Back to normal size" }).click();
  await game.getByRole("button", { name: "Minimise games" }).click();
  await expect(game.locator(".g-body")).toBeHidden();
  await game.getByRole("button", { name: "Open games" }).click();
  await expect(game.locator(".g-body")).toBeVisible();
  // match pairs: two players flip cards without errors
  await game.getByRole("button", { name: "Other games" }).click();
  await game.locator("[data-game='match']").click();
  await game.locator("[data-card='0']").click(); await game.locator("[data-card='1']").click();
  await expect(game.locator(".g-pl")).toHaveCount(2);
  await game.getByRole("button", { name: "Games", exact: true }).click();
  // dice race and tap rush start
  await game.locator("[data-game='dice']").click();
  await game.getByRole("button", { name: /Roll/ }).click();
  await game.getByRole("button", { name: "Games", exact: true }).click();
  await game.locator("[data-game='tap']").click();
  await game.getByRole("button", { name: "Player 1: Start" }).click();
  await expect(game.locator(".g-cell.lit")).toHaveCount(1);
  await game.getByRole("button", { name: "Stop" }).click();

  // bill made and paid: nothing stays saved on the phone
  const o = ((await (await request.get(`${API}/orders`, { headers: s.auth })).json()) as { id: string }[])[0];
  const bill = await (await request.post(`${API}/orders/${o.id}/bill`, { headers: s.auth })).json() as { id: string; total: string };
  await expect(page.locator("#track")).toContainText("Your bill is ready", { timeout: 15_000 });
  expect((await request.post(`${API}/bills/${bill.id}/payments`, { headers: s.auth, data: { idempotency_key: crypto.randomUUID(), method: "cash", amount: bill.total } })).ok()).toBeTruthy();
  await expect(page.locator("#track")).toContainText("Paid. Thank you!", { timeout: 15_000 });
  await page.reload();
  await expect(page.locator("#track")).toBeHidden();
  expect(await page.evaluate(() => Object.keys(localStorage).filter((k) => k.startsWith("tq.order.")).map((k) => localStorage.getItem(k)))).toEqual(["[]"]);
});

test("guest asks for the table to be cleaned: with no waiter it lands in the admin bell, Done shows on the guest's phone", async ({ page, browser, request }) => {
  const s = await seedMenu(request, { serviceCharge: null });
  const ov = await (await request.get(`${API}/table-qr`, { headers: s.auth })).json() as { tables: { table_id: string; menu_url: string }[] };
  const url = ov.tables.find((t) => t.table_id === s.tableId)!.menu_url;
  const guest = await (await browser.newContext()).newPage();
  await guest.goto(url);
  const box = guest.locator("#callstaff");
  await expect(box).toBeVisible();
  await box.getByRole("button", { name: /Clean table/ }).click();
  await expect(box).toContainText("Request sent");
  await openMenuPos(page, s);
  await page.getByTestId("notification-bell").click();
  const row = page.getByTestId("guest-request").first();
  await expect(row).toContainText("Clean the table", { timeout: 15_000 });
  await row.getByRole("button", { name: "Done" }).click();
  await expect(page.getByTestId("guest-request")).toHaveCount(0);
  await expect(box).toContainText("Done", { timeout: 15_000 });
});
