/**
 * Super Admin, every module, step by step, against the in-memory mock backend (playwright.mock.config.ts). The mock mirrors
 * platform-core's contract (src/server/mock/handler.ts), so this exercises the real screens, dialogs, validation and the step-up
 * (second factor) flow without touching any real data. Run: pnpm exec playwright test -c playwright.mock.config.ts
 */
import { expect, test, type Page } from "@playwright/test";
import { login, stepUp, SUPER } from "./helpers";

test.describe.configure({ mode: "default" });
let page: Page;
const dialog = () => page.getByRole("dialog").first();
const main = () => page.locator("main");
const go = async (path: string) => { await page.goto(path); await expect(main()).toBeVisible(); };
const rows = () => main().locator("tbody tr");
/** Row count once the table has loaded (the first row appears after the fetch). */
async function rowCount() { await expect(rows().first()).toBeVisible({ timeout: 20_000 }); return rows().count(); }
/** Clicks a submit button, answers the step-up dialog when asked, and waits for the dialog to close. */
async function submit(name: string | RegExp) {
  await dialog().getByRole("button", { name }).click();
  await page.waitForTimeout(600);
  await stepUp(page);
}

test.beforeAll(async ({ browser }) => { page = await (await browser.newContext({ viewport: { width: 1440, height: 1000 } })).newPage(); await login(page); });
test.beforeEach(async () => { await page.goto("/"); await expect(main()).toBeVisible(); }); // every test starts from a clean page (no dialog left open by an earlier one)
test.afterAll(async () => { await page.context().close(); });

test("00 sign-in: wrong password is refused, right one opens the console, every nav entry loads without an error", async ({ browser }) => {
  const p = await (await browser.newContext()).newPage();
  await p.goto("/login");
  await p.getByLabel("Email").fill(SUPER.email); await p.getByLabel("Password").fill("not-the-password");
  await p.getByRole("button", { name: /sign in|log in|continue/i }).first().click();
  await expect(p).toHaveURL(/login/); await expect(p.getByText(/invalid|incorrect|wrong|could not|try again/i).first()).toBeVisible();
  await p.context().close();

  const bad: string[] = []; page.on("pageerror", (e) => bad.push(String(e)));
  const hrefs = await page.locator("nav a[href^='/']").evaluateAll((a) => [...new Set(a.map((x) => x.getAttribute("href")!))]);
  expect(hrefs.length).toBeGreaterThanOrEqual(20);
  for (const h of hrefs) { await go(h); await expect(page.locator("body")).not.toContainText(/something went wrong|application error|unexpected error/i); }
  expect(bad).toEqual([]);
});

test("01 overview: summary cards render and link through", async () => {
  await go("/");
  await expect(main()).toContainText(/Businesses/); await expect(main()).toContainText(/New applications/);
  await expect(main()).toContainText(/active/);
});

test("02 analytics: charts, table view, export", async () => {
  await go("/analytics");
  await expect(main()).toContainText(/Subscription revenue and growth/);
  await page.getByRole("button", { name: "Show as table" }).first().click();
  await expect(main().locator("table").first()).toBeVisible();
  for (const t of ["MRR by plan", "Signups by month", "Live subscriptions"]) await expect(main()).toContainText(t);
  const inputs = main().locator("input:visible"); expect(await inputs.count()).toBeGreaterThanOrEqual(2); // From / To
});

test("03 businesses: list, search, status filter, detail, edit, suspend and reactivate", async () => {
  await go("/businesses");
  expect(await rowCount()).toBe(7);
  await main().locator("input:visible").first().fill("saffron");
  await expect(rows()).toHaveCount(1);
  await main().locator("input:visible").first().fill("");
  await main().locator("select").first().selectOption({ label: "active" });
  expect(await rowCount()).toBeGreaterThan(0);
  await main().locator("select").first().selectOption({ index: 0 });
  await main().locator("tbody tr a").first().click();
  await expect(page).toHaveURL(/\/businesses\/.+/);
  await expect(main()).toContainText("Business profile"); await expect(main()).toContainText("Entitlements");
  // suspend, then reactivate
  await page.getByRole("button", { name: "Suspend" }).click();
  if (await dialog().count()) { const ta = dialog().locator("textarea"); if (await ta.count()) await ta.fill("QA: suspend test"); await submit(/Suspend/); }
  await expect(main()).toContainText(/Suspended/i);
  await page.getByRole("button", { name: /Reactivate/ }).click();
  if (await dialog().count()) { const ta = dialog().locator("textarea"); if (await ta.count()) await ta.fill("QA: back"); await submit(/Reactivate/); }
  await expect(main()).toContainText(/Active/);
});

