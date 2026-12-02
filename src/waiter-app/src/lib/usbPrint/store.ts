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
