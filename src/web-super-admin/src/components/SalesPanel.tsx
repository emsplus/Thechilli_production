"use client";
import { useState } from "react";
import { Button, Card, Dialog, Input, Table, useToast } from "@chilli/ui";
import { api, ApiError } from "@/lib/api";
import type { TenantOrders, TenantSales } from "@/lib/api/types";
import { fmtDateTime } from "@/lib/format";
import { useCan } from "@/lib/session";
import { useResource } from "@/lib/useResource";
import { DefList, InlineError, ResourceView, TextArea } from "./ui";

const inr = (v: string) => new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 2 }).format(Number(v));
const ranges: { id: string; label: string; days: number }[] = [{ id: "7", label: "7 days", days: 7 }, { id: "30", label: "30 days", days: 30 }, { id: "90", label: "90 days", days: 90 }];
const iso = (d: Date) => d.toISOString().slice(0, 10);

/** Business page: what this restaurant sold, read live from its POS (bills, sales, best sellers), plus the audited "clean test data" action. */
export function SalesPanel({ tenantRef, tenantName }: { tenantRef: string; tenantName: string }) {
  const can = useCan();
  const toast = useToast();
  const [days, setDays] = useState("30");
  const [clean, setClean] = useState(false);
  const res = useResource(() => {
    const end = new Date(); const start = new Date(end.getTime() - (Number(days) - 1) * 86400000);
    return api.tenants.sales(tenantRef, { start: iso(start), end: iso(end) });
  }, `sales:${tenantRef}:${days}`);
  return (
    <Card as="section">
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
        <h2 className="hq-card-title">Sales</h2>
        <div style={{ display: "flex", gap: 6 }}>
          {ranges.map((r) => <Button key={r.id} size="sm" variant={days === r.id ? "primary" : "secondary"} onClick={() => setDays(r.id)}>{r.label}</Button>)}
        </div>
      </div>
      <ResourceView res={res} empty={{ title: "No data" }} isEmpty={() => false}>
        {(s: TenantSales) => (
          <>
            <DefList items={[["Bills", String(s.bills)], ["Sales", inr(s.sales)], ["Average bill", inr(s.average_bill)], ["Tax", inr(s.tax)], ["Unpaid (udhaar)", `${s.unpaid.bills} bills · ${inr(s.unpaid.amount)}`]]} />
            <h3 className="hq-h2">Best sellers</h3>
            <Table<TenantSales["top_items"][number]> caption="Best sellers" getKey={(r) => r.name} rows={s.top_items} empty={<p className="hq-muted">No sales in this period.</p>} columns={[
              { key: "n", header: "Item", render: (r) => r.name }, { key: "q", header: "Sold", render: (r) => String(r.quantity) }, { key: "a", header: "Amount", render: (r) => inr(r.amount) }]} />
            <h3 className="hq-h2">Day by day</h3>
            <Table<TenantSales["by_day"][number]> caption="Day by day" getKey={(r) => r.date} rows={s.by_day} empty={<p className="hq-muted">No sales in this period.</p>} columns={[
              { key: "d", header: "Date", render: (r) => r.date }, { key: "b", header: "Bills", render: (r) => String(r.bills) }, { key: "s", header: "Sales", render: (r) => inr(r.sales) }]} />
            <h3 className="hq-h2">Payment methods</h3>
            <Table<TenantSales["by_payment"][number]> caption="Payment methods" getKey={(r) => r.method} rows={s.by_payment} empty={<p className="hq-muted">None.</p>} columns={[
              { key: "m", header: "Method", render: (r) => r.method }, { key: "c", header: "Payments", render: (r) => String(r.payments) }, { key: "a", header: "Amount", render: (r) => inr(r.amount) }]} />
            {s.by_outlet.length > 1 ? (<>
              <h3 className="hq-h2">Outlets</h3>
              <Table<TenantSales["by_outlet"][number]> caption="Outlets" getKey={(r) => r.outlet} rows={s.by_outlet} empty={null} columns={[
                { key: "o", header: "Outlet", render: (r) => r.outlet }, { key: "b", header: "Bills", render: (r) => String(r.bills) }, { key: "s", header: "Sales", render: (r) => inr(r.sales) }]} />
            </>) : null}
          </>
        )}
      </ResourceView>
      {can("tenants.reset_data") ? (
        <p style={{ marginTop: 16 }}><Button variant="danger-soft" onClick={() => setClean(true)}>Delete chosen bills…</Button></p>
      ) : null}
      {clean ? <CleanDialog tenantRef={tenantRef} tenantName={tenantName} onClose={() => setClean(false)}
        onDone={(n) => { setClean(false); toast.show(`Deleted ${n} order(s) with their bills and payments.`, "success"); res.reload(); }} /> : null}
    </Card>
  );
}