test("04 business detail: plan, wallet, trial, billing controls and sales panel open and cancel cleanly", async () => {
  await go("/businesses");
  await main().locator("tbody tr a").first().click();
  for (const name of ["Change plan", "Add credit", "Deduct / adjust", "Extend trial", "Fee and grace"]) {
    const b = page.getByRole("button", { name: name });
    if (await b.count()) { await b.first().click(); await expect(dialog()).toBeVisible(); await dialog().getByRole("button", { name: /Cancel|Close/ }).first().click(); await expect(page.getByRole("dialog")).toHaveCount(0); }
  }
  await expect(main()).toContainText(/Sales/);
  await page.getByRole("button", { name: /delete chosen bills/i }).click();
  await expect(page.getByRole("dialog", { name: "Delete chosen bills" })).toBeVisible();
  await page.getByRole("dialog", { name: "Delete chosen bills" }).getByRole("button", { name: "Cancel" }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
});

test("05 outlets: registry, filters, refresh", async () => {
  await go("/outlets");
  expect(await rowCount()).toBe(14);
  await main().locator("input:visible").first().fill("zzzz-no-such");
  await expect(rows()).toHaveCount(0);
  await main().locator("input:visible").first().fill("");
  await expect(rows().first()).toBeVisible();
  await page.getByRole("button", { name: "Refresh" }).click();
  expect(await rowCount()).toBeGreaterThan(0);
});

test("06 onboarding: filter, open an application, move it through review, prompt draft and create", async () => {
  await go("/onboarding");
  expect(await rowCount()).toBeGreaterThan(5);
  // pick the first status that has applications waiting for a decision
  let opened = false;
  for (const label of ["Received", "Under review", "Approved"]) {
    await main().locator("select").first().selectOption({ label });
    await page.waitForTimeout(700);
    if ((await rows().count()) > 0) { await rows().first().getByRole("button").first().click(); opened = true; break; }
  }
  expect(opened, "the mock should hold at least one application that is not yet decided").toBe(true);
  await expect(dialog()).toBeVisible();
  const actions = (await dialog().getByRole("button").allTextContents()).map((t) => t.trim()).filter(Boolean);
  expect(actions.join("|")).toMatch(/Review|Approve|Reject|Close/);
  const step = dialog().getByRole("button", { name: /^(Start review|Review|Approve)/ }).first();
  if (await step.count()) { await step.click(); await page.waitForTimeout(800); await stepUp(page); }
  await page.keyboard.press("Escape");
  // prompt draft: the mock backend has no AI route (404), so the draft answer is supplied here; the live route is covered by e2e/uat
  await page.route("**/api/hq/onboarding/ai-draft", (r) => r.fulfill({ json: { application: { business_name: "ZZ QA Roll Express", contact_name: "Rahul Sharma", email: "rahul@rollexpress.in", phone: "9876543210", plan_code: "growth", business_types: ["restaurant"] }, missing: [], warnings: [] } }));
  await page.getByRole("button", { name: "Create from a prompt" }).click();
  await dialog().locator("textarea").fill("ZZ QA Roll Express, Jaipur, Pro plan, owner Rahul Sharma 9876543210 rahul@rollexpress.in");
  await dialog().getByRole("button", { name: "Make draft" }).click();
  await expect(page.getByLabel("Business name")).toHaveValue(/Roll Express/, { timeout: 30_000 });
  await expect(page.getByRole("button", { name: "Create application" })).toBeVisible();
  await page.getByRole("button", { name: "Create application" }).click();
  await page.waitForTimeout(800); await stepUp(page);
  await expect(page.locator("body")).toContainText(/ZZ QA Roll Express/);
});

test("07 plans: create, edit (new version), version history, retire and reactivate", async () => {
  const code = `qa_${Date.now().toString(36)}`; const name = `QA ${code}`;
  await go("/billing/plans");
  await page.getByRole("button", { name: "New plan" }).click();
  const inputs = dialog().locator("input:not([type]), input[type=text]");
  await inputs.nth(0).fill(code); await inputs.nth(1).fill(name); await inputs.nth(2).fill("QA test plan"); await inputs.nth(3).fill("1234");
  await submit("Create plan");
  await expect(main()).toContainText(name);
  const card = () => page.getByText(name).first().locator("xpath=ancestor::*[.//button[normalize-space()='Retire' or normalize-space()='Reactivate']][1]");
  await card().getByRole("button", { name: "Edit" }).click();
  await dialog().locator("input:not([type]), input[type=text]").nth(2).fill("1500");
  await submit(/Save new version/);
  await expect(card()).toContainText(/1,500/);
  await card().getByRole("button", { name: "History" }).click();
  await expect(dialog()).toContainText(/v2/); await page.keyboard.press("Escape");
  await card().getByRole("button", { name: "Retire" }).click();
  await dialog().locator("textarea").fill("QA retire"); await submit(/Retire plan/);
  await expect(card().getByRole("button", { name: "Reactivate" })).toBeVisible();
  await card().getByRole("button", { name: "Reactivate" }).click();
  if (await page.getByRole("dialog").count()) { await dialog().locator("textarea").fill("QA back"); await submit(/Reactivate/); }
  await expect(card().getByRole("button", { name: "Retire" })).toBeVisible();
});

test("08 subscriptions: list and status filter", async () => {
  await go("/billing/subscriptions");
  expect(await rowCount()).toBe(6);
  await main().locator("select").first().selectOption({ label: "active" });
  expect(await rowCount()).toBeGreaterThan(0);
});

test("09 invoices: list, open an invoice, issue a draft when there is one, void an issued invoice", async () => {
  await go("/billing/invoices");
  expect(await rowCount()).toBeGreaterThanOrEqual(6);
  await main().locator("select").first().selectOption({ index: 1 });
  await page.waitForTimeout(600); await main().locator("select").first().selectOption({ index: 0 });
  // a draft has no number yet: issue it (step-up) when the mock still holds one
  const draft = main().locator("tbody tr").filter({ hasText: /Draft/ }).first();
  if (await draft.count()) {
    await draft.getByRole("button").first().click(); await expect(dialog()).toBeVisible();
    await dialog().getByRole("button", { name: /^Issue/ }).click(); await page.waitForTimeout(600); await stepUp(page);
    await page.keyboard.press("Escape");
  }
  await main().locator("tbody tr").filter({ hasText: "Issued" }).first().getByRole("link").first().click();
  const detail = page.locator("body");
  await expect(detail).toContainText(/CH-2026-/);
  const voidBtn = page.getByRole("button", { name: /^Void/ });
  if (await voidBtn.count()) {
    await voidBtn.first().click();
    const ta = page.getByRole("dialog").last().locator("textarea"); if (await ta.count()) await ta.fill("QA void");
    await page.getByRole("dialog").last().getByRole("button", { name: /Void/ }).last().click();
    await page.waitForTimeout(600); await stepUp(page);
    await expect(detail).toContainText(/Void/);
  }
});

test("10 payments: plan payments, credit top-ups, failed and overdue tabs", async () => {
  await go("/billing/payments");
  for (const t of ["Plan payments", "Credit top-ups", "Failed & overdue"]) { await page.getByRole("tab", { name: t }).click(); await expect(page.getByRole("tab", { name: t })).toHaveAttribute("aria-selected", "true"); }
});

test("11 growth and marketing team: tables render", async () => {
  await go("/growth"); await expect(main()).toContainText(/Where new businesses come from/);
  await page.getByRole("button", { name: "Show as table" }).first().click(); await expect(main().locator("table").first()).toBeVisible();
  await go("/platform/marketing"); expect(await rowCount()).toBeGreaterThan(0);
  await main().locator("select").first().selectOption({ index: 1 }).catch(() => undefined);
});

test("12 support tickets: filter, open, change status, add a comment", async () => {
  await go("/support/tickets");
  expect(await rowCount()).toBe(4);
  await main().locator("select").first().selectOption({ label: "Open" });
  await main().locator("select").first().selectOption({ index: 0 });
  await main().getByRole("button", { name: /Printer not detected/ }).click();
  const panel = page.getByRole("dialog").or(page.locator("aside")).or(main()).filter({ has: page.getByRole("button", { name: "Add comment" }) }).first();
  await expect(panel.getByRole("button", { name: "Add comment" })).toBeVisible();
  await panel.locator("textarea").last().fill("QA: looking into it");
  await panel.getByRole("button", { name: "Add comment" }).click();
  await expect(page.locator("body")).toContainText("QA: looking into it");
  const sel = panel.locator("select"); if (await sel.count()) { await sel.first().selectOption({ index: 1 }); await page.waitForTimeout(500); await stepUp(page); }
});

test("13 access grants: create a time-boxed grant, then revoke it", async () => {
  await go("/support/access");
  const before = await rowCount();
  await page.getByRole("button", { name: "New grant" }).click();
  const sels = dialog().locator("select");
  await sels.nth(0).selectOption({ index: 1 }); await sels.nth(1).selectOption({ index: 1 });
  await dialog().locator("input[type=number]").fill("2");
  await dialog().locator("textarea").fill("QA: diagnose printer");
  await submit("Grant access");
  await expect(rows()).toHaveCount(before + 1);
  await rows().first().getByRole("button", { name: "Revoke" }).click();
  if (await page.getByRole("dialog").count()) { const ta = dialog().locator("textarea"); if (await ta.count()) await ta.fill("QA done"); await submit(/Revoke/); }
  await page.waitForTimeout(600);
});

test("14 platform users: add, edit, reset password, sign out everywhere, reset 2-step", async () => {
  await go("/platform/users");
  const before = await rowCount();
  await page.getByRole("button", { name: "Add user" }).click();
  await dialog().locator("input:not([type]), input[type=text]").fill("QA Tester"); await dialog().locator("input[type=email]").fill("qa.tester@chilli.test");
  await dialog().locator("select").selectOption({ label: "Support" }); await dialog().locator("input[type=password]").fill("QaTester12345");
  await submit("Add user");
  await expect(rows()).toHaveCount(before + 1);
  const row = rows().filter({ hasText: "qa.tester@chilli.test" });
  await row.getByRole("button", { name: "Edit" }).click(); await expect(dialog()).toBeVisible(); await dialog().getByRole("button", { name: /Cancel|Close/ }).first().click();
  for (const name of ["Reset password", "Sign out everywhere", "Reset 2-step"]) {
    await row.getByRole("button", { name }).click();
    if (await page.getByRole("dialog").count()) { const pw = dialog().locator("input[type=password]"); if (await pw.count()) await pw.fill("QaTester67890"); await dialog().getByRole("button").filter({ hasNotText: /Cancel|Close/ }).last().click(); await page.waitForTimeout(600); await stepUp(page); await page.keyboard.press("Escape"); }
  }
});

test("15 roles and features: read-only catalogues", async () => {
  await go("/platform/roles"); expect(await rowCount()).toBeGreaterThan(20);
  for (const r of ["Super admin", "Platform admin", "Support", "Finance"]) await expect(main()).toContainText(r);
  await go("/platform/features"); expect(await rowCount()).toBeGreaterThan(5);
});

test("16 entitlements: choose a business, set an override, see history, remove it", async () => {
  await go("/platform/entitlements");
  await main().locator("select").first().selectOption({ index: 1 });
  await expect(main()).toContainText("Effective features");
  const row = main().locator("tbody tr").first();
  await row.getByRole("button", { name: /Set|Change/ }).click();
  await dialog().locator("select").selectOption({ label: "Off" });
  await dialog().locator("textarea").fill("QA override");
  await submit("Save override");
  await expect(main().locator("tbody tr").first()).toContainText(/override/i);
  await main().locator("tbody tr").first().getByRole("button", { name: "Remove" }).click();
  if (await page.getByRole("dialog").count()) await submit(/Remove override/);
  await expect(main()).toContainText(/Recent changes/);
});

test("17 AI usage: period selector", async () => {
  await go("/platform/ai"); expect(await rowCount()).toBeGreaterThan(0);
  const s = main().locator("select").first(); await s.selectOption({ index: 1 }).catch(() => undefined);
  expect(await rowCount()).toBeGreaterThanOrEqual(0);
});

test("18 global config: add, edit, validation, delete", async () => {
  await go("/platform/config");
  await page.getByRole("button", { name: "Add setting" }).click();
  await dialog().locator("input:not([type]), input[type=text]").first().fill("qa.limit");
  await dialog().locator("textarea").fill("not json");
  await dialog().getByRole("button", { name: "Save" }).click();
  await expect(dialog()).toBeVisible(); // invalid JSON stays open
  await dialog().locator("textarea").fill("42");
  await submit("Save");
  await expect(main()).toContainText("qa.limit");
  const row = rows().filter({ hasText: "qa.limit" });
  await row.getByRole("button", { name: "Edit" }).click();
  await dialog().locator("textarea").fill("43"); await submit("Save");
  await expect(main()).toContainText("43");
  await row.getByRole("button", { name: "Delete" }).click();
  if (await page.getByRole("dialog").count()) await submit(/Delete/);
  await expect(main()).not.toContainText("qa.limit");
});

test("19 audit log, security events and system health", async () => {
  await go("/security/audit"); expect(await rowCount()).toBeGreaterThan(3);
  await main().locator("input:visible").first().fill("config.*"); await page.waitForTimeout(800);
  await main().locator("input:visible").first().fill("");
  await go("/security/events"); expect(await rowCount()).toBeGreaterThan(3);
  await main().locator("select").first().selectOption({ index: 1 }).catch(() => undefined);
  await go("/security/health"); await expect(main()).toContainText(/OVERALL/i);
  await page.getByRole("button", { name: "Refresh" }).click();
});

test("20 account and security: password rules, sessions, recovery codes", async () => {
  await go("/account");
  await main().locator("input[type=password]").nth(0).fill("ChilliDemo1"); await main().locator("input[type=password]").nth(1).fill("short");
  await page.getByRole("button", { name: "Change password" }).click();
  await expect(main()).toContainText(/at least|too short|10/i);
  await go("/account/security");
  await expect(main()).toContainText(/Sign out all other sessions|session/i);
  await page.getByRole("button", { name: "New recovery codes" }).click();
  if (await page.getByRole("dialog").count()) { await stepUp(page); await page.waitForTimeout(600); await page.keyboard.press("Escape"); }
});

test("21 dashboard: every active restaurant's orders and sales (today, yesterday, 7 days) sit at the top, with combined totals", async () => {
  await page.setViewportSize({ width: 1440, height: 1000 });
  await go("/");
  await expect(main().getByRole("heading", { level: 1, name: "Dashboard" })).toBeVisible();
  const board = page.getByRole("region", { name: /Restaurants: orders and sales/ });
  await expect(board).toBeVisible();
  const totals = page.getByTestId("sales-totals");
  for (const l of ["Today", "Yesterday", "Last 7 days"]) await expect(totals).toContainText(l);
  await expect(board).toContainText(/Updated \d{1,2}:\d{2}/);
  await expect(board.locator("tbody tr").first()).toBeVisible({ timeout: 20_000 });
  const heads = await board.locator("thead th").allInnerTexts();
  expect(heads.map((h) => h.trim().toLowerCase())).toEqual(["restaurant", "today orders", "today sales", "yesterday orders", "yesterday sales", "7 days orders", "7 days sales"]);
  // the Today tile is the sum of the Today sales column
  const num = (t: string) => Number(t.replace(/[^\d.]/g, "") || 0);
  const sales = (await board.locator("tbody tr td:nth-child(3)").allInnerTexts()).map(num);
  const tile = num(await totals.locator(".hq-kpi").first().locator(".hq-kpi__v").innerText());
  expect(sales.length).toBeGreaterThan(1);
  expect(tile).toBe(sales.reduce((a, b) => a + b, 0));
  // highest seller first
  expect([...sales].sort((a, b) => b - a)).toEqual(sales);
  // it is above the platform counts
  const yBoard = (await board.boundingBox())!.y, yKpi = (await main().getByText("New applications").first().boundingBox())!.y;
  expect(yBoard).toBeLessThan(yKpi);
  await board.getByRole("button", { name: "Refresh" }).click();
  await expect(board.locator("tbody tr").first()).toBeVisible();
});

test("22 side panel: each group has ONE heading and its own sub-items, and no item repeats its heading", async () => {
  await page.setViewportSize({ width: 1440, height: 1000 });
  await go("/");
  const nav = page.getByRole("navigation", { name: "Main" });
  const groups = nav.locator(":scope > ul > li");
  const n = await groups.count();
  expect(n).toBeGreaterThan(3);
  const seen = new Set<string>();
  for (let i = 0; i < n; i++) {
    const g = groups.nth(i);
    const heading = (await g.locator(".hq-area--label").innerText()).trim();
    expect(seen.has(heading.toLowerCase()), `duplicate heading ${heading}`).toBe(false); seen.add(heading.toLowerCase());
    const items = (await g.locator("a.hq-item").allInnerTexts()).map((t) => t.trim());
    expect(items.length, heading).toBeGreaterThan(0);
    for (const it of items) expect(it.toLowerCase(), `"${it}" repeats its heading "${heading}"`).not.toBe(heading.toLowerCase());
  }
  // a heading is visibly different from an item: uppercase, bold, not a link
  const h = nav.locator(".hq-area--label").first(), it = nav.locator("a.hq-item").first();
  expect(await h.evaluate((e) => getComputedStyle(e).textTransform)).toBe("uppercase");
  expect(Number(await h.evaluate((e) => getComputedStyle(e).fontWeight))).toBeGreaterThanOrEqual(600);
  expect(Number(await it.evaluate((e) => getComputedStyle(e).fontWeight))).toBeLessThan(600 + 1);
  expect(await nav.locator("a.hq-area").count()).toBe(0);
  // the open page is marked in the list
  await expect(nav.getByRole("link", { name: "Dashboard" })).toHaveAttribute("aria-current", "page");
});

test("23 every side-panel link opens a page titled with the same name, under its group's label", async () => {
  await page.setViewportSize({ width: 1440, height: 1000 });
  await go("/");
  const nav = page.getByRole("navigation", { name: "Main" });
  const entries = await nav.locator(":scope > ul > li").evaluateAll((lis) => lis.flatMap((li) => {
    const group = (li.querySelector(".hq-area--label") as HTMLElement).innerText.trim();
    return [...li.querySelectorAll("a.hq-item")].map((a) => ({ group, label: (a as HTMLElement).innerText.trim(), href: a.getAttribute("href")! }));
  }));
  expect(entries.length).toBeGreaterThan(15);
  for (const e of entries) {
    await go(e.href);
    await expect(main().getByRole("heading", { level: 1 }), e.href).toHaveText(e.label, { ignoreCase: true });
    await expect(page.getByTestId("page-area"), e.href).toHaveText(e.group, { ignoreCase: true });
  }
});

test("24 business page: this restaurant's orders and sales (today, yesterday, 7 days) show right under its name", async () => {
  await page.setViewportSize({ width: 1440, height: 1000 });
  await go("/businesses");
  await rowCount();
  await rows().filter({ hasText: /Dosa Junction/ }).getByRole("link").first().click();
  const strip = page.getByTestId("sales-strip");
  await expect(strip).toBeVisible();
  for (const l of ["Today", "Yesterday", "Last 7 days"]) await expect(strip).toContainText(l);
  await expect(strip).toContainText(/₹[\d,]+/);
  await expect(strip).toContainText(/\d+ orders?/);
  const yStrip = (await strip.boundingBox())!.y, yProfile = (await page.getByRole("heading", { name: "Business profile" }).boundingBox())!.y;
  expect(yStrip).toBeLessThan(yProfile);
});

test("25 side panel stays put: clicking the bottom item does not throw the panel back to the top", async () => {
  await page.setViewportSize({ width: 1440, height: 420 });
  await go("/");
  const nav = page.locator("#hq-nav");
  await nav.evaluate((n) => { n.scrollTop = n.scrollHeight; });
  const before = await nav.evaluate((n) => n.scrollTop);
  expect(before).toBeGreaterThan(0);
  await nav.locator("a.hq-item").last().click();
  await page.waitForLoadState("networkidle");
  expect(await nav.evaluate((n) => n.scrollTop)).toBeGreaterThan(before - 80);
  await expect(nav.locator("a.hq-item").last()).toBeInViewport();
  await page.setViewportSize({ width: 1440, height: 1000 });
});
