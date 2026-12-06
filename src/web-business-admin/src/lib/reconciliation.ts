import { apiRequest as request } from "./api";

/**
 * Finance > Reconciliation (owner-only, permission payments.setup): settlement import and per-line match status against
 * payments-service, proxied by pos-service (app/api/v1/reconciliation.py -> app/services/payments_client.py, mirroring the
 * existing online-payments proxy so the tenant-bound service token is minted server-side and never reaches the browser).
 *
 * Distinct from the unrelated `reconciliation()` in lib/api.ts (GET /system/reconciliation): that one is pos-service's own
 * internal self-consistency check (lib/types.ts `Reconciliation`), not this payments-service settlement feature.
 */

export type ReconStatus = "matched" | "mismatched" | "unmatched";
export type SettlementItemType = "payment" | "refund";

export interface SettlementItemIn {
  type: SettlementItemType;
  provider_txn_id: string;
  /** Integer minor units (paise). */
  amount: number;
  fee?: number;
  tax?: number;
}
export interface SettlementIn {
  provider: "razorpay";
  settlement_ref: string;
  /** ISO datetime. */
  settled_at: string;
  items: SettlementItemIn[];
}
export interface SettlementImportResult {
  settlement_id: string;
  created: boolean;
  counts: Partial<Record<ReconStatus, number>>;
}
export interface ReconRecord {
  id: string;
  settlement_id: string;
  item_type: SettlementItemType;
  provider_txn_id: string;
  amount: number;
  fee: number;
  tax: number;
  status: ReconStatus;
  intent_id: string | null;
  expected_amount: number | null;
}
export interface UnsettledIntent {
  id: string;
  reference: string;
  method: string;
  amount: number;
  currency: string;
  status: string;
  captured_amount: number;
  refunded_amount: number;
  created_at: string;
}

export const reconciliationApi = {
  /** POST /payments/reconciliation/settlements: import a settlement batch (up to 5000 items). 201 new, 200 replay of the same settlement_ref. */
  importSettlement: (b: SettlementIn) => request<SettlementImportResult>("/payments/reconciliation/settlements", { method: "POST", body: JSON.stringify(b) }),
  /** Re-runs matching for a settlement already imported (after fixing intent data on the pos-service side). */
  rematch: (settlementId: string) => request<ReconRecord[]>(`/payments/reconciliation/settlements/${encodeURIComponent(settlementId)}/rematch`, { method: "POST" }),
  /** Per-line match records, optionally filtered by status. */
  records: (status?: ReconStatus) => request<ReconRecord[]>(`/payments/reconciliation/records${status ? `?status=${status}` : ""}`),
  /** Paid intents with no matched settlement line yet. */
  unsettled: () => request<UnsettledIntent[]>("/payments/reconciliation/unsettled"),
};

/** Integer paise -> "123.45" (exact, no float division); reused from lib/billing.ts's convention but kept local to avoid pulling in Chilli-wallet concepts. */
export function paiseToAmount(paise: number): string {
  const p = Math.trunc(paise);
  const abs = Math.abs(p);
  return `${p < 0 ? "-" : ""}${Math.floor(abs / 100)}.${String(abs % 100).padStart(2, "0")}`;
}
/** Mismatch delta (amount - expected_amount), null when there is nothing to compare (unmatched, or no expected amount). */
export function delta(r: Pick<ReconRecord, "amount" | "expected_amount">): number | null {
  return r.expected_amount === null || r.expected_amount === undefined ? null : r.amount - r.expected_amount;
}
