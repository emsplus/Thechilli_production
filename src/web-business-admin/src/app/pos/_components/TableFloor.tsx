"use client";

import { useEffect, useState } from "react";
import { Plus, ShoppingBag } from "lucide-react";
import { Button } from "@chilli/ui";
import { cn } from "@/lib/cn";
import { formatCurrency } from "@/lib/money";
import { AREA_LABEL } from "@/lib/tableWhere";
import { useTableAlert } from "@/lib/tableAlert";
import type { DiningTable, TableStatus } from "@/lib/types";
import { tableLine, useNowMs } from "./OrderSetup";

const natural = (a: string, b: string) => a.localeCompare(b, "en", { numeric: true, sensitivity: "base" });

/**
 * Traditional counter design, first screen: every table of the restaurant, Indoor and Outdoor, with its live state. Tap a free table to
 * take an order on it (the order window opens with the table already chosen); tap a running one to open its order.
 * One table can hold several orders (two groups of friends, separate bills): right-click a running table, or tap its small "+", to start
 * a sub-order on it; the card then says "2 orders". Takeaway and delivery are not tables: "Takeaway / Delivery" opens the same order
 * window with a takeaway ticket.
 */
export function TableFloor({ tables, status, currency, drafts, onPick, onSubOrder, onTakeaway }: {
  tables: DiningTable[]; status: Map<string, TableStatus>; currency: string; /** table id -> dishes of an order that was never placed */ drafts?: Map<string, number>;
  onPick: (t: DiningTable) => void; /** a new, separate order on a table that already has one */ onSubOrder: (t: DiningTable) => void; onTakeaway: () => void;
}) {
  const nowMs = useNowMs();
  const limitMin = useTableAlert();
  const areas = (["indoor", "outdoor"] as const).filter((a) => tables.some((t) => t.area === a));
  const [menu, setMenu] = useState<{ t: DiningTable; x: number; y: number } | null>(null); // right-click menu of a running table
  useEffect(() => {
    if (!menu) return;
    const close = () => setMenu(null);
    const key = (e: KeyboardEvent) => { if (e.key === "Escape") close(); };
    window.addEventListener("click", close); window.addEventListener("scroll", close, true); window.addEventListener("keydown", key); window.addEventListener("blur", close);
    return () => { window.removeEventListener("click", close); window.removeEventListener("scroll", close, true); window.removeEventListener("keydown", key); window.removeEventListener("blur", close); };
  }, [menu]);
  const free = tables.filter((t) => { const s = status.get(t.id)?.status; return !s || s === "free"; }).length;
  return (
    <section aria-label="Tables" className="flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto rounded-2xl border border-border bg-surface p-4" data-testid="table-floor">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-fg-muted"><span className="font-semibold text-fg">{free}</span> of {tables.length} tables free · tap a table to take its order</p>
        <Button variant="secondary" iconStart={<ShoppingBag />} onClick={onTakeaway} data-testid="floor-takeaway">Takeaway / Delivery</Button>
      </div>
      {tables.length === 0 && <p className="rounded-lg bg-warning-soft px-3 py-2 text-sm text-warning-fg">No tables set up yet. Add tables in Manage, Tables, or use Takeaway / Delivery.</p>}
      {areas.map((area) => (
        <div key={area}>
          <h2 className="mb-2 text-xs font-semibold uppercase tracking-[0.06em] text-fg-subtle">{AREA_LABEL[area] ?? area}</h2>
          <div className="grid grid-cols-[repeat(auto-fill,minmax(8.5rem,1fr))] gap-3">
            {tables.filter((t) => t.area === area).sort((a, b) => natural(a.label, b.label)).map((t) => {
              const st = status.get(t.id);
              const line = tableLine(t, st, undefined, currency, nowMs, limitMin);
              const total = (st?.orders ?? []).reduce((n, o) => n + Number(o.subtotal ?? 0), 0);
              const reserved = st?.status === "reserved";
              const asked = st?.status === "bill_requested" || st?.status === "bill_printed"; // the guest wants to pay: the counter must not miss it
              const draft = drafts?.get(t.id) ?? 0;
              const ready = !line.busy && draft > 0; // dishes taken but never placed: shown so they are not forgotten
              return (
                <div key={t.id} className="relative">
                <button type="button" onClick={() => onPick(t)} onContextMenu={line.busy ? (e) => { e.preventDefault(); setMenu({ t, x: e.clientX, y: e.clientY }); } : undefined} data-table={t.label} data-busy={line.busy ? "" : undefined} title={line.title}
                  className={cn("flex min-h-24 w-full flex-col items-start justify-between rounded-2xl border-2 p-3 text-left transition-[background-color,transform] active:scale-[0.97]",
                    asked ? "border-primary bg-primary-soft/50 ring-2 ring-primary/40 hover:bg-primary-soft/70"
                      : ready ? "border-dashed border-warning bg-warning-soft/40 hover:bg-warning-soft/60"
                      : line.long ? "border-danger/60 bg-danger-soft hover:bg-danger-soft/70" : line.busy ? "border-warning/60 bg-warning-soft hover:bg-warning-soft/70"
                      : reserved ? "border-info/50 bg-surface-2 hover:bg-surface-2/70" : "border-success/40 bg-surface hover:bg-success-soft/40")}>
                  <span className="font-display text-xl font-extrabold text-fg"><span className="sr-only">Table </span>{t.label}</span>
                  <span className="w-full">
                    <span className={cn("block truncate text-xs font-semibold", asked ? "text-primary-soft-fg" : line.long ? "text-danger-fg" : line.busy ? "text-warning-fg" : "text-fg-muted")}>{ready ? `Not placed · ${draft} ${draft === 1 ? "item" : "items"}` : (st?.orders.length ?? 0) > 1 ? `${st!.orders.length} orders` : line.text}</span>
                    {line.busy && total > 0 && <span className="tnum block text-sm font-bold text-fg">{formatCurrency(total.toFixed(2), currency)}</span>}
                  </span>
                </button>
                {line.busy && (
                  <button type="button" aria-label={`New sub-order on table ${t.label}`} title="Another order on this table (separate bill)" data-testid={`sub-${t.label}`}
                    onClick={() => onSubOrder(t)}
                    className="absolute right-2 top-2 inline-flex size-7 items-center justify-center rounded-full bg-surface/80 text-fg-muted ring-1 ring-border hover:bg-surface hover:text-fg"><Plus aria-hidden className="size-4" /></button>
                )}
                </div>
              );
            })}
          </div>
        </div>
      ))}
      {menu && (
        <div role="menu" aria-label={`Table ${menu.t.label}`} className="fixed z-50 min-w-52 rounded-xl border border-border bg-surface p-1 shadow-pop" style={{ left: Math.min(menu.x, window.innerWidth - 230), top: Math.min(menu.y, window.innerHeight - 110) }}>
          <button type="button" role="menuitem" className="flex w-full items-center rounded-lg px-3 py-2 text-left text-sm font-semibold text-fg hover:bg-surface-2" onClick={() => onPick(menu.t)}>Open order</button>
          <button type="button" role="menuitem" data-testid="menu-sub-order" className="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-left text-sm font-semibold text-fg hover:bg-surface-2" onClick={() => onSubOrder(menu.t)}><Plus aria-hidden className="size-4" />New sub-order (separate bill)</button>
        </div>
      )}
    </section>
  );
}