function CleanDialog({ tenantRef, tenantName, onClose, onDone }: { tenantRef: string; tenantName: string; onClose: () => void; onDone: (orders: number) => void }) {
  const list = useResource(() => api.tenants.orders(tenantRef), `orders:${tenantRef}`);
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [name, setName] = useState("");
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError>();
  const ok = picked.size > 0 && name.trim() === tenantName.trim() && reason.trim().length >= 5;
  const toggle = (id: string) => setPicked((p) => { const n = new Set(p); if (n.has(id)) n.delete(id); else n.add(id); return n; });
  const go = async () => {
    setBusy(true); setError(undefined);
    try { const r = await api.tenants.deleteOrders(tenantRef, { order_ids: [...picked], confirm_name: name.trim(), reason: reason.trim() }); onDone(r.deleted.orders ?? picked.size); }
    catch (e) { setError(e as ApiError); } finally { setBusy(false); }
  };
  return (
    <Dialog open onOpenChange={(o) => { if (!o && !busy) onClose(); }} title="Delete chosen bills"
      description={`Tick the orders to delete from ${tenantName}. Each one is removed with its bill, payments, KOT, print jobs and, when it was the newest, its bill / KOT number. Other orders stay. Stock used by these sales is not returned. This cannot be undone: take a database backup first.`}
      footer={<><Button onClick={onClose}>Cancel</Button><Button variant="danger-soft" loading={busy} disabled={!ok} onClick={go}>{`Delete ${picked.size} order${picked.size === 1 ? "" : "s"}`}</Button></>}>
      <ResourceView res={list} empty={{ title: "No orders" }} isEmpty={(d: TenantOrders) => d.items.length === 0}>
        {(d: TenantOrders) => (
          <div style={{ maxHeight: 300, overflow: "auto", border: "1px solid var(--ch-border, #ddd)", borderRadius: 8, padding: 8 }} data-testid="order-picker">
            {d.items.map((o) => (
              <label key={o.order_id} style={{ display: "flex", gap: 8, alignItems: "flex-start", padding: "6px 0", borderBottom: "1px solid #eee", cursor: "pointer" }}>
                <input type="checkbox" checked={picked.has(o.order_id)} onChange={() => toggle(o.order_id)} />
                <span style={{ flex: 1, fontSize: 13 }}>
                  <strong>{o.bill ? o.bill.invoice : "No bill yet"}</strong> · {fmtDateTime(o.created_at)} · {o.order_type}{o.token ? ` · token ${o.token}` : ""}
                  <br /><span className="hq-muted">{o.items ?? "-"}</span>
                </span>
                <span style={{ fontSize: 13, textAlign: "right" }}>{o.bill ? inr(o.bill.total) : "-"}<br /><span className="hq-muted">{o.bill ? (Number(o.bill.paid) >= Number(o.bill.total) ? "paid" : "unpaid") : o.status}</span></span>
              </label>
            ))}
          </div>
        )}
      </ResourceView>
      <Input label={`Type the business name exactly: ${tenantName}`} value={name} onChange={(e) => setName(e.target.value)} />
      <TextArea label="Reason" value={reason} onChange={setReason} hint="Recorded in the audit log (here and on the POS)." />
      <InlineError error={error} />
    </Dialog>
  );
}
