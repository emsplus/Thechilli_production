"use client";
import { useMemo } from "react";
import { Button, Card, Table } from "@chilli/ui";
import { api } from "@/lib/api";
import type { Tenant, TenantSales } from "@/lib/api/types";
import { fmtNumber } from "@/lib/format";
import { useResource } from "@/lib/useResource";
import { InlineError, LoadingRows } from "./ui";
import { TenantLink } from "./TenantLink";

const inr = (n: number) => new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 }).format(n);
const pad = (n: number) => String(n).padStart(2, "0");
/** A local calendar day as YYYY-MM-DD (the restaurant's own day, not UTC). */
export const ymd = (d: Date) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
const daysAgo = (n: number) => { const d = new Date(); d.setDate(d.getDate() - n); return d; };

export interface Totals { orders: number; sales: number }
export interface BoardRow { tenant: Tenant; ok: boolean; today: Totals; yesterday: Totals; week: Totals }
const ZERO: Totals = { orders: 0, sales: 0 };
const add = (a: Totals, b: Totals): Totals => ({ orders: a.orders + b.orders, sales: a.sales + b.sales });

/** One sales read (the last 7 local days) gives today, yesterday and the week for a restaurant. */
export function summarise(s: TenantSales, today: string, yesterday: string): Pick<BoardRow, "today" | "yesterday" | "week"> {
  const day = (d: string): Totals => { const r = s.by_day.find((x) => x.date === d); return r ? { orders: r.bills, sales: Number(r.sales) } : ZERO; };
  return { today: day(today), yesterday: day(yesterday), week: { orders: s.bills, sales: Number(s.sales) } };
}

async function pool<T, R>(items: T[], size: number, fn: (x: T) => Promise<R>): Promise<R[]> {
  const out: R[] = new Array(items.length); let i = 0;
  await Promise.all(Array.from({ length: Math.min(size, items.length) }, async () => { while (i < items.length) { const k = i++; out[k] = await fn(items[k]); } }));
  return out;
}

/** Overview, top: what every active restaurant sold today, yesterday and over the last 7 days, live from each POS. */
export function SalesBoard() {
  const res = useResource(async () => {
    const list = await api.tenants.list({ limit: 50, status: "active" });
    const today = ymd(new Date()), yesterday = ymd(daysAgo(1)), start = ymd(daysAgo(6));
    const rows = await pool(list.items, 5, async (tenant): Promise<BoardRow> => {
      try { return { tenant, ok: true, ...summarise(await api.tenants.sales(tenant.id, { start, end: today }), today, yesterday) }; }
      catch { return { tenant, ok: false, today: ZERO, yesterday: ZERO, week: ZERO }; } // e.g. not on the POS yet: shown as "no data"
    });
    return { rows: rows.sort((a, b) => b.today.sales - a.today.sales || a.tenant.display_name.localeCompare(b.tenant.display_name)), at: new Date(), more: list.total > list.items.length };
  }, "ov-sales");

  const total = useMemo(() => {
    const ok = res.data?.rows.filter((r) => r.ok) ?? [];
    return { today: ok.reduce((t, r) => add(t, r.today), ZERO), yesterday: ok.reduce((t, r) => add(t, r.yesterday), ZERO), week: ok.reduce((t, r) => add(t, r.week), ZERO) };
  }, [res.data]);
  const stamp = res.data ? res.data.at.toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit" }) : null;

  return (
    <Card as="section" aria-labelledby="ov-sales-h" style={{ marginBottom: 16 }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
        <div>
          <h2 className="hq-card-title" id="ov-sales-h">Restaurants: orders and sales</h2>
          <p className="hq-muted" style={{ margin: 0 }}>Live from each restaurant&apos;s POS{stamp ? `. Updated ${stamp}.` : "."}</p>
        </div>
        <Button size="sm" loading={res.loading && !!res.data} onClick={res.reload}>Refresh</Button>
      </div>
      {res.loading && !res.data ? <LoadingRows rows={3} /> : null}
      <InlineError error={res.error} />
      {res.data ? (
        <>
          <div className="hq-grid" style={{ margin: "16px 0" }} data-testid="sales-totals">
            <Tile label="Today" t={total.today} />
            <Tile label="Yesterday" t={total.yesterday} />
            <Tile label="Last 7 days" t={total.week} />
          </div>
          <Table<BoardRow> caption="Orders and sales by restaurant" getKey={(r) => r.tenant.id} rows={res.data.rows} empty={<p className="hq-muted">No active restaurants yet.</p>} columns={[
            { key: "n", header: "Restaurant", render: (r) => <TenantLink id={r.tenant.id} name={r.tenant.display_name} /> },
            { key: "to", header: "Today orders", render: (r) => <Num ok={r.ok} v={fmtNumber(r.today.orders)} /> },
            { key: "ts", header: "Today sales", render: (r) => <Num ok={r.ok} v={inr(r.today.sales)} strong /> },
            { key: "yo", header: "Yesterday orders", render: (r) => <Num ok={r.ok} v={fmtNumber(r.yesterday.orders)} /> },
            { key: "ys", header: "Yesterday sales", render: (r) => <Num ok={r.ok} v={inr(r.yesterday.sales)} /> },
            { key: "wo", header: "7 days orders", render: (r) => <Num ok={r.ok} v={fmtNumber(r.week.orders)} /> },
            { key: "ws", header: "7 days sales", render: (r) => <Num ok={r.ok} v={inr(r.week.sales)} /> },
          ]} />
          {res.data.rows.some((r) => !r.ok) ? <p className="hq-muted" style={{ marginTop: 8 }}>A dash means that restaurant is not on the POS yet, or did not answer.</p> : null}
          {res.data.more ? <p className="hq-muted" style={{ marginTop: 8 }}>Showing the first 50 active restaurants.</p> : null}
        </>
      ) : null}
    </Card>
  );
}

function Tile({ label, t }: { label: string; t: Totals }) {
  return (
    <div className="hq-kpi">
      <p className="hq-kpi__l">{label}</p>
      <p className="hq-kpi__v">{inr(t.sales)}</p>
      <p className="hq-muted" style={{ margin: 0 }}>{fmtNumber(t.orders)} order{t.orders === 1 ? "" : "s"}</p>
    </div>
  );
}

function Num({ ok, v, strong }: { ok: boolean; v: string; strong?: boolean }) {
  return ok ? <span className="hq-num" style={strong ? { fontWeight: 600 } : undefined}>{v}</span> : <span className="hq-muted">–</span>;
}

/** Business page, right under the title: this restaurant's orders and sales today, yesterday and over the last 7 days. */
export function SalesStrip({ tenantRef }: { tenantRef: string }) {
  const res = useResource(async () => {
    const today = ymd(new Date()), yesterday = ymd(daysAgo(1));
    return summarise(await api.tenants.sales(tenantRef, { start: ymd(daysAgo(6)), end: today }), today, yesterday);
  }, `strip:${tenantRef}`);
  if (res.error) return null; // the Sales panel further down explains why (e.g. not on the POS yet)
  return (
    <div className="hq-grid" style={{ marginBottom: 16 }} data-testid="sales-strip" aria-label="Orders and sales">
      {res.data ? (<><Tile label="Today" t={res.data.today} /><Tile label="Yesterday" t={res.data.yesterday} /><Tile label="Last 7 days" t={res.data.week} /></>) : <LoadingRows rows={1} />}
    </div>
  );
}
