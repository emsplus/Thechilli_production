"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { Plus, RefreshCw, RotateCcw, Truck, UserX } from "lucide-react";
import { Badge, Button, Dialog, Input, Notice, Select, Table, Textarea, type BadgeTone } from "@chilli/ui";
import { Card, CardHeader, PillTabs, Skeleton, toast } from "@/components/ui";
import { ApiError } from "@/lib/api";
import { dispatch, type DispatchOrder, type DispatchOrderStatus, type Rider, type RiderRole } from "@/lib/dispatchApi";

/**
 * Manage > Dispatch: the standalone delivery-service's rider roster and orders board (delivery-service/app/api/v1/admin.py),
 * reached through pos-service's /dispatch proxy (pos-service app/api/v1/dispatch.py). This is a different system from the
 * "Delivery" tab (pos-service's own /delivery/*, self-delivery accept/confirm-payment): here an order already has a rider
 * workflow -- assignment (manual or auto), a customer OTP at the door, a manager override and cancellation.
 */

const ORDER_STATUSES: DispatchOrderStatus[] = ["placed", "accepted", "preparing", "ready", "out_for_delivery", "delivered", "cancelled"];
const STATUS_LABEL: Record<DispatchOrderStatus, { label: string; tone: BadgeTone }> = {
  placed: { label: "Placed", tone: "warning" }, accepted: { label: "Accepted", tone: "info" }, preparing: { label: "Preparing", tone: "info" },
  ready: { label: "Ready", tone: "success" }, out_for_delivery: { label: "Out for delivery", tone: "info" }, delivered: { label: "Delivered", tone: "neutral" },
  cancelled: { label: "Cancelled", tone: "neutral" },
};
const TERMINAL: DispatchOrderStatus[] = ["delivered", "cancelled"];
type Filter = "open" | DispatchOrderStatus;

const rupees = (paise: number) => `₹${(paise / 100).toFixed(2)}`;
const errText = (e: unknown, fallback: string) => (e instanceof ApiError ? (e.status === 0 ? "No connection. Try again when online." : e.message) : fallback);

