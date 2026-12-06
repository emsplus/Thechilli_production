import { createHmac } from "node:crypto";
import { expect, type Page } from "@playwright/test";

/** Mock backend demo accounts (src/server/mock/seed.ts, stepup.ts). */
export const SUPER = { email: "super@chilli.test", password: "ChilliDemo1" };
const SECRET = "CHILLIDEMOSTEPUPKEY234567ABCDEFG";
const ALPHA = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567";
const decode = (s: string) => { let bits = ""; for (const c of s) bits += ALPHA.indexOf(c).toString(2).padStart(5, "0"); return Buffer.from(bits.match(/.{8}/g)!.map((b) => parseInt(b, 2))); };
/** A valid code for the demo authenticator (RFC 6238, same as the mock). `stepOffset` 1 = the next window (single-use codes). */
export function totp(stepOffset = 0): string {
  const buf = Buffer.alloc(8); buf.writeBigUInt64BE(BigInt(Math.floor(Date.now() / 30_000) + stepOffset));
  const mac = createHmac("sha1", decode(SECRET)).update(buf).digest(); const off = mac[mac.length - 1] & 15;
  return String((mac.readUInt32BE(off) & 0x7fffffff) % 1_000_000).padStart(6, "0");
}

export async function login(page: Page, who = SUPER) {
  await page.goto("/login");
  await page.getByLabel("Email").fill(who.email);
  await page.getByLabel("Password").fill(who.password);
  await page.getByRole("button", { name: /sign in|log in|continue/i }).first().click();
  await expect(page).not.toHaveURL(/login/, { timeout: 30_000 });
}

let lastStep = -1;
/** Answers the "Confirm with your code" step-up dialog if it appears. Codes are single-use and the mock accepts the previous, current
 *  and next 30 s window, so walk forward one window per use and wait for the clock when all three are spent. */
export async function stepUp(page: Page) {
  if (!(await page.getByText("Confirm with your code").count())) return;
  const now = () => Math.floor(Date.now() / 30_000);
  let step = Math.max(lastStep + 1, now() - 1);
  while (step > now() + 1) { await page.waitForTimeout(2_000); }
  lastStep = step;
  await page.getByLabel("6-digit code").fill(totpAtStep(step));
  await page.getByRole("button", { name: "Confirm" }).click();
}
function totpAtStep(step: number): string {
  const buf = Buffer.alloc(8); buf.writeBigUInt64BE(BigInt(step));
  const mac = createHmac("sha1", decode(SECRET)).update(buf).digest(); const off = mac[mac.length - 1] & 15;
  return String((mac.readUInt32BE(off) & 0x7fffffff) % 1_000_000).padStart(6, "0");
}
