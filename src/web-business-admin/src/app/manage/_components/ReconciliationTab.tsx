"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { RefreshCw, Upload } from "lucide-react";
import { Badge, type BadgeTone, Button, Input, Notice, Textarea } from "@chilli/ui";
import { Card, CardHeader, PillTabs, Skeleton, toast } from "@/components/ui";
import { ApiError } from "@/lib/api";
import {
  delta, paiseToAmount, reconciliationApi, type ReconRecord, type ReconStatus, type SettlementItemIn, type UnsettledIntent,
} from "@/lib/reconciliation";
import { useCan } from "@/lib/useRole";

const errText = (e: unknown, fallback: string) => (e instanceof ApiError ? (e.status === 0 ? "No connection. Try again when online." : e.message) : fallback);
const STATUS_TONE: Record<ReconStatus, BadgeTone> = { matched: "success", mismatched: "danger", unmatched: "warning" };
const STATUS_LABEL: Record<ReconStatus, string> = { matched: "Matched", mismatched: "Mismatched", unmatched: "Unmatched" };

/**
 * One line of the paste box: "type,provider_txn_id,amount[,fee[,tax]]" (amount/fee/tax in paise). A simple structured
 * paste instead of a CSV-file upload parser - good enough for the batches support pastes in by hand; a file-upload
 * parser (Excel/CSV from the provider's own settlement export) would be a natural follow-up.
 */
function parseItems(text: string): { items: SettlementItemIn[]; errors: string[] } {
  const items: SettlementItemIn[] = [];
  const errors: string[] = [];
  text.split("\n").map((l) => l.trim()).filter(Boolean).forEach((line, i) => {
    const row = i + 1;
    const parts = line.split(",").map((p) => p.trim());
    const [type, provider_txn_id, amountS, feeS, taxS] = parts;
    if (type !== "payment" && type !== "refund") { errors.push(`Row ${row}: type must be "payment" or "refund"`); return; }
    if (!provider_txn_id) { errors.push(`Row ${row}: provider transaction id is required`); return; }
    const amount = Number(amountS);
    if (!Number.isFinite(amount) || amount <= 0 || !Number.isInteger(amount)) { errors.push(`Row ${row}: amount must be a whole number of paise, greater than 0`); return; }
    const fee = feeS ? Number(feeS) : 0;
    const tax = taxS ? Number(taxS) : 0;
    if (!Number.isFinite(fee) || fee < 0 || !Number.isInteger(fee)) { errors.push(`Row ${row}: fee must be a whole number of paise`); return; }
    if (!Number.isFinite(tax) || tax < 0 || !Number.isInteger(tax)) { errors.push(`Row ${row}: GST must be a whole number of paise`); return; }
    items.push({ type, provider_txn_id, amount, fee, tax });
  });
  return { items, errors };
}

function ImportForm({ onImported }: { onImported: () => void }) {
  const [ref, setRef] = useState("");
  const [settledAt, setSettledAt] = useState(() => new Date().toISOString().slice(0, 16));
  const [text, setText] = useState("");
  const [saving, setSaving] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const { items, errors } = useMemo(() => parseItems(text), [text]);
  const canSubmit = ref.trim().length > 0 && !!settledAt && items.length > 0 && errors.length === 0;

  async function submit() {
    if (!canSubmit) return;
    setSaving(true); setErr(null);
    try {
      const r = await reconciliationApi.importSettlement({ provider: "razorpay", settlement_ref: ref.trim(), settled_at: new Date(settledAt).toISOString(), items });
      toast.success(r.created ? `Settlement imported: ${Object.entries(r.counts).map(([k, v]) => `${v} ${k}`).join(", ") || "0 lines"}` : "Settlement already imported (same reference) - counts refreshed");
      setRef(""); setText("");
      onImported();
    } catch (e) { setErr(errText(e, "Could not import the settlement")); } finally { setSaving(false); }
  }

  return (
    <Card>
      <CardHeader title="Import a settlement" description="Razorpay settlement batch: paste the payment / refund lines below. Up to 5,000 lines per batch." />
      <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); void submit(); }}>
        <div className="grid gap-4 sm:grid-cols-2">
          <Input label="Settlement reference" placeholder="e.g. RZPX0012345" value={ref} onChange={(e) => setRef(e.target.value)} hint="The provider's settlement UTR / reference." />
          <Input label="Settled at" type="datetime-local" value={settledAt} onChange={(e) => setSettledAt(e.target.value)} />
        </div>
        <Textarea
          label="Items"
          rows={8}
          placeholder={"payment,pay_abc123,150000,2950,531\nrefund,pay_xyz789,50000,0,0"}
          value={text}
          onChange={(e) => setText(e.target.value)}
          hint='One line per item: "type,provider_txn_id,amount,fee,gst" - type is "payment" or "refund", amounts are whole paise. fee and gst default to 0.'
          error={text && errors.length ? `${errors.slice(0, 3).join("; ")}${errors.length > 3 ? ` (+${errors.length - 3} more)` : ""}` : undefined}
        />
        {!!text && !errors.length && <p className="text-sm text-fg-muted">{items.length} line{items.length === 1 ? "" : "s"} ready to import.</p>}
        {err && <Notice tone="danger">{err}</Notice>}
        <Button type="submit" iconStart={<Upload />} loading={saving} disabled={saving || !canSubmit}>Import settlement</Button>
      </form>
    </Card>
  );
}