// ---- Rider roster -------------------------------------------------------------------------------------------------
function RiderRoster({ riders, err, busy, onReload, onAdd, onPatch }: {
  riders: Rider[] | null; err: string | null; busy: string | null; onReload: () => void;
  onAdd: (name: string, phone: string, role: RiderRole) => Promise<void>;
  onPatch: (r: Rider, patch: { name?: string; active?: boolean }) => Promise<void>;
}) {
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  const [phone, setPhone] = useState("");
  const [role, setRole] = useState<RiderRole>("rider");
  const [editing, setEditing] = useState<Rider | null>(null);
  const [editName, setEditName] = useState("");

  const submit = async () => {
    if (name.trim().length < 1 || phone.trim().length < 5) return;
    await onAdd(name.trim(), phone.trim(), role);
    setOpen(false); setName(""); setPhone(""); setRole("rider");
  };
  const saveEdit = async () => {
    if (!editing) return;
    await onPatch(editing, { name: editName.trim() || editing.name });
    setEditing(null);
  };

  return (
    <Card>
      <CardHeader title="Riders" description="Who can be assigned a delivery order."
        action={<span className="inline-flex gap-2">
          <Button size="sm" variant="ghost" className="min-h-11" iconStart={<RefreshCw />} onClick={onReload}>Refresh</Button>
          <Button size="sm" iconStart={<Plus />} onClick={() => setOpen(true)}>Add rider</Button>
        </span>} />
      {err && <Notice tone="danger" className="mb-3">{err}</Notice>}
      {riders === null ? <Skeleton className="h-32 rounded-xl" /> : riders.length === 0 ? (
        <p className="rounded-xl bg-surface-2 px-4 py-6 text-center text-sm text-fg-muted">No riders yet. Add one to start assigning orders.</p>
      ) : (
        <Table caption="Riders" rows={riders} getKey={(r) => r.id}
          columns={[
            { key: "name", header: "Name", render: (r) => editing?.id === r.id
              ? <input aria-label="Rider name" value={editName} onChange={(e) => setEditName(e.target.value)} className="ch-input min-w-32" />
              : <span className="font-semibold text-fg">{r.name}</span> },
            { key: "phone", header: "Phone", render: (r) => <span className="tnum">{r.phone}</span> },
            { key: "role", header: "Role", render: (r) => <Badge tone={r.role === "manager" ? "info" : "neutral"}>{r.role === "manager" ? "Manager" : "Rider"}</Badge> },
            { key: "active", header: "Active", render: (r) => (
              <label className="inline-flex items-center gap-2">
                <input type="checkbox" role="switch" aria-label="Active" className="ch-check__box ch-check__box--switch" checked={r.active} disabled={busy !== null}
                  onChange={(e) => void onPatch(r, { active: e.target.checked })} />
              </label>
            ) },
            { key: "act", header: "Action", align: "end", render: (r) => editing?.id === r.id ? (
              <span className="inline-flex gap-1">
                <Button size="sm" className="min-h-11" loading={busy === `patch:${r.id}`} onClick={() => void saveEdit()}>Save</Button>
                <Button size="sm" variant="ghost" className="min-h-11" onClick={() => setEditing(null)}>Cancel</Button>
              </span>
            ) : <Button size="sm" variant="ghost" className="min-h-11" onClick={() => { setEditing(r); setEditName(r.name); }}>Rename</Button> },
          ]} />
      )}
      <Dialog open={open} onOpenChange={setOpen} title="Add a rider" description="They will be offered orders once active."
        footer={<><Button onClick={() => setOpen(false)}>Cancel</Button><Button variant="primary" loading={busy === "add"} onClick={() => void submit()}>Add rider</Button></>}>
        <div className="space-y-3">
          <Input label="Name" value={name} onChange={(e) => setName(e.target.value)} />
          <Input label="Phone" inputMode="tel" value={phone} onChange={(e) => setPhone(e.target.value)} hint="With country code, e.g. 9198xxxxxxx" />
          <Select label="Role" value={role} onChange={(e) => setRole(e.target.value as RiderRole)}>
            <option value="rider">Rider</option>
            <option value="manager">Dispatch manager</option>
          </Select>
        </div>
      </Dialog>
    </Card>
  );
}

// ---- Orders board --------------------------------------------------------------------------------------------------
/** Mounted (via `key`) only while a reason is being asked for one order, so its draft text always starts blank. */
function ReasonDialog({ title, busy, onClose, onSubmit }: { title: string; busy: boolean; onClose: () => void; onSubmit: (reason: string) => void }) {
  const [reason, setReason] = useState("");
  const ok = reason.trim().length >= 3;
  return (
    <Dialog open onOpenChange={(o) => { if (!o) onClose(); }} title={title} description="Give a short reason; it is kept with the order."
      footer={<><Button onClick={onClose}>Cancel</Button><Button variant="danger-soft" disabled={!ok} loading={busy} onClick={() => onSubmit(reason.trim())}>Confirm</Button></>}>
      <Textarea label="Reason" value={reason} onChange={(e) => setReason(e.target.value)} placeholder="e.g. Customer unreachable" />
    </Dialog>
  );
}

function AssignCell({ order, riders, busy, onAssign }: { order: DispatchOrder; riders: Rider[]; busy: string | null; onAssign: (o: DispatchOrder, riderId: string | null) => void }) {
  const active = riders.filter((r) => r.active && r.role === "rider");
  const value = order.rider_id ?? order.offered_rider_id ?? "";
  if (TERMINAL.includes(order.status)) return <span className="text-sm text-fg-muted">-</span>;
  return (
    <select aria-label="Assign rider" className="ch-input ch-select" value={value} disabled={busy === `assign:${order.id}`}
      onChange={(e) => onAssign(order, e.target.value || null)}>
      <option value="">{order.rider_id ? "Unassigned" : "Auto-assign..."}</option>
      {active.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}
    </select>
  );
}

