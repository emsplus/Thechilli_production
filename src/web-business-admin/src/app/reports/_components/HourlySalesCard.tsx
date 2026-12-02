"use client";

import { Notice, Skeleton } from "@chilli/ui";
import { Card, CardHeader } from "@/components/ui";
import { HorizontalBars, num } from "@/components/charts";
import { api } from "@/lib/api";
import { formatMoney } from "@/lib/money";
import { useInsight } from "./useInsight";
import { DataGrid } from "./parts";

/** "9 PM" / "12 AM": the hour of the day on a 12-hour clock. */
const hourName = (h: number) => `${h % 12 === 0 ? 12 : h % 12} ${h < 12 ? "AM" : "PM"}`;
const span = (h: number) => `${hourName(h)} to ${hourName((h + 1) % 24)}`;

/** Sales by the hour of the day for the reports range (restaurant-local time): where the rush is, and the average per day. */
export function HourlySalesCard({ from, to, tick }: { from: string; to: string; tick: number }) {
  const { data, error, loading } = useInsight(api.salesByHourOfDay, from, to, tick);
  const rows = (data?.hours ?? []).filter((h) => h.bills > 0);
  return (
    <Card className="mb-5" data-testid="hourly-sales">
      <CardHeader title="Sales by hour" description={data?.peak_hour != null ? `Busiest hour: ${span(data.peak_hour)} · what customers paid, by the hour of the sale` : "What customers paid, by the hour of the sale"} />
      {error && <Notice tone="danger">{error}</Notice>}
      {loading && <div role="status" aria-label="Loading sales by hour"><Skeleton className="h-48 rounded-xl" /></div>}
      {data && rows.length === 0 && <p className="py-4 text-sm text-fg-muted">No sales in this range.</p>}
      {data && rows.length > 0 && (
        <div className="grid grid-cols-1 gap-5 xl:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
          <HorizontalBars ariaLabel="Sales by hour of the day" data={rows.map((h) => ({ key: String(h.hour), label: span(h.hour), value: num(h.gross_total),
            sub: `${h.bills} bill${h.bills === 1 ? "" : "s"}${data.days > 1 ? ` · ${Number(h.avg_bills_per_day)} a day` : ""}`, valueText: formatMoney(h.gross_total) }))} />
          <DataGrid caption="Sales by hour table" getKey={(h) => String(h.hour)} rows={rows} total={{ hour: -1, bills: data.totals.bills, gross_total: data.totals.gross_total, avg_bills_per_day: 0, avg_gross_per_day: String((num(data.totals.gross_total) / data.days).toFixed(2)) }}
            cols={[
              { header: "Hour", render: (h) => (h.hour < 0 ? "Total" : span(h.hour)) },
              { header: "Bills", end: true, render: (h) => h.bills },
              { header: "Sales", end: true, render: (h) => formatMoney(h.gross_total) },
              ...(data.days > 1 ? [{ header: "Avg a day", end: true, render: (h: (typeof rows)[number]) => formatMoney(h.avg_gross_per_day) }] : []),
            ]} />
        </div>
      )}
    </Card>
  );
}
