"use client";
import { useState } from "react";
import { api, ApiError } from "@/lib/api";
import { guestItems, guestLabel, useGuestOrders, useTableRequests } from "@/lib/guestOrders";
import { useOnline } from "@/lib/sync";

/** QR guest orders at the top of every screen: Accept sends it to the kitchen, Reject drops it; "Seen" clears one that already went to the kitchen. */
export function GuestRequests({ allowed }: { allowed: boolean }) {
  const { list, refresh } = useGuestOrders(allowed);
  const { list: reqs, refresh: refreshReqs } = useTableRequests(allowed);
  const online = useOnline();
  const [busy, setBusy] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  if (!allowed || (list.length === 0 && reqs.length === 0)) return null;
  async function doneReq(id: string) {
    setBusy(id); setErr(null);
    try { await api.tableRequestDone(id); } catch (e) { setErr(e instanceof ApiError ? e.message : "Could not do that. Please try again."); }
    finally { setBusy(null); void refreshReqs(); }
  }
  async function run(id: string, what: "accept" | "reject" | "seen") {
    setBusy(id); setErr(null);
    try {
      if (what === "accept") await api.acceptGuestOrder(id); else if (what === "reject") await api.rejectGuestOrder(id); else await api.guestOrdersSeen([id]);
    } catch (e) { setErr(e instanceof ApiError ? e.message : "Could not do that. Please try again."); }
    finally { setBusy(null); void refresh(); }
  }
  return (
    <section aria-label="Guest orders" data-testid="guest-requests">
      {err && <div className="banner err" role="alert">{err}</div>}
      {reqs.map((r) => (
        <div key={r.id} className="card" data-testid="table-request">
          <strong>Table {r.table ?? "?"} · {r.label}</strong>
          {r.note && <div>{r.note}</div>}
          <div className="row" style={{ gap: 8, marginTop: 8 }}>
            <button className="btn primary" disabled={busy === r.id || !online} onClick={() => void doneReq(r.id)}>Done</button>
          </div>
        </div>
      ))}
      {list.map((g) => (
        <div key={g.id} className="card" data-testid="guest-request" data-status={g.status}>
          <strong>{guestLabel(g)} · {g.status === "pending" ? "guest order waiting" : "guest order sent to the kitchen"}</strong>
          <div>{guestItems(g)}</div>
          {(g.guest_name || g.guest_phone || g.note) && <div className="small muted">{[g.guest_name, g.guest_phone, g.note].filter(Boolean).join(" · ")}</div>}
          <div className="row" style={{ gap: 8, marginTop: 8 }}>
            {g.status === "pending" ? (<>
              <button className="btn primary" disabled={busy === g.id || !online} onClick={() => void run(g.id, "accept")}>Accept, send to kitchen</button>
              <button className="btn" disabled={busy === g.id || !online} onClick={() => void run(g.id, "reject")}>Reject</button>
            </>) : <button className="btn" disabled={busy === g.id || !online} onClick={() => void run(g.id, "seen")}>Seen</button>}
          </div>
        </div>
      ))}
    </section>
  );
}
