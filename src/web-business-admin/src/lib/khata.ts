import { apiRequest as request } from "./api";

/** Udhaar / khata (pos-service docs/CREDIT_KHATA.md): a bill on credit stays unpaid, tagged with the customer who owes it. */
export interface KhataCustomer { customer_id: string; name: string | null; phone: string | null; balance: string; bills: number; oldest: string | null }
export interface KhataBill {
  bill_id: string; invoice: string; at: string; total: string; paid: string; due: string; note: string | null;
  lines: { name: string; qty: number; amount: string }[]; payments: { at: string; method: string; amount: string }[];
}
export interface KhataDay { date: string; billed: string; paid: string; bills: KhataBill[] }
export interface KhataStatement { customer: { id: string; name: string | null; phone: string | null }; balance: string; days: KhataDay[] }
export interface KhataCollected { customer_id: string; received: string; balance: string; applied: { bill_id: string; invoice: string; amount: string }[] }

export const khata = {
  /** Puts an unpaid bill on a customer's khata: an existing customer id, or name + mobile number. */
  putBill: (billId: string, b: { customer_id?: string; name?: string; phone?: string; note?: string }) =>
    request<{ bill_id: string; customer_id: string; due: string }>(`/credit/bills/${billId}`, { method: "POST", body: JSON.stringify(b) }),
  customers: () => request<KhataCustomer[]>("/credit/customers"),
  /** Adds a customer to the khata by hand (name + mobile). Listed with nothing owed until a bill is put on their udhaar. */
  addCustomer: (b: { name: string; phone: string }) => request<KhataCustomer>("/credit/customers", { method: "POST", body: JSON.stringify(b) }),
  statement: (id: string, start?: string, end?: string) => {
    const q = new URLSearchParams(); if (start) q.set("start", start); if (end) q.set("end", end);
    return request<KhataStatement>(`/credit/customers/${id}/statement${q.size ? `?${q}` : ""}`);
  },
  collect: (id: string, b: { idempotency_key: string; method: "cash" | "card" | "upi" | "other"; amount: string }) =>
    request<KhataCollected>(`/credit/customers/${id}/collect`, { method: "POST", body: JSON.stringify(b) }),
};
