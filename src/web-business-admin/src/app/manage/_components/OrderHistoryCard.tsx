"use client";

import { useMemo, useState } from "react";
import { Trash2 } from "lucide-react";
import { Button, Checkbox, Dialog, Input, Notice } from "@chilli/ui";
import { Card, CardHeader, toast } from "@/components/ui";
import { api, ApiError, type OrderHistoryDetail, type OrderHistoryPreview } from "@/lib/api";
import { todayIn } from "@/lib/datetime";
import { formatCurrency } from "@/lib/money";
import { useTaxConfig } from "@/lib/taxConfig";

const METHODS = [{ id: "cash", label: "Cash" }, { id: "upi", label: "UPI" }, { id: "card", label: "Card" }, { id: "other", label: "Other" }] as const;
const METHOD_NAME: Record<string, string> = Object.fromEntries(METHODS.map((m) => [m.id, m.label]));

/**
 * Manage > Order history (its own tab) (owner only; the server asks for the owner's password). Pick payment methods and dates, see what
 * it would remove, then delete. Sales reports and the monthly figures are worked out from the bills, so they fall by themselves.
 */
export function OrderHistoryCard() {
  const cfg = useTaxConfig();
  const cur = cfg?.currency ?? "";
  const today = todayIn(cfg?.timezone ?? "Asia/Kolkata");
  const [methods, setMethods] = useState<string[]>([]);
  const [from, setFrom] = useState(`${today.slice(0, 8)}01`);
  const [to, setTo] = useState(today);
  const [pv, setPv] = useState<OrderHistoryPreview | null>(null);
  const [sel, setSel] = useState<Set<string>>(new Set()); // the orders ticked in the list: only these are deleted
  const [busy, setBusy] = useState(false);
  const [ask, setAsk] = useState(false);
  const [password, setPassword] = useState("");
  const [closedToo, setClosedToo] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [open, setOpen] = useState<{ id: string; d?: OrderHistoryDetail; err?: string } | null>(null); // the order being looked at
  const view = async (id: string) => {
    setOpen({ id });
    try { const d = await api.historyOrder(id); setOpen((o) => (o?.id === id ? { id, d } : o)); }
    catch (e) { setOpen((o) => (o?.id === id ? { id, err: e instanceof ApiError ? e.message : "Could not open this order." } : o)); }
  };
  const money = (v: string) => formatCurrency(v, cur);
  const valid = methods.length > 0 && !!from && !!to && from <= to;

  const reset = () => { setPv(null); setSel(new Set()); setErr(null); };
  const picked = useMemo(() => (pv?.items ?? []).filter((i) => sel.has(i.order_id)), [pv, sel]);
  const pickedTotal = useMemo(() => picked.reduce((n, i) => n + Number(i.amount), 0), [picked]);
  const pickedClosed = picked.filter((i) => i.closed_day).length;
  const toggle = (id: string, on: boolean) => setSel((s) => { const n = new Set(s); if (on) n.add(id); else n.delete(id); return n; });
  const when = (iso: string) => new Date(iso).toLocaleString("en-IN", { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit", timeZone: cfg?.timezone ?? "Asia/Kolkata" });
  const check = async () => {
    if (!valid || busy) return;
    setBusy(true); reset();
    try { const r = await api.historyPreview({ from_date: from, to_date: to, methods }); setPv(r); setSel(new Set(r.items.map((i) => i.order_id))); }
    catch (e) { setErr(e instanceof ApiError ? e.message : "Could not check. Try again."); }
    finally { setBusy(false); }
  };
  const remove = async () => {
    if (!pv || !password || busy) return;
    setBusy(true); setErr(null);
    try {
      const r = await api.historyDelete({ from_date: from, to_date: to, methods, password, include_closed_days: closedToo, order_ids: [...sel] });
      toast.success(`${r.deleted_orders} order${r.deleted_orders === 1 ? "" : "s"} deleted`, { description: `${money(r.total)} taken out of your sales figures.` });
      setAsk(false); setPassword(""); reset(); setClosedToo(false);
    } catch (e) { setErr(e instanceof ApiError ? e.message : "Could not delete. Nothing was deleted."); }
    finally { setBusy(false); }
  };

  return (
    <Card>
      <CardHeader title="Order history" description="Delete paid orders by how they were paid and by date. Your sales and monthly figures go down by the same amount." />
      <fieldset className="mb-3">
        <legend className="mb-1 text-sm font-semibold text-fg">Paid by</legend>
        <div className="flex flex-wrap gap-x-5 gap-y-1">
          {METHODS.map((m) => (
            <Checkbox key={m.id} label={m.label} checked={methods.includes(m.id)} data-testid={`history-method-${m.id}`}
              onChange={(e) => { setMethods((cur) => e.target.checked ? [...cur, m.id] : cur.filter((x) => x !== m.id)); reset(); }} />
          ))}
        </div>
      </fieldset>
      <div className="flex flex-wrap items-end gap-3">
        <div className="w-44"><Input label="From" type="date" value={from} max={to} onChange={(e) => { setFrom(e.target.value); reset(); }} /></div>
        <div className="w-44"><Input label="To" type="date" value={to} min={from} onChange={(e) => { setTo(e.target.value); reset(); }} /></div>
        <Button type="button" variant="secondary" loading={busy && !ask} disabled={!valid} onClick={() => void check()} data-testid="history-check">Check</Button>
      </div>
      {err && !ask && <Notice tone="danger" title="Could not continue" className="mt-3">{err}</Notice>}
      {pv && (
        <div className="mt-3 space-y-2" data-testid="history-preview">
          {pv.orders === 0 ? <p className="text-sm text-fg-muted">No paid orders match this choice.</p> : (
            <>
              <p className="text-sm text-fg" data-testid="history-summary"><span className="font-semibold">{picked.length}</span> of {pv.orders} order{pv.orders === 1 ? "" : "s"} ticked · <span className="font-semibold">{money(pickedTotal.toFixed(2))}</span> would be deleted. Untick the ones you want to keep.</p>
              <div className="flex gap-2 text-sm">
                <button type="button" className="font-semibold text-primary" onClick={() => setSel(new Set(pv.items.map((i) => i.order_id)))}>Tick all</button>
                <span aria-hidden className="text-fg-subtle">·</span>
                <button type="button" className="font-semibold text-primary" onClick={() => setSel(new Set())}>Untick all</button>
              </div>
              <ul className="max-h-72 divide-y divide-border overflow-y-auto rounded-xl border border-border" aria-label="Orders that would be deleted" data-testid="history-list">
                {pv.items.map((i) => (
                  <li key={i.order_id} className="flex items-center gap-2 px-3 py-1.5">
                    <div className="min-w-0 flex-1"><Checkbox checked={sel.has(i.order_id)} onChange={(e) => toggle(i.order_id, e.target.checked)} data-testid="history-row"
                      label={`${i.where}${i.invoice ? ` · ${i.invoice}` : ""} · ${money(i.amount)}`}
                      hint={`${when(i.at)} · ${i.methods.map((m) => METHOD_NAME[m] ?? m).join(" + ")}${i.closed_day ? " · closed day" : ""}`} /></div>
                    <button type="button" className="shrink-0 text-sm font-semibold text-primary" onClick={() => void view(i.order_id)} data-testid="history-open">View</button>
                  </li>
                ))}
              </ul>
              {pv.mixed_skipped > 0 && <p className="text-sm text-fg-muted">{pv.mixed_skipped} order{pv.mixed_skipped === 1 ? " was" : "s were"} paid with another method too, so {pv.mixed_skipped === 1 ? "it stays" : "they stay"}. Choose all the methods used to delete them.</p>}
              {pv.too_many && <Notice tone="warning" title="Too many at once">Pick a shorter range (at most 5000 orders at a time).</Notice>}
              {pickedClosed > 0 && (
                <Notice tone="warning" title={`${pickedClosed} of the ticked orders are in days already closed with End of day`}>
                  Their Z report is a saved record and stays as it was. Tick the box below to delete these sales as well.
                  <div className="mt-2"><Checkbox label="Include closed days" checked={closedToo} onChange={(e) => setClosedToo(e.target.checked)} data-testid="history-include-closed" /></div>
                </Notice>
              )}
              <Button type="button" variant="danger-soft" iconStart={<Trash2 />} disabled={pv.too_many || picked.length === 0 || (pickedClosed > 0 && !closedToo)} onClick={() => { setErr(null); setAsk(true); }} data-testid="history-delete">Delete these orders…</Button>
            </>
          )}
        </div>
      )}
      <Dialog open={!!open} onOpenChange={(o) => { if (!o) setOpen(null); }} title={open?.d?.invoice ? `Bill ${open.d.invoice}` : "Bill"}
        description={open?.d ? `${open.d.where} · ${when(open.d.at)}` : undefined}
        footer={<Button type="button" variant="secondary" onClick={() => setOpen(null)}>Close</Button>}>
        {open?.err ? <p role="alert" className="pb-3 text-sm font-medium text-danger-fg">{open.err}</p> : !open?.d ? <p className="pb-3 text-sm text-fg-muted">Loading…</p> : (
          <div className="space-y-3 pb-3 text-sm" data-testid="history-detail">
            <p className="text-fg-muted">
              {open.d.customer_name || open.d.customer_phone ? <>Customer: <span className="font-semibold text-fg">{[open.d.customer_name, open.d.customer_phone].filter(Boolean).join(" · ")}</span></> : "No customer on this bill"}
              {open.d.cashier ? <> · Billed by <span className="font-semibold text-fg">{open.d.cashier}</span></> : null}
            </p>
            {open.d.note && <p className="text-fg-muted">Note: {open.d.note}</p>}
            <ul className="divide-y divide-border rounded-xl border border-border">
              {open.d.lines.map((l, k) => (
                <li key={k} className="flex justify-between gap-3 px-3 py-1.5">
                  <span className="min-w-0">{l.quantity} × {l.name}{l.note ? <span className="block text-xs text-fg-muted">{l.note}</span> : null}</span>
                  <span className="tnum shrink-0">{money(l.amount)}</span>
                </li>
              ))}
            </ul>
            <dl className="space-y-0.5">
              <div className="flex justify-between"><dt className="text-fg-muted">Items</dt><dd className="tnum">{money(open.d.subtotal)}</dd></div>
              {Number(open.d.discount) > 0 && <div className="flex justify-between"><dt className="text-fg-muted">Discount</dt><dd className="tnum">− {money(open.d.discount)}</dd></div>}
              {Number(open.d.service_charge) > 0 && <div className="flex justify-between"><dt className="text-fg-muted">Service charge</dt><dd className="tnum">{money(open.d.service_charge)}</dd></div>}
              <div className="flex justify-between"><dt className="text-fg-muted">{open.d.tax_name || "GST"}</dt><dd className="tnum">{money(open.d.tax)}</dd></div>
              <div className="flex justify-between font-semibold"><dt>Total</dt><dd className="tnum">{money(open.d.total)}</dd></div>
            </dl>
            <p className="text-fg-muted">Paid: {open.d.payments.map((x) => `${METHOD_NAME[x.method] ?? x.method} ${money(x.amount)}`).join(" + ") || "—"}</p>
          </div>
        )}
      </Dialog>
      <Dialog open={ask} onOpenChange={(o) => { if (!busy) { setAsk(o); if (!o) { setPassword(""); setErr(null); } } }} title="Delete these orders?"
        description={pv ? `${picked.length} order${picked.length === 1 ? "" : "s"}, ${money(pickedTotal.toFixed(2))}, paid by ${methods.map((m) => METHOD_NAME[m]).join(" / ")}, ${from} to ${to}. This cannot be undone.` : undefined}
        footer={<>
          <Button type="button" variant="secondary" disabled={busy} onClick={() => setAsk(false)}>Keep them</Button>
          <Button type="button" variant="danger" iconStart={<Trash2 />} loading={busy} disabled={!password} onClick={() => void remove()} data-testid="history-confirm">Delete for good</Button>
        </>}>
        <form className="space-y-3 pb-3" noValidate onSubmit={(e) => { e.preventDefault(); e.stopPropagation(); /* the Restaurant form around this card must not save too */ void remove(); }}>
          <p className="text-sm text-fg-muted">The bills, payments and kitchen tickets of these orders are removed. Stock they used is not returned: fix it with a stock count.</p>
          <Input label="Your password" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} data-testid="history-password" />
          {err && <p role="alert" className="text-sm font-medium text-danger-fg">{err}</p>}
        </form>
      </Dialog>
    </Card>
  );
}
