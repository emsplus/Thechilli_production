"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { Banknote, CreditCard, QrCode, UserPlus } from "lucide-react";
import { Button, EmptyState, Input, Notice, PageHeader, Sheet, Skeleton } from "@chilli/ui";
import { ApiError } from "@/lib/api";
import { formatDate, formatDateTime } from "@/lib/datetime";
import { extras } from "@/lib/extras";
import { khata, type KhataCustomer, type KhataStatement } from "@/lib/khata";
import { useLocale, useMsg } from "@/lib/i18n";
import { useMoneyFormat, useCurrency } from "@/lib/taxConfig";
import { useNotify } from "@/lib/useNotify";
import { uuid } from "@/lib/uuid";
import { UpiQr } from "@/app/pos/_components/PaySheet";

const MSG = {
  title: { en: "Udhaar / Khata", hi: "उधार / खाता", hinglish: "Udhaar / Khata" },
  sub: { en: "Customers who owe money. Open one to see every order date by date and to take a payment.", hi: "जिन ग्राहकों पर बकाया है। हर तारीख का ऑर्डर देखने और पैसे लेने के लिए खोलें।", hinglish: "Jin customers par baaki hai. Har date ka order dekhne aur payment lene ke liye kholein." },
  none: { en: "No one owes you money right now.", hi: "अभी किसी पर बकाया नहीं है।", hinglish: "Abhi kisi par baaki nahi hai." },
  total: { en: "Total outstanding", hi: "कुल बकाया", hinglish: "Kul baaki" },
  bills: { en: "{n} bills", hi: "{n} बिल", hinglish: "{n} bill" },
  since: { en: "since {d}", hi: "{d} से", hinglish: "{d} se" },
  due: { en: "Due", hi: "बाकी", hinglish: "Baaki" },
  paid: { en: "Paid", hi: "दिया", hinglish: "Diya" },
  billed: { en: "Billed", hi: "बिल", hinglish: "Bill" },
  collect: { en: "Take payment", hi: "पैसे लें", hinglish: "Payment lein" },
  amount: { en: "Amount received", hi: "मिली रकम", hinglish: "Mili rakam" },
  all: { en: "Full amount", hi: "पूरी रकम", hinglish: "Poori rakam" },
  cash: { en: "Cash", hi: "नकद", hinglish: "Cash" }, card: { en: "Card", hi: "कार्ड", hinglish: "Card" }, upi: { en: "UPI", hi: "UPI", hinglish: "UPI" },
  confirm: { en: "Payment received", hi: "पैसे मिल गए", hinglish: "Payment mil gaya" },
  upiNone: { en: "No UPI id saved. Add it in Manage > Restaurant > UPI payments to show a QR.", hi: "UPI आईडी सेव नहीं है।", hinglish: "UPI id save nahi hai. Manage > Restaurant > UPI payments mein jodein." },
  back: { en: "Back to the list", hi: "सूची पर वापस", hinglish: "List par wapas" },
  load: { en: "Could not load.", hi: "लोड नहीं हो सका।", hinglish: "Load nahi ho saka." },
  received: { en: "Payment recorded", hi: "पेमेंट दर्ज हुआ", hinglish: "Payment darj hua" },
  bal: { en: "Balance", hi: "बकाया", hinglish: "Baaki" },
  add: { en: "Add customer", hi: "ग्राहक जोड़ें", hinglish: "Customer add karein" },
  addSub: { en: "Add someone to the khata by hand. Their name and mobile number are needed, as for any udhaar.", hi: "किसी को हाथ से खाते में जोड़ें। नाम और मोबाइल नंबर ज़रूरी हैं।", hinglish: "Kisi ko haath se khata mein jodein. Naam aur mobile number zaroori hain." },
  name: { en: "Customer name", hi: "ग्राहक का नाम", hinglish: "Customer ka naam" },
  phone: { en: "Mobile number", hi: "मोबाइल नंबर", hinglish: "Mobile number" },
  phoneBad: { en: "Enter a 10-digit mobile number.", hi: "10 अंकों का मोबाइल नंबर डालें।", hinglish: "10 digit ka mobile number dalein." },
  save: { en: "Add to khata", hi: "खाते में जोड़ें", hinglish: "Khata mein jodein" },
  added: { en: "Added to the khata", hi: "खाते में जुड़ गया", hinglish: "Khata mein jud gaya" },
  noDues: { en: "No dues", hi: "कोई बकाया नहीं", hinglish: "Kuch baaki nahi" },
  pick: { en: "Pick a customer to see the statement and take a payment.", hi: "स्टेटमेंट देखने और पैसे लेने के लिए ग्राहक चुनें।", hinglish: "Statement dekhne aur payment lene ke liye customer chunein." },
  noBills: { en: "No orders on udhaar yet. Put a bill on this customer's udhaar from the payment screen.", hi: "अभी कोई उधार ऑर्डर नहीं। पेमेंट स्क्रीन से बिल इस ग्राहक के उधार में डालें।", hinglish: "Abhi koi udhaar order nahi. Payment screen se bill is customer ke udhaar mein dalein." },
};

