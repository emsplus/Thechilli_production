"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { apiRequest as request, ApiError } from "./api";

/**
 * QR guest orders for the bell (pos-service docs/TABLE_QR_ORDERING.md "Staff confirms"). `pending`: the guest's order waits for a
 * waiter / cashier to accept (then it goes to the kitchen) or reject. `auto`: it already went to the kitchen (the owner's switch is
 * off) and is only here so staff notice it until they press Seen. One poll while the tab is visible.
 */
export interface GuestOrder {
  id: string; status: "pending" | "auto"; table: string | null; guest_name: string | null; guest_phone: string | null; note: string | null;
  created_at: string; items: { name: string; quantity: number }[];
}
export const GUEST_POLL_MS = 3_000;

export const guestApi = {
  list: () => request<GuestOrder[]>("/table-qr/guest-orders"),
  accept: (id: string) => request<{ order_id: string }>(`/table-qr/guest-orders/${id}/accept`, { method: "POST" }),
  reject: (id: string, reason?: string) => request(`/table-qr/guest-orders/${id}/reject`, { method: "POST", body: JSON.stringify({ reason }) }),
  seen: (ids?: string[]) => request(`/table-qr/guest-orders/read`, { method: "POST", body: JSON.stringify({ ids: ids ?? null }) }),
};

/** "Table T4" / "Takeaway": what staff recognise the guest order by. */
export const guestLabel = (g: Pick<GuestOrder, "table">) => (g.table ? `Table ${g.table}` : "Takeaway (common QR)");
export const guestItems = (g: Pick<GuestOrder, "items">) => g.items.map((i) => `${i.quantity} × ${i.name}`).join(", ");

export function useGuestOrders(enabled: boolean, onArrived: (fresh: GuestOrder[]) => void) {
  const [list, setList] = useState<GuestOrder[]>([]);
  const known = useRef<Set<string> | null>(null);
  const cb = useRef(onArrived);
  useEffect(() => { cb.current = onArrived; });
  const refresh = useCallback(async () => {
    try {
      const next = await guestApi.list();
      const had = known.current;
      known.current = new Set(next.map((g) => g.id));
      setList(next);
      if (had) { const fresh = next.filter((g) => !had.has(g.id)); if (fresh.length) cb.current(fresh); }
    } catch (e) { if (e instanceof ApiError && (e.status === 403 || e.status === 404)) known.current = new Set(); }
  }, []);
  useEffect(() => {
    if (!enabled) return;
    void Promise.resolve().then(refresh);
    const t = setInterval(() => { if (document.visibilityState === "visible") void refresh(); }, GUEST_POLL_MS);
    const vis = () => { if (document.visibilityState === "visible") void refresh(); };
    document.addEventListener("visibilitychange", vis);
    return () => { clearInterval(t); document.removeEventListener("visibilitychange", vis); };
  }, [enabled, refresh]);
  return { list, refresh };
}

/** A guest's request from the table (clean it, water, bill, other). The admin bell gets the ones that had no waiter to go to. */
export interface GuestRequest { id: string; kind: string; label: string; note: string | null; table: string | null; created_at: string; to_waiter?: boolean }
export const requestApi = {
  list: () => request<GuestRequest[]>("/table-qr/requests"),
  done: (id: string) => request(`/table-qr/requests/${id}/done`, { method: "POST" }),
};
export function useGuestRequests(enabled: boolean, onArrived: (fresh: GuestRequest[]) => void) {
  const [list, setList] = useState<GuestRequest[]>([]);
  const known = useRef<Set<string> | null>(null);
  const cb = useRef(onArrived);
  useEffect(() => { cb.current = onArrived; });
  const refresh = useCallback(async () => {
    try {
      const next = await requestApi.list();
      const had = known.current;
      known.current = new Set(next.map((g) => g.id));
      setList(next);
      if (had) { const fresh = next.filter((g) => !had.has(g.id)); if (fresh.length) cb.current(fresh); }
    } catch (e) { if (e instanceof ApiError && (e.status === 403 || e.status === 404)) known.current = new Set(); }
  }, []);
  useEffect(() => {
    if (!enabled) return;
    void Promise.resolve().then(refresh);
    const t = setInterval(() => { if (document.visibilityState === "visible") void refresh(); }, GUEST_POLL_MS);
    return () => clearInterval(t);
  }, [enabled, refresh]);
  return { list, refresh };
}
