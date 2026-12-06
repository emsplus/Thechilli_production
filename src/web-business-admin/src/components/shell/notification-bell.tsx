"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { Banknote, Bell, BellRing, HandHelping, Package, QrCode, ReceiptText, Volume2, VolumeX } from "lucide-react";
import { Button, Sheet } from "@chilli/ui";
import { toast } from "@/components/ui";
import { TakePayment } from "@/components/pos/TakePayment";
import { api, ApiError } from "@/lib/api";
import { alarm, bellSoundOn, chime, setBellSound } from "@/lib/chime";
import { cn } from "@/lib/cn";
import { relativeTime } from "@/lib/datetime";
import { formatCurrency } from "@/lib/money";
import { useCurrency } from "@/lib/taxConfig";
import { isReminder, markBillRequestsRead, refreshBillRequests, reminderText, requestKey, requestLabel, useBillRequests } from "@/lib/billRequests";
import { guestApi, guestItems, guestLabel, requestApi, useGuestOrders, useGuestRequests, type GuestOrder, type GuestRequest } from "@/lib/guestOrders";
import { useOpenAlerts } from "@/lib/useOpenAlerts";
import { useCan } from "@/lib/useRole";
import type { Bill, BillRequest } from "@/lib/types";

/** Where the cashier makes a requested bill: the counter opens that order as a ticket (/pos?order=<id>). */
export const billHref = (orderId: string) => `/pos?order=${encodeURIComponent(orderId)}`;

/**
 * Top-bar bell = notification centre. Bill requests and payment reminders from the waiter app (for staff who can bill:
 * bills.finalize) and the open low-stock alerts. Badge = unread requests / reminders + open alerts. A new bill request shows a
 * toast (no sound); a new PAYMENT REMINDER ("Table T2 is waiting to pay: bill ..., ₹760.00 (asked by Ramesh)") shows a toast with
 * "Take payment" and plays the chime (switch in the panel, on by default). "Take payment" opens the counter's pay sheet for that
 * bill; the reminder leaves the list by itself once the bill is paid, or with "Dismiss".
 * Opening a request (here, on its Orders card or at the counter) marks it read.
 */
