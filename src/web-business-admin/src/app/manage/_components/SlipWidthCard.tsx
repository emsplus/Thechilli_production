"use client";

import { useEffect, useState } from "react";
import { Printer } from "lucide-react";
import { Button } from "@chilli/ui";
import { Card, CardHeader, toast } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { refreshRestaurantMeta } from "@/lib/restaurantMeta";

type Width = 58 | 80;

/**
 * Fallback slip paper width. The width follows the outlet's printer by itself (Manage > Printers: 32 columns = 58 mm, 42+ = 80 mm), so
 * nothing needs setting once a printer is added. This value (PUT /restaurant `slip_width_mm`, owner only) is used only when the outlet
 * has no printer, e.g. plain browser printing.
 */
export function SlipWidthCard() {
  const [saved, setSaved] = useState<Width | null>(null);
  const [active, setActive] = useState<number | null>(null);
  const [value, setValue] = useState<Width>(80);
  const [saving, setSaving] = useState(false);
  useEffect(() => {
    void api.restaurant().then((r) => { const w: Width = r.slip_width_mm === 58 ? 58 : 80; setSaved(w); setValue(w); setActive(r.slip_width_effective_mm ?? w); }).catch(() => undefined);
  }, []);
  const save = async () => {
    if (saving || value === saved) return;
    setSaving(true);
    try {
      // PUT /restaurant replaces name / GSTIN / address, so the current profile goes along unchanged.
      const r = await api.restaurant();
      await api.updateRestaurant({ name: r.name, trn: r.trn, address: r.address ?? null, slip_width_mm: value });
      setSaved(value); refreshRestaurantMeta();
      setActive((await api.restaurant()).slip_width_effective_mm ?? value);
      toast.success(`Slips set to ${value} mm paper`);
    } catch (e) {
      toast.error(e instanceof ApiError ? e.message : "Could not save the slip width. Check your connection and try again.");
    } finally { setSaving(false); }
  };
  return (
    <Card>
      <CardHeader title="Slip paper width (no printer added)" description="With a printer added in Manage > Printers the slip width follows it automatically. This only applies when no printer is set up." />
      <div className="flex flex-wrap items-center gap-3">
        <div role="radiogroup" aria-label="Slip paper width" className="flex gap-2">
          {([80, 58] as const).map((w) => (
            <label key={w} className="flex min-h-11 cursor-pointer items-center gap-2 rounded-md border border-border px-3 py-2 text-sm">
              <input type="radio" className="size-4 accent-[var(--c-primary)]" name="slip-width" value={w} checked={value === w} data-testid={`slip-width-${w}`} onChange={() => setValue(w)} />
              {w} mm
            </label>
          ))}
        </div>
        <Button type="button" iconStart={<Printer />} loading={saving} disabled={saved === null || value === saved} onClick={() => void save()}>Save width</Button>
      </div>
      <p className="mt-3 text-sm text-fg-muted">
        Currently in use: <span className="font-semibold text-fg">{active ?? "..."} mm</span>{active !== null && active !== saved ? " (from your printer)" : ""}.
      </p>
    </Card>
  );
}
