"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { BadgeIndianRupee, Check, Plus, Save, Trash2, Wallet } from "lucide-react";
import { Badge, Button, Dialog, Input, Notice, Select, Skeleton } from "@chilli/ui";
import { Card, EmptyState, Tabs, TabsContent, TabsList, TabsTrigger, toast } from "@/components/ui";
import { ViewHeader } from "@/components/ui/view-header";
import { api, ApiError } from "@/lib/api";
import { formatDate, formatDateTime, todayIn } from "@/lib/datetime";
import { extras, type DeductionRule, type Payslip, type Salary } from "@/lib/extras";
import { formatMoney } from "@/lib/money";
import { useTaxConfig } from "@/lib/taxConfig";
import type { StaffMember } from "@/lib/types";
import { useCan } from "@/lib/useRole";

const msg = (e: unknown, fb: string) => (e instanceof ApiError ? e.message : fb);
const TONE = { draft: "warning", finalized: "neutral", paid: "success" } as const;
const tone = (s: string) => (TONE as Record<string, "warning" | "neutral" | "success">)[s] ?? "neutral";
const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
const label = (p: { year: number; month: number }) => `${MONTHS[p.month - 1]} ${p.year}`;

/**
 * Manage > Staff > Payroll. The owner (payroll.manage): salary per person (from a date), generate a month's payslips (unpaid leave and
 * absences are deducted by the server), finalize, mark paid with a reference. Everyone else with payroll.view_self sees their own
 * payslips. Amounts are what the server computed; nothing is calculated here.
 */
export function PayrollView({ embedded = false }: { embedded?: boolean }) {
  const { can, ready } = useCan();
  if (ready && !can("payroll.view_self") && !can("payroll.manage")) return <><ViewHeader embedded={embedded} title="Payroll" /><Card><EmptyState icon={<Wallet />} title="Payroll is not available for this account" /></Card></>;
  const manage = ready && can("payroll.manage");
  return (
    <>
      <ViewHeader embedded={embedded} title="Payroll" description={manage ? "Set each person's monthly salary, generate the month's payslips, finalize and mark them paid." : "Your payslips."} />
      {manage ? (
        <Tabs defaultValue="payslips">
          <TabsList><TabsTrigger value="payslips">Payslips</TabsTrigger><TabsTrigger value="salaries">Salaries</TabsTrigger><TabsTrigger value="deductions">Deductions</TabsTrigger><TabsTrigger value="mine">My payslips</TabsTrigger></TabsList>
          <TabsContent value="payslips"><Payslips /></TabsContent>
          <TabsContent value="salaries"><Salaries /></TabsContent>
          <TabsContent value="deductions"><Deductions /></TabsContent>
          <TabsContent value="mine"><Mine /></TabsContent>
        </Tabs>
      ) : <Mine />}
    </>
  );
}

function PayslipRow({ p, actions }: { p: Payslip; actions?: React.ReactNode }) {
  return (
    <li className="flex flex-wrap items-center justify-between gap-2 py-2.5" data-testid="payslip">
      <div className="min-w-0">
        <p className="font-medium">{p.user_name} <span className="text-fg-muted">{label(p)}</span></p>
        <p className="text-sm text-fg-muted">
          Gross {formatMoney(p.monthly_gross)}, unpaid {Number(p.lop_days)} of {p.basis_days} days (-{formatMoney(p.lop_amount)})
          {(p.deductions ?? []).map((d) => <span key={d.code} data-testid="payslip-deduction">, {d.label} -{formatMoney(d.amount)}</span>)}, net <span className="font-semibold text-fg">{formatMoney(p.net_pay)}</span>
          {p.paid_at ? ` · paid ${formatDateTime(p.paid_at)}${p.paid_reference ? ` (${p.paid_reference})` : ""}` : ""}
        </p>
      </div>
      <div className="flex items-center gap-2"><Badge tone={tone(p.status)}>{p.status}</Badge>{actions}</div>
    </li>
  );
}

function Mine() {
  const [rows, setRows] = useState<Payslip[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { extras.myPayslips().then((r) => { setRows(r); setError(null); }).catch((e) => setError(msg(e, "Could not load your payslips."))); }, []);
  return (
    <Card>
      <h3 className="mb-3 text-sm font-semibold">My payslips</h3>
      {error && <Notice tone="danger">{error}</Notice>}
      {!rows && !error && <Skeleton className="h-24" />}
      {rows && rows.length === 0 && <p className="text-sm text-fg-muted">No payslips yet.</p>}
      {rows && rows.length > 0 && <ul className="divide-y divide-border">{rows.map((p) => <PayslipRow key={p.id} p={p} />)}</ul>}
    </Card>
  );
}

