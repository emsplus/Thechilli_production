"use client";

import { useState } from "react";
import { Badge, Button, Select, Sheet, Textarea, type BadgeTone } from "@chilli/ui";
import { DataTable, type DataColumn } from "@chilli/ui/data";
import { useNotify } from "@/lib/useNotify";
import { aggregatorApi, AGG_ACTION_NEEDS_REASON, AGG_ORDER_STATUSES, type AggOrder, type AggOrderAction } from "@/lib/aggregatorApi";
import { minorToDecimal, errText, Gate, useSection } from "./shared";

const TONE: Record<string, BadgeTone> = {
  needs_mapping: "warning", received: "info", accepted: "info", ready: "info", dispatched: "info",
  delivered: "success", rejected: "danger", cancelled: "neutral",
};

/** What each status may legally move to next (aggregator-service/app/services/orders.py transition rules, mirrored
 *  here only to decide which buttons to show; the server is the one that actually enforces it, 409 otherwise). */
const NEXT: Record<string, AggOrderAction[]> = {
  needs_mapping: [], received: ["accept", "reject"], accepted: ["ready", "cancel"], ready: ["dispatch", "cancel"],
  dispatched: ["deliver"], delivered: [], rejected: [], cancelled: [],
};
const ACTION_LABEL: Record<AggOrderAction, string> = { accept: "Accept", reject: "Reject", ready: "Mark ready", dispatch: "Dispatch", deliver: "Mark delivered", cancel: "Cancel" };

export function OrdersQueueSection() {
  const toast = useNotify();
  const [status, setStatus] = useState("");
  const { state, reload } = useSection(() => aggregatorApi.orders({ status: status || undefined }), [status]);
  const [view, setView] = useState<AggOrder | null>(null);
  const [confirm, setConfirm] = useState<{ order: AggOrder; action: AggOrderAction } | null>(null);
  const [busy, setBusy] = useState(false);

  async function act(order: AggOrder, action: AggOrderAction, reason?: string) {
    setBusy(true);
    try {
      await aggregatorApi.orderAction(order.id, action, reason);
      toast.success(`${order.provider} order ${order.external_order_id}: ${ACTION_LABEL[action].toLowerCase()}`);
      setConfirm(null); setView(null); void reload();
    } catch (e) { toast.error(errText(e, "Could not update the order")); } finally { setBusy(false); }
  }

  const columns: DataColumn<AggOrder>[] = [
    { key: "provider", header: "Provider", sortValue: (o) => o.provider, render: (o) => <span className="capitalize">{o.provider}</span> },
    { key: "ext", header: "Provider order id", sortValue: (o) => o.external_order_id, render: (o) => <button type="button" className="min-h-11 font-semibold text-primary underline-offset-2 hover:underline" onClick={() => setView(o)}>{o.external_order_id}</button> },
    { key: "status", header: "Status", sortValue: (o) => o.status, render: (o) => <Badge tone={TONE[o.status] ?? "neutral"}>{o.status.replace(/_/g, " ")}</Badge> },
    { key: "pos", header: "POS state", render: (o) => o.pos_reject_reason ? <span className="text-xs text-danger-fg">{o.pos_reject_reason}</span> : <span className="text-xs text-fg-muted">{o.pos_state ?? "—"}</span> },
    { key: "total", header: "Total", align: "end", sortValue: (o) => o.total_minor, render: (o) => <span className="tnum">{o.currency} {minorToDecimal(o.total_minor)}</span> },
    { key: "act", header: "Actions", render: (o) => (
      <span className="flex flex-wrap gap-1">
        {(NEXT[o.status] ?? []).map((a) => (
          <Button key={a} size="sm" variant={a === "cancel" || a === "reject" ? "danger-soft" : "primary"}
            onClick={() => (AGG_ACTION_NEEDS_REASON.has(a) ? setConfirm({ order: o, action: a }) : void act(o, a))}>
            {ACTION_LABEL[a]}
          </Button>
        ))}
        <Button size="sm" variant="ghost" onClick={() => setView(o)}>View</Button>
      </span>
    ) },
  ];

  return (
    <section aria-label="Orders">
      <div className="mb-3 flex flex-wrap items-end gap-3">
        <div className="w-56"><Select label="Status" value={status} onChange={(e) => setStatus(e.target.value)}>
          <option value="">All</option>
          {AGG_ORDER_STATUSES.map((s) => <option key={s} value={s}>{s.replace(/_/g, " ")}</option>)}
        </Select></div>
      </div>
      <Gate state={state} reload={() => void reload()}>
        {(rows) => (
          <DataTable caption="Aggregator orders" columns={columns} rows={rows} getKey={(o) => o.id} exportName="aggregator-orders"
            empty={<div className="py-8 text-center"><p className="font-semibold text-fg">No orders here</p><p className="mt-1 text-sm text-fg-muted">Swiggy / Zomato orders show up here once a store is mapped and verified.</p></div>} />
        )}
      </Gate>
      <OrderDetail order={view} busy={busy} onClose={() => setView(null)} onAct={(o, a) => (AGG_ACTION_NEEDS_REASON.has(a) ? setConfirm({ order: o, action: a }) : void act(o, a))} />
      <ReasonDialog state={confirm} busy={busy} onClose={() => setConfirm(null)} onConfirm={(reason) => confirm && void act(confirm.order, confirm.action, reason)} />
    </section>
  );
}

