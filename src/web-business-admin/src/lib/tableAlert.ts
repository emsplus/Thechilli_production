import { useSyncExternalStore } from "react";

/**
 * Table timing: an occupied table shows "running long" once its order has been open this many minutes.
 * Set in Manage > Restaurant > Table timing: pos-service stores it per restaurant (PUT /restaurant `table_alert_minutes`, owner only) and
 * `adoptServerTableAlert` makes the server value win on every load; the device copy is what offline starts read.
 */
export const TABLE_ALERT_MIN = 10;
export const TABLE_ALERT_MAX = 480;
export const TABLE_ALERT_DEFAULT = 60;
const KEY = "pos.tables.alertMin";
const EVT = "pos-table-alert";

/** Whole minutes within [10, 480]; anything else falls back to the default (60). */
export function parseTableAlert(v: unknown): number {
  const n = typeof v === "number" ? v : typeof v === "string" && v.trim() !== "" ? Number(v) : NaN;
  return Number.isInteger(n) && n >= TABLE_ALERT_MIN && n <= TABLE_ALERT_MAX ? n : TABLE_ALERT_DEFAULT;
}

const read = () => { try { return parseTableAlert(localStorage.getItem(KEY)); } catch { return TABLE_ALERT_DEFAULT; } };
const subscribe = (cb: () => void) => {
  window.addEventListener(EVT, cb);
  window.addEventListener("storage", cb);
  return () => { window.removeEventListener(EVT, cb); window.removeEventListener("storage", cb); };
};

export function getTableAlert(): number { return typeof window === "undefined" ? TABLE_ALERT_DEFAULT : read(); }

export function setTableAlert(min: number) {
  try { localStorage.setItem(KEY, String(parseTableAlert(min))); } catch { /* storage unavailable: lasts this page only */ }
  window.dispatchEvent(new Event(EVT));
}

export function adoptServerTableAlert(r: { table_alert_minutes?: number | null } | null | undefined) {
  const v = r?.table_alert_minutes;
  if (typeof v === "number" && parseTableAlert(v) === v && v !== getTableAlert()) setTableAlert(v);
}

export function useTableAlert(): number {
  return useSyncExternalStore(subscribe, read, () => TABLE_ALERT_DEFAULT);
}

/** Minutes since the oldest of the orders on a table was opened (null when none carries a time). */
export function minutesOpen(openedAt: (string | null | undefined)[], nowMs: number): number | null {
  const ts = openedAt.map((s) => (s ? Date.parse(s) : NaN)).filter((n) => Number.isFinite(n));
  return ts.length ? Math.max(0, Math.floor((nowMs - Math.min(...ts)) / 60_000)) : null;
}