function Payslips() {
  const tz = useTaxConfig()?.timezone ?? "Asia/Kolkata";
  const [ym, setYm] = useState(() => todayIn(tz).slice(0, 7));
  const [rows, setRows] = useState<Payslip[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [pay, setPay] = useState<Payslip | null>(null);
  const [ref, setRef] = useState("");
  const [year, month] = useMemo(() => [Number(ym.slice(0, 4)), Number(ym.slice(5, 7))], [ym]);
  const ok = Number.isInteger(year) && year >= 2020 && month >= 1 && month <= 12;

  const load = useCallback(async () => {
    if (!ok) return;
    try { setRows(await extras.payslips({ year, month })); setError(null); } catch (e) { setError(msg(e, "Could not load payslips.")); }
  }, [ok, year, month]);
  useEffect(() => { void Promise.resolve().then(load); }, [load]);

  async function generate() {
    setBusy(true);
    try {
      const r = await extras.generatePayslipsForMonth({ year, month });
      toast.success(`${r.created.length} payslip${r.created.length === 1 ? "" : "s"} created${r.skipped.length ? `, ${r.skipped.length} skipped (already made or no salary set)` : ""}`);
      await load();
    } catch (e) { toast.error(msg(e, "Could not generate payslips.")); } finally { setBusy(false); }
  }
  async function finalize(p: Payslip) {
    try { await extras.finalizePayslip(p.id); toast.success("Finalized"); await load(); } catch (e) { toast.error(msg(e, "Could not finalize.")); }
  }
  async function markPaid() {
    if (!pay) return;
    setBusy(true);
    try { await extras.markPayslipPaid(pay.id, ref.trim()); toast.success("Marked paid"); setPay(null); setRef(""); await load(); } catch (e) { toast.error(msg(e, "Could not mark paid.")); } finally { setBusy(false); }
  }

  return (
    <Card>
      <div className="mb-3 flex flex-wrap items-end justify-between gap-3">
        <div className="w-48"><Input label="Month" type="month" value={ym} onChange={(e) => setYm(e.target.value)} /></div>
        <Button type="button" variant="primary" iconStart={<BadgeIndianRupee />} loading={busy} disabled={!ok} onClick={() => void generate()}>Generate for {ok ? label({ year, month }) : "month"}</Button>
      </div>
      <p className="mb-3 text-sm text-fg-muted">A draft can be generated again until it is finalized. Staff without a salary are skipped: set it under Salaries.</p>
      {error && <Notice tone="danger">{error}</Notice>}
      {!rows && !error && <Skeleton className="h-24" />}
      {rows && rows.length === 0 && <p className="text-sm text-fg-muted">No payslips for this month yet.</p>}
      {rows && rows.length > 0 && (
        <ul className="divide-y divide-border">
          {rows.map((p) => (
            <PayslipRow key={p.id} p={p} actions={
              p.status === "draft" ? <Button size="sm" variant="primary" iconStart={<Check />} onClick={() => void finalize(p)}>Finalize</Button>
                : p.status === "finalized" ? <Button size="sm" variant="primary" onClick={() => { setPay(p); setRef(""); }}>Mark paid</Button> : null} />
          ))}
        </ul>
      )}
      <Dialog open={pay !== null} onOpenChange={(o) => { if (!o && !busy) setPay(null); }} title={pay ? `Mark ${pay.user_name}'s ${label(pay)} payslip paid` : "Mark paid"}
        footer={<><Button onClick={() => setPay(null)} disabled={busy}>Back</Button><Button variant="primary" loading={busy} onClick={() => void markPaid()}>Mark paid</Button></>}>
        <div className="pb-3"><Input label="Payment reference (optional)" maxLength={120} value={ref} onChange={(e) => setRef(e.target.value)} hint="For example the bank transfer or UPI reference." /></div>
      </Dialog>
    </Card>
  );
}

function Salaries() {
  const tz = useTaxConfig()?.timezone ?? "Asia/Kolkata";
  const [staff, setStaff] = useState<StaffMember[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [sel, setSel] = useState<StaffMember | null>(null);
  const [hist, setHist] = useState<Salary[] | null>(null);
  const [gross, setGross] = useState("");
  const [from, setFrom] = useState(() => todayIn(tz).slice(0, 8) + "01");
  const [busy, setBusy] = useState(false);
  useEffect(() => { api.staff().then((s) => { setStaff(s.filter((x) => x.is_active)); setError(null); }).catch((e) => setError(msg(e, "Could not load staff."))); }, []);

  const openSeq = useRef(0);
  async function open(s: StaffMember) {
    const mine = ++openSeq.current;
    setSel(s); setHist(null); setGross("");
    try { const h = await extras.salaryHistory(s.id); if (mine === openSeq.current) setHist(h); }
    catch (e) { if (mine === openSeq.current) { toast.error(msg(e, "Could not load the salary history.")); setHist([]); } }
  }
  const grossOk = /^\d{1,8}(\.\d{1,2})?$/.test(gross.trim()) && Number(gross) > 0;
  async function save() {
    if (!sel || !grossOk || busy) return;
    setBusy(true);
    try { await extras.setSalary(sel.id, { monthly_gross: gross.trim(), effective_from: from }); toast.success("Salary saved"); setHist(await extras.salaryHistory(sel.id)); setGross(""); }
    catch (e) { toast.error(msg(e, "Could not save the salary.")); } finally { setBusy(false); }
  }
  return (
    <Card>
      <h3 className="mb-1 text-sm font-semibold">Monthly salary</h3>
      <p className="mb-3 text-sm text-fg-muted">A new salary applies from its date. Payslips already generated do not change.</p>
      {error && <Notice tone="danger">{error}</Notice>}
      {!staff && !error && <Skeleton className="h-24" />}
      {staff && (
        <ul className="divide-y divide-border">
          {staff.map((s) => (
            <li key={s.id} className="flex items-center justify-between gap-2 py-2.5" data-testid="salary-staff">
              <p className="font-medium">{s.full_name} <span className="text-sm font-normal text-fg-muted">{s.role}</span></p>
              <Button size="sm" onClick={() => void open(s)}>Salary</Button>
            </li>
          ))}
        </ul>
      )}
      <Dialog open={sel !== null} onOpenChange={(o) => { if (!o && !busy) setSel(null); }} title={sel ? `${sel.full_name}'s salary` : "Salary"}
        footer={<><Button onClick={() => setSel(null)} disabled={busy}>Close</Button><Button variant="primary" loading={busy} disabled={!grossOk || !from} onClick={() => void save()}>Save salary</Button></>}>
        <div className="space-y-3 pb-3">
          {!hist ? <Skeleton className="h-12" /> : hist.length === 0 ? <p className="text-sm text-fg-muted">No salary set yet.</p> : (
            <ul className="text-sm text-fg-muted">{hist.map((h) => <li key={h.id}>{formatMoney(h.monthly_gross)} a month from {formatDate(h.effective_from)}</li>)}</ul>
          )}
          <div className="grid grid-cols-2 gap-3">
            <Input label="Monthly salary" inputMode="decimal" value={gross} error={gross && !grossOk ? "Enter an amount" : undefined} onChange={(e) => setGross(e.target.value)} />
            <Input label="From" type="date" value={from} onChange={(e) => setFrom(e.target.value)} />
          </div>
        </div>
      </Dialog>
    </Card>
  );
}

const BLANK: DeductionRule = { code: "", label: "", kind: "percent", value: "", base_cap: null, max_gross: null };
const slug = (s: string) => s.toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "").replace(/^[0-9_]+/, "").slice(0, 20);
const amountOk = (s: string | null | undefined) => s == null || s === "" || (/^\d{1,10}(\.\d{1,2})?$/.test(s.trim()) && Number(s) > 0);

/** The deductions every new payslip takes (PF, ESI, a levy ...). The numbers are the owner's: they come from the accountant, none are built in. */
function Deductions() {
  const [rules, setRules] = useState<DeductionRule[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => { extras.payrollSettings().then((s) => { setRules(s.deductions); setError(null); }).catch((e) => setError(msg(e, "Could not load the deduction rules."))); }, []);

  const set = (i: number, patch: Partial<DeductionRule>) => setRules((r) => (r ?? []).map((x, j) => (j === i ? { ...x, ...patch } : x)));
  const rowOk = (r: DeductionRule) => r.label.trim() !== "" && slug(r.code || r.label) !== "" && amountOk(r.value) && r.value.trim() !== "" && Number(r.value) <= (r.kind === "percent" ? 100 : 1e10)
    && amountOk(r.base_cap) && amountOk(r.max_gross);
  const codes = (rules ?? []).map((r) => slug(r.code || r.label));
  const dup = new Set(codes).size !== codes.length;
  const valid = !!rules && rules.every(rowOk) && !dup;
  const why = !rules ? null : rules.some((r) => r.label.trim() !== "" && slug(r.code || r.label) === "") ? "A name must contain at least one letter."
    : rules.some((r) => r.kind === "percent" && Number(r.value) > 100) ? "A percentage cannot be more than 100."
    : rules.some((r) => r.label.trim() === "" || r.value.trim() === "") ? "Every rule needs a name and a value." : null;
  async function save() {
    if (!rules || !valid || busy) return;
    setBusy(true);
    try {
      const clean = rules.map((r) => ({ code: slug(r.code || r.label), label: r.label.trim(), kind: r.kind, value: r.value.trim(),
        base_cap: r.kind === "percent" && r.base_cap?.trim() ? r.base_cap.trim() : null, max_gross: r.max_gross?.trim() ? r.max_gross.trim() : null }));
      const s = await extras.savePayrollSettings(clean);
      setRules(s.deductions); toast.success("Deduction rules saved. Draft payslips pick them up when generated again.");
    } catch (e) { toast.error(msg(e, "Could not save the rules.")); } finally { setBusy(false); }
  }
  return (
    <Card>
      <h3 className="mb-1 text-sm font-semibold">Deductions on every payslip</h3>
      <p className="mb-3 text-sm text-fg-muted">Add PF, ESI or any other deduction exactly as your accountant tells you. A percentage is taken from the pay after unpaid leave (optionally only up to a wage limit); a rule can be limited to staff whose monthly gross is at most an amount. Nothing is deducted until you add a rule. Finalized payslips never change.</p>
      {error && <Notice tone="danger">{error}</Notice>}
      {!rules && !error && <Skeleton className="h-24" />}
      {rules && rules.length === 0 && <p className="mb-3 text-sm text-fg-muted" data-testid="no-deductions">No deductions set up.</p>}
      {rules && (
        <ul className="space-y-3">
          {rules.map((r, i) => (
            <li key={i} className="grid gap-3 rounded-md border border-border p-3 sm:grid-cols-6" data-testid="deduction-rule">
              <div className="sm:col-span-2"><Input label="Name" maxLength={40} value={r.label} onChange={(e) => set(i, { label: e.target.value })} /></div>
              <Select label="Type" value={r.kind} onChange={(e) => set(i, { kind: e.target.value as DeductionRule["kind"] })}><option value="percent">Percent</option><option value="fixed">Fixed amount</option></Select>
              <Input label={r.kind === "percent" ? "Percent" : "Amount"} inputMode="decimal" value={r.value} error={r.value && !amountOk(r.value) ? "Enter a number" : undefined} onChange={(e) => set(i, { value: e.target.value })} />
              {r.kind === "percent" ? <Input label="Wage limit (optional)" inputMode="decimal" value={r.base_cap ?? ""} onChange={(e) => set(i, { base_cap: e.target.value })} /> : <span />}
              <Input label="Only if gross is at most (optional)" inputMode="decimal" value={r.max_gross ?? ""} onChange={(e) => set(i, { max_gross: e.target.value })} />
              <div className="sm:col-span-6"><Button size="sm" iconStart={<Trash2 />} onClick={() => setRules((x) => (x ?? []).filter((_, j) => j !== i))}>Remove</Button></div>
            </li>
          ))}
        </ul>
      )}
      {dup && <Notice tone="danger" className="mt-3">Two rules have names that are too alike (they would get the same short id). Rename one.</Notice>}
      {!dup && why && <p className="mt-3 text-sm text-fg-muted" role="status">{why}</p>}
      {rules && (
        <div className="mt-4 flex flex-wrap gap-2">
          <Button type="button" iconStart={<Plus />} disabled={rules.length >= 10} onClick={() => setRules([...rules, { ...BLANK }])}>Add a deduction</Button>
          <Button type="button" variant="primary" iconStart={<Save />} loading={busy} disabled={!valid} onClick={() => void save()}>Save rules</Button>
        </div>
      )}
    </Card>
  );
}
