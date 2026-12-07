import { useSyncExternalStore } from "react";

/**
 * Pay methods a restaurant does not take (PUT /restaurant `payment_methods_off`, owner only; GET /auth/me `order_rules.payment_methods_off`
 * and GET /restaurant return it). Cash and udhaar are always there. The server value wins on every load (adoptServerPaymentOff);
 * the device copy only serves the first paint and offline starts.
 */
export type OffMethod = "card" | "upi";
const KEY = "pos.payment.off";
const EVT = "pos-payment-off";
const NONE: readonly OffMethod[] = [];

export const parseOff = (v: unknown): OffMethod[] =>
  (Array.isArray(v) ? v : typeof v === "string" ? v.split(",") : []).filter((x): x is OffMethod => x === "card" || x === "upi");

let cache: { raw: string | null; val: readonly OffMethod[] } = { raw: null, val: NONE };
const read = (): readonly OffMethod[] => {
  let raw: string | null = null;
  try { raw = localStorage.getItem(KEY); } catch { /* storage unavailable */ }
  if (raw !== cache.raw) cache = { raw, val: raw ? parseOff(raw) : NONE }; // stable reference for useSyncExternalStore
  return cache.val;
};
const subscribe = (cb: () => void) => {
  window.addEventListener(EVT, cb);
  window.addEventListener("storage", cb);
  return () => { window.removeEventListener(EVT, cb); window.removeEventListener("storage", cb); };
};

export function adoptServerPaymentOff(v: { payment_methods_off?: unknown } | null | undefined) {
  if (!v || !("payment_methods_off" in v)) return;
  const next = parseOff(v.payment_methods_off).sort().join(",");
  try { if ((localStorage.getItem(KEY) ?? "") !== next) { localStorage.setItem(KEY, next); window.dispatchEvent(new Event(EVT)); } } catch { /* ignore */ }
}

/** The methods switched off for this restaurant, live. */
export function usePaymentMethodsOff(): readonly OffMethod[] {
  return useSyncExternalStore(subscribe, read, () => NONE);
}
