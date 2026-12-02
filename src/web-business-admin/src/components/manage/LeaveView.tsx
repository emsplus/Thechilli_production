"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { CalendarDays, Check, Plus, X } from "lucide-react";
import { Badge, Button, Dialog, Input, Notice, Select, Skeleton, Textarea } from "@chilli/ui";
import { Card, EmptyState, Tabs, TabsContent, TabsList, TabsTrigger, toast } from "@/components/ui";
import { ViewHeader } from "@/components/ui/view-header";
import { ApiError } from "@/lib/api";
import { formatDate, todayIn } from "@/lib/datetime";
import { extras, type LeaveBalance, type LeaveRequest, type LeaveType } from "@/lib/extras";
import { useTaxConfig } from "@/lib/taxConfig";
import { useCan } from "@/lib/useRole";

const msg = (e: unknown, fb: string) => (e instanceof ApiError ? e.message : fb);
const TONE = { pending: "warning", approved: "success", rejected: "danger", cancelled: "neutral" } as const;
const tone = (s: string) => (TONE as Record<string, "warning" | "success" | "danger" | "neutral">)[s] ?? "neutral";
const range = (r: LeaveRequest) => (r.start_date === r.end_date ? formatDate(r.start_date) : `${formatDate(r.start_date)} to ${formatDate(r.end_date)}`);

/**
 * Manage > Staff > Leave. Everyone: their balance, apply for leave, their requests (cancel). Owner / manager (leaves.manage): the
 * team's requests with Approve / Reject (an optional note), and the leave types (paid or unpaid, yearly quota).
 */
export function LeaveView({ embedded = false }: { embedded?: boolean }) {
  const { can, ready } = useCan();
  const tz = useTaxConfig()?.timezone ?? "Asia/Kolkata";
  if (ready && !can("leaves.apply")) return <><ViewHeader embedded={embedded} title="Leave" /><Card><EmptyState icon={<CalendarDays />} title="Leave is not available for this account" /></Card></>;
  const manage = ready && can("leaves.manage");
  return (
    <>
      <ViewHeader embedded={embedded} title="Leave" description="Apply for leave and see your balance. Owners and managers approve requests and set up the leave types." />
      <Tabs defaultValue="mine">
        <TabsList>
          <TabsTrigger value="mine">My leave</TabsTrigger>
          {manage && <TabsTrigger value="requests">Requests</TabsTrigger>}
          {manage && <TabsTrigger value="types">Leave types</TabsTrigger>}
        </TabsList>
        <TabsContent value="mine"><MyLeave tz={tz} /></TabsContent>
        {manage && <TabsContent value="requests"><TeamRequests /></TabsContent>}
        {manage && <TabsContent value="types"><Types /></TabsContent>}
      </Tabs>
    </>
  );
}