function RecordsTable({ records, onRematch, rematching }: { records: ReconRecord[]; onRematch: (settlementId: string) => void; rematching: string | null }) {
  const bySettlement = useMemo(() => {
    const m = new Map<string, ReconRecord[]>();
    for (const r of records) m.set(r.settlement_id, [...(m.get(r.settlement_id) ?? []), r]);
    return [...m.entries()];
  }, [records]);

  if (!records.length) return <p className="rounded-xl bg-surface-2 px-4 py-6 text-center text-sm text-fg-muted">No reconciliation records for this filter.</p>;

  return (
    <div className="space-y-6">
      {bySettlement.map(([settlementId, rows]) => (
        <div key={settlementId}>
          <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
            <div className="text-sm font-semibold text-fg">Settlement <code className="font-mono text-xs text-fg-muted">{settlementId.slice(0, 8)}</code></div>
            <Button size="sm" variant="secondary" iconStart={<RefreshCw className={rematching === settlementId ? "animate-spin" : undefined} />} loading={rematching === settlementId} onClick={() => onRematch(settlementId)}>
              Rematch
            </Button>
          </div>
          <div className="overflow-x-auto rounded-xl border border-border">
            <table className="w-full min-w-[720px] text-left text-sm">
              <thead className="bg-surface-2 text-xs font-semibold uppercase tracking-wide text-fg-muted">
                <tr>
                  <th className="px-3 py-2">Type</th>
                  <th className="px-3 py-2">Provider txn id</th>
                  <th className="px-3 py-2">Amount</th>
                  <th className="px-3 py-2">Expected</th>
                  <th className="px-3 py-2">Delta</th>
                  <th className="px-3 py-2">Fee</th>
                  <th className="px-3 py-2">GST</th>
                  <th className="px-3 py-2">Status</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => {
                  const d = delta(r);
                  const mismatched = r.status === "mismatched";
                  return (
                    <tr key={r.id} className="border-t border-border">
                      <td className="px-3 py-2 capitalize">{r.item_type}</td>
                      <td className="px-3 py-2 font-mono text-xs">{r.provider_txn_id}</td>
                      <td className="px-3 py-2">{paiseToAmount(r.amount)}</td>
                      <td className="px-3 py-2">{r.expected_amount === null ? "-" : paiseToAmount(r.expected_amount)}</td>
                      <td className={mismatched ? "px-3 py-2 font-semibold text-danger-fg" : "px-3 py-2 text-fg-muted"}>{d === null ? "-" : `${d > 0 ? "+" : ""}${paiseToAmount(d)}`}</td>
                      <td className="px-3 py-2">{paiseToAmount(r.fee)}</td>
                      <td className="px-3 py-2">{paiseToAmount(r.tax)}</td>
                      <td className="px-3 py-2"><Badge tone={STATUS_TONE[r.status]}>{STATUS_LABEL[r.status]}</Badge></td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      ))}
    </div>
  );
}

function UnsettledList({ intents }: { intents: UnsettledIntent[] }) {
  if (!intents.length) return <p className="rounded-xl bg-surface-2 px-4 py-6 text-center text-sm text-fg-muted">Every paid intent appears in a settlement.</p>;
  return (
    <div className="overflow-x-auto rounded-xl border border-border">
      <table className="w-full min-w-[640px] text-left text-sm">
        <thead className="bg-surface-2 text-xs font-semibold uppercase tracking-wide text-fg-muted">
          <tr>
            <th className="px-3 py-2">Reference</th>
            <th className="px-3 py-2">Method</th>
            <th className="px-3 py-2">Amount</th>
            <th className="px-3 py-2">Captured</th>
            <th className="px-3 py-2">Refunded</th>
            <th className="px-3 py-2">Status</th>
            <th className="px-3 py-2">Created</th>
          </tr>
        </thead>
        <tbody>
          {intents.map((i) => (
            <tr key={i.id} className="border-t border-border">
              <td className="px-3 py-2 font-mono text-xs">{i.reference}</td>
              <td className="px-3 py-2 capitalize">{i.method.replace(/_/g, " ")}</td>
              <td className="px-3 py-2">{paiseToAmount(i.amount)} {i.currency}</td>
              <td className="px-3 py-2">{paiseToAmount(i.captured_amount)}</td>
              <td className="px-3 py-2">{paiseToAmount(i.refunded_amount)}</td>
              <td className="px-3 py-2"><Badge tone="neutral">{i.status}</Badge></td>
              <td className="px-3 py-2 text-fg-muted">{new Date(i.created_at).toLocaleString()}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/**
 * Manage > Finance / Reconciliation (owner-only, permission payments.setup): settlement import and per-line match status
 * against payments-service, proxied by pos-service (app/api/v1/reconciliation.py). Distinct from the unrelated
 * "Reconciliation" in Manage > System (SystemView.tsx / GET /system/reconciliation): that one is pos-service's own
 * internal self-consistency check and is untouched by this screen.
 */
export function ReconciliationTab() {
  const { can, ready } = useCan();
  const canEdit = ready && can("payments.setup");

  const [filter, setFilter] = useState<ReconStatus | "all">("all");
  const [records, setRecords] = useState<ReconRecord[] | undefined>(undefined); // undefined = loading
  const [unsettled, setUnsettled] = useState<UnsettledIntent[] | undefined>(undefined);
  const [err, setErr] = useState<string | null>(null);
  const [rematching, setRematching] = useState<string | null>(null);

  const loadRecords = useCallback(async (status: ReconStatus | "all") => {
    try { setRecords(await reconciliationApi.records(status === "all" ? undefined : status)); setErr(null); }
    catch (e) { setErr(errText(e, "Could not load reconciliation records")); }
  }, []);
  const loadUnsettled = useCallback(async () => {
    try { setUnsettled(await reconciliationApi.unsettled()); }
    catch (e) { setErr((old) => old ?? errText(e, "Could not load unsettled payments")); }
  }, []);

  useEffect(() => { if (canEdit) { void loadRecords(filter); void loadUnsettled(); } }, [canEdit, filter, loadRecords, loadUnsettled]);

  async function rematch(settlementId: string) {
    setRematching(settlementId);
    try { await reconciliationApi.rematch(settlementId); toast.success("Rematch complete"); await loadRecords(filter); await loadUnsettled(); }
    catch (e) { toast.error(errText(e, "Could not rematch this settlement")); }
    finally { setRematching(null); }
  }

  if (!ready) return <div role="status" aria-label="Loading"><Skeleton className="h-64 rounded-2xl" /></div>;

  if (!canEdit) {
    return (
      <Notice tone="info" title="Finance / Reconciliation">
        Only the owner (or someone with &quot;Set up payment provider&quot; permission) can see settlement reconciliation.
      </Notice>
    );
  }

  return (
    <div className="space-y-6">
      <ImportForm onImported={() => { void loadRecords(filter); void loadUnsettled(); }} />

      <Card>
        <CardHeader title="Reconciliation records" description="Every settlement line matched against your payment intents; mismatched amounts are highlighted." />
        <div className="mb-4">
          <PillTabs label="Status" value={filter} onChange={(v) => setFilter(v as ReconStatus | "all")}
            options={[{ value: "all", label: "All" }, { value: "matched", label: "Matched" }, { value: "mismatched", label: "Mismatched" }, { value: "unmatched", label: "Unmatched" }]} />
        </div>
        {err && records === undefined ? (
          <Notice tone="danger" title="Reconciliation records" action={<Button size="sm" onClick={() => void loadRecords(filter)}>Retry</Button>}>{err}</Notice>
        ) : records === undefined ? (
          <div role="status" aria-label="Loading"><Skeleton className="h-48 rounded-xl" /></div>
        ) : (
          <RecordsTable records={records} onRematch={(id) => void rematch(id)} rematching={rematching} />
        )}
      </Card>

      <Card>
        <CardHeader title="Unsettled payments" description="Payments your restaurant has collected that have not yet appeared in a settlement batch." />
        {unsettled === undefined ? <div role="status" aria-label="Loading"><Skeleton className="h-48 rounded-xl" /></div> : <UnsettledList intents={unsettled} />}
      </Card>
    </div>
  );
}