export function NotificationBell() {
  const router = useRouter();
  const pathname = usePathname();
  const { can, ready } = useCan();
  const canBill = ready && can("bills.finalize");
  const alerts = useOpenAlerts() ?? 0;
  const currency = useCurrency();
  const [open, setOpen] = useState(false);
  const [now, setNow] = useState(0);
  const [paying, setPaying] = useState<Bill | null>(null);
  const [sound, setSound] = useState(true);
  useEffect(() => { void Promise.resolve().then(() => setSound(bellSoundOn())); }, []);
  const money = useCallback((v: string) => formatCurrency(v, currency), [currency]);
  const openBill = useCallback((r: BillRequest) => {
    markBillRequestsRead([r.order_id]);
    setOpen(false);
    router.push(billHref(r.order_id));
  }, [router]);
  /** "Take payment": the bill's own pay sheet (same as Orders > Take payment). An older server without bill_id: open it at the counter. */
  const takePayment = useCallback((r: BillRequest) => {
    markBillRequestsRead([r.order_id]);
    setOpen(false);
    if (!r.bill_id) { router.push(billHref(r.order_id)); return; }
    api.bill(r.bill_id).then(setPaying).catch((e) => toast.error("Could not open the bill", { description: e instanceof ApiError && e.status === 0 ? "No internet connection." : "Please try again." }));
  }, [router]);
  const dismiss = useCallback((r: BillRequest) => {
    markBillRequestsRead([r.order_id]);
    api.dismissPaymentReminder(r.order_id).then(() => refreshBillRequests())
      .catch((e) => { if (!(e instanceof ApiError && (e.status === 404 || e.status === 405))) toast.error("Could not dismiss it", { description: "Please try again." }); });
  }, []);
  const onArrived = useCallback((rs: BillRequest[]) => {
    if (rs.some(isReminder) && bellSoundOn()) chime();
    for (const r of rs) {
      if (isReminder(r)) {
        toast.message(reminderText(r, money), { id: `bill-${requestKey(r)}`, duration: 15_000, action: { label: "Take payment", onClick: () => takePayment(r) } });
        continue;
      }
      toast.message(`${requestLabel(r)} asks for the bill`, {
        id: `bill-${requestKey(r)}`, duration: 10_000,
        description: [r.requested_by_name ?? r.waiter_name, `${r.item_count} ${r.item_count === 1 ? "item" : "items"}`].filter(Boolean).join(" · "),
        action: { label: "Open bill", onClick: () => openBill(r) },
      });
    }
  }, [openBill, takePayment, money]);
  const { requests, reminders, unread, seen } = useBillRequests(canBill, onArrived);
  // QR guest orders: waiting for staff (accept / reject) or already in the kitchen (Seen). Same people who can place orders.
  const canGuest = ready && can("orders.create");
  const { list: guests, refresh: refreshGuests } = useGuestOrders(canGuest, useCallback((fresh: GuestOrder[]) => {
    for (const g of fresh) toast.message(g.status === "pending" ? `${guestLabel(g)}: a guest order is waiting` : `${guestLabel(g)}: a guest order reached the kitchen`,
      { id: `guest-${g.id}`, duration: 12_000, description: guestItems(g) });
  }, []));
  // A guest order waiting for staff rings LOUD every second for the first 2 minutes, then every 3 seconds, until someone accepts or rejects it
  // (while this tab is visible and the bell sound is on).
  // Guest requests from a table (clean, water, bill...) that no waiter can take: they ring here until someone taps Done.
  const { list: reqs, refresh: refreshReqs } = useGuestRequests(canGuest, useCallback((fresh: GuestRequest[]) => {
    for (const r of fresh) toast.message(`Table ${r.table ?? "?"}: ${r.label}`, { id: `req-${r.id}`, duration: 12_000, description: r.note ?? undefined });
  }, []));
  const [reqBusy, setReqBusy] = useState<string | null>(null);
  const markDone = useCallback(async (r: GuestRequest) => {
    setReqBusy(r.id);
    try { await requestApi.done(r.id); } catch (e) { toast.error("Could not mark it done", { description: e instanceof ApiError ? e.message : "Please try again." }); }
    finally { setReqBusy(null); void refreshReqs(); }
  }, [refreshReqs]);
  const waitingGuests = guests.filter((g) => g.status === "pending").length + reqs.filter((r) => !r.to_waiter).length; // a request that went to a waiter is listed here but does not ring here
  useEffect(() => {
    if (!waitingGuests) return;
    const started = Date.now();
    let t: ReturnType<typeof setTimeout>;
    const ring = () => {
      if (document.visibilityState === "visible" && bellSoundOn()) alarm();
      t = setTimeout(ring, Date.now() - started < 120_000 ? 1000 : 3000);
    };
    ring();
    return () => clearTimeout(t);
  }, [waitingGuests]);
  const [guestBusy, setGuestBusy] = useState<string | null>(null);
  const decide = useCallback(async (g: GuestOrder, what: "accept" | "reject") => {
    setGuestBusy(g.id);
    try {
      if (what === "accept") { await guestApi.accept(g.id); toast.success(`${guestLabel(g)}: sent to the kitchen`); } else { await guestApi.reject(g.id); toast.message(`${guestLabel(g)}: guest order rejected`); }
    } catch (e) { toast.error(what === "accept" ? "Could not accept it" : "Could not reject it", { description: e instanceof ApiError ? e.message : "Please try again." }); }
    finally { setGuestBusy(null); void refreshGuests(); }
  }, [refreshGuests]);
  useEffect(() => { if (!open) return; const t = () => setNow(Date.now()); t(); const i = setInterval(t, 30_000); return () => clearInterval(i); }, [open]);
  const count = unread.length + alerts + guests.length + reqs.length;
  const unreadReminders = reminders.filter((r) => !seen.has(requestKey(r))).length;
  const toggleSound = () => { const on = !sound; setSound(on); setBellSound(on); if (on) chime(); }; // the tap also unlocks audio for later reminders
  const label = count > 0 ? `Notifications, ${count} new` : "Notifications";
  return (
    <>
      <button type="button" aria-label={label} title="Notifications" aria-haspopup="dialog" aria-expanded={open} onClick={() => setOpen(true)} data-testid="notification-bell"
        className={cn("relative grid size-11 shrink-0 place-items-center rounded-full text-fg-muted transition-colors hover:bg-surface-2 hover:text-fg focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring",
          (open || pathname.startsWith("/alerts")) && "bg-primary-soft text-primary-soft-fg", (unread.length > 0 || waitingGuests > 0) && "text-danger-fg")}>
        {unread.length > 0 || waitingGuests > 0 ? <BellRing aria-hidden className={cn("size-5", waitingGuests > 0 && "animate-pulse")} /> : <Bell aria-hidden className="size-5" />}
        {count > 0 && <span aria-hidden data-testid="notification-count" className="tnum absolute right-0.5 top-0.5 grid min-w-[1.15rem] place-items-center rounded-full bg-danger-solid px-1 text-[0.65rem] font-bold leading-[1.15rem] text-white ring-2 ring-surface">{count > 9 ? "9+" : count}</span>}
      </button>
      <Sheet side="right" open={open} onOpenChange={setOpen} title="Notifications"
        footer={(unread.length > 0 || canBill) ? <div className="flex flex-wrap gap-2">
          {unread.length > 0 && <Button variant="secondary" onClick={() => markBillRequestsRead("all")}>Mark all read</Button>}
          {canBill && <Button variant="ghost" aria-pressed={sound} onClick={toggleSound} data-testid="bell-sound" iconStart={sound ? <Volume2 aria-hidden /> : <VolumeX aria-hidden />}>{sound ? "Sound on" : "Sound off"}</Button>}
        </div> : undefined}>
        <div className="space-y-5">
          {canGuest && reqs.length > 0 && (
            <section aria-labelledby="nb-req">
              <h3 id="nb-req" className="mb-2 flex items-center gap-2 text-sm font-semibold text-fg"><HandHelping aria-hidden className="size-4" />Guest requests
                <span className="rounded-full bg-danger-soft px-2 text-xs font-bold text-danger-fg">{reqs.length}</span></h3>
              <ul className="space-y-2" data-testid="guest-requests">
                {reqs.map((r) => (
                  <li key={r.id} data-testid="guest-request" className="rounded-xl border border-warning bg-warning-soft p-3">
                    <p className="font-semibold text-fg">Table {r.table ?? "?"} · {r.label}</p>
                    {r.note && <p className="text-sm text-fg">{r.note}</p>}
                    <time className="block text-xs text-fg-subtle" dateTime={r.created_at}>{now ? relativeTime(r.created_at, now) : ""}</time>
                    <div className="mt-2"><Button variant="primary" loading={reqBusy === r.id} onClick={() => void markDone(r)}>Done</Button></div>
                  </li>
                ))}
              </ul>
            </section>
          )}
          {canGuest && guests.length > 0 && (
            <section aria-labelledby="nb-guest">
              <h3 id="nb-guest" className="mb-2 flex items-center gap-2 text-sm font-semibold text-fg"><QrCode aria-hidden className="size-4" />Guest orders (QR)
                <span className="rounded-full bg-danger-soft px-2 text-xs font-bold text-danger-fg">{guests.length}</span></h3>
              <ul className="space-y-2" data-testid="guest-orders">
                {guests.map((g) => (
                  <li key={g.id} data-testid="guest-order" data-status={g.status} className={cn("rounded-xl border p-3", g.status === "pending" ? "border-warning bg-warning-soft" : "border-border bg-surface")}>
                    <p className="font-semibold text-fg">{guestLabel(g)} · {g.status === "pending" ? "waiting for you" : "sent to the kitchen"}</p>
                    <p className="text-sm text-fg">{guestItems(g)}</p>
                    {(g.guest_name || g.guest_phone || g.note) && <p className="text-xs text-fg-muted">{[g.guest_name, g.guest_phone, g.note].filter(Boolean).join(" · ")}</p>}
                    <time className="block text-xs text-fg-subtle" dateTime={g.created_at}>{now ? relativeTime(g.created_at, now) : ""}</time>
                    <div className="mt-2 flex gap-2">
                      {g.status === "pending" ? (<>
                        <Button variant="primary" loading={guestBusy === g.id} onClick={() => void decide(g, "accept")}>Accept and send to kitchen</Button>
                        <Button variant="secondary" disabled={guestBusy === g.id} onClick={() => void decide(g, "reject")}>Reject</Button>
                      </>) : <Button variant="secondary" onClick={() => void guestApi.seen([g.id]).then(refreshGuests)}>Seen</Button>}
                    </div>
                  </li>
                ))}
              </ul>
            </section>
          )}
          {canBill && reminders.length > 0 && (
            <section aria-labelledby="nb-pay">
              <h3 id="nb-pay" className="mb-2 flex items-center gap-2 text-sm font-semibold text-fg"><Banknote aria-hidden className="size-4" />Waiting to pay
                {unreadReminders > 0 && <span className="rounded-full bg-danger-soft px-2 text-xs font-bold text-danger-fg">{unreadReminders} new</span>}</h3>
              <ul className="space-y-2" data-testid="payment-reminders">
                {reminders.map((r) => {
                  const isNew = !seen.has(requestKey(r));
                  return (
                    <li key={requestKey(r)} data-unread={isNew ? "true" : "false"} data-testid="payment-reminder"
                      className={cn("rounded-xl border p-3", isNew ? "border-warning bg-warning-soft" : "border-border bg-surface")}>
                      <p className="font-semibold text-fg"><span translate="no">{reminderText(r, money)}</span>{isNew && <span className="sr-only"> (new)</span>}</p>
                      <time className="block text-xs text-fg-subtle" dateTime={r.requested_at}>{now ? relativeTime(r.requested_at, now) : ""}</time>
                      <div className="mt-2 flex gap-2">
                        <Button variant="primary" onClick={() => takePayment(r)} iconStart={<Banknote aria-hidden />}>Take payment</Button>
                        <Button variant="secondary" onClick={() => dismiss(r)}>Dismiss</Button>
                      </div>
                    </li>
                  );
                })}
              </ul>
            </section>
          )}
          {canBill && (
            <section aria-labelledby="nb-bills">
              <h3 id="nb-bills" className="mb-2 flex items-center gap-2 text-sm font-semibold text-fg"><ReceiptText aria-hidden className="size-4" />Bill requests
                {unread.length - unreadReminders > 0 && <span className="rounded-full bg-danger-soft px-2 text-xs font-bold text-danger-fg">{unread.length - unreadReminders} new</span>}</h3>
              {requests.length === 0 ? <p className="text-sm text-fg-muted">No waiter is waiting for a bill.</p> : (
                <ul className="space-y-2" data-testid="bill-requests">
                  {requests.map((r) => {
                    const isNew = !seen.has(requestKey(r));
                    return (
                      <li key={requestKey(r)}>
                        <button type="button" onClick={() => openBill(r)} data-unread={isNew ? "true" : "false"}
                          className={cn("flex w-full min-h-14 items-start gap-3 rounded-xl border p-3 text-left transition-colors hover:bg-surface-2",
                            isNew ? "border-warning bg-warning-soft" : "border-border bg-surface")}>
                          <span aria-hidden className={cn("mt-1.5 size-2.5 shrink-0 rounded-full", isNew ? "bg-danger-solid" : "bg-transparent")} />
                          <span className="min-w-0 flex-1">
                            <span className="block font-semibold text-fg">{requestLabel(r)} asks for the bill{isNew && <span className="sr-only"> (new)</span>}</span>
                            <span className="block text-sm text-fg-muted">
                              {[r.requested_by_name ?? r.waiter_name, `${r.item_count} ${r.item_count === 1 ? "item" : "items"}`].filter(Boolean).join(" · ")} · <span className="ch-money" translate="no">{formatCurrency(r.subtotal, currency)}</span>
                            </span>
                            <time className="block text-xs text-fg-subtle" dateTime={r.requested_at}>{now ? relativeTime(r.requested_at, now) : ""}</time>
                          </span>
                          <span className="self-center text-sm font-semibold text-primary">Open bill</span>
                        </button>
                      </li>
                    );
                  })}
                </ul>
              )}
            </section>
          )}
          <section aria-labelledby="nb-stock">
            <h3 id="nb-stock" className="mb-2 flex items-center gap-2 text-sm font-semibold text-fg"><Package aria-hidden className="size-4" />Low stock</h3>
            <Link href="/alerts" onClick={() => setOpen(false)} className="flex min-h-11 items-center justify-between rounded-xl border border-border px-3 text-sm hover:bg-surface-2">
              <span>{alerts > 0 ? `${alerts} open ${alerts === 1 ? "alert" : "alerts"}` : "No open alerts"}</span><span className="font-semibold text-primary">View alerts</span>
            </Link>
          </section>
        </div>
      </Sheet>
      <TakePayment bill={paying} onClose={() => setPaying(null)} onPaid={() => void refreshBillRequests()} />
    </>
  );
}
