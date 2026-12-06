"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { api, auth, type GuestOrderDto, type TableRequestDto } from "./api";

/** The waiter's view of QR guest orders: polled while the app is visible and online. A new pending one vibrates once (no sound: the app has none). */
export const GUEST_POLL_MS = 3_000;
export const guestLabel = (g: Pick<GuestOrderDto, "table">) => (g.table ? `Table ${g.table}` : "Takeaway (common QR)");
export const guestItems = (g: Pick<GuestOrderDto, "items">) => g.items.map((i) => `${i.quantity} × ${i.name}`).join(", ");

let audio: AudioContext | null = null;
/** Two short tones; browsers allow audio only after the first tap on the page, and it never throws. */
function beep() {
  try {
    audio ??= new AudioContext();
    if (audio.state === "suspended") void audio.resume();
    const t = audio.currentTime;
    [988, 1319, 988].forEach((f, i) => {
      const o = audio!.createOscillator(), g = audio!.createGain();
      o.frequency.value = f; g.gain.setValueAtTime(0.9, t + i * 0.22); g.gain.exponentialRampToValueAtTime(0.001, t + i * 0.22 + 0.2);
      o.type = "square"; o.connect(g).connect(audio!.destination); o.start(t + i * 0.22); o.stop(t + i * 0.22 + 0.21);
    });
  } catch { /* no audio: the card and the vibration still show */ }
}

export function useGuestOrders(allowed: boolean) {
  const [list, setList] = useState<GuestOrderDto[]>([]);
  const known = useRef<Set<string> | null>(null);
  const refresh = useCallback(async () => {
    if (!auth.token) return;
    try {
      const next = await api.guestOrders();
      const had = known.current;
      known.current = new Set(next.map((g) => g.id));
      setList(next);
    } catch { /* offline or forbidden: keep what is shown */ }
  }, []);
  // A waiting guest order alarms LOUD every second for the first 2 minutes, then every 3 s, until someone accepts or rejects it (app visible).
  const waiting = list.filter((g) => g.status === "pending").length;
  useEffect(() => {
    if (!waiting) return;
    const started = Date.now();
    let t: ReturnType<typeof setTimeout>;
    const ring = () => {
      if (document.visibilityState === "visible") { beep(); try { navigator.vibrate?.([200, 100, 200]); } catch { /* not supported */ } }
      t = setTimeout(ring, Date.now() - started < 120_000 ? 1000 : 3000);
    };
    ring();
    return () => clearTimeout(t);
  }, [waiting]);
  useEffect(() => {
    if (!allowed) return;
    void Promise.resolve().then(refresh);
    const t = setInterval(() => { if (document.visibilityState === "visible") void refresh(); }, GUEST_POLL_MS);
    const vis = () => { if (document.visibilityState === "visible") void refresh(); };
    document.addEventListener("visibilitychange", vis);
    return () => { clearInterval(t); document.removeEventListener("visibilitychange", vis); };
  }, [allowed, refresh]);
  return { list, refresh };
}

/** Guest requests from a table (clean it, water, bill, other): they ring like a guest order until a waiter taps Done. */
export function useTableRequests(allowed: boolean) {
  const [list, setList] = useState<TableRequestDto[]>([]);
  const refresh = useCallback(async () => {
    if (!auth.token) return;
    try { setList(await api.tableRequests()); } catch { /* offline or forbidden: keep what is shown */ }
  }, []);
  const waiting = list.length;
  useEffect(() => {
    if (!waiting) return;
    const started = Date.now();
    let t: ReturnType<typeof setTimeout>;
    const ring = () => {
      if (document.visibilityState === "visible") { beep(); try { navigator.vibrate?.([200, 100, 200]); } catch { /* not supported */ } }
      t = setTimeout(ring, Date.now() - started < 120_000 ? 1000 : 3000);
    };
    ring();
    return () => clearTimeout(t);
  }, [waiting]);
  useEffect(() => {
    if (!allowed) return;
    void Promise.resolve().then(refresh);
    const t = setInterval(() => { if (document.visibilityState === "visible") void refresh(); }, GUEST_POLL_MS);
    const vis = () => { if (document.visibilityState === "visible") void refresh(); };
    document.addEventListener("visibilitychange", vis);
    return () => { clearInterval(t); document.removeEventListener("visibilitychange", vis); };
  }, [allowed, refresh]);
  return { list, refresh };
}
