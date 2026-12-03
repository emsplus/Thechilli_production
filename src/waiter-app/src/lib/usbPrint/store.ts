import type { HubConfig } from "./core";

const KEY = "pos.usbHub";
export function loadHub(): HubConfig | null {
  try {
    const v = JSON.parse(localStorage.getItem(KEY) ?? "null") as Partial<HubConfig> | null;
    return v && v.server && v.token && v.hubId ? { server: v.server, token: v.token, hubId: v.hubId } : null;
  } catch { return null; }
}
export function saveHub(c: HubConfig): void { try { localStorage.setItem(KEY, JSON.stringify(c)); } catch { /* storage unavailable */ } }
export function clearHub(): void { try { localStorage.removeItem(KEY); } catch { /* storage unavailable */ } }

const AUTO_KEY = "pos.usbHub.auto";
/** Printing was on when the app was last used (and the user did not press Stop): the app starts it again by itself when it opens. */
export const loadAutostart = (): boolean => { try { return localStorage.getItem(AUTO_KEY) === "1"; } catch { return false; } };
export function saveAutostart(on: boolean): void { try { if (on) localStorage.setItem(AUTO_KEY, "1"); else localStorage.removeItem(AUTO_KEY); } catch { /* storage unavailable */ } }

const SEEN_KEY = "pos.usbHub.printed";
const SEEN_MAX = 300;
/** Printed job ids, kept in localStorage (newest 300) so a reload, a Stop / Start or a killed tab never prints a requeued slip twice. */
export function persistedSeen(): { has(id: string): boolean; add(id: string): void } {
  const read = (): string[] => { try { const v = JSON.parse(localStorage.getItem(SEEN_KEY) ?? "[]"); return Array.isArray(v) ? v.filter((x) => typeof x === "string") : []; } catch { return []; } };
  let ids = new Set(read());
  return {
    has: (id) => ids.has(id) || (ids = new Set([...ids, ...read()])).has(id),
    add: (id) => { ids.add(id); const keep = [...ids].slice(-SEEN_MAX); ids = new Set(keep); try { localStorage.setItem(SEEN_KEY, JSON.stringify(keep)); } catch { /* storage unavailable: still remembered for this session */ } },
  };
}