function MyLeave({ tz }: { tz: string }) {
  const [types, setTypes] = useState<LeaveType[] | null>(null);
  const [bal, setBal] = useState<LeaveBalance[]>([]);
  const [reqs, setReqs] = useState<LeaveRequest[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const today = todayIn(tz);
  const [f, setF] = useState({ type: "", start: today, end: today, reason: "" });
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      const [t, b, r] = await Promise.all([extras.leaveTypes(), extras.myLeaveBalance(), extras.myLeaves()]);
      setTypes(t); setBal(b); setReqs(r); setError(null);
      setF((x) => (x.type || !t.length ? x : { ...x, type: t[0].id }));
    } catch (e) { setError(msg(e, "Could not load your leave.")); }
  }, []);
  useEffect(() => { void Promise.resolve().then(load); }, [load]);

  const valid = !!f.type && !!f.start && !!f.end && f.end >= f.start && f.reason.trim().length > 0;
  async function apply() {
    if (!valid || busy) return;
    setBusy(true);
    try {
      await extras.applyLeave({ leave_type_id: f.type, start_date: f.start, end_date: f.end, reason: f.reason.trim() });
      toast.success("Leave request sent"); setF((x) => ({ ...x, reason: "" })); await load();
    } catch (e) { toast.error(msg(e, "Could not send the request.")); } finally { setBusy(false); }
  }
  async function cancel(id: string) {
    try { await extras.cancelLeave(id); toast.success("Request cancelled"); await load(); } catch (e) { toast.error(msg(e, "Could not cancel.")); }
  }

  if (error) return <Notice tone="danger">{error}</Notice>;
  if (!types || !reqs) return <Skeleton className="h-40" />;
  return (
    <div className="space-y-4">
      <Card>
        <h3 className="mb-3 text-sm font-semibold">Balance this year</h3>
        {bal.length === 0 ? <p className="text-sm text-fg-muted">No leave types are set up yet.</p> : (
          <ul className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
            {bal.map((b) => (
              <li key={b.leave_type_id} className="rounded-md border border-border p-3" data-testid="leave-balance">
                <p className="font-semibold">{b.leave_type_name} <span className="text-xs font-normal text-fg-muted">{b.paid ? "paid" : "unpaid"}</span></p>
                <p className="text-sm text-fg-muted">{b.available} left of {b.total} (used {b.used})</p>
              </li>
            ))}
          </ul>
        )}
      </Card>
      <Card>
        <h3 className="mb-3 text-sm font-semibold">Apply for leave</h3>
        {types.length === 0 ? <p className="text-sm text-fg-muted">Ask the owner to add a leave type first.</p> : (
          <div className="grid gap-3 sm:grid-cols-2">
            <Select label="Type" value={f.type} onChange={(e) => setF({ ...f, type: e.target.value })}>
              {types.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
            </Select>
            <div className="grid grid-cols-2 gap-3">
              <Input label="From" type="date" value={f.start} onChange={(e) => setF({ ...f, start: e.target.value, end: f.end < e.target.value ? e.target.value : f.end })} />
              <Input label="To" type="date" min={f.start} value={f.end} onChange={(e) => setF({ ...f, end: e.target.value })} />
            </div>
            <div className="sm:col-span-2"><Textarea label="Reason" maxLength={500} value={f.reason} onChange={(e) => setF({ ...f, reason: e.target.value })} /></div>
            <div className="sm:col-span-2"><Button type="button" iconStart={<Plus />} loading={busy} disabled={!valid} onClick={() => void apply()}>Send request</Button></div>
          </div>
        )}
      </Card>
      <Card>
        <h3 className="mb-3 text-sm font-semibold">My requests</h3>
        {reqs.length === 0 ? <p className="text-sm text-fg-muted">No requests yet.</p> : (
          <ul className="divide-y divide-border">
            {reqs.map((r) => (
              <li key={r.id} className="flex flex-wrap items-center justify-between gap-2 py-2.5" data-testid="my-leave">
                <div className="min-w-0">
                  <p className="font-medium">{r.leave_type_name}: {range(r)} <span className="text-fg-muted">({r.days} day{r.days === 1 ? "" : "s"})</span></p>
                  <p className="truncate text-sm text-fg-muted">{r.reason}{r.decision_note ? ` · ${r.decision_note}` : ""}</p>
                </div>
                <div className="flex items-center gap-2">
                  <Badge tone={tone(r.status)}>{r.status}</Badge>
                  {(r.status === "pending" || r.status === "approved") && <Button size="sm" onClick={() => void cancel(r.id)}>Cancel</Button>}
                </div>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}

function TeamRequests() {
  const [status, setStatus] = useState("pending");
  const [rows, setRows] = useState<LeaveRequest[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [ask, setAsk] = useState<{ r: LeaveRequest; approve: boolean } | null>(null);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);

  const seq = useRef(0);
  const load = useCallback(async () => {
    const mine = ++seq.current;
    setRows(null);                                     // never show the old filter's rows under the new label
    try { const r = await extras.leaveRequests(status === "all" ? {} : { status }); if (mine === seq.current) { setRows(r); setError(null); } }
    catch (e) { if (mine === seq.current) setError(msg(e, "Could not load requests.")); }
  }, [status]);
  useEffect(() => { void Promise.resolve().then(load); }, [load]);

  async function decide() {
    if (!ask || busy) return;
    setBusy(true);
    try {
      await (ask.approve ? extras.approveLeave(ask.r.id, note.trim()) : extras.rejectLeave(ask.r.id, note.trim()));
      toast.success(ask.approve ? "Approved" : "Rejected"); setAsk(null); setNote(""); await load();
    } catch (e) { toast.error(msg(e, "Could not save the decision.")); } finally { setBusy(false); }
  }

  return (
    <Card>
      <div className="mb-3 flex flex-wrap items-end justify-between gap-3">
        <h3 className="text-sm font-semibold">Leave requests</h3>
        <div className="w-44">
          <Select label="Show" value={status} onChange={(e) => setStatus(e.target.value)}>
            {["pending", "approved", "rejected", "cancelled", "all"].map((s) => <option key={s} value={s}>{s}</option>)}
          </Select>
        </div>
      </div>
      {error && <Notice tone="danger">{error}</Notice>}
      {!rows && !error && <Skeleton className="h-24" />}
      {rows && rows.length === 0 && <p className="text-sm text-fg-muted">No {status === "all" ? "" : status} requests.</p>}
      {rows && rows.length > 0 && (
        <ul className="divide-y divide-border">
          {rows.map((r) => (
            <li key={r.id} className="flex flex-wrap items-center justify-between gap-2 py-2.5" data-testid="team-leave">
              <div className="min-w-0">
                <p className="font-medium">{r.user_name}: {r.leave_type_name}, {range(r)} <span className="text-fg-muted">({r.days} day{r.days === 1 ? "" : "s"})</span></p>
                <p className="truncate text-sm text-fg-muted">{r.reason}{r.decision_note ? ` · ${r.decision_note}` : ""}</p>
              </div>
              <div className="flex items-center gap-2">
                <Badge tone={tone(r.status)}>{r.status}</Badge>
                {r.status === "pending" && <>
                  <Button size="sm" variant="primary" iconStart={<Check />} onClick={() => { setAsk({ r, approve: true }); setNote(""); }}>Approve</Button>
                  <Button size="sm" iconStart={<X />} onClick={() => { setAsk({ r, approve: false }); setNote(""); }}>Reject</Button>
                </>}
              </div>
            </li>
          ))}
        </ul>
      )}
      <Dialog open={ask !== null} onOpenChange={(o) => { if (!o && !busy) setAsk(null); }} title={ask ? `${ask.approve ? "Approve" : "Reject"} ${ask.r.user_name}'s leave` : "Leave"}
        footer={<><Button onClick={() => setAsk(null)} disabled={busy}>Back</Button><Button variant="primary" loading={busy} onClick={() => void decide()}>{ask?.approve ? "Approve" : "Reject"}</Button></>}>
        <Textarea label="Note (optional, the staff member sees it)" maxLength={500} value={note} onChange={(e) => setNote(e.target.value)} />
      </Dialog>
    </Card>
  );
}

function Types() {
  const [rows, setRows] = useState<LeaveType[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [f, setF] = useState({ name: "", paid: "paid", quota: "" });
  const [busy, setBusy] = useState(false);
  const load = useCallback(async () => { try { setRows(await extras.leaveTypes(true)); setError(null); } catch (e) { setError(msg(e, "Could not load leave types.")); } }, []);
  useEffect(() => { void Promise.resolve().then(load); }, [load]);

  const quotaOk = f.quota.trim() === "" || /^\d{1,3}$/.test(f.quota.trim()) && Number(f.quota) <= 365;
  async function add() {
    if (!f.name.trim() || !quotaOk || busy) return;
    setBusy(true);
    try {
      await extras.createLeaveType({ name: f.name.trim(), paid: f.paid === "paid", annual_quota: f.quota.trim() === "" ? null : Number(f.quota) });
      toast.success("Leave type added"); setF({ name: "", paid: "paid", quota: "" }); await load();
    } catch (e) { toast.error(msg(e, "Could not add the leave type.")); } finally { setBusy(false); }
  }
  async function toggle(t: LeaveType) {
    try { await extras.updateLeaveType(t.id, { is_active: !t.is_active }); await load(); } catch (e) { toast.error(msg(e, "Could not change the leave type.")); }
  }
  return (
    <Card>
      <h3 className="mb-3 text-sm font-semibold">Leave types</h3>
      {error && <Notice tone="danger">{error}</Notice>}
      {!rows && !error && <Skeleton className="h-24" />}
      {rows && rows.length === 0 && <p className="mb-3 text-sm text-fg-muted">No leave types yet. Add one below, for example Casual leave (paid, 12 days).</p>}
      {rows && rows.length > 0 && (
        <ul className="mb-4 divide-y divide-border">
          {rows.map((t) => (
            <li key={t.id} className="flex items-center justify-between gap-2 py-2.5" data-testid="leave-type">
              <p className="font-medium">{t.name} <span className="text-sm font-normal text-fg-muted">{t.paid ? "paid" : "unpaid"}, {t.annual_quota == null ? "no yearly limit" : `${t.annual_quota} days a year`}</span></p>
              <div className="flex items-center gap-2">
                {!t.is_active && <Badge tone="neutral">retired</Badge>}
                <Button size="sm" onClick={() => void toggle(t)}>{t.is_active ? "Retire" : "Bring back"}</Button>
              </div>
            </li>
          ))}
        </ul>
      )}
      <div className="grid gap-3 sm:grid-cols-4">
        <div className="sm:col-span-2"><Input label="Name" maxLength={40} value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></div>
        <Select label="Pay" value={f.paid} onChange={(e) => setF({ ...f, paid: e.target.value })}><option value="paid">Paid</option><option value="unpaid">Unpaid</option></Select>
        <Input label="Days a year" inputMode="numeric" placeholder="no limit" value={f.quota} error={quotaOk ? undefined : "0 to 365"} onChange={(e) => setF({ ...f, quota: e.target.value })} />
        <div className="sm:col-span-4"><Button type="button" iconStart={<Plus />} loading={busy} disabled={!f.name.trim() || !quotaOk} onClick={() => void add()}>Add leave type</Button></div>
      </div>
    </Card>
  );
}
