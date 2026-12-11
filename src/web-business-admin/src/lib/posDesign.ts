import { useSyncExternalStore } from "react";

/**
 * Counter layout (computer / laptop only): "modern" = menu beside the order panel, "traditional" = the table floor first.
 * It is a setting of the whole restaurant (Manage > Restaurant, restaurants.pos_design): every computer follows it. The restaurant's
 * value arrives with GET /restaurant and is mirrored on the device so the screen opens right even before the network answers.
 */
export type PosDesign = "modern" | "traditional";
const KEY = "pos.design.server";
const OLD_DEVICE_KEY = "pos.design"; // an earlier build kept a per-device pick here: it no longer counts
const EVT = "pos-design";

export const parsePosDesign = (v: unknown): PosDesign => (v === "traditional" ? "traditional" : "modern");
const valid = (v: unknown): v is PosDesign => v === "modern" || v === "traditional";

const get = (k: string): string | null => { try { return localStorage.getItem(k); } catch { return null; } };
const put = (k: string, v: string | null) => { try { if (v === null) localStorage.removeItem(k); else localStorage.setItem(k, v); } catch { /* storage unavailable: lasts this page only */ } };

const read = (): PosDesign => parsePosDesign(get(KEY));
const subscribe = (cb: () => void) => {
  window.addEventListener(EVT, cb);
  window.addEventListener("storage", cb);
  return () => { window.removeEventListener(EVT, cb); window.removeEventListener("storage", cb); };
};

/** The restaurant's choice (from GET /restaurant on every load, or right after the owner saves it). */
export function adoptServerPosDesign(v: unknown) {
  put(OLD_DEVICE_KEY, null);
  if (!valid(v) || get(KEY) === v) return;
  put(KEY, v);
  window.dispatchEvent(new Event(EVT));
}

export function usePosDesign(): PosDesign {
  return useSyncExternalStore(subscribe, read, () => "modern");
}
