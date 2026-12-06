"use client";

import { useState } from "react";
import { Button, Input, Notice, Select } from "@chilli/ui";
import { useNotify } from "@/lib/useNotify";
import { aggregatorApi, AGG_PROVIDERS, type Payout } from "@/lib/aggregatorApi";
import { errText, ErrorNotice } from "./shared";

/**
 * Settlement reconciliation is a once-a-period, back-office task (match the provider's payout against what was
 * ingested): a minimal import form plus Reconcile, not a full ledger. docs: POST /settlements/import (idempotent on
 * provider + external_payout_id), POST /settlements/{id}/reconcile.
 */
export function SettlementsSection() {
  const toast = useNotify();
  const [f, setF] = useState({ provider: AGG_PROVIDERS[0] as string, external_payout_id: "", currency: "INR", period_start: "", period_end: "", gross: "", commission: "", fees: "0", net: "" });
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [payout, setPayout] = useState<Payout | null>(null);
  const up = (p: Partial<typeof f>) => setF((x) => ({ ...x, ...p }));
  const minor = (s: string) => Math.round(Number(s || "0") * 100);

  async function importIt() {
    if (!f.external_payout_id.trim() || !f.period_start || !f.period_end) { setErr("Fill in the payout id and period."); return; }
    setBusy(true); setErr(null);
    try {
      const p = await aggregatorApi.importPayout({
        provider: f.provider, external_payout_id: f.external_payout_id.trim(), currency: f.currency,
        period_start: new Date(f.period_start).toISOString(), period_end: new Date(f.period_end).toISOString(),
        gross_minor: minor(f.gross), commission_minor: minor(f.commission), fees_minor: minor(f.fees), net_minor: minor(f.net), lines: [],
      });
      setPayout(p);
      toast.success("Payout imported");
    } catch (e) { setErr(errText(e, "Could not import the payout")); } finally { setBusy(false); }
  }

  async function reconcile() {
    if (!payout) return;
    setBusy(true);
    try { setPayout(await aggregatorApi.reconcilePayout(payout.id)); toast.success("Reconciled"); }
    catch (e) { toast.error(errText(e, "Could not reconcile")); } finally { setBusy(false); }
  }

  return (
    <section aria-label="Settlements" className="max-w-2xl space-y-4">
      <Notice tone="info">A lightweight start: import one payout at a time and check it against what aggregator-service ingested. Line-level upload and a full ledger can follow once this is in daily use.</Notice>
      <ErrorNotice message={err} />
      <div className="grid gap-3 sm:grid-cols-2">
        <Select label="Provider" value={f.provider} onChange={(e) => up({ provider: e.target.value })}>
          {AGG_PROVIDERS.map((p) => <option key={p} value={p}>{p[0].toUpperCase() + p.slice(1)}</option>)}
        </Select>
        <Input label="Provider payout id" value={f.external_payout_id} onChange={(e) => up({ external_payout_id: e.target.value })} />
        <Input label="Period start" type="date" value={f.period_start} onChange={(e) => up({ period_start: e.target.value })} />
        <Input label="Period end" type="date" value={f.period_end} onChange={(e) => up({ period_end: e.target.value })} />
        <Input label="Currency" value={f.currency} maxLength={3} onChange={(e) => up({ currency: e.target.value.toUpperCase() })} />
        <Input label="Gross" inputMode="decimal" value={f.gross} onChange={(e) => up({ gross: e.target.value })} />
        <Input label="Commission" inputMode="decimal" value={f.commission} onChange={(e) => up({ commission: e.target.value })} />
        <Input label="Fees" inputMode="decimal" value={f.fees} onChange={(e) => up({ fees: e.target.value })} />
        <Input label="Net" inputMode="decimal" value={f.net} onChange={(e) => up({ net: e.target.value })} />
      </div>
      <div className="flex gap-2">
        <Button variant="primary" loading={busy} onClick={() => void importIt()}>Import payout</Button>
        {payout && <Button onClick={() => void reconcile()} loading={busy}>Reconcile</Button>}
      </div>
      {payout && (
        <div className="rounded-xl border border-border p-3 text-sm">
          <p className="font-semibold text-fg">{payout.provider} · {payout.external_payout_id} · {payout.status}</p>
          {Array.isArray(payout.discrepancies) && payout.discrepancies.length > 0 ? (
            <p className="mt-1 text-danger-fg">{payout.discrepancies.length} discrepanc{payout.discrepancies.length === 1 ? "y" : "ies"} found.</p>
          ) : <p className="mt-1 text-fg-muted">No discrepancies.</p>}
        </div>
      )}
    </section>
  );
}
