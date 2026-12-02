"use client";

import { useCallback, useSyncExternalStore } from "react";

/** The counter's "Non-veg only" filter (the mirror of "Veg only"; turning one on turns the other off, see MenuPanel): off by default, remembered on this device (a per-device convenience, not a setting). */
export const NON_VEG_ONLY_KEY = "pos.nonVegOnly";
const listeners = new Set<() => void>();
let memory: boolean | null = null; // this tab's choice: still works when storage is blocked (private mode)

function read(): boolean {
  if (memory !== null) return memory;
  try { return window.localStorage.getItem(NON_VEG_ONLY_KEY) === "1"; } catch { return false; }
}

function subscribe(cb: () => void) {
  listeners.add(cb);
  const onStorage = (e: StorageEvent) => { if (e.key === NON_VEG_ONLY_KEY) { memory = null; cb(); } };
  window.addEventListener("storage", onStorage);
  return () => { listeners.delete(cb); window.removeEventListener("storage", onStorage); };
}

export function useNonVegOnly(): [boolean, (on: boolean) => void] {
  const on = useSyncExternalStore(subscribe, read, () => false);
  const set = useCallback((v: boolean) => {
    memory = v;
    try { if (v) window.localStorage.setItem(NON_VEG_ONLY_KEY, "1"); else window.localStorage.removeItem(NON_VEG_ONLY_KEY); } catch { /* private mode: not remembered */ }
    listeners.forEach((l) => l());
  }, []);
  return [on, set];
}
