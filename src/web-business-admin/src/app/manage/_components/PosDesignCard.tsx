"use client";

import { useEffect, useState } from "react";
import { LayoutDashboard } from "lucide-react";
import { Button } from "@chilli/ui";
import { Card, CardHeader, toast } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { refreshRestaurantMeta } from "@/lib/restaurantMeta";
import { adoptServerPosDesign, parsePosDesign, type PosDesign } from "@/lib/posDesign";

const OPTIONS: { id: PosDesign; label: string; hint: string }[] = [
  { id: "modern", label: "Modern design", hint: "Menu on the left, the order on the right. Pick the table inside the order." },
  { id: "traditional", label: "Traditional design", hint: "The tables first (Indoor / Outdoor). Tap a table and its order opens with the table already chosen." },
];

/**
 * The counter screen computers and laptops open by default (PUT /restaurant `pos_design`, owner only), so staff do not have to
 * switch it themselves. Phones and tablets always use the modern screen. Lives inside the Restaurant form: every button is type="button".
 */
export function PosDesignCard() {
  const [saved, setSaved] = useState<PosDesign | null>(null); // the restaurant's saved default (not this device's own pick)
  useEffect(() => { void api.restaurant().then((r) => setSaved(parsePosDesign(r.pos_design))).catch(() => undefined); }, []);
  const current = saved ?? "modern";
  const [value, setValue] = useState<PosDesign | null>(null);
  const [saving, setSaving] = useState(false);
  const shown = value ?? current;
  const save = async () => {
    if (saving || shown === current) return;
    setSaving(true);
    try {
      // PUT /restaurant replaces name / GSTIN / address, so the current profile goes along unchanged.
      const r = await api.restaurant();
      await api.updateRestaurant({ name: r.name, trn: r.trn, address: r.address ?? null, pos_design: shown });
      adoptServerPosDesign(shown); setSaved(shown); setValue(null); refreshRestaurantMeta();
      toast.success(`Counter opens on the ${shown} design`);
    } catch (e) {
      toast.error(e instanceof ApiError ? e.message : "Could not save. Check your connection and try again.");
    } finally { setSaving(false); }
  };
  return (
    <Card>
      <CardHeader title="Counter screen (computer / laptop)" description="Which design every computer and laptop of this restaurant opens the counter on. It applies to all of them at once; phones and tablets always use Modern." />
      <div role="radiogroup" aria-label="Counter screen" className="grid gap-2 sm:grid-cols-2">
        {OPTIONS.map((o) => (
          <label key={o.id} className="flex cursor-pointer items-start gap-2 rounded-xl border border-border p-3 text-sm has-[:checked]:border-primary has-[:checked]:bg-primary-soft/40">
            <input type="radio" name="pos-design" className="mt-1 size-4 accent-[var(--c-primary)]" checked={shown === o.id} data-testid={`pos-design-${o.id}`} onChange={() => setValue(o.id)} />
            <span><span className="block font-semibold text-fg">{o.label}</span><span className="text-fg-muted">{o.hint}</span></span>
          </label>
        ))}
      </div>
      <div className="mt-3"><Button type="button" iconStart={<LayoutDashboard />} loading={saving} disabled={saved === null || shown === current} onClick={() => void save()}>Save</Button></div>
    </Card>
  );
}
