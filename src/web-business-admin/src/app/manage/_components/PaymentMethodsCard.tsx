"use client";

import { useState } from "react";
import { Wallet } from "lucide-react";
import { Button } from "@chilli/ui";
import { Card, CardHeader, toast } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { useMsg } from "@/lib/i18n";
import { MSG } from "./payment-methods-messages";
import { adoptServerPaymentOff, usePaymentMethodsOff, type OffMethod } from "@/lib/paymentMethods";

/** Manage > Restaurant: which pay-sheet methods this restaurant takes (PUT /restaurant `payment_methods_off`, owner only). */
export function PaymentMethodsCard() {
  const t = useMsg(MSG);
  const off = usePaymentMethodsOff();
  const [draft, setDraft] = useState<OffMethod[] | null>(null);
  const cur = draft ?? [...off];
  const dirty = draft !== null && [...draft].sort().join() !== [...off].sort().join();
  const [saving, setSaving] = useState(false);
  const toggle = (m: OffMethod) => setDraft(cur.includes(m) ? cur.filter((x) => x !== m) : [...cur, m]);
  const save = async () => {
    if (saving || !dirty) return;
    setSaving(true);
    try {
      const r = await api.restaurant(); // PUT /restaurant replaces name / GSTIN / address, so the current profile goes along unchanged
      await api.updateRestaurant({ name: r.name, trn: r.trn, address: r.address ?? null, payment_methods_off: cur });
      adoptServerPaymentOff({ payment_methods_off: cur }); setDraft(null);
      toast.success(t("saved"));
    } catch (e) { toast.error(e instanceof ApiError ? e.message : t("fail")); } finally { setSaving(false); }
  };
  return (
    <Card>
      <CardHeader title={t("title")} description={t("desc")} />
      <div className="flex flex-wrap gap-4" data-testid="payment-methods">
        {(["card", "upi"] as const).map((m) => (
          <label key={m} className="flex cursor-pointer items-center gap-2 text-sm font-medium text-fg">
            <input type="checkbox" checked={!cur.includes(m)} onChange={() => toggle(m)} className="size-4 accent-[var(--c-primary)]" />{t(m)}
          </label>
        ))}
      </div>
      <div className="mt-3"><Button type="button" iconStart={<Wallet />} loading={saving} disabled={!dirty} onClick={() => void save()}>{t("save")}</Button></div>
    </Card>
  );
}