export function DispatchTab() {
  const [riders, setRiders] = useState<Rider[] | null>(null);
  const [ridersErr, setRidersErr] = useState<string | null>(null);
  const [orders, setOrders] = useState<DispatchOrder[] | null>(null);
  const [ordersErr, setOrdersErr] = useState<string | null>(null);
  const [filter, setFilter] = useState<Filter>("open");
  const [busy, setBusy] = useState<string | null>(null);
  const [reasonFor, setReasonFor] = useState<{ order: DispatchOrder; kind: "override" | "cancel" } | null>(null);

  const loadRiders = useCallback(async () => {
    try { setRiders(await dispatch.riders()); setRidersErr(null); } catch (e) { setRidersErr(errText(e, "Could not load riders")); }
  }, []);
  const loadOrders = useCallback(async () => {
    try { setOrders(await dispatch.orders()); setOrdersErr(null); } catch (e) { setOrdersErr(errText(e, "Could not load orders")); }
  }, []);
  useEffect(() => {
    void Promise.resolve().then(() => { void loadRiders(); void loadOrders(); });
    const id = setInterval(() => { if (document.visibilityState === "visible") void loadOrders(); }, 20_000);
    return () => clearInterval(id);
  }, [loadRiders, loadOrders]);

  const addRider = useCallback(async (name: string, phone: string, role: RiderRole) => {
    setBusy("add");
    try { await dispatch.addRider({ name, phone, role }); toast.success("Rider added"); await loadRiders(); }
    catch (e) { toast.error(errText(e, "Could not add rider")); } finally { setBusy(null); }
  }, [loadRiders]);

  const patchRider = useCallback(async (r: Rider, patch: { name?: string; active?: boolean }) => {
    setBusy(`patch:${r.id}`);
    try { await dispatch.patchRider(r.id, patch); await loadRiders(); }
    catch (e) { toast.error(errText(e, "Could not update rider")); } finally { setBusy(null); }
  }, [loadRiders]);

  const assign = useCallback(async (o: DispatchOrder, riderId: string | null) => {
    setBusy(`assign:${o.id}`);
    try { await dispatch.assign(o.id, riderId); toast.success(riderId ? "Rider offered the order" : "Auto-assigning..."); await loadOrders(); }
    catch (e) { toast.error(errText(e, "Could not assign")); } finally { setBusy(null); }
  }, [loadOrders]);

  const resetOtp = useCallback(async (o: DispatchOrder) => {
    setBusy(`otp:${o.id}`);
    try { await dispatch.resetOtp(o.id); toast.success(`OTP reset for ${o.order_code}`); await loadOrders(); }
    catch (e) { toast.error(errText(e, "Could not reset the OTP")); } finally { setBusy(null); }
  }, [loadOrders]);

  const confirmReason = useCallback(async (reason: string) => {
    if (!reasonFor) return;
    const { order, kind } = reasonFor;
    setBusy(`${kind}:${order.id}`);
    try {
      await (kind === "override" ? dispatch.overrideDeliver(order.id, reason) : dispatch.cancel(order.id, reason));
      toast.success(kind === "override" ? `${order.order_code} marked delivered` : `${order.order_code} cancelled`);
      setReasonFor(null); await loadOrders();
    } catch (e) { toast.error(errText(e, "Could not update the order")); } finally { setBusy(null); }
  }, [reasonFor, loadOrders]);

  const all = useMemo(() => orders ?? [], [orders]);
  const shown = useMemo(() => all.filter((o) => (filter === "open" ? !TERMINAL.includes(o.status) : o.status === filter)), [all, filter]);
  const count = (f: Filter) => all.filter((o) => (f === "open" ? !TERMINAL.includes(o.status) : o.status === f)).length;

  return (
    <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,22rem)_minmax(0,1fr)]">
      <RiderRoster riders={riders} err={ridersErr} busy={busy} onReload={() => void loadRiders()} onAdd={addRider} onPatch={patchRider} />

      <Card>
        <CardHeader title="Dispatch board" description="Standalone delivery orders: assign a rider, reset the delivery OTP, or override / cancel."
          action={<Button size="sm" variant="ghost" className="min-h-11" iconStart={<RefreshCw />} onClick={() => void loadOrders()}>Refresh</Button>} />
        <div className="mb-3 max-w-full overflow-x-auto">
          <PillTabs label="Show" value={filter} onChange={(v) => setFilter(v as Filter)} size="sm"
            options={[{ value: "open", label: `Open (${count("open")})` }, ...ORDER_STATUSES.map((s) => ({ value: s, label: `${STATUS_LABEL[s].label} (${count(s)})` }))]} />
        </div>
        {ordersErr && <Notice tone="danger" className="mb-3">{ordersErr}</Notice>}
        {orders === null ? <Skeleton className="h-40 rounded-xl" /> : shown.length === 0 ? (
          <p className="rounded-xl bg-surface-2 px-4 py-6 text-center text-sm text-fg-muted">No orders here right now.</p>
        ) : (
          <Table caption="Dispatch orders" rows={shown} getKey={(o) => o.id}
            columns={[
              { key: "code", header: "Order", render: (o) => <span className="font-semibold text-fg">{o.order_code}</span> },
              { key: "who", header: "Customer", render: (o) => <div className="max-w-56"><div className="truncate font-medium">{o.customer_name || o.wa_number}</div><div className="truncate text-xs text-fg-muted">{o.address_text}</div></div> },
              { key: "total", header: "Total", align: "end", render: (o) => <span className="tnum">{rupees(o.total)}</span> },
              { key: "status", header: "Status", render: (o) => <span className="inline-flex flex-wrap gap-1"><Badge tone={STATUS_LABEL[o.status].tone}>{STATUS_LABEL[o.status].label}</Badge>{o.otp_locked && <Badge tone="danger">OTP locked</Badge>}</span> },
              { key: "rider", header: "Rider", render: (o) => <AssignCell order={o} riders={riders ?? []} busy={busy} onAssign={(ord, rid) => void assign(ord, rid)} /> },
              { key: "act", header: "Action", align: "end", render: (o) => (
                <span className="inline-flex flex-wrap justify-end gap-1">
                  {!TERMINAL.includes(o.status) && (
                    <Button size="sm" className="min-h-11" variant="ghost" iconStart={<RotateCcw />} loading={busy === `otp:${o.id}`} disabled={busy !== null} onClick={() => void resetOtp(o)}>Reset OTP</Button>
                  )}
                  {!TERMINAL.includes(o.status) && (
                    <Button size="sm" className="min-h-11" variant="secondary" iconStart={<Truck />} disabled={busy !== null} onClick={() => setReasonFor({ order: o, kind: "override" })}>Mark delivered</Button>
                  )}
                  {!TERMINAL.includes(o.status) && (
                    <Button size="sm" className="min-h-11" variant="danger-soft" iconStart={<UserX />} disabled={busy !== null} onClick={() => setReasonFor({ order: o, kind: "cancel" })}>Cancel</Button>
                  )}
                </span>
              ) },
            ]} />
        )}
      </Card>

      {reasonFor && (
        <ReasonDialog
          key={`${reasonFor.kind}:${reasonFor.order.id}`}
          title={reasonFor.kind === "override" ? "Mark delivered (override)" : "Cancel this order"}
          busy={busy === `${reasonFor.kind}:${reasonFor.order.id}`}
          onClose={() => setReasonFor(null)}
          onSubmit={(reason) => void confirmReason(reason)}
        />
      )}
    </div>
  );
}
