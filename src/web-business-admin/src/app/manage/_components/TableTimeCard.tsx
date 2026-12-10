"use client";

import { useState } from "react";
import { Timer } from "lucide-react";
import { Button, Input } from "@chilli/ui";
import { Card, CardHeader, toast } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { refreshRestaurantMeta } from "@/lib/restaurantMeta";
import { setTableAlert, TABLE_ALERT_MAX, TABLE_ALERT_MIN, useTableAlert } from "@/lib/tableAlert";
import { formatWait } from "@/lib/ticketAge";

/**
 * Table timing: how long an order may stay open on a table before the table shows as "running long" in the counter's table picker
 * (each occupied table already shows its items and how many minutes it has been open). Stored per restaurant (PUT /restaurant
 * `table_alert_minutes`, owner only); the device copy follows the server. Lives inside the Restaurant form, so Enter saves this card.
 */
export function TableTimeCard() {
  const limit = useTableAlert();
  const [draft, setDraft] = useState<string | null>(null);
  const value = draft ?? String(limit);
  const n = Number(value);
  const valid = /^\d{1,3}$/.test(value.trim()) && n >= TABLE_ALERT_MIN && n <= TABLE_ALERT_MAX;
  const [saving, setSaving] = useState(false);
  const save = async () => {
    if (!valid || saving) return;
    setSaving(true);
    try {
      // PUT /restaurant replaces name / GSTIN / address, so the current profile goes along unchanged.
      const r = await api.restaurant();
      await api.updateRestaurant({ name: r.name, trn: r.trn, address: r.address ?? null, table_alert_minutes: n });
      setTableAlert(n); setDraft(null); refreshRestaurantMeta();
      toast.success(`Table timing set to ${formatWait(n)}`);
    } catch (e) {
      toast.error(e instanceof ApiError ? e.message : "Could not save the table timing. Check your connection and try again.");
    } finally { setSaving(false); }
  };
  return (
    <Card>
      <CardHeader title="Table timing" description="A table with an open order shows its items and how long it has been occupied. After this time it shows as running long." />
      <div className="flex flex-wrap items-end gap-3">
        <div className="w-40">
          <Input label="Running long after (minutes)" inputMode="numeric" value={value} data-testid="table-alert-minutes"
            error={valid ? undefined : `Enter ${TABLE_ALERT_MIN} to ${TABLE_ALERT_MAX} minutes`}
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); void save(); } }} />
        </div>
        <Button type="button" iconStart={<Timer />} loading={saving} disabled={!valid || n === limit} onClick={() => void save()}>Save timing</Button>
      </div>
      <p className="mt-3 text-sm text-fg-muted">Tables show as running long from <span className="font-semibold text-fg">{formatWait(limit)}</span>.</p>
    </Card>
  );
}