/** Manage > Udhaar / Khata: who owes what, the date-wise statement of orders, and taking a payment (cash / card / UPI QR). */
export function KhataView() {
  const t = useMsg(MSG);
  const money = useMoneyFormat();
  const toast = useNotify();
  const [list, setList] = useState<KhataCustomer[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState<string | null>(null);

  const load = useCallback(async () => {
    try { setList(await khata.customers()); setError(null); }
    catch (e) { setError(e instanceof ApiError ? e.message : t("load")); }
  }, [t]);
  useEffect(() => { void Promise.resolve().then(load); }, [load]);

  const total = useMemo(() => (list ?? []).reduce((s, c) => s + Number(c.balance), 0), [list]);

  const [adding, setAdding] = useState(false);
  const onAdded = (c: KhataCustomer) => { setAdding(false); toast.success(t("added")); setOpen(c.customer_id); void load(); };

  const listCard = (
    <div className={open ? "hidden lg:block" : undefined} data-testid="khata-list-column">
      {list && list.length === 0 && <EmptyState title={t("none")} />}
      {list && list.length > 0 && (
        <div className="space-y-3 lg:sticky lg:top-[calc(var(--topbar-h)+1rem)] lg:max-h-[calc(100vh-var(--topbar-h)-2rem)] lg:overflow-y-auto">
          <div className="rounded-xl border border-border bg-surface p-4"><p className="text-sm text-fg-muted">{t("total")}</p><p className="tnum text-2xl font-bold">{money(total)}</p></div>
          <ul className="space-y-2" data-testid="khata-list">
            {list.map((c) => (
              <li key={c.customer_id}>
                <button type="button" onClick={() => setOpen(c.customer_id)} aria-current={open === c.customer_id ? "true" : undefined}
                  className={`flex w-full items-center justify-between gap-3 rounded-xl border p-3 text-left hover:bg-surface-2 ${open === c.customer_id ? "border-primary bg-primary-soft" : "border-border bg-surface"}`}>
                  <span className="min-w-0"><span className="block truncate font-semibold text-fg">{c.name ?? c.phone}</span>
                    <span className="block text-xs text-fg-muted">{c.phone}{c.bills > 0 ? ` · ${t("bills", { n: c.bills })}` : ""}{c.oldest ? ` · ${t("since", { d: formatDate(c.oldest) })}` : ""}</span></span>
                  {Number(c.balance) > 0 ? <span className="tnum shrink-0 text-lg font-bold text-danger">{money(c.balance)}</span> : <span className="shrink-0 text-xs font-semibold text-success">{t("noDues")}</span>}
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
  return (
    <div className="space-y-4">
      <PageHeader title={t("title")} description={t("sub")} actions={<Button variant="primary" iconStart={<UserPlus />} onClick={() => setAdding(true)}>{t("add")}</Button>} />
      {error && <Notice tone="danger">{error}</Notice>}
      {!list && !error && <Skeleton height={120} />}
      {list && (
        <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,20rem)_minmax(0,1fr)]">
          {listCard}
          <div className={open ? undefined : "hidden lg:block"}>
            {open
              ? <Statement key={open} id={open} onBack={() => { setOpen(null); void load(); }} onChanged={() => void load()} money={money} t={t} toast={toast} />
              : <div className="rounded-xl border border-dashed border-border p-6 text-sm text-fg-muted" data-testid="khata-pick">{t("pick")}</div>}
          </div>
        </div>
      )}
      <AddCustomerSheet open={adding} onClose={() => setAdding(false)} onAdded={onAdded} t={t} />
    </div>
  );
}

function AddCustomerSheet({ open, onClose, onAdded, t }: { open: boolean; onClose: () => void; onAdded: (c: KhataCustomer) => void; t: (k: keyof typeof MSG, p?: Record<string, string | number>) => string }) {
  const { locale } = useLocale();
  const [name, setName] = useState(""); const [phone, setPhone] = useState("");
  const [busy, setBusy] = useState(false); const [err, setErr] = useState<string | null>(null);
  const digits = phone.replace(/\D/g, "").replace(/^(91|0)(?=\d{10}$)/, "");
  const phoneOk = /^[6-9]\d{9}$/.test(digits);
  const valid = name.trim().length > 0 && phoneOk;
  async function save() {
    if (!valid) return;
    setBusy(true); setErr(null);
    try { const c = await khata.addCustomer({ name: name.trim(), phone: digits }); setName(""); setPhone(""); onAdded(c); }
    catch (e) { setErr(e instanceof ApiError ? e.message : t("load")); } finally { setBusy(false); }
  }
  return (
    <Sheet side="right" open={open} onOpenChange={(o) => { if (!o && !busy) onClose(); }} title={t("add")} description={t("addSub")} locale={locale}
      footer={<Button className="w-full" variant="primary" loading={busy} disabled={!valid} onClick={() => void save()}>{t("save")}</Button>}>
      <div className="space-y-3 pb-3">
        {err && <Notice tone="danger">{err}</Notice>}
        <Input label={t("name")} value={name} onChange={(e) => setName(e.target.value)} maxLength={200} autoComplete="off" />
        <Input label={t("phone")} value={phone} inputMode="tel" onChange={(e) => setPhone(e.target.value)} maxLength={16} autoComplete="off"
          error={phone.trim() !== "" && !phoneOk ? t("phoneBad") : undefined} />
      </div>
    </Sheet>
  );
}

function Statement({ id, onBack, onChanged, money, t, toast }: { id: string; onBack: () => void; onChanged: () => void; money: (v: string | number | null | undefined) => string; t: (k: keyof typeof MSG, p?: Record<string, string | number>) => string; toast: ReturnType<typeof useNotify> }) {
  const currency = useCurrency();
  const [st, setSt] = useState<KhataStatement | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [amount, setAmount] = useState("");
  const [method, setMethod] = useState<"cash" | "card" | "upi">("cash");
  const [key, setKey] = useState(() => uuid());
  const [busy, setBusy] = useState(false);
  const [vpa, setVpa] = useState<string | null | undefined>(undefined);

  const load = useCallback(async () => {
    try { const s = await khata.statement(id); setSt(s); setAmount((a) => a || s.balance); setError(null); }
    catch (e) { setError(e instanceof ApiError ? e.message : t("load")); }
  }, [id, t]);
  useEffect(() => { void Promise.resolve().then(load); }, [load]);
  useEffect(() => { if (method === "upi" && vpa === undefined) extras.upi().then((r) => setVpa(r.upi_vpa ?? null)).catch(() => setVpa(null)); }, [method, vpa]);

  const upiUri = method === "upi" && vpa && Number(amount) > 0
    ? `upi://pay?pa=${encodeURIComponent(vpa).replace(/%40/g, "@")}&pn=${encodeURIComponent(st?.customer.name ? "Khata" : "Restaurant")}&am=${Number(amount).toFixed(2)}&cu=${encodeURIComponent(currency || "INR")}` : null;

  async function confirm() {
    if (!st || !(Number(amount) > 0)) return;
    setBusy(true);
    try {
      const r = await khata.collect(id, { idempotency_key: key, method, amount: Number(amount).toFixed(2) });
      toast.success(`${t("received")}. ${t("bal")}: ${money(r.balance)}`);
      setKey(uuid()); setAmount(""); await load(); onChanged();
    } catch (e) { toast.error(e instanceof ApiError ? e.message : t("load")); }
    finally { setBusy(false); }
  }

  if (error) return <div className="space-y-3"><Button variant="secondary" onClick={onBack}>{t("back")}</Button><Notice tone="danger">{error}</Notice></div>;
  if (!st) return <Skeleton height={160} />;
  const M = { cash: Banknote, card: CreditCard, upi: QrCode } as const;
  return (
    <div className="space-y-4" data-testid="khata-statement">
      <div className="lg:hidden"><Button variant="secondary" onClick={onBack}>{t("back")}</Button></div>
      <div className="flex items-end justify-between gap-3 rounded-xl border border-border bg-surface p-4">
        <div><p className="text-lg font-bold">{st.customer.name ?? st.customer.phone}</p><p className="text-sm text-fg-muted">{st.customer.phone}</p></div>
        <div className="text-right"><p className="text-xs text-fg-muted">{t("due")}</p><p className="tnum text-2xl font-bold text-danger">{money(st.balance)}</p></div>
      </div>
      {Number(st.balance) > 0 && (
        <div className="space-y-3 rounded-xl border border-border bg-surface-2 p-4">
          <p className="font-semibold">{t("collect")}</p>
          <div className="flex flex-wrap gap-2">
            {(["cash", "card", "upi"] as const).map((m) => { const I = M[m]; return (
              <Button key={m} size="sm" variant={method === m ? "primary" : "secondary"} iconStart={<I />} onClick={() => setMethod(m)}>{t(m)}</Button>); })}
          </div>
          <div className="flex items-end gap-2">
            <div className="flex-1"><Input label={t("amount")} value={amount} inputMode="decimal" onChange={(e) => setAmount(e.target.value.replace(/[^0-9.]/g, ""))} /></div>
            <Button variant="secondary" onClick={() => setAmount(st.balance)}>{t("all")}</Button>
          </div>
          {method === "upi" && (
            <div className="flex flex-col items-center gap-2">{upiUri ? <UpiQr uri={upiUri} /> : <p className="text-sm text-fg-muted">{vpa === null ? t("upiNone") : ""}</p>}</div>
          )}
          <Button variant="primary" className="w-full" loading={busy} disabled={!(Number(amount) > 0)} onClick={() => void confirm()}>{t("confirm")} {Number(amount) > 0 ? money(amount) : ""}</Button>
        </div>
      )}
      {st.days.length === 0 && <p className="rounded-xl border border-dashed border-border p-4 text-sm text-fg-muted">{t("noBills")}</p>}
      <div className="space-y-3">
        {st.days.map((d) => (
          <section key={d.date} className="rounded-xl border border-border bg-surface p-3">
            <div className="mb-2 flex items-center justify-between"><h3 className="font-semibold">{formatDate(d.date)}</h3>
              <span className="tnum text-xs text-fg-muted">{t("billed")} {money(d.billed)} · {t("paid")} {money(d.paid)}</span></div>
            <ul className="space-y-2">
              {d.bills.map((b) => (
                <li key={b.bill_id} className="rounded-lg bg-surface-2 p-2 text-sm">
                  <div className="flex items-center justify-between"><span className="font-medium">{b.invoice} · {formatDateTime(b.at)}</span>
                    <span className={`tnum font-semibold ${Number(b.due) > 0 ? "text-danger" : "text-success"}`}>{Number(b.due) > 0 ? `${t("due")} ${money(b.due)}` : t("paid")}</span></div>
                  <p className="text-fg-muted">{b.lines.map((l) => `${l.name} ×${l.qty}`).join(", ")}</p>
                  {b.payments.length > 0 && <p className="text-xs text-fg-muted">{b.payments.map((p) => `${p.method} ${money(p.amount)} (${formatDate(p.at)})`).join(" · ")}</p>}
                </li>
              ))}
            </ul>
          </section>
        ))}
      </div>
    </div>
  );
}