function OrderDetail({ order, busy, onClose, onAct }: { order: AggOrder | null; busy: boolean; onClose: () => void; onAct: (o: AggOrder, a: AggOrderAction) => void }) {
  return (
    <Sheet side="right" open={!!order} onOpenChange={(o) => { if (!o) onClose(); }} title={order ? `${order.provider} · ${order.external_order_id}` : "Order"}
      description={order ? `${order.status.replace(/_/g, " ")}${order.pos_order_id ? ` · POS order ${order.pos_order_id}` : ""}` : undefined}
      footer={order ? <span className="flex flex-wrap gap-2">{(NEXT[order.status] ?? []).map((a) => (
        <Button key={a} loading={busy} variant={a === "cancel" || a === "reject" ? "danger-soft" : "primary"} onClick={() => onAct(order, a)}>{ACTION_LABEL[a]}</Button>
      ))}</span> : undefined}>
      {order && (
        <div className="space-y-3">
          {order.pos_reject_reason && <p className="rounded-xl bg-danger-soft p-3 text-sm text-danger-fg">{order.pos_reject_code}: {order.pos_reject_reason}</p>}
          <ul className="divide-y divide-border rounded-xl border border-border">
            {order.items.map((i) => (
              <li key={i.line_no} className="flex items-center justify-between gap-3 px-3 py-2 text-sm">
                <div className="min-w-0">
                  <p className="truncate font-medium text-fg">{i.name}</p>
                  <p className="tnum text-xs text-fg-subtle">{i.internal_item_id ? "Mapped" : "Not mapped"} · SKU {i.external_item_id} · x{i.quantity}</p>
                </div>
                <span className="tnum shrink-0 text-fg">{order.currency} {minorToDecimal(i.unit_price_minor * i.quantity)}</span>
              </li>
            ))}
          </ul>
          <p className="tnum text-right font-semibold text-fg">Total: {order.currency} {minorToDecimal(order.total_minor)}</p>
        </div>
      )}
    </Sheet>
  );
}

function ReasonDialog({ state, busy, onClose, onConfirm }: { state: { order: AggOrder; action: AggOrderAction } | null; busy: boolean; onClose: () => void; onConfirm: (reason: string) => void }) {
  const [reason, setReason] = useState("");
  return (
    <Sheet side="right" open={!!state} onOpenChange={(o) => { if (!o && !busy) { setReason(""); onClose(); } }}
      title={state ? `${ACTION_LABEL[state.action]} this order?` : ""} description="A reason helps if the provider or the kitchen asks later."
      footer={<><Button onClick={() => { setReason(""); onClose(); }} disabled={busy}>Back</Button><Button variant="danger-soft" loading={busy} onClick={() => onConfirm(reason.trim())}>{state ? ACTION_LABEL[state.action] : "Confirm"}</Button></>}>
      <div className="pb-3"><Textarea label="Reason (optional)" rows={2} maxLength={300} value={reason} onChange={(e) => setReason(e.target.value)} /></div>
    </Sheet>
  );
}
